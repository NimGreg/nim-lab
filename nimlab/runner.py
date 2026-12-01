"""Orchestration d'un run de test : file d'attente, progression, arrêt, archivage."""

from __future__ import annotations

import itertools
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator

from . import classify
from .config import Settings
from .probe import ProbeResult, probe_model
from .ratelimit import RateLimiter
from .storage import ResultStore

MAX_LIVE_RUNS = 5


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(slots=True)
class RunOptions:
    """Options d'un run, telles que demandées par l'interface."""

    tool_test: bool = False
    timeout: float = 60.0
    max_tokens: int = 256
    concurrency: int = 3
    rpm: int = 30

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_test": self.tool_test,
            "timeout": self.timeout,
            "max_tokens": self.max_tokens,
            "concurrency": self.concurrency,
            "rpm": self.rpm,
        }


def estimate_requests(model_count: int, tool_test: bool) -> int:
    """Nombre de requêtes amont que le run va consommer, au maximum."""
    return model_count * (2 if tool_test else 1)


class ProbeRun:
    """Un run de test de modèles, exécuté en arrière-plan."""

    def __init__(
        self,
        models: list[str],
        options: RunOptions,
        *,
        api_key: str,
        settings: Settings,
        limiter: RateLimiter,
        store: ResultStore | None = None,
    ) -> None:
        self.id = f"run-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
        self.models = list(models)
        self.options = options
        self.settings = settings
        self.state = "pending"
        self.started_at = _now_iso()
        self.finished_at: str | None = None
        self.results: list[ProbeResult] = []
        self.requests_used = 0
        self.estimated_requests = estimate_requests(len(self.models), options.tool_test)

        self._api_key = api_key
        self._limiter = limiter
        self._store = store
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._events: list[dict[str, Any]] = []
        self._seq = itertools.count(1)
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ événements #

    def _emit(self, kind: str, **payload: Any) -> None:
        event = {"seq": next(self._seq), "type": kind, "at": _now_iso(), **payload}
        with self._cond:
            self._events.append(event)
            self._cond.notify_all()

    def events_since(self, index: int) -> list[dict[str, Any]]:
        with self._cond:
            return self._events[index:]

    def iter_events(self, from_index: int = 0, tick: float = 1.0) -> Iterator[dict[str, Any] | None]:
        """Itère les événements du run ; `None` sert de battement pour le SSE."""
        index = from_index
        while True:
            with self._cond:
                while index >= len(self._events) and self.state in ("pending", "running"):
                    if not self._cond.wait(timeout=tick):
                        yield None
                pending = self._events[index:]
                index = len(self._events)
                done = self.state not in ("pending", "running")
            for event in pending:
                yield event
            if done and not pending:
                return

    # ------------------------------------------------------------ exécution #

    def start(self) -> None:
        if self._thread is not None:
            return
        self.state = "running"
        self._emit(
            "run_started",
            run=self.summary(),
            models=self.models,
            estimated_requests=self.estimated_requests,
        )
        self._thread = threading.Thread(target=self._run, name=f"probe-{self.id}", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        workers = max(1, min(self.options.concurrency, len(self.models) or 1))
        try:
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="probe") as pool:
                futures = {
                    pool.submit(self._probe_one, model): model for model in self.models
                }
                for future in futures:
                    future.add_done_callback(lambda _f: None)
                for future, model in futures.items():
                    try:
                        result = future.result()
                    except Exception as exc:  # noqa: BLE001 - un modèle ne doit pas tuer le run
                        result = ProbeResult(model, classify.NETWORK, f"erreur interne : {exc}")
                    self._record(result)
        except Exception as exc:  # noqa: BLE001
            self.state = "error"
            self._emit("error", message=f"run interrompu : {exc}")
        finally:
            if self.state == "running":
                self.state = "stopped" if self._stop.is_set() else "done"
            self.finished_at = _now_iso()
            self._archive()
            self._emit("run_finished", run=self.summary())

    def _probe_one(self, model: str) -> ProbeResult:
        if self._stop.is_set():
            return ProbeResult(model, classify.STOPPED, "arrêt demandé")
        return probe_model(
            model,
            api_key=self._api_key,
            upstream_base=self.settings.upstream_base,
            limiter=self._limiter,
            stop_event=self._stop,
            timeout=self.options.timeout,
            max_tokens=self.options.max_tokens,
            with_tools=self.options.tool_test,
        )

    def _record(self, result: ProbeResult) -> None:
        self.results.append(result)
        self.requests_used += result.requests_used
        self._emit(
            "result",
            result=result.to_dict(),
            done=len(self.results),
            total=len(self.models),
            requests_used=self.requests_used,
        )

    def stop(self) -> None:
        """Demande l'arrêt : plus aucune requête n'est envoyée."""
        self._stop.set()
        self._emit("stopping")
        with self._cond:
            self._cond.notify_all()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    # -------------------------------------------------------------- rapports #

    def summary(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for result in self.results:
            counts[result.verdict] = counts.get(result.verdict, 0) + 1
        return {
            "id": self.id,
            "state": self.state,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "total": len(self.models),
            "done": len(self.results),
            "counts": counts,
            "ok": counts.get(classify.OK, 0),
            "options": self.options.to_dict(),
            "upstream": self.settings.upstream_base,
            "estimated_requests": self.estimated_requests,
            "requests_used": self.requests_used,
        }

    def to_dict(self) -> dict[str, Any]:
        data = self.summary()
        data["results"] = [result.to_dict() for result in self.results]
        return data

    def _archive(self) -> None:
        if self._store is None:
            return
        try:
            self._store.save_run(self.to_dict())
        except OSError as exc:  # pragma: no cover - disque plein, droits…
            self._emit("error", message=f"résultats non enregistrés : {exc}")


class RunRegistry:
    """Garde les derniers runs en mémoire pour le suivi en direct."""

    def __init__(self, max_runs: int = MAX_LIVE_RUNS) -> None:
        self._runs: dict[str, ProbeRun] = {}
        self._order: list[str] = []
        self._lock = threading.Lock()
        self._max = max_runs

    def add(self, run: ProbeRun) -> None:
        with self._lock:
            self._runs[run.id] = run
            self._order.append(run.id)
            while len(self._order) > self._max:
                old = self._order.pop(0)
                self._runs.pop(old, None)

    def get(self, run_id: str) -> ProbeRun | None:
        with self._lock:
            return self._runs.get(run_id)

    def active(self) -> ProbeRun | None:
        """Dernier run encore en cours, s'il y en a un."""
        with self._lock:
            for run_id in reversed(self._order):
                run = self._runs.get(run_id)
                if run and run.state in ("pending", "running"):
                    return run
        return None

    def stop_all(self) -> None:
        with self._lock:
            runs = list(self._runs.values())
        for run in runs:
            run.stop()
