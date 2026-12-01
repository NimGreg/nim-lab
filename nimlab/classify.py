"""Classification des réponses amont et catégorisation des modèles.

Deux rôles distincts :

* :func:`classify_http` traduit un statut HTTP NIM en verdict exploitable
  (RETIRÉ, INTROUVABLE, LIMITÉ…) avec un message lisible en français ;
* :func:`categorize_model` devine si un identifiant de modèle est un modèle de
  chat ou autre chose (embeddings, garde-fou, rerank, vision, audio, image…).
  L'heuristique est la liste :data:`NON_CHAT_PATTERNS`, volontairement simple et
  modifiable : l'interface permet en plus de reclasser un modèle à la main.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime

# --------------------------------------------------------------------------- #
# Verdicts
# --------------------------------------------------------------------------- #

OK = "ok"
EOL = "eol"
NOT_FOUND = "not_found"
AUTH = "auth"
RATE_LIMITED = "rate_limited"
SILENT = "silent"
SERVER_ERROR = "server_error"
NETWORK = "network"
BAD_REQUEST = "bad_request"
BAD_STREAM = "bad_stream"
STOPPED = "stopped"
NO_KEY = "no_key"

#: Libellés affichés dans l'interface.
VERDICT_LABELS: dict[str, str] = {
    OK: "OK",
    EOL: "RETIRÉ",
    NOT_FOUND: "INTROUVABLE",
    AUTH: "CLÉ REFUSÉE",
    RATE_LIMITED: "LIMITÉ",
    SILENT: "SILENCIEUX",
    SERVER_ERROR: "ERREUR SERVEUR",
    NETWORK: "RÉSEAU",
    BAD_REQUEST: "REQUÊTE REFUSÉE",
    BAD_STREAM: "FLUX INVALIDE",
    STOPPED: "ARRÊTÉ",
    NO_KEY: "CLÉ MANQUANTE",
}

#: Verdicts considérés comme « le modèle répond ».
GOOD_VERDICTS = frozenset({OK})


@dataclass(slots=True)
class Classification:
    """Résultat de l'analyse d'une réponse amont."""

    verdict: str
    message: str
    status: int | None = None
    retry_after: float | None = None
    eol_date: str | None = None
    detail: dict[str, object] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return VERDICT_LABELS.get(self.verdict, self.verdict)

    def to_dict(self) -> dict[str, object]:
        return {
            "verdict": self.verdict,
            "label": self.label,
            "message": self.message,
            "status": self.status,
            "retry_after": self.retry_after,
            "eol_date": self.eol_date,
            "detail": self.detail,
        }


_DATE_PATTERNS = (
    re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"),
    re.compile(r"\b(\d{4}/\d{2}/\d{2})\b"),
    re.compile(
        r"\b((?:January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+\d{1,2},?\s+\d{4})\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|"
        r"November|December)\s+\d{4})\b",
        re.IGNORECASE,
    ),
)


def extract_message(body: str) -> str:
    """Extrait un message lisible d'un corps d'erreur JSON ou texte."""
    text = (body or "").strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return text[:500]
    return _message_from_json(data)[:500]


def _message_from_json(data: object) -> str:
    if isinstance(data, str):
        return data.strip()
    if isinstance(data, list):
        return " ".join(_message_from_json(item) for item in data if item).strip()
    if isinstance(data, dict):
        for key in ("message", "detail", "title", "error_message", "reason"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, (dict, list)) and value:
                nested = _message_from_json(value)
                if nested:
                    return nested
        error = data.get("error")
        if error is not None and error is not data:
            nested = _message_from_json(error)
            if nested:
                return nested
        return json.dumps(data, ensure_ascii=False)[:500]
    return ""


def extract_eol_date(text: str) -> str | None:
    """Repère une date de fin de vie dans un message d'erreur, si présente."""
    for pattern in _DATE_PATTERNS:
        found = pattern.search(text or "")
        if found:
            return found.group(1)
    return None


def parse_retry_after(value: str | None) -> float | None:
    """Convertit un en-tête Retry-After (secondes ou date HTTP) en secondes."""
    if value is None:
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        from datetime import datetime, timezone

        when = parsedate_to_datetime(raw)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, IndexError):
        return None


