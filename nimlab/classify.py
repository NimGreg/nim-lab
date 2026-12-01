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
    #: Code stable quand le message vient d'ici plutot que de NIM : l'interface
    #: le traduit, tandis qu'un texte amont est laisse tel quel.
    message_code: str = ""

    @property
    def label(self) -> str:
        return VERDICT_LABELS.get(self.verdict, self.verdict)

    def to_dict(self) -> dict[str, object]:
        return {
            "verdict": self.verdict,
            "label": self.label,
            "message": self.message,
            "message_code": self.message_code,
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
        if message:
            return Classification(OK, message, status=status)
        return Classification(OK, "réponse acceptée", status=status, message_code="accepted")

    if status == 410:
        eol = extract_eol_date(message) or extract_eol_date(body)
        if message:
            return Classification(EOL, message, status=status, eol_date=eol)
        return Classification(
            EOL,
            "modèle retiré du catalogue (end of life)",
            status=status,
            eol_date=eol,
            message_code="eol",
        )

    if status == 404:
        if message:
            return Classification(NOT_FOUND, message, status=status)
        return Classification(
            NOT_FOUND,
            "modèle introuvable sur ce point d'accès",
            status=status,
            message_code="not_found",
        )

    if status in (401, 403):
        if message:
            return Classification(AUTH, message, status=status)
        return Classification(
            AUTH,
            "clé API refusée ou sans accès à ce modèle",
            status=status,
            message_code="auth",
        )

    if status == 429:
        retry = parse_retry_after(head.get("retry-after"))
        suffix = f" — réessayer dans {retry:.0f} s" if retry is not None else ""
        if message:
            return Classification(
                RATE_LIMITED, message + suffix, status=status, retry_after=retry
            )
        return Classification(
            RATE_LIMITED,
            "plafond de requêtes atteint" + suffix,
            status=status,
            retry_after=retry,
            message_code="rate_limited.retry" if retry is not None else "rate_limited",
        )

    if 500 <= status < 600:
        if message:
            return Classification(SERVER_ERROR, message, status=status)
        return Classification(
            SERVER_ERROR,
            f"erreur serveur amont ({status})",
            status=status,
            message_code="server_error",
        )

    if message:
        return Classification(BAD_REQUEST, message, status=status)
    return Classification(
        BAD_REQUEST,
        f"requête refusée ({status})",
        status=status,
        message_code="bad_request",
    )


# --------------------------------------------------------------------------- #
# Catégorisation des modèles
# --------------------------------------------------------------------------- #

#: Heuristique modifiable : (motif dans l'identifiant, famille, code de raison).
#: Le code est stable : l'interface le traduit, le français vit dans
#: :data:`REASON_LABELS` pour la ligne de commande et le pont MCP.
NON_CHAT_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("embedqa", "embeddings", "embeddings"),
    ("embed", "embeddings", "embeddings"),
    ("embedding", "embeddings", "embeddings"),
    ("rerank", "rerank", "rerank"),
    ("retriever", "rerank", "retriever"),
    ("nemoguard", "garde-fou", "garde-fou"),
    ("guard", "garde-fou", "garde-fou"),
    ("shield", "garde-fou", "garde-fou"),
    ("safety", "garde-fou", "garde-fou"),
    ("topic-control", "garde-fou", "topic"),
    ("jailbreak", "garde-fou", "jailbreak"),
    ("clip", "vision", "clip"),
    ("dinov", "vision", "encodeur-visuel"),
    ("ocr", "document", "ocr"),
    ("paddle", "document", "document"),
    ("parse", "document", "document"),
    ("table-structure", "document", "tableau"),
    ("graphic-elements", "document", "document"),
    ("page-element", "document", "document"),
    ("deplot", "document", "graphique"),
    ("translat", "traduction", "traduction"),
    ("seamless", "traduction", "traduction-parole"),
    ("megatron-1b-nmt", "traduction", "traduction"),
    ("riva", "audio", "audio"),
    ("whisper", "audio", "transcription"),
    ("parakeet", "audio", "transcription"),
    ("canary", "audio", "transcription"),
    ("fastpitch", "audio", "tts"),
    ("audio2face", "audio", "animation"),
    ("stable-diffusion", "image", "image"),
    ("sdxl", "image", "image"),
    ("flux", "image", "image"),
    ("sana", "image", "image"),
    ("consistory", "image", "image"),
    ("edify", "image", "image3d"),
    ("cosmos", "vidéo", "video"),
    ("depth", "vision", "profondeur"),
    ("segment", "vision", "segmentation"),
    ("grounding", "vision", "detection"),
    ("molmim", "science", "molecule"),
    ("genmol", "science", "molecule"),
    ("diffdock", "science", "docking"),
    ("esmfold", "science", "proteine.repliement"),
    ("alphafold", "science", "proteine.repliement"),
    ("proteinmpnn", "science", "proteine.conception"),
    ("rfdiffusion", "science", "proteine.conception"),
    ("evo2", "science", "genome"),
    ("geneformer", "science", "genome"),
    ("earth2", "science", "meteo"),
    ("fourcastnet", "science", "meteo"),
    ("protein", "science", "proteine"),
)

