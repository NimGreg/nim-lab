"""Pont MCP : protocole JSON-RPC et outils, contre le faux NIM uniquement."""

from __future__ import annotations

import io
import json
import unittest
from typing import Any

from mcp_server import LabClient, McpServeur, OutilErreur, _schema_public

from .helpers import CLE_DE_TEST, LocalLab


class BaseMcp(unittest.TestCase):
    """Un NIM Lab local branché sur le faux NIM, piloté par le pont MCP."""

    def setUp(self) -> None:
        self.lab = LocalLab(rpm=120, concurrency=4).__enter__()
        self.serveur = McpServeur(LabClient(f"http://127.0.0.1:{self.lab.port}"))

    def tearDown(self) -> None:
        self.lab.__exit__(None, None, None)

    def appeler(self, nom: str, arguments: dict[str, Any] | None = None) -> Any:
        reponse = self.serveur.traiter(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": nom, "arguments": arguments or {}},
            }
        )
        resultat = reponse["result"]
        texte = resultat["content"][0]["text"]
        if resultat.get("isError"):
            raise OutilErreur(texte)
        return json.loads(texte)


class TestProtocole(BaseMcp):
    def test_initialize_renvoie_les_capacites(self) -> None:
        reponse = self.serveur.traiter(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"},
            }
        )
        resultat = reponse["result"]
        self.assertEqual(resultat["protocolVersion"], "2025-06-18")
        self.assertIn("tools", resultat["capabilities"])
        self.assertEqual(resultat["serverInfo"]["name"], "nimlab")

    def test_notification_sans_reponse(self) -> None:
        self.assertIsNone(
            self.serveur.traiter({"jsonrpc": "2.0", "method": "notifications/initialized"})
        )

    def test_methode_inconnue(self) -> None:
        reponse = self.serveur.traiter({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
        self.assertEqual(reponse["error"]["code"], -32601)

    def test_liste_des_outils(self) -> None:
        reponse = self.serveur.traiter({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
        noms = [outil["name"] for outil in reponse["result"]["tools"]]
        self.assertIn("tester_modeles", noms)
        self.assertIn("comparer", noms)
        for outil in reponse["result"]["tools"]:
            self.assertIn("inputSchema", outil)
            self.assertNotIn("fonction", outil, "la fonction Python ne doit pas fuir")

    def test_outil_inconnu_signale(self) -> None:
        reponse = self.serveur.traiter(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "rm_rf", "arguments": {}},
            }
        )
        self.assertTrue(reponse["result"]["isError"])

    def test_boucle_stdio(self) -> None:
        entree = io.StringIO(
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
            + "\n"
            + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
            + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            + "\n"
        )
        sortie = io.StringIO()
        McpServeur(self.serveur.client, entree=entree, sortie=sortie).servir()
        lignes = [json.loads(l) for l in sortie.getvalue().splitlines() if l.strip()]
        self.assertEqual([m["id"] for m in lignes], [1, 2], "la notification ne répond pas")

    def test_json_illisible_ne_tue_pas_la_boucle(self) -> None:
        entree = io.StringIO('pas du json\n{"jsonrpc":"2.0","id":9,"method":"ping"}\n')
        sortie = io.StringIO()
        McpServeur(self.serveur.client, entree=entree, sortie=sortie).servir()
        lignes = [json.loads(l) for l in sortie.getvalue().splitlines() if l.strip()]
        self.assertEqual(lignes[0]["error"]["code"], -32700)
        self.assertEqual(lignes[1]["id"], 9)


class TestOutils(BaseMcp):
    def test_etat_sans_la_cle(self) -> None:
        etat = self.appeler("etat")
        self.assertTrue(etat["cle_definie"])
        self.assertEqual(etat["cle_indice"], "nvapi-…ABCD")
        self.assertNotIn(CLE_DE_TEST, json.dumps(etat))

    def test_catalogue_chat_par_defaut(self) -> None:
        donnees = self.appeler("modeles")
        identifiants = [m["id"] for m in donnees["modeles"]]
        self.assertIn("fake/ok", identifiants)
        self.assertTrue(all(m["categorie"] == "chat" for m in donnees["modeles"]))

    def test_catalogue_complet_sur_demande(self) -> None:
        tout = self.appeler("modeles", {"chat_seulement": False})
        self.assertGreater(len(tout["modeles"]), tout["chat"])

    def test_tester_modeles_rend_les_verdicts(self) -> None:
        resume = self.appeler(
            "tester_modeles", {"modeles": ["fake/ok", "fake/eol", "fake/missing"], "delai_s": 2}
        )
        verdicts = {r["modele"]: r["verdict"] for r in resume["resultats"]}
        self.assertEqual(verdicts["fake/ok"], "ok")
        self.assertEqual(verdicts["fake/eol"], "eol")
        self.assertEqual(verdicts["fake/missing"], "not_found")
        self.assertEqual(resume["requetes_envoyees"], 3)

    def test_dernier_run_apres_test(self) -> None:
        self.appeler("tester_modeles", {"modeles": ["fake/ok"], "delai_s": 2})
        run = self.appeler("dernier_run")
        self.assertEqual(run["ok"], 1)
        self.assertEqual(self.appeler("modeles_ok")["modeles_ok"], ["fake/ok"])

    def test_discuter_renvoie_la_reponse_et_les_stats(self) -> None:
        reponse = self.appeler("discuter", {"modele": "fake/ok", "prompt": "Bonjour"})
        self.assertEqual(reponse["reponse"], "prêt")
        self.assertEqual(reponse["stats"]["fin"], "stop")
        self.assertIsNotNone(reponse["stats"]["ttft_ms"])

    def test_discuter_remonte_une_erreur_classee(self) -> None:
        reponse = self.appeler("discuter", {"modele": "fake/eol", "prompt": "Bonjour"})
        self.assertEqual(reponse["erreur"]["verdict"], "eol")
        self.assertEqual(reponse["erreur"]["fin_de_vie"], "2025-06-01")

    def test_discuter_raisonnement_sur_demande(self) -> None:
        sans = self.appeler("discuter", {"modele": "fake/reasoning", "prompt": "Bonjour"})
        self.assertNotIn("raisonnement", sans)
        avec = self.appeler(
            "discuter",
            {"modele": "fake/reasoning", "prompt": "Bonjour", "avec_raisonnement": True},
        )
        self.assertIn("raisonnement", avec)

    def test_comparer_plusieurs_modeles(self) -> None:
        donnees = self.appeler(
            "comparer", {"modeles": ["fake/ok", "fake/eol"], "prompt": "Bonjour"}
        )
        self.assertEqual(len(donnees["reponses"]), 2)
        self.assertEqual(donnees["reponses"][0]["reponse"], "prêt")
        self.assertEqual(donnees["reponses"][1]["erreur"]["verdict"], "eol")

    def test_comparer_refuse_une_liste_vide(self) -> None:
        with self.assertRaises(OutilErreur):
            self.appeler("comparer", {"modeles": [], "prompt": "Bonjour"})

    def test_arguments_manquants_signales(self) -> None:
        with self.assertRaises(OutilErreur):
            self.appeler("discuter", {"modele": "fake/ok"})


class TestLectureUrl(BaseMcp):
    """Le pont expose la lecture de page, avec les mêmes garde-fous que l'interface."""

    def test_adresse_locale_refusee(self) -> None:
        with self.assertRaises(OutilErreur) as cas:
            self.appeler("lire_url", {"url": "http://127.0.0.1:1/"})
        self.assertIn("locale", str(cas.exception))

    def test_url_obligatoire(self) -> None:
        with self.assertRaises(OutilErreur):
            self.appeler("lire_url", {})

    def test_discuter_refuse_une_url_interdite(self) -> None:
        with self.assertRaises(OutilErreur):
            self.appeler(
                "discuter",
                {"modele": "fake/ok", "prompt": "Résume.", "url": "http://192.168.0.1/"},
            )

    def test_outil_declare(self) -> None:
        noms = [outil["name"] for outil in _schema_public()]
        self.assertIn("lire_url", noms)
        for nom in ("discuter", "comparer"):
            schema = next(o for o in _schema_public() if o["name"] == nom)
            self.assertIn("url", schema["inputSchema"]["properties"])


class TestEncodageDuProtocole(unittest.TestCase):
    """MCP exige de l'UTF-8 ; une console Windows en cp1252 corrompait les accents."""

    def test_trame_en_ascii_pur(self) -> None:
        sortie = io.StringIO()
        serveur = McpServeur(LabClient("http://127.0.0.1:1"), sortie=sortie)
        serveur._envoyer({"jsonrpc": "2.0", "id": 1, "result": {"texte": "prêt, État, déjà"}})
        trame = sortie.getvalue()
        self.assertTrue(trame.isascii(), f"trame non ASCII : {trame!r}")
        self.assertEqual(json.loads(trame)["result"]["texte"], "prêt, État, déjà")

    def test_descriptions_accentuees_intactes(self) -> None:
        sortie = io.StringIO()
        serveur = McpServeur(LabClient("http://127.0.0.1:1"), sortie=sortie)
        serveur._envoyer(serveur.traiter({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))
        trame = sortie.getvalue()
        self.assertTrue(trame.isascii())
        outils = {o["name"]: o["description"] for o in json.loads(trame)["result"]["tools"]}
        self.assertTrue(outils["etat"].startswith("État de NIM Lab"))


class TestSchemas(unittest.TestCase):
    def test_schemas_exportables(self) -> None:
        """Les schémas partent tels quels au harnais : ils doivent être sérialisables."""
        json.dumps(_schema_public())

    def test_noms_compatibles_mcp(self) -> None:
        import re

        for outil in _schema_public():
            self.assertRegex(outil["name"], r"^[a-zA-Z0-9_-]{1,64}$")
            self.assertTrue(outil["description"].strip())


if __name__ == "__main__":
    unittest.main()
