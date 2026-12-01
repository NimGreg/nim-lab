"""Limiteur de débit partagé : concurrence + budget de requêtes par minute.

Un seul limiteur sert à la fois les tests de modèles et le chat, pour que le
compteur affiché corresponde à tout ce que ce serveur a envoyé.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Callable, Iterator

#: Pas de réveil maximal, pour rester réactif au bouton Arrêter.
POLL_INTERVAL = 0.25


class RateLimiter:
    """Autorise au plus `concurrency` appels simultanés et `rpm` par fenêtre."""

    def __init__(
        self,
        rpm: int,
        concurrency: int,
        *,
        window: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if rpm < 1 or concurrency < 1:
            raise ValueError("rpm et concurrency doivent valoir au moins 1")
        self._rpm = int(rpm)
        self._concurrency = int(concurrency)
        self._window = float(window)
        self._clock = clock
        self._cond = threading.Condition()
        self._sent: deque[float] = deque()
        self._active = 0
        self._queued = 0
        self._paused_until = 0.0
        self._total_sent = 0

    # ----------------------------------------------------------------- état #

    def configure(self, *, rpm: int | None = None, concurrency: int | None = None) -> None:
        """Change le budget à chaud ; les appels en cours ne sont pas interrompus."""
        with self._cond:
            if rpm is not None:
                self._rpm = max(1, int(rpm))
            if concurrency is not None:
                self._concurrency = max(1, int(concurrency))
            self._cond.notify_all()

    def _prune(self, now: float) -> None:
        horizon = now - self._window
        while self._sent and self._sent[0] <= horizon:
            self._sent.popleft()

    def compute_wait(self, now: float) -> float:
        """Attente nécessaire avant d'avoir le droit d'envoyer (0 si libre).

        À appeler avec le verrou tenu ; exposé pour les tests unitaires.
        """
        self._prune(now)
        if self._active >= self._concurrency:
            return POLL_INTERVAL
        if now < self._paused_until:
            return self._paused_until - now
        if len(self._sent) >= self._rpm:
            return max(0.0, self._sent[0] + self._window - now)
        return 0.0

    def sent_last_minute(self) -> int:
        with self._cond:
            self._prune(self._clock())
            return len(self._sent)

    def snapshot(self) -> dict[str, object]:
        """Vue instantanée destinée à l'interface."""
        with self._cond:
            now = self._clock()
            self._prune(now)
            return {
                "rpm": self._rpm,
                "concurrency": self._concurrency,
                "window": self._window,
                "sent_last_window": len(self._sent),
                "active": self._active,
                "queued": self._queued,
                "paused_for": max(0.0, round(self._paused_until - now, 2)),
                "total_sent": self._total_sent,
            }

    # --------------------------------------------------------------- jetons #

    def acquire(
        self,
        stop_event: threading.Event | None = None,
        timeout: float | None = None,
    ) -> bool:
        """Attend un jeton. Renvoie False si arrêt demandé ou délai dépassé."""
        deadline = None if timeout is None else self._clock() + timeout
        with self._cond:
            self._queued += 1
            try:
                while True:
                    if stop_event is not None and stop_event.is_set():
                        return False
                    now = self._clock()
                    wait = self.compute_wait(now)
                    if wait <= 0.0:
                        self._active += 1
                        self._sent.append(now)
                        self._total_sent += 1
                        return True
                    if deadline is not None and now >= deadline:
                        return False
                    if deadline is not None:
                        wait = min(wait, max(0.0, deadline - now))
                    self._cond.wait(min(wait, POLL_INTERVAL))
            finally:
                self._queued -= 1

    def release(self) -> None:
        """Rend un jeton de concurrence."""
        with self._cond:
            self._active = max(0, self._active - 1)
            self._cond.notify_all()

    @contextmanager
    def slot(
        self,
        stop_event: threading.Event | None = None,
        timeout: float | None = None,
    ) -> Iterator[bool]:
        """Contexte qui tient un jeton ; la valeur dit s'il a été obtenu."""
        granted = self.acquire(stop_event, timeout)
        try:
            yield granted
        finally:
            if granted:
                self.release()

    def note_retry_after(self, seconds: float | None) -> None:
        """Met tout le limiteur en pause après un 429 (respect de Retry-After)."""
        if not seconds or seconds <= 0:
            seconds = 1.0
        with self._cond:
            self._paused_until = max(self._paused_until, self._clock() + float(seconds))
            self._cond.notify_all()

    def pause_for(self, seconds: float) -> None:
        """Alias explicite de :meth:`note_retry_after`."""
        self.note_retry_after(seconds)
