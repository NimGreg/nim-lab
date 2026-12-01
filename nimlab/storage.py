"""Conservation des runs de test dans un fichier JSON local.

Jamais de clé API : tout texte stocké passe par :func:`nimlab.keystore.scrub`.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from .keystore import scrub

MAX_RUNS = 50


def sanitize(value: Any) -> Any:
    """Copie récursive d'une structure JSON en masquant tout motif de clé."""
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, dict):
        return {str(k): sanitize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize(item) for item in value]
    return value


class ResultStore:
    """Historique des runs, un seul fichier JSON réécrit atomiquement."""

    def __init__(self, path: Path, max_runs: int = MAX_RUNS) -> None:
        self.path = Path(path)
        self.max_runs = max_runs
        self._lock = threading.Lock()

    def _read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        runs = data.get("runs") if isinstance(data, dict) else data
        return [run for run in runs if isinstance(run, dict)] if isinstance(runs, list) else []

    def _write_all(self, runs: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "runs": runs[: self.max_runs]}
        handle = tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", delete=False, dir=str(self.path.parent), suffix=".tmp"
        )
        try:
            with handle as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=1)
            os.replace(handle.name, self.path)
        except BaseException:
            Path(handle.name).unlink(missing_ok=True)
            raise

    def save_run(self, run: dict[str, Any]) -> None:
        """Insère ou met à jour un run (identifié par `id`)."""
        clean = sanitize(run)
        run_id = clean.get("id")
        with self._lock:
            runs = [item for item in self._read_all() if item.get("id") != run_id]
            runs.insert(0, clean)
            self._write_all(runs)

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        """Résumés des runs, du plus récent au plus ancien."""
        with self._lock:
            runs = self._read_all()
        return [_summary(run) for run in runs[:limit]]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            for run in self._read_all():
                if run.get("id") == run_id:
                    return run
        return None

    def ok_models(self, run_id: str | None = None) -> list[str]:
        """Identifiants des modèles OK d'un run (le dernier par défaut)."""
        with self._lock:
            runs = self._read_all()
        run = None
        if run_id:
            run = next((item for item in runs if item.get("id") == run_id), None)
        elif runs:
            run = runs[0]
        if not run:
            return []
        return [
            str(result.get("model"))
            for result in run.get("results", [])
            if isinstance(result, dict) and result.get("ok")
        ]


def _summary(run: dict[str, Any]) -> dict[str, Any]:
    results = run.get("results", [])
    counts: dict[str, int] = {}
    for result in results:
        if isinstance(result, dict):
            key = str(result.get("verdict", "?"))
            counts[key] = counts.get(key, 0) + 1
    return {
        "id": run.get("id"),
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at"),
        "state": run.get("state"),
        "upstream": run.get("upstream"),
        "options": run.get("options", {}),
        "total": len(results),
        "ok": counts.get("ok", 0),
        "counts": counts,
        "requests_used": run.get("requests_used", 0),
    }
