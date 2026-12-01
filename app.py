#!/usr/bin/env python3
"""NIM Lab — point d'entrée.

Lance un petit serveur HTTP sur 127.0.0.1, ouvre le navigateur sur l'interface,
et attend Ctrl+C pour s'arrêter proprement. Aucune dépendance à installer.

    python app.py
    python app.py --port 9000 --no-browser
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
import threading
import webbrowser
from pathlib import Path

from nimlab import config
from nimlab.config import Settings
from nimlab.server import NimLabServer

PORT_ATTEMPTS = 10


def _force_utf8_output() -> None:
    """Évite les plantages d'affichage sur une console Windows en cp1252."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):  # pragma: no cover
                pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="app.py", description="NIM Lab : tester et essayer les modèles NVIDIA NIM."
    )
    parser.add_argument(
        "--port", type=int, default=config.DEFAULT_PORT, help="port local (défaut : 8777)"
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="adresse d'écoute ; hors boucle locale, un jeton est exigé",
    )
    parser.add_argument(
        "--token",
        default=None,
        help=(
            "jeton d'accès, obligatoire pour écouter hors de la boucle locale "
            f"(sinon {config.TOKEN_ENV})"
        ),
    )
    parser.add_argument("--no-browser", action="store_true", help="ne pas ouvrir le navigateur")
    parser.add_argument("--quiet", action="store_true", help="ne pas journaliser les requêtes")
    parser.add_argument(
        "--concurrency",
        type=int,
        default=config.DEFAULT_CONCURRENCY,
        help="appels simultanés vers NIM (défaut : 3)",
    )
    parser.add_argument(
        "--rpm",
        type=int,
        default=config.DEFAULT_RPM,
        help="budget de requêtes par minute (défaut : 30)",
    )
    return parser.parse_args(argv)


def build_settings(args: argparse.Namespace) -> Settings:
    """Construit les réglages.

    Écouter ailleurs que sur la boucle locale n'est possible qu'avec un jeton :
    sans lui, quiconque atteint le port se sert de la clé NVIDIA.
    """
    jeton = (getattr(args, "token", None) or os.environ.get(config.TOKEN_ENV) or "").strip()
    if args.host.lower() not in config.LOCAL_HOSTNAMES:
        if not jeton:
            raise SystemExit(
                f"adresse refusée : {args.host}. "
                "Écouter hors de la boucle locale exige un jeton d'accès : "
f"définissez {config.TOKEN_ENV} ou passez --token. "
                "Sans jeton, le serveur n'a aucune authentification et votre clé "
                "NVIDIA est à la portée de qui atteint le port."
            )
        if len(jeton) < config.MIN_TOKEN_LENGTH:
            raise SystemExit(
                f"jeton trop court : {config.MIN_TOKEN_LENGTH} caractères au minimum."
            )
    return Settings(
        host=args.host,
        port=args.port,
        upstream_base=config.upstream_base_from_env(),
        concurrency=max(1, args.concurrency),
        rpm=max(1, args.rpm),
        results_dir=config.RESULTS_DIR,
        web_dir=config.WEB_DIR,
        token=jeton,
    )


def start_server(settings: Settings, *, quiet: bool = False) -> NimLabServer:
    """Démarre le serveur, en essayant les ports suivants si le port est pris."""
    first = settings.port
    for offset in range(PORT_ATTEMPTS):
        settings.port = first + offset
        try:
            return NimLabServer(settings, quiet=quiet)
        except OSError as exc:
            if offset == PORT_ATTEMPTS - 1:
                raise SystemExit(
                    f"impossible d'écouter entre les ports {first} et {settings.port} : {exc}"
                ) from exc
            print(f"port {settings.port} occupé, essai du suivant…")
    raise SystemExit("aucun port disponible")  # pragma: no cover


def _banner(server: NimLabServer) -> None:
    settings = server.settings
    key = server.keys
    print("NIM Lab")
    print(f"  interface      {server.url}")
    print(f"  relais vers    {settings.upstream_base}")
    if not settings.is_real_nim:
        if settings.relais_en_boucle_locale:
            print("  ATTENTION : relais vers la boucle locale — faux serveur de test.")
        else:
            print("  relais personnalisé (NIM auto-hébergé ou autre API compatible OpenAI).")
    if key.is_set:
        origine = {
            "env": config.API_KEY_ENV,
            "fichier": "fichier chiffré mémorisé",
            "ui": "interface",
        }.get(key.source or "", key.source or "?")
        print(f"  clé définie    {key.hint()}  (source : {origine})")
    else:
        print(f"  clé            absente — à saisir dans l'interface (ou {config.API_KEY_ENV})")
    print(f"  limiteur       {settings.concurrency} en parallèle, {settings.rpm} req/min")
    print(f"  résultats      {Path(settings.results_dir) / 'runs.json'}")
    print("  Ctrl+C pour arrêter.")


def main(argv: list[str] | None = None) -> int:
    _force_utf8_output()
    args = parse_args(argv)
    settings = build_settings(args)

    if not settings.web_dir.is_dir():
        raise SystemExit(f"dossier web introuvable : {settings.web_dir}")
    settings.results_dir.mkdir(parents=True, exist_ok=True)

    server = start_server(settings, quiet=args.quiet)
    thread = threading.Thread(target=server.serve_forever, name="nimlab-http", daemon=True)
    thread.start()
    _banner(server)

    stopping = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        del signum
        stopping.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_signal)
        except (ValueError, OSError):  # pragma: no cover - plateformes limitées
            pass

    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(server.url)).start()

    try:
        while not stopping.wait(0.5):
            pass
    except KeyboardInterrupt:  # pragma: no cover
        pass
    finally:
        print("\nArrêt…")
        server.stop_runs()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
