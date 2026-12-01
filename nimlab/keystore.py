"""Détention de la clé API.

Par défaut la clé ne vit qu'en mémoire : jamais journalisée, jamais renvoyée au
front, seul un indice (`nvapi-…XXXX`) sort d'ici. Sur demande explicite, elle
peut être mémorisée dans un fichier chiffré par le système — voir
:mod:`nimlab.keyfile`. Le chemin de ce fichier doit être fourni à la
construction : sans lui, ce magasin ne touche jamais au disque, ce qui garde les
tests à l'écart de la vraie clé de l'utilisateur.
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

from . import config, keyfile

#: Repère les clés NVIDIA dans un texte, pour les masquer avant affichage.
_KEY_PATTERN = re.compile(r"nvapi-[A-Za-z0-9_\-]{4,}")

#: NIM glisse l'identifiant de compte dans certains messages d'erreur 404
#: (« Not found for account 'xxx' »). Ce n'est pas la clé, mais cela identifie
#: le compte : on le masque avant tout stockage ou export.
_ACCOUNT_PATTERN = re.compile(r"(?i)(\baccount\s+)(['\"])[A-Za-z0-9_\-]{8,}(['\"])")

MIN_KEY_LENGTH = 8


class KeyStore:
    """Détenteur unique de la clé API, protégé par un verrou."""

    def __init__(
        self,
        environ: dict[str, str] | None = None,
        *,
        fichier: Path | None = None,
    ) -> None:
        env = os.environ if environ is None else environ
        self._lock = threading.Lock()
        self._fichier = fichier
        raw = (env.get(config.API_KEY_ENV) or "").strip()
        self._key: str | None = raw or None
        self._source: str | None = "env" if raw else None
        if self._key is None and fichier is not None:
            memorisee = keyfile.lire(fichier)
            if memorisee:
                self._key, self._source = memorisee, "fichier"

    def set(self, key: str, *, memoriser: bool = False) -> None:
        """Enregistre une clé saisie dans l'interface.

        `memoriser` l'écrit en plus dans le fichier chiffré, si le magasin a été
        construit avec un chemin et que le système sait chiffrer.
        """
        cleaned = (key or "").strip()
        if len(cleaned) < MIN_KEY_LENGTH:
            raise ValueError("clé trop courte")
        if any(c.isspace() for c in cleaned):
            raise ValueError("la clé ne doit pas contenir d'espace")
        with self._lock:
            self._key = cleaned
            self._source = "ui"
        if memoriser:
            self.memoriser()

    def memoriser(self) -> Path:
        """Écrit la clé courante dans le fichier chiffré. Lève si c'est impossible."""
        if self._fichier is None:
            raise keyfile.StockageIndisponible("mémorisation désactivée pour ce serveur")
        cle = self.require()
        return keyfile.enregistrer(cle, self._fichier)

    def oublier_fichier(self) -> bool:
        """Supprime la clé mémorisée sur disque. Renvoie True si un fichier existait."""
        if self._fichier is None:
            return False
        return keyfile.oublier(self._fichier)

    @property
    def est_memorisee(self) -> bool:
        return self._fichier is not None and keyfile.existe(self._fichier)

    def clear(self) -> None:
        """Oublie la clé courante, en mémoire **et** sur disque."""
        self.oublier_fichier()
        with self._lock:
            self._key = None
            self._source = None

    def get(self) -> str | None:
        """Renvoie la clé pour un appel amont (usage interne au serveur)."""
        with self._lock:
            return self._key

    def require(self) -> str:
        """Comme :meth:`get`, mais lève si aucune clé n'est définie."""
        key = self.get()
        if not key:
            raise KeyMissing("aucune clé API définie")
        return key

    @property
    def is_set(self) -> bool:
        return self.get() is not None

    @property
    def source(self) -> str | None:
        with self._lock:
            return self._source

    def hint(self) -> str | None:
        """Indice affichable : préfixe + 4 derniers caractères."""
        key = self.get()
        if not key:
            return None
        tail = key[-4:]
        prefix = "nvapi-" if key.startswith("nvapi-") else ""
        return f"{prefix}…{tail}"

    def public_dict(self) -> dict[str, object]:
        return {
            "key_set": self.is_set,
            "key_hint": self.hint(),
            "key_source": self.source,
            "key_stored": self.est_memorisee,
            "storage_available": self._fichier is not None and keyfile.disponible(),
            "storage_reason": keyfile.raison_indisponible(),
            "storage_reason_code": "" if keyfile.disponible() else keyfile.CODE_INDISPONIBLE,
            "storage_path": str(self._fichier) if self._fichier is not None else None,
        }

    def scrub(self, text: str) -> str:
        """Masque la clé courante et tout motif `nvapi-…` dans un texte."""
        return scrub(text, self.get())


class KeyMissing(RuntimeError):
    """Aucune clé API n'est disponible."""


def scrub(text: str, key: str | None = None) -> str:
    """Masque la clé, tout motif de clé NVIDIA et l'identifiant de compte."""
    if not text:
        return text
    out = text
    if key:
        out = out.replace(key, "nvapi-***")
    out = _KEY_PATTERN.sub("nvapi-***", out)
    return _ACCOUNT_PATTERN.sub(r"\1\2***\3", out)
