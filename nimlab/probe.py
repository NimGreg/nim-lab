"""Test d'un modèle : un appel en streaming, mesures et verdict.

Un test « répond / ne répond pas » coûte une requête amont ; le test facultatif
de tool calling en coûte une seconde.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from . import classify, keystore, upstream
from .ratelimit import RateLimiter

#: Prompt court et fixe, identique pour tous les modèles.
#:
#: En anglais, et il le reste quelle que soit la langue de l'interface : c'est
#: un paramètre de la mesure. Le faire varier rendrait deux résultats
#: incomparables pour une raison étrangère au modèle, et le catalogue NVIDIA
#: est peuplé de modèles entraînés d'abord en anglais.
PROBE_PROMPT = "Reply with only the word: ready"

#: Prompt du test de tool calling, anglais pour la même raison.
TOOL_PROMPT = (
    "What time is it in Paris? You must call the get_time tool with the "
    "Europe/Paris time zone. Do not write any text."
)

#: Outil factice imposé au modèle pour le test de tool calling.
TOOL_SPEC: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_time",
            "description": "Returns the current time in a time zone.",
            "parameters": {
                "type": "object",
                "properties": {
                    "timezone": {
                        "type": "string",
                        "description": "IANA time zone, for example Europe/Paris.",
                    }
                },
                "required": ["timezone"],
            },
        },
    }
]

#: On arrête de lire dès qu'on a de quoi juger : inutile de brûler des jetons.
MAX_CONTENT_CHARS = 120

#: Un modèle à raisonnement peut penser très longtemps sans produire un jeton de
#: réponse. Sans plafond de jetons, rien ne bornait sa sonde : on coupe au-delà
#: de ce volume de raisonnement, c'est largement assez pour conclure qu'il répond.
MAX_REASONING_CHARS = 4000
EXCERPT_CHARS = 160

TOOL_OK = "ok"
TOOL_INVALID_ARGS = "invalid_args"
TOOL_WRONG_NAME = "wrong_name"
TOOL_NO_CALL = "no_call"
TOOL_ERROR = "error"
TOOL_SKIPPED = "skipped"

TOOL_LABELS = {
    TOOL_OK: "OUTIL OK",
    TOOL_INVALID_ARGS: "ARGUMENTS INVALIDES",
    TOOL_WRONG_NAME: "MAUVAIS OUTIL",
    TOOL_NO_CALL: "PAS D'APPEL D'OUTIL",
    TOOL_ERROR: "ERREUR",
    TOOL_SKIPPED: "NON TESTÉ",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(slots=True)
class ProbeResult:
    """Mesures et verdict pour un modèle."""

    model: str
    verdict: str
    message: str = ""
    status: int | None = None
    ttft_ms: float | None = None
    total_ms: float | None = None
    chars: int = 0
    approx_tps: float | None = None
    excerpt: str = ""
    used_reasoning: bool = False
    content_empty: bool = False
    truncated: bool = False
    eol_date: str | None = None
    retry_after: float | None = None
    usage: dict[str, Any] | None = None
    tool: dict[str, Any] | None = None
    requests_used: int = 0
    tested_at: str = field(default_factory=_now_iso)
    #: Code stable quand le message vient d'ici plutot que de NIM.
    message_code: str = ""

    @property
    def label(self) -> str:
        return classify.VERDICT_LABELS.get(self.verdict, self.verdict)

    @property
    def ok(self) -> bool:
        return self.verdict in classify.GOOD_VERDICTS

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["label"] = self.label
        data["ok"] = self.ok
        return data


def probe_model(
    model: str,
    *,
    api_key: str,
    upstream_base: str,
    limiter: RateLimiter,
    stop_event: threading.Event | None = None,
    timeout: float = 60.0,
    max_tokens: int = 0,
    with_tools: bool = False,
) -> ProbeResult:
    """Teste un modèle et renvoie son verdict (jamais d'exception attendue)."""
    result = _probe_chat(
        model,
        api_key=api_key,
        upstream_base=upstream_base,
        limiter=limiter,
        stop_event=stop_event,
        timeout=timeout,
        max_tokens=max_tokens,
    )
    if with_tools and result.ok and not (stop_event and stop_event.is_set()):
        tool, used = probe_tool_calling(
            model,
            api_key=api_key,
            upstream_base=upstream_base,
            limiter=limiter,
            stop_event=stop_event,
            timeout=timeout,
        )
        result.tool = tool
        result.requests_used += used
    elif with_tools:
        result.tool = _tool_detail(
            TOOL_SKIPPED,
            "test d'outil ignoré : le modèle ne répond pas",
            code="outil.ignore",
        )
    return result


def _probe_chat(
    model: str,
    *,
    api_key: str,
    upstream_base: str,
    limiter: RateLimiter,
    stop_event: threading.Event | None,
    timeout: float,
    max_tokens: int,
) -> ProbeResult:
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": PROBE_PROMPT}],
        "temperature": 0.0,
        "stream": True,
    }
    if max_tokens:  # 0 = sans plafond : on laisse le modèle finir sa phrase
        payload["max_tokens"] = int(max_tokens)

    if not limiter.acquire(stop_event):
        return ProbeResult(
            model,
            classify.STOPPED,
            "test annulé avant envoi",
            message_code="annule.avant.envoi",
        )

    started = time.monotonic()
    response: upstream.UpstreamResponse | None = None
    try:
        try:
            response = upstream.open_upstream(
                method="POST",
                path="/chat/completions",
                api_key=api_key,
                upstream_base=upstream_base,
                payload=payload,
                timeout=timeout,
                stream=True,
            )
        except upstream.UpstreamTimeout:
            # Délai atteint avant la moindre en-tête HTTP : c'est la connexion
            # qui n'aboutit pas, pas le modèle qui se tait.
            return ProbeResult(
                model,
                classify.NETWORK,
                "aucune réponse HTTP (connexion ou en-têtes) avant la fin du délai",
                total_ms=_ms(started),
                requests_used=1,
                message_code="reseau.sans.reponse",
            )
        except upstream.UpstreamError as exc:
            return ProbeResult(
                model,
                classify.NETWORK,
                keystore.scrub(str(exc), api_key),
                total_ms=_ms(started),
                requests_used=1,
            )

        if response.status != 200:
            body = response.read_text()
            verdict = classify.classify_http(response.status, response.headers, body)
            if verdict.verdict == classify.RATE_LIMITED:
                limiter.note_retry_after(verdict.retry_after)
            return ProbeResult(
                model,
                verdict.verdict,
                keystore.scrub(verdict.message, api_key),
                status=verdict.status,
                eol_date=verdict.eol_date,
                retry_after=verdict.retry_after,
                total_ms=_ms(started),
                requests_used=1,
                message_code=verdict.message_code,
            )

        return _read_probe_stream(
            model,
            response,
            api_key=api_key,
            stop_event=stop_event,
            started=started,
            duree_max=timeout,
        )
    finally:
        if response is not None:
            response.close()
        limiter.release()


