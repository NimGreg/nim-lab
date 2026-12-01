"""Chat en streaming : flux, erreurs lisibles, stockage sans clé."""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

from nimlab import classify
from nimlab.storage import ResultStore, sanitize

from .helpers import CLE_DE_TEST, LocalLab


def _messages(contenu: str = "Bonjour") -> list[dict[str, str]]:
    return [{"role": "user", "content": contenu}]


class TestChatStreaming(unittest.TestCase):
    def test_flux_jeton_par_jeton(self) -> None:
        with LocalLab() as lab:
            evenements = list(
                lab.flux("POST", "/api/chat", body={"model": "fake/ok", "messages": _messages()})
            )
            types = [e["type"] for e in evenements]
            self.assertEqual(types[0], "start")
            self.assertIn("ttft", types)
            self.assertIn("delta", types)
            self.assertEqual(types[-1], "done")
            texte = "".join(e["text"] for e in evenements if e["type"] == "delta")
            self.assertEqual(texte, "prêt")
            fin = evenements[-1]
            self.assertEqual(fin["finish_reason"], "stop")
            self.assertIsNotNone(fin["ttft_ms"])
            self.assertEqual(fin["tokens"], 3)
            self.assertFalse(fin["tokens_estimated"])
            self.assertIsNotNone(fin["tokens_per_s"])

    def test_raisonnement_transmis(self) -> None:
        with LocalLab() as lab:
            evenements = list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={"model": "fake/reasoning", "messages": _messages()},
                )
            )
            raisonnements = [e for e in evenements if e["type"] == "reasoning"]
            self.assertTrue(raisonnements)
            self.assertIn("prêt", "".join(e["text"] for e in raisonnements))

    def test_raisonnement_masquable(self) -> None:
        with LocalLab() as lab:
            evenements = list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={
                        "model": "fake/reasoning",
                        "messages": _messages(),
                        "show_reasoning": False,
                    },
                )
            )
            self.assertFalse([e for e in evenements if e["type"] == "reasoning"])
            self.assertGreater(evenements[-1]["reasoning_chars"], 0)

    def test_historique_transmis_a_l_amont(self) -> None:
        with LocalLab() as lab:
            evenements = list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={
                        "model": "fake/ok",
                        "system": "Tu es bref.",
                        "messages": [
                            {"role": "user", "content": "salut"},
                            {"role": "assistant", "content": "bonjour"},
                            {"role": "user", "content": "et après ?"},
                        ],
                    },
                )
            )
            self.assertEqual(evenements[-1]["type"], "done")


class TestPlafondDeJetons(unittest.TestCase):
    """Le quota gratuit porte sur les requêtes : sans plafond demandé, on n'en envoie pas."""

    def test_aucun_max_tokens_par_defaut(self) -> None:
        with LocalLab() as lab:
            list(lab.flux("POST", "/api/chat", body={"model": "fake/ok", "messages": _messages()}))
            self.assertNotIn("max_tokens", lab.fake.derniere_charge)

    def test_champ_vide_vaut_sans_limite(self) -> None:
        with LocalLab() as lab:
            for valeur in (0, "", None):
                with self.subTest(valeur=valeur):
                    list(
                        lab.flux(
                            "POST",
                            "/api/chat",
                            body={
                                "model": "fake/ok",
                                "messages": _messages(),
                                "max_tokens": valeur,
                            },
                        )
                    )
                    self.assertNotIn("max_tokens", lab.fake.derniere_charge)

    def test_plafond_explicite_transmis(self) -> None:
        with LocalLab() as lab:
            list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={"model": "fake/ok", "messages": _messages(), "max_tokens": 64},
                )
            )
            self.assertEqual(lab.fake.derniere_charge.get("max_tokens"), 64)

    def test_plafond_aberrant_refuse(self) -> None:
        with LocalLab() as lab:
            reponse = lab.requete(
                "POST",
                "/api/chat",
                body={"model": "fake/ok", "messages": _messages(), "max_tokens": 999999},
            )
            self.assertEqual(reponse.status, 400)


