"""Réglages et constantes de NIM Lab.

L'hôte amont est figé ici : aucune requête du navigateur ne peut le changer.
Seule la variable d'environnement ``NIMLAB_UPSTREAM_BASE``, lue au démarrage,
permet de pointer vers le faux serveur des tests.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

#: Base de l'API NVIDIA NIM (compatible OpenAI).
NIM_UPSTREAM_BASE = "https://integrate.api.nvidia.com/v1"

#: Variable d'environnement contenant la clé API.
API_KEY_ENV = "NVIDIA_API_KEY"

#: Variable d'environnement permettant de viser un faux serveur local.
UPSTREAM_ENV = "NIMLAB_UPSTREAM_BASE"

#: En-tête personnalisé exigé sur toutes les routes /api/* (anti-CSRF simple).
CLIENT_HEADER = "X-NIMLab-Client"
CLIENT_HEADER_VALUE = "1"

#: Jeton d'accès, exigé dès que le serveur écoute ailleurs que sur la boucle locale.
TOKEN_ENV = "NIMLAB_TOKEN"
TOKEN_HEADER = "X-NIMLab-Token"

#: En dessous, un jeton se devine : le serveur refuse de démarrer.
MIN_TOKEN_LENGTH = 16

#: Liste blanche stricte du relais : (méthode, chemin relatif à la base).
ALLOWED_UPSTREAM: frozenset[tuple[str, str]] = frozenset(
    {("GET", "/models"), ("POST", "/chat/completions")}
)

#: Noms d'hôtes acceptés dans l'en-tête Host.
LOCAL_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

DEFAULT_PORT = 8777
DEFAULT_CONCURRENCY = 3
DEFAULT_RPM = 30
DEFAULT_PROBE_TIMEOUT = 60.0
DEFAULT_PROBE_MAX_TOKENS = 0  # 0 = sans plafond

#: Garde-fou : plafond gratuit observé (~40 req/min, non confirmé par NVIDIA).
OBSERVED_FREE_RPM_CAP = 40

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
RESULTS_DIR = PROJECT_ROOT / "results"


def _clean_base(url: str) -> str:
    """Valide une base d'API et renvoie sa forme normalisée (sans / final)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(f"base amont invalide : {url!r}")
    if parts.query or parts.fragment:
        raise ValueError("la base amont ne doit porter ni requête ni fragment")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


def upstream_base_from_env(environ: dict[str, str] | None = None) -> str:
    """Base amont : NIM par défaut, surchargée par l'environnement pour les tests."""
    env = os.environ if environ is None else environ
    raw = env.get(UPSTREAM_ENV, "").strip()
    return _clean_base(raw) if raw else NIM_UPSTREAM_BASE


@dataclass(slots=True)
class Settings:
    """Configuration d'une instance du serveur local."""

    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    upstream_base: str = NIM_UPSTREAM_BASE
    concurrency: int = DEFAULT_CONCURRENCY
    rpm: int = DEFAULT_RPM
    probe_timeout: float = DEFAULT_PROBE_TIMEOUT
    probe_max_tokens: int = DEFAULT_PROBE_MAX_TOKENS
    results_dir: Path = field(default_factory=lambda: RESULTS_DIR)
    web_dir: Path = field(default_factory=lambda: WEB_DIR)
    #: Jeton d'accès. Vide = serveur purement local, sans authentification.
    token: str = ""

    def __post_init__(self) -> None:
        self.upstream_base = _clean_base(self.upstream_base)

    @property
    def relais_en_boucle_locale(self) -> bool:
        """Vrai si le relais vise la machine même : faux serveur de test.

        Un relais détourné n'est pas forcément un test : viser un NIM
        auto-hébergé est un usage légitime, et le message de démarrage ne doit
        pas le présenter comme une anomalie.
        """
        hote = urlsplit(self.upstream_base).hostname or ""
        return hote.lower() in LOCAL_HOSTNAMES

    @property
    def est_local(self) -> bool:
        """Vrai si le serveur n'écoute que sur la boucle locale."""
        return self.host.lower() in LOCAL_HOSTNAMES

    @property
    def is_real_nim(self) -> bool:
        """Vrai si le relais pointe vers le vrai service NVIDIA."""
        return self.upstream_base == NIM_UPSTREAM_BASE

    @property
    def base_url(self) -> str:
        """URL locale de l'interface."""
        return f"http://{self.host}:{self.port}/"

    def public_dict(self) -> dict[str, object]:
        """Vue transmissible au front (aucun secret)."""
        return {
            "upstream_base": self.upstream_base,
            "is_real_nim": self.is_real_nim,
            "relais_local": self.relais_en_boucle_locale,
            "concurrency": self.concurrency,
            "rpm": self.rpm,
            "rpm_cap_hint": OBSERVED_FREE_RPM_CAP,
            "probe_timeout": self.probe_timeout,
            "probe_max_tokens": self.probe_max_tokens,
            "port": self.port,
            # Jamais le jeton lui-même : seulement l'information qu'il en faut un.
            "jeton_requis": bool(self.token),
            "est_local": self.est_local,
        }
