"""Faux serveur NIM local : reproduit chaque cas d'échec observé en production.

Le mode est choisi par l'identifiant de modèle demandé (voir :data:`MODES`).
Utilisable dans les tests (`FakeNim()` en contexte) ou à la main ::

    python -m tests.fake_nim --port 8999
    set NIMLAB_UPSTREAM_BASE=http://127.0.0.1:8999/v1 && python app.py

Il n'appelle jamais le vrai service NVIDIA.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

#: Identifiant de modèle -> comportement simulé.
MODES: dict[str, str] = {
    "fake/ok": "réponse en streaming normale",
    "fake/ok-slow": "réponse après un premier jeton lent",
    "fake/reasoning": "uniquement reasoning_content, contenu vide",
    "fake/bavard": "raisonne sans fin, sans jamais produire de contenu",
    "fake/eol": "410 end of life avec date",
    "fake/missing": "404 modèle introuvable",
    "fake/unauthorized": "401 clé refusée",
    "fake/forbidden": "403 accès refusé",
    "fake/limited": "429 avec Retry-After",
    "fake/silent": "200 puis aucun jeton",
    "fake/error": "500 erreur serveur",
    "fake/badrequest": "400 requête refusée",
    "fake/cut": "flux coupé après un jeton",
    "fake/empty": "200 puis flux vide",
    "fake/notsse": "200 mais corps non SSE",
    "fake/tool-ok": "tool_call valide",
    "fake/tool-bad": "tool_call aux arguments JSON invalides",
    "fake/tool-none": "répond du texte au lieu d'appeler l'outil",
}

#: Modèles non conversationnels, pour tester la catégorisation côté client.
OTHER_MODELS = (
    "fake/nv-embedqa-e5-v5",
    "fake/nv-rerankqa-mistral-4b",
    "fake/llama-3.1-nemoguard-8b-content-safety",
    "fake/stable-diffusion-xl",
    "fake/parakeet-ctc-asr",
)

DEFAULT_SILENT_SECONDS = 5.0


def _sse(obj: dict[str, Any]) -> bytes:
    return b"data: " + json.dumps(obj).encode("utf-8") + b"\n\n"


def _chunk(model: str, *, content: str = "", reasoning: str = "", finish: str | None = None) -> dict:
    delta: dict[str, Any] = {}
    if content:
        delta["content"] = content
    if reasoning:
        delta["reasoning_content"] = reasoning
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion.chunk",
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "FakeNIM/1.0"

    # pas de bruit dans la sortie des tests
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D102
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    # ------------------------------------------------------------- utilitaires #

    @property
    def opts(self) -> Any:
        return self.server  # type: ignore[return-value]

    def _json(self, status: int, payload: dict[str, Any], headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _sse_headers(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _auth_ok(self) -> bool:
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return False
        token = header[7:].strip()
        expected = getattr(self.server, "expected_key", None)
        return bool(token) and (expected is None or token == expected)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError:
            return {}
        if not isinstance(data, dict):
            return {}
        # Les tests inspectent la charge utile réellement reçue (plafond de jetons…).
        self.server.derniere_charge = data  # type: ignore[attr-defined]
        return data

    # ------------------------------------------------------------------ routes #

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") == "/v1/models":
            if not self._auth_ok():
                self._json(401, {"error": {"message": "Invalid API key"}})
                return
            now = int(time.time())
            data = [
                {"id": name, "object": "model", "created": now, "owned_by": "fake"}
                for name in list(MODES) + list(OTHER_MODELS)
            ]
            self._json(200, {"object": "list", "data": data})
            return
        self._json(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.rstrip("/") != "/v1/chat/completions":
            self._json(404, {"error": {"message": "not found"}})
            return
        payload = self._read_json()
        model = str(payload.get("model") or "")
        wants_stream = bool(payload.get("stream"))
        wants_tools = bool(payload.get("tools"))

        if model == "fake/unauthorized" or not self._auth_ok():
            self._json(401, {"error": {"message": "Invalid API key"}})
            return
        if model == "fake/forbidden":
            self._json(403, {"error": {"message": "Access to this model is not allowed"}})
            return
        if model == "fake/eol":
            self._json(
                410,
                {
                    "detail": "Model fake/eol reached end of life on 2025-06-01 "
                    "and is no longer available."
                },
            )
            return
        if model == "fake/missing":
            self._json(404, {"error": {"message": "Model not found"}})
            return
        if model == "fake/limited":
            self._json(
                429,
                {"error": {"message": "Too many requests"}},
                {"Retry-After": str(getattr(self.server, "retry_after", 2))},
            )
            return
        if model == "fake/error":
            self._json(500, {"error": {"message": "Internal server error"}})
            return
        if model == "fake/badrequest":
            self._json(400, {"error": {"message": "max_tokens is too large"}})
            return
        if model not in MODES and model not in OTHER_MODELS:
            self._json(404, {"error": {"message": f"Model {model} not found"}})
            return
        if model in OTHER_MODELS:
            self._json(400, {"error": {"message": "This model does not support chat completions"}})
            return

        if wants_tools:
            self._tool_response(model, wants_stream)
            return
        if wants_stream:
            self._stream(model)
            return
        self._json(
            200,
            {
                "id": "chatcmpl-fake",
                "model": model,
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "prêt"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 2, "total_tokens": 14},
            },
        )

    # ------------------------------------------------------------------ modes #

    def _write(self, data: bytes) -> bool:
        try:
            self.wfile.write(data)
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError, OSError):
            return False

    def _stream(self, model: str) -> None:
        if model == "fake/silent":
            self._sse_headers()
            deadline = time.monotonic() + float(getattr(self.server, "silent_seconds", DEFAULT_SILENT_SECONDS))
            while time.monotonic() < deadline:
                if getattr(self.server, "stopping", None) and self.server.stopping.is_set():
                    break
                time.sleep(0.05)
            return
        if model == "fake/notsse":
            body = b"<html>passerelle en vrac</html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if model == "fake/empty":
            self._sse_headers()
            return

        self._sse_headers()
        if model == "fake/ok-slow":
            time.sleep(float(getattr(self.server, "slow_seconds", 0.3)))

        if model == "fake/bavard":
            # Ne se tait jamais : le délai de silence ne peut pas l'arrêter.
            self._sse_headers()
            limite = time.monotonic() + 30.0  # garde-fou pour que les tests finissent
            tour = 0
            while time.monotonic() < limite:
                if not self._write(_sse(_chunk(model, reasoning="je réfléchis encore… "))):
                    return
                tour += 1
                time.sleep(0.02)
            return
        if model == "fake/reasoning":
            pieces = [
                _chunk(model, reasoning="L'utilisateur veut un mot. "),
                _chunk(model, reasoning="Je réponds « prêt »."),
                _chunk(model, finish="stop"),
            ]
        elif model == "fake/cut":
            if self._write(_sse(_chunk(model, content="pr"))):
                time.sleep(0.02)
            try:
                self.connection.close()
            except OSError:
                pass
            return
        else:
            pieces = [
                _chunk(model, content="pr"),
                _chunk(model, content="êt"),
                _chunk(model, finish="stop"),
            ]

        for piece in pieces:
            if not self._write(_sse(piece)):
                return
            time.sleep(0.01)
        usage = {
            "id": "chatcmpl-fake",
            "model": model,
            "choices": [],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
        }
        self._write(_sse(usage))
        self._write(b"data: [DONE]\n\n")

    def _tool_response(self, model: str, wants_stream: bool) -> None:
        if model == "fake/tool-bad":
            arguments = "{timezone: Europe/Paris"  # JSON invalide
        else:
            arguments = json.dumps({"timezone": "Europe/Paris"})

        if model == "fake/tool-none":
            message = {"role": "assistant", "content": "Il est environ 14 h à Paris."}
            finish = "stop"
        else:
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "get_time", "arguments": arguments},
                    }
                ],
            }
            finish = "tool_calls"

        if not wants_stream:
            self._json(
                200,
                {
                    "id": "chatcmpl-fake",
                    "model": model,
                    "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                },
            )
            return

        self._sse_headers()
        delta = dict(message)
        delta.pop("role", None)
        event = {
            "id": "chatcmpl-fake",
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
        self._write(_sse(event))
        self._write(b"data: [DONE]\n\n")


class FakeNim:
    """Faux serveur NIM démarrable en contexte."""

    def __init__(
        self,
        *,
        expected_key: str | None = None,
        silent_seconds: float = DEFAULT_SILENT_SECONDS,
        slow_seconds: float = 0.3,
        retry_after: float = 2,
        verbose: bool = False,
        port: int = 0,
    ) -> None:
        self._server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        self._server.daemon_threads = True
        self._server.expected_key = expected_key  # type: ignore[attr-defined]
        self._server.silent_seconds = silent_seconds  # type: ignore[attr-defined]
        self._server.slow_seconds = slow_seconds  # type: ignore[attr-defined]
        self._server.retry_after = retry_after  # type: ignore[attr-defined]
        self._server.verbose = verbose  # type: ignore[attr-defined]
        self._server.stopping = threading.Event()  # type: ignore[attr-defined]
        self._server.derniere_charge = {}  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    @property
    def derniere_charge(self) -> dict[str, Any]:
        """Dernière charge utile JSON reçue, pour que les tests l'inspectent."""
        return getattr(self._server, "derniere_charge", {})

    @property
    def base(self) -> str:
        """Base d'API à passer à NIM Lab."""
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self) -> "FakeNim":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.stopping.set()  # type: ignore[attr-defined]
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    def __enter__(self) -> "FakeNim":
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()


def main() -> None:
    """Point d'entrée manuel."""
    parser = argparse.ArgumentParser(description="Faux serveur NIM pour NIM Lab")
    parser.add_argument("--port", type=int, default=8999)
    parser.add_argument("--silent-seconds", type=float, default=DEFAULT_SILENT_SECONDS)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    fake = FakeNim(port=args.port, silent_seconds=args.silent_seconds, verbose=not args.quiet)
    fake.start()
    print(f"Faux NIM sur {fake.base}")
    print("Modes :")
    for name, description in MODES.items():
        print(f"  {name:22s} {description}")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nArrêt du faux NIM.")
    finally:
        fake.stop()


if __name__ == "__main__":
    main()
