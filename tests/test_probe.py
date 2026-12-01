"""Test des modèles : verdicts, mesures, tool calling, runs complets."""

from __future__ import annotations

import json
import socket
import time
import unittest

from nimlab import classify, probe
from nimlab.config import Settings
from nimlab.ratelimit import RateLimiter
from nimlab.runner import ProbeRun, RunOptions, estimate_requests

from .fake_nim import FakeNim
from .helpers import CLE_DE_TEST, LocalLab


class TestVerdicts(unittest.TestCase):
    """Chaque mode du faux serveur doit tomber dans la bonne catégorie."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.fake = FakeNim(silent_seconds=3.0, slow_seconds=0.2).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.fake.stop()

    def sonder(self, modele: str, *, timeout: float = 1.0, outils: bool = False) -> probe.ProbeResult:
        return probe.probe_model(
            modele,
            api_key=CLE_DE_TEST,
            upstream_base=self.fake.base,
            limiter=RateLimiter(rpm=200, concurrency=4),
            timeout=timeout,
            with_tools=outils,
        )

    def test_modele_qui_repond(self) -> None:
        resultat = self.sonder("fake/ok")
        self.assertEqual(resultat.verdict, classify.OK)
        self.assertTrue(resultat.ok)
        self.assertIsNotNone(resultat.ttft_ms)
        self.assertIsNotNone(resultat.total_ms)
        self.assertEqual(resultat.excerpt, "prêt")
        self.assertEqual(resultat.requests_used, 1)
        self.assertFalse(resultat.used_reasoning)

    def test_modele_intarissable_borne_dans_le_temps(self) -> None:
        """Sans plafond de jetons, un modèle qui raisonne sans fin bloquait tout le run."""
        debut = time.monotonic()
        resultat = self.sonder("fake/bavard", timeout=1.5)
        duree = time.monotonic() - debut
        self.assertLess(duree, 8.0, f"la sonde n'a pas rendu la main ({duree:.1f} s)")
        self.assertEqual(resultat.verdict, classify.OK)
        self.assertTrue(resultat.used_reasoning)
        self.assertTrue(resultat.truncated, "la coupure doit être signalée")

    def test_sonde_sans_plafond_de_jetons(self) -> None:
        """Par défaut la sonde n'impose pas de max_tokens : un modèle peut finir sa phrase."""
        self.sonder("fake/ok")
        self.assertNotIn("max_tokens", self.fake.derniere_charge)

    def test_plafond_de_sonde_transmis_si_demande(self) -> None:
        probe.probe_model(
            "fake/ok",
            api_key=CLE_DE_TEST,
            upstream_base=self.fake.base,
            limiter=RateLimiter(rpm=200, concurrency=4),
            timeout=1.0,
            max_tokens=32,
        )
        self.assertEqual(self.fake.derniere_charge.get("max_tokens"), 32)

    def test_premier_jeton_lent(self) -> None:
        resultat = self.sonder("fake/ok-slow", timeout=2.0)
        self.assertEqual(resultat.verdict, classify.OK)
        assert resultat.ttft_ms is not None
        self.assertGreater(resultat.ttft_ms, 150)

    def test_raisonnement_seul_compte_comme_reponse(self) -> None:
        resultat = self.sonder("fake/reasoning")
        self.assertEqual(resultat.verdict, classify.OK)
        self.assertTrue(resultat.used_reasoning)
        self.assertTrue(resultat.content_empty)
        self.assertIn("raisonnement", resultat.message)

    def test_chaque_message_ecrit_ici_porte_son_code(self) -> None:
        """Un message sans code s'affiche en français, langue de l'interface ou non.

        C'est exactement ce qui est arrivé : le « répond » d'un modèle qui marche
        tombait au milieu d'une interface anglaise, parce que le code était
        calculé puis jamais transmis.
        """
        attendus = {
            "fake/ok": "repond",
            "fake/reasoning": "repond.raisonnement",
            "fake/empty": "flux.vide",
            "fake/notsse": "hors.sse",
            "fake/silent": "silent",
        }
        for modele, code in attendus.items():
            with self.subTest(modele=modele):
                self.assertEqual(self.sonder(modele, timeout=2.0).message_code, code)

    def test_fin_de_vie(self) -> None:
        resultat = self.sonder("fake/eol")
        self.assertEqual(resultat.verdict, classify.EOL)
        self.assertEqual(resultat.status, 410)
        self.assertEqual(resultat.eol_date, "2025-06-01")

    def test_introuvable(self) -> None:
        self.assertEqual(self.sonder("fake/missing").verdict, classify.NOT_FOUND)

    def test_cle_refusee(self) -> None:
        self.assertEqual(self.sonder("fake/unauthorized").verdict, classify.AUTH)
        self.assertEqual(self.sonder("fake/forbidden").verdict, classify.AUTH)

    def test_limite_de_debit(self) -> None:
        resultat = self.sonder("fake/limited")
        self.assertEqual(resultat.verdict, classify.RATE_LIMITED)
        self.assertEqual(resultat.retry_after, 2.0)

    def test_limite_met_le_limiteur_en_pause(self) -> None:
        limiteur = RateLimiter(rpm=200, concurrency=4)
        probe.probe_model(
            "fake/limited",
            api_key=CLE_DE_TEST,
            upstream_base=self.fake.base,
            limiter=limiteur,
            timeout=1.0,
        )
        self.assertGreater(limiteur.snapshot()["paused_for"], 0.2)

    def test_silence(self) -> None:
        resultat = self.sonder("fake/silent", timeout=1.0)
        self.assertEqual(resultat.verdict, classify.SILENT)
        self.assertIsNone(resultat.ttft_ms)

    def test_erreur_serveur(self) -> None:
        self.assertEqual(self.sonder("fake/error").verdict, classify.SERVER_ERROR)

    def test_requete_refusee(self) -> None:
        self.assertEqual(self.sonder("fake/badrequest").verdict, classify.BAD_REQUEST)

    def test_flux_coupe_apres_un_jeton(self) -> None:
        resultat = self.sonder("fake/cut")
        self.assertEqual(resultat.verdict, classify.OK)
        self.assertTrue(resultat.truncated)

    def test_flux_vide(self) -> None:
        resultat = self.sonder("fake/empty")
        self.assertEqual(resultat.verdict, classify.BAD_STREAM)

    def test_reponse_hors_format_sse(self) -> None:
        resultat = self.sonder("fake/notsse")
        self.assertEqual(resultat.verdict, classify.BAD_STREAM)
        self.assertIn("SSE", resultat.message)

    def test_reseau_injoignable(self) -> None:
        with socket.socket() as libre:   # un port que personne n'écoute
            libre.bind(("127.0.0.1", 0))
            port = libre.getsockname()[1]
        resultat = probe.probe_model(
            "fake/ok",
            api_key=CLE_DE_TEST,
            upstream_base=f"http://127.0.0.1:{port}/v1",
            limiter=RateLimiter(rpm=10, concurrency=1),
            timeout=2.0,
        )
        self.assertEqual(resultat.verdict, classify.NETWORK)

    def test_serialisation(self) -> None:
        donnees = self.sonder("fake/ok").to_dict()
        json.dumps(donnees)  # doit rester sérialisable
        self.assertEqual(donnees["label"], "OK")
        self.assertTrue(donnees["ok"])


