"""Mémorisation optionnelle de la clé API, chiffrée par le système.

Le cahier des charges initial interdisait tout passage de la clé sur disque.
C'est un choix qui a été levé explicitement, pour éviter de ressaisir la clé à
chaque lancement. Le compromis retenu :

- la mémorisation est **facultative** et désactivée par défaut ;
- le chiffrement est délégué à Windows (DPAPI, `CryptProtectData`), lié au
  compte Windows en cours : un autre compte de la même machine, ou le fichier
  copié ailleurs, ne peut pas le déchiffrer ;
- hors Windows, on refuse d'écrire : la bibliothèque standard de Python n'offre
  aucun chiffrement symétrique digne de ce nom, et une obfuscation maison
  donnerait une fausse impression de sécurité.

Le fichier vit dans le profil de l'utilisateur, jamais dans le dossier du
projet, pour qu'il ne parte pas dans une archive ou un dépôt par mégarde.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

#: Entropie propre à l'application : un autre programme ne déchiffre pas ce fichier
#: sans la connaître, même sous le même compte Windows.
_ENTROPIE = b"NIM Lab / nvapi key v1"

_DESCRIPTION = "NIM Lab - clé API NVIDIA"
_UI_FORBIDDEN = 0x01


class StockageIndisponible(RuntimeError):
    """Le système ne propose pas de chiffrement utilisable ici."""


def chemin_fichier() -> Path:
    """Emplacement du fichier chiffré, dans le profil de l'utilisateur."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return Path(base) / "NIMLab" / "key.bin"
    return Path(os.path.expanduser("~")) / ".nimlab" / "key.bin"


def disponible() -> bool:
    """Vrai si la mémorisation chiffrée est possible sur ce système."""
    return sys.platform == "win32"


#: Code stable de la raison, pour que l'interface la traduise.
CODE_INDISPONIBLE = "stockage.hors.windows"


def raison_indisponible() -> str:
    """Pourquoi la mémorisation est refusée, en une phrase pour l'interface."""
    if disponible():
        return ""
    return (
        "mémorisation refusée hors Windows : pas de chiffrement système accessible "
        "sans dépendance, et une clé en clair sur disque n'est pas acceptable"
    )


# --------------------------------------------------------------------- DPAPI #


def _blobs():  # type: ignore[no-untyped-def]
    """Charge les structures DPAPI. Isolé pour que l'import reste multi-plateforme."""
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    return ctypes, DATA_BLOB, crypt32, kernel32


def _en_blob(donnees: bytes, ctypes, DATA_BLOB):  # type: ignore[no-untyped-def]
    tampon = ctypes.create_string_buffer(donnees, len(donnees))
    return DATA_BLOB(len(donnees), ctypes.cast(tampon, ctypes.POINTER(ctypes.c_char)))


def _vider(blob, ctypes, kernel32) -> bytes:  # type: ignore[no-untyped-def]
    brut = ctypes.string_at(blob.pbData, blob.cbData)
    kernel32.LocalFree(blob.pbData)
    return brut


def chiffrer(texte: str) -> bytes:
    """Chiffre la clé pour le compte Windows courant."""
    if not disponible():
        raise StockageIndisponible(raison_indisponible())
    ctypes, DATA_BLOB, crypt32, kernel32 = _blobs()
    entree = _en_blob(texte.encode("utf-8"), ctypes, DATA_BLOB)
    entropie = _en_blob(_ENTROPIE, ctypes, DATA_BLOB)
    sortie = DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(entree),
        _DESCRIPTION,
        ctypes.byref(entropie),
        None,
        None,
        _UI_FORBIDDEN,
        ctypes.byref(sortie),
    )
    if not ok:
        raise StockageIndisponible(f"CryptProtectData a échoué ({ctypes.get_last_error()})")
    return _vider(sortie, ctypes, kernel32)


def dechiffrer(donnees: bytes) -> str:
    """Déchiffre la clé. Lève `StockageIndisponible` si le fichier n'est pas à nous."""
    if not disponible():
        raise StockageIndisponible(raison_indisponible())
    ctypes, DATA_BLOB, crypt32, kernel32 = _blobs()
    entree = _en_blob(donnees, ctypes, DATA_BLOB)
    entropie = _en_blob(_ENTROPIE, ctypes, DATA_BLOB)
    sortie = DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(entree),
        None,
        ctypes.byref(entropie),
        None,
        None,
        _UI_FORBIDDEN,
        ctypes.byref(sortie),
    )
    if not ok:
        raise StockageIndisponible(
            "déchiffrement impossible : fichier écrit par un autre compte ou corrompu"
        )
    return _vider(sortie, ctypes, kernel32).decode("utf-8")


# ---------------------------------------------------------------- fichier #


def enregistrer(cle: str, chemin: Path | None = None) -> Path:
    """Écrit la clé chiffrée. Renvoie le chemin du fichier."""
    cible = chemin or chemin_fichier()
    donnees = chiffrer(cle)
    cible.parent.mkdir(parents=True, exist_ok=True)
    temporaire = cible.with_suffix(".tmp")
    temporaire.write_bytes(donnees)
    os.replace(temporaire, cible)
    return cible


def lire(chemin: Path | None = None) -> str | None:
    """Relit la clé mémorisée, ou None si elle est absente ou illisible."""
    cible = chemin or chemin_fichier()
    try:
        donnees = cible.read_bytes()
    except OSError:
        return None
    if not donnees:
        return None
    try:
        return dechiffrer(donnees).strip() or None
    except StockageIndisponible:
        return None


def oublier(chemin: Path | None = None) -> bool:
    """Supprime le fichier. Renvoie True s'il existait."""
    cible = chemin or chemin_fichier()
    try:
        cible.unlink()
        return True
    except OSError:
        return False


def existe(chemin: Path | None = None) -> bool:
    """Vrai si un fichier de clé mémorisée est présent."""
    cible = chemin or chemin_fichier()
    try:
        return cible.is_file() and cible.stat().st_size > 0
    except OSError:
        return False
