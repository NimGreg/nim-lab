"""Relais vers NIM : liste blanche stricte, streaming SSE, erreurs typées.

Aucune URL arbitraire : seuls les couples (méthode, chemin) de
:data:`nimlab.config.ALLOWED_UPSTREAM` sont acceptés, et la base vient
uniquement des réglages du serveur.
"""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import IO, Iterator

from . import config

USER_AGENT = "NIMLab/1.0 (outil local)"
READ_CHUNK = 4096


class UpstreamError(RuntimeError):
    """Échec réseau, DNS, TLS ou délai dépassé avant toute réponse HTTP."""

    def __init__(self, message: str, *, kind: str = "network") -> None:
        super().__init__(message)
        self.kind = kind


class UpstreamTimeout(UpstreamError):
    """Aucun octet reçu dans le délai imparti."""

    def __init__(self, message: str = "délai dépassé sans réponse") -> None:
        super().__init__(message, kind="timeout")


class NotAllowed(ValueError):
    """La requête demandée n'est pas dans la liste blanche du relais."""


@dataclass(slots=True)
class UpstreamResponse:
    """Réponse amont, corps non encore lu."""

    status: int
    headers: dict[str, str]
    stream: IO[bytes]
    url: str
    #: Octets lus par :func:`iter_sse` (sert à distinguer flux vide et hors format).
    bytes_read: int = 0

    def read_text(self, limit: int = 64_000) -> str:
        """Lit le corps (tronqué) en texte, sans lever."""
        try:
            raw = self.stream.read(limit) or b""
        except (OSError, ValueError):
            return ""
        return raw.decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self.stream.close()
        except Exception:  # noqa: BLE001 - fermeture best effort
            pass

def check_allowed(method: str, path: str) -> None:
    """Lève :class:`NotAllowed` si (méthode, chemin) n'est pas autorisé."""
    if (method.upper(), path) not in config.ALLOWED_UPSTREAM:
        raise NotAllowed(f"relais refusé pour {method.upper()} {path}")


def build_url(upstream_base: str, path: str) -> str:
    """Compose l'URL amont à partir de la base configurée et d'un chemin blanc."""
    if not path.startswith("/") or "//" in path or ".." in path:
        raise NotAllowed(f"chemin amont invalide : {path!r}")
    return f"{upstream_base}{path}"


def open_upstream(
    *,
    method: str,
    path: str,
    api_key: str,
    upstream_base: str,
    payload: dict[str, object] | None = None,
    timeout: float = 30.0,
    stream: bool = False,
) -> UpstreamResponse:
    """Ouvre une requête vers NIM et renvoie la réponse (corps non lu).

    Les erreurs HTTP (4xx/5xx) sont renvoyées comme réponses normales ; seules
    les pannes réseau lèvent :class:`UpstreamError`.
    """
    method = method.upper()
    check_allowed(method, path)
    url = build_url(upstream_base, path)

    body = None
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "text/event-stream" if stream else "application/json",
        "User-Agent": USER_AGENT,
    }
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        response = urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 - URL en liste blanche
    except urllib.error.HTTPError as exc:  # réponse HTTP d'erreur : exploitable
        return UpstreamResponse(
            status=exc.code,
            headers={k: v for k, v in exc.headers.items()},
            stream=exc,
            url=url,
        )
    except socket.timeout as exc:  # pragma: no cover - dépend du réseau
        raise UpstreamTimeout(str(exc) or "délai dépassé") from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, socket.timeout):
            raise UpstreamTimeout() from exc
        raise UpstreamError(f"amont injoignable : {reason}") from exc
    except OSError as exc:
        raise UpstreamError(f"erreur réseau : {exc}") from exc

    return UpstreamResponse(
        status=getattr(response, "status", 200),
        headers={k: v for k, v in response.headers.items()},
        stream=response,
        url=url,
    )


def iter_sse(response: UpstreamResponse) -> Iterator[tuple[float, str]]:
    """Découpe un flux SSE amont en payloads `data:`, avec l'instant de réception.

    Lève :class:`UpstreamTimeout` si le socket expire en cours de flux.
    """
    buffer = b""
    while True:
        try:
            chunk = response.stream.read(READ_CHUNK)
        except socket.timeout as exc:
            raise UpstreamTimeout("flux interrompu par un délai d'attente") from exc
        except (OSError, ValueError) as exc:
            raise UpstreamError(f"flux amont coupé : {exc}") from exc
        now = time.monotonic()
        if not chunk:
            break
        response.bytes_read += len(chunk)
        buffer += chunk
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            text = line.strip().decode("utf-8", errors="replace")
            if not text or text.startswith(":"):
                continue
            if text.startswith("data:"):
                yield now, text[5:].strip()
    tail = buffer.strip().decode("utf-8", errors="replace")
    if tail.startswith("data:"):
        yield time.monotonic(), tail[5:].strip()


def parse_sse_json(payload: str) -> dict[str, object] | None:
    """Décode un payload SSE JSON ; renvoie None pour `[DONE]` ou du bruit."""
    if not payload or payload == "[DONE]":
        return None
    try:
        data = json.loads(payload)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def extract_delta(event: dict[str, object]) -> tuple[str, str, str | None, dict | None]:
    """Extrait (contenu, raisonnement, finish_reason, tool_calls) d'un événement."""
    choices = event.get("choices")
    if not isinstance(choices, list) or not choices:
        return "", "", None, None
    first = choices[0]
    if not isinstance(first, dict):
        return "", "", None, None
    delta = first.get("delta")
    if not isinstance(delta, dict):
        delta = first.get("message") if isinstance(first.get("message"), dict) else {}
    content = delta.get("content") or ""
    reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
    tool_calls = delta.get("tool_calls") if isinstance(delta.get("tool_calls"), list) else None
    finish = first.get("finish_reason")
    return (
        content if isinstance(content, str) else "",
        reasoning if isinstance(reasoning, str) else "",
        finish if isinstance(finish, str) else None,
        tool_calls,
    )