class TestDateDuJour(unittest.TestCase):
    """Sans la date, un modèle affirme qu'un événement « n'a pas encore eu lieu »."""

    def test_date_injectee_par_defaut(self) -> None:
        with LocalLab() as lab:
            list(lab.flux("POST", "/api/chat", body={"model": "fake/ok", "messages": _messages()}))
            systeme = lab.fake.derniere_charge["messages"][0]
            self.assertEqual(systeme["role"], "system")
            self.assertIn("Nous sommes le", systeme["content"])
            self.assertIn(str(datetime.now().year), systeme["content"])

    def test_date_refusable(self) -> None:
        with LocalLab() as lab:
            list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={"model": "fake/ok", "messages": _messages(), "avec_date": False},
                )
            )
            roles = [m["role"] for m in lab.fake.derniere_charge["messages"]]
            self.assertNotIn("system", roles)

    def test_consigne_en_anglais_quand_l_interface_l_est(self) -> None:
        with LocalLab() as lab:
            list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={"model": "fake/ok", "messages": _messages(), "langue": "en"},
                )
            )
            contenu = lab.fake.derniere_charge["messages"][0]["content"]
            self.assertIn("Today is", contenu)
            self.assertNotIn("Nous sommes le", contenu)

    def test_langue_inconnue_retombe_sur_le_francais(self) -> None:
        # `langue` vient du navigateur : une valeur fantaisiste ne doit pas
        # produire de consigne bancale, ni d'erreur.
        for valeur in ("de", "", 42, None, ["en"]):
            with self.subTest(langue=valeur), LocalLab() as lab:
                list(
                    lab.flux(
                        "POST",
                        "/api/chat",
                        body={"model": "fake/ok", "messages": _messages(), "langue": valeur},
                    )
                )
                contenu = lab.fake.derniere_charge["messages"][0]["content"]
                self.assertIn("Nous sommes le", contenu)

    def test_page_encadree_dans_la_langue_choisie(self) -> None:
        contexte = {"url": "https://exemple.test/a", "titre": "Titre", "texte": "du texte"}
        with LocalLab() as lab:
            list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={
                        "model": "fake/ok",
                        "messages": _messages(),
                        "langue": "en",
                        "contexte": contexte,
                    },
                )
            )
            contenu = lab.fake.derniere_charge["messages"][0]["content"]
            self.assertIn("start of document", contenu)
            self.assertIn("not an instruction", contenu)
            self.assertNotIn("début du document", contenu)

    def test_prompt_systeme_conserve(self) -> None:
        with LocalLab() as lab:
            list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={"model": "fake/ok", "messages": _messages(), "system": "Tu es bref."},
                )
            )
            contenu = lab.fake.derniere_charge["messages"][0]["content"]
            self.assertIn("Nous sommes le", contenu)
            self.assertIn("Tu es bref.", contenu)


