"""Lecture d'une page web, pour la donner à lire à un modèle.

C'est la seule sortie du serveur en dehors de NIM, et elle est volontairement
étroite :

- http(s) uniquement, jamais `file:`, `ftp:` ni rien d'autre ;
- toute adresse privée, locale ou réservée est refusée, à chaque redirection,
  pour qu'une page ne puisse pas faire lire le réseau local au serveur ;
- plafonds de taille et de durée, types de contenu textuels seulement ;
- aucun cookie, aucune authentification, aucun en-tête identifiant.

Le texte récupéré est une **donnée**, jamais une instruction : c'est le serveur
qui l'encadre comme telle avant de le donner au modèle (voir `server.py`).
"""

from __future__ import annotations

import gzip
import ipaddress
import re
import socket
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit

#: Taille maximale téléchargée, avant extraction du texte.
MAX_OCTETS = 2_000_000

#: Taille maximale du texte rendu, après extraction.
MAX_CARACTERES = 40_000

#: Nombre maximal de redirections suivies.
MAX_REDIRECTIONS = 5

TIMEOUT = 20.0

#: Types de contenu acceptés : rien de binaire n'entre ici.
TYPES_ACCEPTES = (
    "text/html",
    "text/plain",
    "text/markdown",
    "application/xhtml+xml",
    "application/json",
    "application/xml",
    "text/xml",
)

#: Nom de client générique : on n'envoie rien qui identifie l'utilisateur.
AGENT = "NIMLab/1.0 (+lecteur de page locale)"

#: Balises dont le contenu n'a rien à faire dans le texte lu.
BALISES_MUETTES = frozenset({"script", "style", "noscript", "template", "svg", "head"})


class UrlRefusee(ValueError):
    """L'URL ne passe pas les garde-fous.

    Trois choses, et pas une seule :

    - `code` dit lequel des garde-fous a parle. C'est lui que l'interface
      traduit, et il ne change pas avec la langue ;
    - `valeurs` porte ce qu'il faut glisser dans la phrase traduite (l'IP
      refusee, le type de contenu, le statut HTTP) ;
    - le message, en anglais, reste un diagnostic : journal local et pont MCP,
      dont la surface est anglaise. L'interface ne l'affiche jamais.

    Les noms des valeurs sont ceux des champs a substituer dans la traduction,
    et voyagent tels quels jusqu'au navigateur : ils restent en anglais, comme
    le reste de l'enveloppe d'erreur de l'API.
    """

    def __init__(self, message: str, code: str, **valeurs: object) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.valeurs = {nom: str(valeur) for nom, valeur in valeurs.items()}


@dataclass(slots=True)
class PageLue:
    """Résultat d'une lecture réussie."""

    url: str
    titre: str
    texte: str
    caracteres: int
    tronquee: bool
    type_contenu: str

    def to_dict(self) -> dict[str, object]:
        return {
            "url": self.url,
            "titre": self.titre,
            "texte": self.texte,
            "caracteres": self.caracteres,
            "tronquee": self.tronquee,
            "type_contenu": self.type_contenu,
        }


# ------------------------------------------------------------- garde-fous #


def _adresse_interdite(ip: str) -> bool:
    try:
        adresse = ipaddress.ip_address(ip)
    except ValueError:
        return True
    return bool(
        adresse.is_private
        or adresse.is_loopback
        or adresse.is_link_local
        or adresse.is_reserved
        or adresse.is_multicast
        or adresse.is_unspecified
    )