def classify_http(
    status: int,
    headers: dict[str, str] | None = None,
    body: str = "",
) -> Classification:
    """Traduit un statut HTTP amont en :class:`Classification`."""
    head = {k.lower(): v for k, v in (headers or {}).items()}
    message = extract_message(body)

    if 200 <= status < 300:
        return Classification(OK, message or "réponse acceptée", status=status)

    if status == 410:
        eol = extract_eol_date(message) or extract_eol_date(body)
        text = message or "modèle retiré du catalogue (end of life)"
        return Classification(EOL, text, status=status, eol_date=eol)

    if status == 404:
        return Classification(
            NOT_FOUND, message or "modèle introuvable sur ce point d'accès", status=status
        )

    if status in (401, 403):
        return Classification(
            AUTH, message or "clé API refusée ou sans accès à ce modèle", status=status
        )

    if status == 429:
        retry = parse_retry_after(head.get("retry-after"))
        suffix = f" — réessayer dans {retry:.0f} s" if retry is not None else ""
        return Classification(
            RATE_LIMITED,
            (message or "plafond de requêtes atteint") + suffix,
            status=status,
            retry_after=retry,
        )

    if 500 <= status < 600:
        return Classification(
            SERVER_ERROR, message or f"erreur serveur amont ({status})", status=status
        )

    return Classification(
        BAD_REQUEST, message or f"requête refusée ({status})", status=status
    )


# --------------------------------------------------------------------------- #
# Catégorisation des modèles
# --------------------------------------------------------------------------- #

#: Heuristique modifiable : (motif dans l'identifiant, famille, raison affichée).
NON_CHAT_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("embedqa", "embeddings", "modèle d'embeddings"),
    ("embed", "embeddings", "modèle d'embeddings"),
    ("embedding", "embeddings", "modèle d'embeddings"),
    ("rerank", "rerank", "modèle de reclassement"),
    ("retriever", "rerank", "modèle de recherche"),
    ("nemoguard", "garde-fou", "modèle de garde-fou / sécurité"),
    ("guard", "garde-fou", "modèle de garde-fou / sécurité"),
    ("shield", "garde-fou", "modèle de garde-fou / sécurité"),
    ("safety", "garde-fou", "modèle de garde-fou / sécurité"),
    ("topic-control", "garde-fou", "contrôle de sujet"),
    ("jailbreak", "garde-fou", "détection de contournement"),
    ("clip", "vision", "encodeur image/texte"),
    ("dinov", "vision", "encodeur visuel"),
    ("ocr", "document", "reconnaissance de texte"),
    ("paddle", "document", "analyse de document"),
    ("parse", "document", "analyse de document"),
    ("table-structure", "document", "analyse de tableau"),
    ("graphic-elements", "document", "analyse de document"),
    ("page-element", "document", "analyse de document"),
    ("deplot", "document", "analyse de graphique"),
    ("translat", "traduction", "modèle de traduction"),
    ("seamless", "traduction", "traduction parole/texte"),
    ("megatron-1b-nmt", "traduction", "modèle de traduction"),
    ("riva", "audio", "modèle audio"),
    ("whisper", "audio", "transcription audio"),
    ("parakeet", "audio", "transcription audio"),
    ("canary", "audio", "transcription audio"),
    ("fastpitch", "audio", "synthèse vocale"),
    ("audio2face", "audio", "animation faciale"),
    ("stable-diffusion", "image", "génération d'images"),
    ("sdxl", "image", "génération d'images"),
    ("flux", "image", "génération d'images"),
    ("sana", "image", "génération d'images"),
    ("consistory", "image", "génération d'images"),
    ("edify", "image", "génération d'images/3D"),
    ("cosmos", "vidéo", "modèle vidéo/monde"),
    ("depth", "vision", "estimation de profondeur"),
    ("segment", "vision", "segmentation"),
    ("grounding", "vision", "détection d'objets"),
    ("molmim", "science", "modèle moléculaire"),
    ("genmol", "science", "modèle moléculaire"),
    ("diffdock", "science", "amarrage moléculaire"),
    ("esmfold", "science", "repliement de protéines"),
    ("alphafold", "science", "repliement de protéines"),
    ("proteinmpnn", "science", "conception de protéines"),
    ("rfdiffusion", "science", "conception de protéines"),
    ("evo2", "science", "modèle génomique"),
    ("geneformer", "science", "modèle génomique"),
    ("earth2", "science", "modèle météo"),
    ("fourcastnet", "science", "modèle météo"),
    ("protein", "science", "modèle de protéines"),
)

#: Exceptions à l'heuristique : identifiants à traiter comme du chat malgré un
#: motif non-chat présent dans leur nom. À compléter au besoin.
CHAT_OVERRIDES: frozenset[str] = frozenset()


@dataclass(slots=True)
class ModelCategory:
    """Catégorie devinée pour un modèle."""

    category: str  # "chat" | "other"
    family: str
    reason: str

    def to_dict(self) -> dict[str, str]:
        return {"category": self.category, "family": self.family, "reason": self.reason}


def categorize_model(model_id: str) -> ModelCategory:
    """Devine si `model_id` est un modèle de chat ou un autre type de modèle."""
    ident = (model_id or "").lower()
    if ident in CHAT_OVERRIDES:
        return ModelCategory("chat", "chat", "forcé comme modèle de chat")
    for needle, family, reason in NON_CHAT_PATTERNS:
        if needle in ident:
            return ModelCategory("other", family, reason)
    return ModelCategory("chat", "chat", "supposé conversationnel (aucun motif non-chat)")
