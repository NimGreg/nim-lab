"""Outils partagés par les tests : serveur local branché sur le faux NIM.

Aucun test ne doit joindre le vrai service NVIDIA : :class:`LocalLab` vérifie
que la base amont est bien une adresse de boucle locale avant de démarrer.
"""

from __future__ import annotations

import http.client
import json
import tempfile
import threading
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit

from nimlab.config import CLIENT_HEADER, CLIENT_HEADER_VALUE, TOKEN_HEADER, Settings
from nimlab.keystore import KeyStore
from nimlab.server import NimLabServer
from nimlab.storage import ResultStore

from .fake_nim import FakeNim

CLE_DE_TEST = "nvapi-test-0000000000ABCD"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class Reponse:
    """Réponse HTTP lue entièrement, avec aide au décodage JSON et SSE."""

    def __init__(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.status = status
        self.headers = headers
        self.body = body

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)

    def events(self) -> list[dict[str, Any]]:
        """Décode un corps SSE en liste d'événements JSON."""
        sortie = []
        for ligne in self.text.splitlines():
            if ligne.startswith("data:"):
                charge = ligne[5:].strip()
                if charge and charge != "[DONE]":
                    sortie.append(json.loads(charge))
        return sortie


class LocalLab:
    """Faux NIM + serveur NIM Lab, à utiliser comme gestionnaire de contexte."""

    def __init__(
        self,
        *,
        cle: str | None = CLE_DE_TEST,
        silent_seconds: float = 0.6,
        slow_seconds: float = 0.2,
        retry_after: float = 1,
        concurrency: int = 3,
        rpm: int = 60,
        probe_timeout: float = 2.0,
        jeton: str = "",
    ) -> None:
        self.fake = FakeNim(
            silent_seconds=silent_seconds, slow_seconds=slow_seconds, retry_after=retry_after
        )
        self.cle = cle
        self._concurrency = concurrency
        self._rpm = rpm
        self._probe_timeout = probe_timeout
        self.jeton = jeton
        self._dossier: tempfile.TemporaryDirectory[str] | None = None
        self.server: NimLabServer | None = None

    def __enter__(self) -> "LocalLab":
        self.fake.start()
        hote = urlsplit(self.fake.base).hostname
        assert hote in {"127.0.0.1", "localhost", "::1"}, "les tests ne doivent viser que la boucle locale"
        self._dossier = tempfile.TemporaryDirectory(prefix="nimlab-tests-")
        racine = Path(self._dossier.name)
        self.settings = Settings(
            port=0,
            upstream_base=self.fake.base,
            concurrency=self._concurrency,
            rpm=self._rpm,
            probe_timeout=self._probe_timeout,
            results_dir=racine,
            web_dir=WEB_DIR,
            token=self.jeton,
        )
        cles = KeyStore({})
        if self.cle:
            cles.set(self.cle)
        self.store = ResultStore(racine / "runs.json")
        self.server = NimLabServer(self.settings, store=self.store, keys=cles, quiet=True)
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        if self.server is not None:
            self.server.stop_runs()
            self.server.shutdown()
            self.server.server_close()
            self._thread.join(timeout=5)
        self.fake.stop()
        if self._dossier is not None:
            self._dossier.cleanup()

    # ------------------------------------------------------------- requêtes #

    @property
    def port(self) -> int:
        assert self.server is not None
        return self.server.settings.port

    def _connexion(self, timeout: float) -> http.client.HTTPConnection:
        return http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)

    def requete(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        headers: dict[str, str] | None = None,
        avec_entete_client: bool = True,
        timeout: float = 15.0,
    ) -> Reponse:
        """Envoie une requête au serveur local et renvoie la réponse complète."""
        entetes = dict(headers or {})
        if avec_entete_client:
            entetes.setdefault(CLIENT_HEADER, CLIENT_HEADER_VALUE)
        if self.jeton:
            entetes.setdefault(TOKEN_HEADER, self.jeton)
        charge = None
        if body is not None:
            charge = json.dumps(body).encode("utf-8")
            entetes.setdefault("Content-Type", "application/json")
        connexion = self._connexion(timeout)
        try:
            connexion.request(method, path, charge, entetes)
            reponse = connexion.getresponse()
            return Reponse(reponse.status, dict(reponse.getheaders()), reponse.read())
        finally:
            connexion.close()

    def json_ok(self, method: str, path: str, **kwargs: Any) -> Any:
        reponse = self.requete(method, path, **kwargs)
        assert reponse.status < 400, f"{method} {path} -> {reponse.status} {reponse.text}"
        return reponse.json()

    def flux(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        timeout: float = 20.0,
    ) -> Iterator[dict[str, Any]]:
        """Itère les événements SSE d'une route en streaming."""
        entetes = {CLIENT_HEADER: CLIENT_HEADER_VALUE}
        charge = None
        if body is not None:
            charge = json.dumps(body).encode("utf-8")
            entetes["Content-Type"] = "application/json"
        connexion = self._connexion(timeout)
        try:
            connexion.request(method, path, charge, entetes)
            reponse = connexion.getresponse()
            assert reponse.status == 200, f"{path} -> {reponse.status}"
            tampon = b""
            while True:
                morceau = reponse.read(1)
                if not morceau:
                    break
                tampon += morceau
                while b"\n\n" in tampon:
                    bloc, tampon = tampon.split(b"\n\n", 1)
                    for ligne in bloc.decode("utf-8").splitlines():
                        if ligne.startswith("data:"):
                            charge_texte = ligne[5:].strip()
                            if charge_texte and charge_texte != "[DONE]":
                                yield json.loads(charge_texte)
        finally:
            connexion.close()