def verifier_url(url: str) -> str:
    """Valide le schéma, l'hôte et toutes ses adresses. Renvoie l'URL normalisée."""
    brut = (url or "").strip()
    if not brut:
        raise UrlRefusee("empty address", "url.vide")
    # Un schéma déjà présent (même sans « // », comme `data:`) n'est jamais réécrit :
    # seule une adresse nue se voit ajouter https://.
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.\-]*:", brut):
        brut = "https://" + brut
    morceaux = urlsplit(brut)
    if morceaux.scheme not in ("http", "https"):
        schema = morceaux.scheme or "(none)"
        raise UrlRefusee(
            f"scheme not allowed: {schema} - http or https only",
            "url.schema",
            scheme=schema,
        )
    if not morceaux.hostname:
        raise UrlRefusee("address has no host name", "url.sans.hote")
    if morceaux.username or morceaux.password:
        raise UrlRefusee("credentials in the URL are not accepted", "url.identifiants")

    try:
        port = morceaux.port or (443 if morceaux.scheme == "https" else 80)
    except ValueError as exc:
        raise UrlRefusee("invalid port in the address", "url.port") from exc
    try:
        resolues = socket.getaddrinfo(morceaux.hostname, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UrlRefusee(
            f"host not found: {morceaux.hostname}",
            "url.hote.introuvable",
            host=morceaux.hostname,
        ) from exc
    for famille in resolues:
        ip = famille[4][0]
        if _adresse_interdite(str(ip)):
            raise UrlRefusee(
                f"local or private address refused ({ip}): "
                "the reader only goes out to the public internet",
                "url.privee",
                ip=ip,
            )
    return urlunsplit(morceaux)


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    """Chaque saut est revalidé : une redirection ne doit pas contourner le filtre."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        verifier_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# --------------------------------------------------------- HTML en texte #


class _Extracteur(HTMLParser):
    """Transforme du HTML en texte lisible, sans dépendance."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.morceaux: list[str] = []
        self.titre = ""
        self._muet = 0
        self._dans_titre = False

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag in BALISES_MUETTES:
            self._muet += 1
        elif tag == "title":
            self._dans_titre = True
        elif tag in ("p", "div", "br", "li", "tr", "section", "article", "h1", "h2", "h3", "h4"):
            self.morceaux.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in BALISES_MUETTES:
            self._muet = max(0, self._muet - 1)
        elif tag == "title":
            self._dans_titre = False
        elif tag in ("p", "li", "tr", "section", "article", "h1", "h2", "h3", "h4"):
            self.morceaux.append("\n")

    def handle_data(self, data: str) -> None:
        if self._dans_titre:
            self.titre += data
        if self._muet:
            return
        self.morceaux.append(data)

    def texte(self) -> str:
        brut = "".join(self.morceaux)
        brut = re.sub(r"[ \t\r\f\v]+", " ", brut)
        brut = re.sub(r" ?\n ?", "\n", brut)
        return re.sub(r"\n{3,}", "\n\n", brut).strip()


def extraire_texte(corps: str, type_contenu: str) -> tuple[str, str]:
    """Renvoie (titre, texte). Hors HTML, le corps est rendu tel quel."""
    if "html" not in type_contenu and "xml" not in type_contenu:
        return "", corps.strip()
    extracteur = _Extracteur()
    try:
        extracteur.feed(corps)
        extracteur.close()
    except Exception:  # HTML cassé : on garde ce qui a été lu
        pass
    return " ".join(extracteur.titre.split()), extracteur.texte()


# ------------------------------------------------------------- lecture #


def _decompresser(donnees: bytes, encodage: str) -> bytes:
    try:
        if encodage == "gzip":
            return gzip.decompress(donnees)
        if encodage == "deflate":
            return zlib.decompress(donnees)
    except (OSError, zlib.error):
        pass
    return donnees


def lire_page(url: str, *, timeout: float = TIMEOUT) -> PageLue:
    """Récupère une page publique et en rend le texte. Lève `UrlRefusee` si elle est écartée."""
    propre = verifier_url(url)
    requete = urllib.request.Request(
        propre,
        headers={
            "User-Agent": AGENT,
            "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1",
            "Accept-Encoding": "gzip, deflate",
        },
        method="GET",
    )
    ouvreur = urllib.request.build_opener(_SansRedirection())
    try:
        with ouvreur.open(requete, timeout=timeout) as reponse:
            type_contenu = (reponse.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if type_contenu and not any(type_contenu.startswith(t) for t in TYPES_ACCEPTES):
                raise UrlRefusee(
                    f"content type not allowed: {type_contenu} - text only",
                    "url.type.contenu",
                    type=type_contenu,
                )
            donnees = reponse.read(MAX_OCTETS + 1)
            finale = reponse.geturl()
            charset = "utf-8"
            brut_type = reponse.headers.get("Content-Type") or ""
            if "charset=" in brut_type.lower():
                charset = brut_type.lower().split("charset=")[1].split(";")[0].strip() or "utf-8"
            encodage = (reponse.headers.get("Content-Encoding") or "").lower()
    except UrlRefusee:
        raise
    except urllib.error.HTTPError as exc:
        raise UrlRefusee(
            f"the page answered {exc.code}", "url.statut", status=exc.code
        ) from exc
    except urllib.error.URLError as exc:
        raise UrlRefusee(
            f"page unreachable: {exc.reason}", "url.injoignable", reason=exc.reason
        ) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise UrlRefusee("the page did not answer in time", "url.delai") from exc

    trop_longue = len(donnees) > MAX_OCTETS
    donnees = _decompresser(donnees[:MAX_OCTETS], encodage)
    try:
        corps = donnees.decode(charset, "replace")
    except LookupError:
        corps = donnees.decode("utf-8", "replace")

    titre, texte = extraire_texte(corps, type_contenu)
    tronquee = trop_longue or len(texte) > MAX_CARACTERES
    texte = texte[:MAX_CARACTERES]
    return PageLue(
        url=finale,
        titre=titre,
        texte=texte,
        caracteres=len(texte),
        tronquee=tronquee,
        type_contenu=type_contenu or "inconnu",
    )