def _read_probe_stream(
    model: str,
    response: upstream.UpstreamResponse,
    *,
    api_key: str,
    stop_event: threading.Event | None,
    started: float,
    duree_max: float | None = None,
) -> ProbeResult:
    content: list[str] = []
    reasoning_chars = 0
    ttft: float | None = None
    events = 0
    finished = False
    usage: dict[str, Any] | None = None
    truncated = False

    try:
        for at, payload in upstream.iter_sse(response):
            if stop_event is not None and stop_event.is_set():
                truncated = True
                break
            if payload == "[DONE]":
                finished = True
                break
            event = upstream.parse_sse_json(payload)
            if event is None:
                continue
            events += 1
            if isinstance(event.get("usage"), dict):
                usage = event["usage"]
            if "error" in event and isinstance(event["error"], dict):
                message = classify.extract_message(json.dumps(event["error"]))
                return ProbeResult(
                    model,
                    classify.BAD_STREAM,
                    keystore.scrub(message or "erreur dans le flux", api_key),
                    status=200,
                    total_ms=_ms(started),
                    requests_used=1,
                    message_code="" if message else "flux.erreur",
                )
            text, reasoning, finish, _tools = upstream.extract_delta(event)
            if (text or reasoning) and ttft is None:
                ttft = at - started
            if text:
                content.append(text)
            if reasoning:
                reasoning_chars += len(reasoning)
            if finish:
                finished = True
                break
            if sum(len(piece) for piece in content) >= MAX_CONTENT_CHARS:
                truncated = True
                break
            if reasoning_chars >= MAX_REASONING_CHARS:
                truncated = True
                break
            # Le délai de silence ne protège que du mutisme : un modèle qui parle
            # sans fin ne le déclenche jamais et bloquerait le run entier.
            if duree_max is not None and at - started >= duree_max:
                truncated = True
                break
    except upstream.UpstreamTimeout as exc:
        if ttft is None:
            return ProbeResult(
                model,
                classify.SILENT,
                "aucun jeton reçu avant la fin du délai",
                status=200,
                total_ms=_ms(started),
                requests_used=1,
                message_code="silent",
            )
        truncated = True
        del exc
    except upstream.UpstreamError as exc:
        if ttft is None:
            return ProbeResult(
                model,
                classify.BAD_STREAM,
                keystore.scrub(str(exc), api_key),
                status=200,
                total_ms=_ms(started),
                requests_used=1,
            )
        truncated = True

    total = _ms(started)
    text = "".join(content)
    chars = len(text)

    if ttft is None:
        verdict = classify.BAD_STREAM
        if events:
            message, code = "flux reçu sans aucun contenu ni raisonnement", "flux.sans.contenu"
        elif response.bytes_read:
            message = "réponse reçue mais hors format SSE (aucun événement exploitable)"
            code = "hors.sse"
        else:
            message, code = "flux vide : aucun octet avant la fermeture", "flux.vide"
        return ProbeResult(
            model,
            verdict,
            message,
            status=200,
            total_ms=total,
            requests_used=1,
            truncated=truncated,
            message_code=code,
        )

    approx_tps = None
    if total and total > 0 and (chars or reasoning_chars):
        approx_tps = round(((chars + reasoning_chars) / 4) / (total / 1000.0), 2)

    message, code = "répond", "repond"
    if not chars and reasoning_chars:
        message = "répond uniquement par du raisonnement (reasoning_content)"
        code = "repond.raisonnement"
    elif truncated:
        message, code = "répond (lecture interrompue avant la fin)", "repond.interrompu"
    elif not finished:
        message, code = "répond (flux coupé avant la fin)", "repond.coupe"
        truncated = True

    return ProbeResult(
        model,
        classify.OK,
        message,
        status=200,
        ttft_ms=round(ttft * 1000, 1),
        total_ms=total,
        chars=chars,
        approx_tps=approx_tps,
        excerpt=keystore.scrub(text[:EXCERPT_CHARS].strip(), api_key),
        used_reasoning=reasoning_chars > 0,
        content_empty=chars == 0,
        truncated=truncated,
        usage=usage,
        requests_used=1,
        message_code=code,
    )