class TestToolCalling(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fake = FakeNim().start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.fake.stop()

    def outil(self, modele: str) -> dict:
        detail, requetes = probe.probe_tool_calling(
            modele,
            api_key=CLE_DE_TEST,
            upstream_base=self.fake.base,
            limiter=RateLimiter(rpm=200, concurrency=4),
            timeout=2.0,
        )
        self.assertEqual(requetes, 1)
        return detail

    def test_appel_valide(self) -> None:
        detail = self.outil("fake/tool-ok")
        self.assertEqual(detail["verdict"], probe.TOOL_OK)
        self.assertTrue(detail["ok"])
        self.assertEqual(detail["name"], "get_time")
        self.assertEqual(detail["arguments"], {"timezone": "Europe/Paris"})

    def test_arguments_invalides(self) -> None:
        detail = self.outil("fake/tool-bad")
        self.assertEqual(detail["verdict"], probe.TOOL_INVALID_ARGS)
        self.assertFalse(detail["ok"])

    def test_pas_d_appel(self) -> None:
        detail = self.outil("fake/tool-none")
        self.assertEqual(detail["verdict"], probe.TOOL_NO_CALL)
        self.assertFalse(detail["ok"])

    def test_erreur_amont(self) -> None:
        self.assertEqual(self.outil("fake/eol")["verdict"], probe.TOOL_ERROR)

    def test_outil_non_teste_si_le_modele_ne_repond_pas(self) -> None:
        resultat = probe.probe_model(
            "fake/eol",
            api_key=CLE_DE_TEST,
            upstream_base=self.fake.base,
            limiter=RateLimiter(rpm=200, concurrency=4),
            timeout=1.0,
            with_tools=True,
        )
        assert resultat.tool is not None
        self.assertEqual(resultat.tool["label"], "NON TESTÉ")
        self.assertEqual(resultat.requests_used, 1)

    def test_deux_requetes_avec_outils(self) -> None:
        resultat = probe.probe_model(
            "fake/tool-ok",
            api_key=CLE_DE_TEST,
            upstream_base=self.fake.base,
            limiter=RateLimiter(rpm=200, concurrency=4),
            timeout=2.0,
            with_tools=True,
        )
        self.assertEqual(resultat.requests_used, 2)


class TestRun(unittest.TestCase):
    def test_estimation(self) -> None:
        self.assertEqual(estimate_requests(10, False), 10)
        self.assertEqual(estimate_requests(10, True), 20)

    def test_run_complet(self) -> None:
        with FakeNim(silent_seconds=0.4) as fake:
            reglages = Settings(upstream_base=fake.base, probe_timeout=1.0)
            run = ProbeRun(
                ["fake/ok", "fake/eol", "fake/tool-ok"],
                RunOptions(tool_test=True, timeout=1.0, concurrency=2, rpm=200),
                api_key=CLE_DE_TEST,
                settings=reglages,
                limiter=RateLimiter(rpm=200, concurrency=2),
            )
            run.start()
            types = [event["type"] for event in run.iter_events() if event]
            self.assertEqual(types[0], "run_started")
            self.assertEqual(types[-1], "run_finished")
            self.assertEqual(run.state, "done")
            self.assertEqual(len(run.results), 3)
            resume = run.summary()
            self.assertEqual(resume["ok"], 2)
            self.assertLessEqual(resume["requests_used"], resume["estimated_requests"])

    def test_arret_du_run(self) -> None:
        with FakeNim(silent_seconds=0.3) as fake:
            reglages = Settings(upstream_base=fake.base, probe_timeout=1.0)
            modeles = ["fake/silent"] + ["fake/ok"] * 6
            run = ProbeRun(
                modeles,
                RunOptions(timeout=1.0, concurrency=1, rpm=200),
                api_key=CLE_DE_TEST,
                settings=reglages,
                limiter=RateLimiter(rpm=200, concurrency=1),
            )
            run.start()
            run.stop()
            for _event in run.iter_events():
                pass
            self.assertEqual(run.state, "stopped")
            arretes = [r for r in run.results if r.verdict == classify.STOPPED]
            self.assertTrue(arretes, "au moins un modèle doit être marqué ARRÊTÉ")


class TestRunViaHttp(unittest.TestCase):
    def test_run_et_suivi_sse(self) -> None:
        with LocalLab(probe_timeout=1.0) as lab:
            creation = lab.json_ok(
                "POST",
                "/api/runs",
                body={"models": ["fake/ok", "fake/eol"], "timeout": 1.0, "rpm": 60},
            )
            self.assertEqual(creation["estimated_requests"], 2)
            run_id = creation["run"]["id"]
            evenements = list(lab.flux("GET", f"/api/runs/{run_id}/events"))
            resultats = [e for e in evenements if e["type"] == "result"]
            self.assertEqual(len(resultats), 2)
            self.assertTrue(all("limiter" in e for e in evenements))

            detail = lab.json_ok("GET", f"/api/runs/{run_id}")
            self.assertEqual(len(detail["run"]["results"]), 2)

            runs = lab.json_ok("GET", "/api/runs")["runs"]
            self.assertEqual(runs[0]["id"], run_id)
            self.assertEqual(lab.store.ok_models(), ["fake/ok"])

    def test_un_seul_run_a_la_fois(self) -> None:
        with LocalLab(probe_timeout=2.0) as lab:
            lab.json_ok("POST", "/api/runs", body={"models": ["fake/silent"], "timeout": 2.0})
            conflit = lab.requete("POST", "/api/runs", body={"models": ["fake/ok"]})
            self.assertEqual(conflit.status, 409)

    def test_arret_via_http(self) -> None:
        with LocalLab(probe_timeout=2.0, concurrency=1) as lab:
            creation = lab.json_ok(
                "POST",
                "/api/runs",
                body={"models": ["fake/silent", "fake/ok", "fake/ok"], "concurrency": 1},
            )
            run_id = creation["run"]["id"]
            lab.json_ok("POST", f"/api/runs/{run_id}/stop")
            resume = lab.json_ok("GET", f"/api/runs/{run_id}")["run"]
            self.assertIn(resume["state"], {"running", "stopped"})

    def test_catalogue_categorise(self) -> None:
        with LocalLab() as lab:
            donnees = lab.json_ok("GET", "/api/models")
            identifiants = {modele["id"]: modele for modele in donnees["models"]}
            self.assertEqual(identifiants["fake/ok"]["category"], "chat")
            self.assertEqual(identifiants["fake/nv-embedqa-e5-v5"]["category"], "other")
            self.assertEqual(donnees["total"], len(donnees["models"]))

    def test_catalogue_sans_cle_valide(self) -> None:
        with LocalLab(cle=None) as lab:
            lab.json_ok("POST", "/api/key", body={"key": "nvapi-autre-cle-9999"})
            reponse = lab.requete("GET", "/api/models")
            self.assertIn(reponse.status, (200, 502))


if __name__ == "__main__":
    unittest.main()