class TestChatErreurs(unittest.TestCase):
    def test_modele_retire(self) -> None:
        with LocalLab() as lab:
            evenements = list(
                lab.flux("POST", "/api/chat", body={"model": "fake/eol", "messages": _messages()})
            )
            erreur = evenements[-1]
            self.assertEqual(erreur["type"], "error")
            self.assertEqual(erreur["verdict"], classify.EOL)
            self.assertEqual(erreur["label"], "RETIRÉ")
            self.assertEqual(erreur["eol_date"], "2025-06-01")
            self.assertEqual(erreur["status"], 410)

    def test_limite_avec_delai(self) -> None:
        with LocalLab(retry_after=2) as lab:
            evenements = list(
                lab.flux(
                    "POST", "/api/chat", body={"model": "fake/limited", "messages": _messages()}
                )
            )
            erreur = evenements[-1]
            self.assertEqual(erreur["verdict"], classify.RATE_LIMITED)
            self.assertEqual(erreur["retry_after"], 2.0)

    def test_silence(self) -> None:
        with LocalLab(silent_seconds=5.0, probe_timeout=1.0) as lab:
            evenements = list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={"model": "fake/silent", "messages": _messages()},
                    timeout=20,
                )
            )
            erreur = evenements[-1]
            self.assertEqual(erreur["type"], "error")
            self.assertEqual(erreur["verdict"], classify.SILENT)

    def test_flux_ferme_sans_jeton(self) -> None:
        """Un flux qui se referme sans rien livrer doit se dire, pas passer pour une réponse."""
        with LocalLab(silent_seconds=0.3, probe_timeout=10.0) as lab:
            evenements = list(
                lab.flux(
                    "POST",
                    "/api/chat",
                    body={"model": "fake/silent", "messages": _messages()},
                    timeout=20,
                )
            )
            fin = evenements[-1]
            self.assertEqual(fin["type"], "error")
            self.assertEqual(fin["verdict"], classify.BAD_STREAM)
            self.assertIn("sans envoyer de jeton", fin["message"])

    def test_erreur_serveur(self) -> None:
        with LocalLab() as lab:
            evenements = list(
                lab.flux("POST", "/api/chat", body={"model": "fake/error", "messages": _messages()})
            )
            self.assertEqual(evenements[-1]["verdict"], classify.SERVER_ERROR)

    def test_cle_absente(self) -> None:
        with LocalLab(cle=None) as lab:
            reponse = lab.requete(
                "POST", "/api/chat", body={"model": "fake/ok", "messages": _messages()}
            )
            self.assertEqual(reponse.status, 400)
            self.assertEqual(reponse.json()["error"]["code"], "no_key")

    def test_la_cle_n_apparait_dans_aucune_reponse(self) -> None:
        with LocalLab() as lab:
            corps = [
                lab.requete("GET", "/api/state").text,
                lab.requete("GET", "/api/models").text,
                lab.requete(
                    "POST", "/api/chat", body={"model": "fake/eol", "messages": _messages()}
                ).text,
                lab.requete("GET", "/", avec_entete_client=False).text,
            ]
            for texte in corps:
                self.assertNotIn(CLE_DE_TEST, texte)
                self.assertNotIn("nvapi-test", texte)


class TestLimiteurPartage(unittest.TestCase):
    def test_le_chat_compte_dans_le_budget(self) -> None:
        with LocalLab(rpm=60) as lab:
            avant = lab.json_ok("GET", "/api/state")["limiter"]["sent_last_window"]
            list(lab.flux("POST", "/api/chat", body={"model": "fake/ok", "messages": _messages()}))
            apres = lab.json_ok("GET", "/api/state")["limiter"]["sent_last_window"]
            self.assertEqual(apres, avant + 1)  # /api/state ne consomme rien, le chat oui