#: Libellés français des codes de raison.
REASON_LABELS: dict[str, str] = {
    "chat.force": "forcé comme modèle de chat",
    "chat.suppose": "supposé conversationnel (aucun motif non-chat)",
    "embeddings": "modèle d'embeddings",
    "rerank": "modèle de reclassement",
    "retriever": "modèle de recherche",
    "garde-fou": "modèle de garde-fou / sécurité",
    "topic": "contrôle de sujet",
    "jailbreak": "détection de contournement",
    "clip": "encodeur image/texte",
    "encodeur-visuel": "encodeur visuel",
    "ocr": "reconnaissance de texte",
    "document": "analyse de document",
    "tableau": "analyse de tableau",
    "graphique": "analyse de graphique",
    "traduction": "modèle de traduction",
    "traduction-parole": "traduction parole/texte",
    "audio": "modèle audio",
    "transcription": "transcription audio",
    "tts": "synthèse vocale",
    "animation": "animation faciale",
    "image": "génération d'images",
    "image3d": "génération d'images/3D",
    "video": "modèle vidéo/monde",
    "profondeur": "estimation de profondeur",
    "segmentation": "segmentation",
    "detection": "détection d'objets",
    "molecule": "modèle moléculaire",
    "docking": "amarrage moléculaire",
    "proteine.repliement": "repliement de protéines",
    "proteine.conception": "conception de protéines",
    "proteine": "modèle de protéines",
    "genome": "modèle génomique",
    "meteo": "modèle météo",
}

#: Exceptions à l'heuristique : identifiants à traiter comme du chat malgré un
#: motif non-chat présent dans leur nom. À compléter au besoin.
CHAT_OVERRIDES: frozenset[str] = frozenset()


@dataclass(slots=True)
class ModelCategory:
    """Catégorie devinée pour un modèle."""

    category: str  # "chat" | "other"
    family: str
    reason: str
    reason_code: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "category": self.category,
            "family": self.family,
            "reason": self.reason,
            "reason_code": self.reason_code,
        }


def _categorie(category: str, family: str, code: str) -> ModelCategory:
    """Assemble une catégorie : le code pour l'interface, le français pour le reste."""
    return ModelCategory(category, family, REASON_LABELS.get(code, code), code)


def categorize_model(model_id: str) -> ModelCategory:
    """Devine si `model_id` est un modèle de chat ou un autre type de modèle."""
    ident = (model_id or "").lower()
    if ident in CHAT_OVERRIDES:
        return _categorie("chat", "chat", "chat.force")
    for needle, family, code in NON_CHAT_PATTERNS:
        if needle in ident:
            return _categorie("other", family, code)
    return _categorie("chat", "chat", "chat.suppose")