def probe_tool_calling(
    model: str,
    *,
    api_key: str,
    upstream_base: str,
    limiter: RateLimiter,
    stop_event: threading.Event | None = None,
    timeout: float = 60.0,
) -> tuple[dict[str, Any], int]:
    """Vérifie qu'un modèle renvoie un tool_call bien formé. Renvoie (détail, requêtes)."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": TOOL_PROMPT}],
        "tools": TOOL_SPEC,
        "tool_choice": "auto",
        "temperature": 0.0,
        "stream": False,
    }

    if not limiter.acquire(stop_event):
        return (
            _tool_detail(
                TOOL_SKIPPED, "test d'outil annulé avant envoi", code="outil.annule"
            ),
            0,
        )

    response: upstream.UpstreamResponse | None = None
    try:
        try:
            response = upstream.open_upstream(
                method="POST",
                path="/chat/completions",
                api_key=api_key,
                upstream_base=upstream_base,
                payload=payload,
                timeout=timeout,
            )
        except upstream.UpstreamError as exc:
            return _tool_detail(TOOL_ERROR, keystore.scrub(str(exc), api_key)), 1

        body = response.read_text()
        if response.status != 200:
            verdict = classify.classify_http(response.status, response.headers, body)
            if verdict.verdict == classify.RATE_LIMITED:
                limiter.note_retry_after(verdict.retry_after)
            return (
                _tool_detail(
                    TOOL_ERROR,
                    keystore.scrub(verdict.message, api_key),
                    status=verdict.status,
                    code=verdict.message_code,
                ),
                1,
            )
        return _evaluate_tool_body(body, api_key), 1
    finally:
        if response is not None:
            response.close()
        limiter.release()


def _tool_detail(
    verdict: str,
    message: str,
    *,
    status: int | None = None,
    name: str | None = None,
    arguments: Any = None,
    code: str = "",
    extrait: str = "",
) -> dict[str, Any]:
    return {
        "requested": True,
        "verdict": verdict,
        "label": TOOL_LABELS.get(verdict, verdict),
        "message": message,
        "message_code": code,
        "extrait": extrait,
        "status": status,
        "name": name,
        "arguments": arguments,
        "ok": verdict == TOOL_OK,
    }


def _evaluate_tool_body(body: str, api_key: str) -> dict[str, Any]:
    """Valide la forme d'un tool_call renvoyé par le modèle."""
    try:
        data = json.loads(body)
    except ValueError:
        return _tool_detail(TOOL_ERROR, "réponse non JSON", status=200, code="outil.non.json")

    choices = data.get("choices") if isinstance(data, dict) else None
    message = {}
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message") or choices[0].get("delta") or {}
    calls = message.get("tool_calls") if isinstance(message, dict) else None

    if not isinstance(calls, list) or not calls:
        text = message.get("content") if isinstance(message, dict) else None
        excerpt = keystore.scrub((text or "")[:120], api_key)
        return _tool_detail(
            TOOL_NO_CALL,
            f"aucun tool_call ; texte renvoyé : {excerpt!r}" if excerpt else "aucun tool_call",
            status=200,
            code="outil.sans.appel.texte" if excerpt else "outil.sans.appel",
            extrait=excerpt,
        )

    call = calls[0] if isinstance(calls[0], dict) else {}
    function = call.get("function") if isinstance(call.get("function"), dict) else {}
    name = function.get("name")
    raw_args = function.get("arguments")

    if name != TOOL_SPEC[0]["function"]["name"]:
        return _tool_detail(
            TOOL_WRONG_NAME,
            f"outil inattendu : {name!r}",
            status=200,
            name=name,
            code="outil.mauvais.nom",
        )

    if isinstance(raw_args, dict):
        parsed: Any = raw_args
    else:
        try:
            parsed = json.loads(raw_args or "")
        except (ValueError, TypeError):
            return _tool_detail(
                TOOL_INVALID_ARGS,
                "arguments non décodables en JSON",
                status=200,
                name=name,
                arguments=keystore.scrub(str(raw_args)[:200], api_key),
                code="outil.args.illisibles",
            )

    if not isinstance(parsed, dict):
        return _tool_detail(
            TOOL_INVALID_ARGS,
            "arguments JSON qui ne sont pas un objet",
            status=200,
            name=name,
            code="outil.args.pas.objet",
        )

    return _tool_detail(
        TOOL_OK,
        "tool_call bien formé",
        status=200,
        name=name,
        arguments=parsed,
        code="outil.bien.forme",
    )


def _ms(started: float) -> float:
    return round((time.monotonic() - started) * 1000, 1)