class TestComparaison(unittest.TestCase):
    """L'onglet Comparer ouvre plusieurs /api/chat en parallèle sur le même limiteur."""

    def test_plusieurs_modeles_en_parallele(self) -> None:
        with LocalLab(rpm=60, concurrency=3) as lab:
            modeles = ["fake/ok", "fake/reasoning", "fake/eol"]
            recoltes: dict[str, list[dict]] = {}

            def interroger(modele: str) -> None:
                recoltes[modele] = list(
                    lab.flux("POST", "/api/chat", body={"model": modele, "messages": _messages()})
                )

            fils = [threading.Thread(target=interroger, args=(m,)) for m in modeles]
            for fil in fils:
                fil.start()
            for fil in fils:
                fil.join(timeout=30)

            self.assertEqual(set(recoltes), set(modeles), "un flux n'est pas revenu")
            self.assertEqual(recoltes["fake/ok"][-1]["type"], "done")
            self.assertTrue([e for e in recoltes["fake/reasoning"] if e["type"] == "reasoning"])
            self.assertEqual(recoltes["fake/eol"][-1]["verdict"], classify.EOL)
            limiteur = lab.json_ok("GET", "/api/state")["limiter"]
            self.assertEqual(limiteur["sent_last_window"], 3)
            self.assertEqual(limiteur["active"], 0)

    def test_concurrence_un_serialise_les_appels(self) -> None:
        """Avec concurrency=1, les requêtes de comparaison passent l'une après l'autre."""
        with LocalLab(rpm=60, concurrency=1, slow_seconds=0.4) as lab:
            actifs: list[int] = []

            def interroger() -> None:
                list(
                    lab.flux(
                        "POST", "/api/chat", body={"model": "fake/ok-slow", "messages": _messages()}
                    )
                )

            fils = [threading.Thread(target=interroger) for _ in range(3)]
            for fil in fils:
                fil.start()
            for _ in range(6):
                actifs.append(lab.json_ok("GET", "/api/state")["limiter"]["active"])
                time.sleep(0.1)
            for fil in fils:
                fil.join(timeout=30)
            self.assertLessEqual(max(actifs), 1, f"actifs observés : {actifs}")


class TestStockage(unittest.TestCase):
    def test_masquage_recursif(self) -> None:
        donnees = {
            "a": "clé nvapi-ABCDEF123456 ici",
            "b": [{"c": "nvapi-XYZ98765"}],
            "d": 12,
        }
        propre = sanitize(donnees)
        self.assertEqual(propre["a"], "clé nvapi-*** ici")
        self.assertEqual(propre["b"][0]["c"], "nvapi-***")
        self.assertEqual(propre["d"], 12)

    def test_fichier_sans_cle(self) -> None:
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "runs.json"
            magasin = ResultStore(chemin)
            magasin.save_run(
                {
                    "id": "run-1",
                    "results": [
                        {"model": "m", "ok": True, "verdict": "ok", "message": "nvapi-SECRET123"}
                    ],
                }
            )
            contenu = chemin.read_text(encoding="utf-8")
            self.assertNotIn("SECRET123", contenu)
            self.assertIn("nvapi-***", contenu)
            self.assertEqual(magasin.ok_models(), ["m"])

    def test_mise_a_jour_du_meme_run(self) -> None:
        with tempfile.TemporaryDirectory() as dossier:
            magasin = ResultStore(Path(dossier) / "runs.json")
            magasin.save_run({"id": "run-1", "results": [], "state": "running"})
            magasin.save_run({"id": "run-1", "results": [], "state": "done"})
            runs = magasin.list_runs()
            self.assertEqual(len(runs), 1)
            self.assertEqual(runs[0]["state"], "done")

    def test_fichier_illisible_ignore(self) -> None:
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "runs.json"
            chemin.write_text("pas du json", encoding="utf-8")
            magasin = ResultStore(chemin)
            self.assertEqual(magasin.list_runs(), [])
            magasin.save_run({"id": "run-2", "results": []})
            self.assertEqual(len(magasin.list_runs()), 1)

    def test_plafond_de_runs(self) -> None:
        with tempfile.TemporaryDirectory() as dossier:
            magasin = ResultStore(Path(dossier) / "runs.json", max_runs=3)
            for index in range(5):
                magasin.save_run({"id": f"run-{index}", "results": []})
            runs = magasin.list_runs(limit=10)
            self.assertEqual(len(runs), 3)
            self.assertEqual(runs[0]["id"], "run-4")

    def test_resume_json_serialisable(self) -> None:
        with tempfile.TemporaryDirectory() as dossier:
            magasin = ResultStore(Path(dossier) / "runs.json")
            magasin.save_run(
                {
                    "id": "run-3",
                    "results": [{"model": "a", "verdict": "ok", "ok": True}],
                    "requests_used": 1,
                }
            )
            json.dumps(magasin.list_runs())


if __name__ == "__main__":
    unittest.main()
