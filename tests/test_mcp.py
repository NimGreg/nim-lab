"""Pont MCP : protocole JSON-RPC et outils, contre le faux NIM uniquement.

Les noms d'outils, de paramètres et de champs sont en anglais : c'est la
surface publique, lue par des agents. Les tests les emploient tels quels, et
servent donc aussi de garde-fou contre un renommage involontaire.
"""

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
        self.assertIn("test_models", noms)
        self.assertIn("compare", noms)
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
    def test_status_sans_la_cle(self) -> None:
        etat = self.appeler("status")
        self.assertTrue(etat["key_set"])
        self.assertEqual(etat["key_hint"], "nvapi-…ABCD")
        self.assertNotIn(CLE_DE_TEST, json.dumps(etat))

    def test_catalogue_chat_par_defaut(self) -> None:
        donnees = self.appeler("models")
        identifiants = [m["id"] for m in donnees["models"]]
        self.assertIn("fake/ok", identifiants)
        self.assertTrue(all(m["category"] == "chat" for m in donnees["models"]))

    def test_catalogue_complet_sur_demande(self) -> None:
        tout = self.appeler("models", {"chat_only": False})
        self.assertGreater(len(tout["models"]), tout["chat"])

    def test_test_models_rend_les_verdicts(self) -> None:
        resume = self.appeler(
            "test_models", {"models": ["fake/ok", "fake/eol", "fake/missing"], "timeout_s": 2}
        )
        verdicts = {r["model"]: r["verdict"] for r in resume["results"]}
        self.assertEqual(verdicts["fake/ok"], "ok")
        self.assertEqual(verdicts["fake/eol"], "eol")
        self.assertEqual(verdicts["fake/missing"], "not_found")
        self.assertEqual(resume["requests_sent"], 3)

    def test_last_run_apres_test(self) -> None:
        self.appeler("test_models", {"models": ["fake/ok"], "timeout_s": 2})
        run = self.appeler("last_run")
        self.assertEqual(run["ok"], 1)
        self.assertEqual(self.appeler("models_ok")["models_ok"], ["fake/ok"])

    def test_chat_renvoie_la_reponse_et_les_stats(self) -> None:
        reponse = self.appeler("chat", {"model": "fake/ok", "prompt": "Bonjour"})
        self.assertEqual(reponse["answer"], "prêt")
        self.assertEqual(reponse["stats"]["finish_reason"], "stop")
        self.assertIsNotNone(reponse["stats"]["ttft_ms"])

    def test_chat_remonte_une_erreur_classee(self) -> None:
        reponse = self.appeler("chat", {"model": "fake/eol", "prompt": "Bonjour"})
        self.assertEqual(reponse["error"]["verdict"], "eol")
        self.assertEqual(reponse["error"]["eol_date"], "2025-06-01")

    def test_chat_raisonnement_sur_demande(self) -> None:
        sans = self.appeler("chat", {"model": "fake/reasoning", "prompt": "Bonjour"})
        self.assertNotIn("reasoning", sans)
        avec = self.appeler(
            "chat",
            {"model": "fake/reasoning", "prompt": "Bonjour", "with_reasoning": True},
        )
        self.assertIn("reasoning", avec)

    def test_compare_plusieurs_modeles(self) -> None:
        donnees = self.appeler("compare", {"models": ["fake/ok", "fake/eol"], "prompt": "Bonjour"})
        self.assertEqual(len(donnees["answers"]), 2)
        self.assertEqual(donnees["answers"][0]["answer"], "prêt")
        self.assertEqual(donnees["answers"][1]["error"]["verdict"], "eol")

    def test_compare_refuse_une_liste_vide(self) -> None:
        with self.assertRaises(OutilErreur):
            self.appeler("compare", {"models": [], "prompt": "Bonjour"})

    def test_arguments_manquants_signales(self) -> None:
        with self.assertRaises(OutilErreur):
            self.appeler("chat", {"model": "fake/ok"})


class TestLangueDesConsignes(BaseMcp):
    """Le pont est anglais : les consignes ajoutées au modèle le sont aussi."""

    def test_anglais_par_defaut(self) -> None:
        self.appeler("chat", {"model": "fake/ok", "prompt": "Bonjour"})
        systeme = self.lab.fake.derniere_charge["messages"][0]["content"]
        self.assertIn("Today is", systeme)

    def test_francais_sur_demande(self) -> None:
        self.appeler("chat", {"model": "fake/ok", "prompt": "Bonjour", "language": "fr"})
        systeme = self.lab.fake.derniere_charge["messages"][0]["content"]
        self.assertIn("Nous sommes le", systeme)

    def test_langue_fantaisiste_retombe_sur_l_anglais(self) -> None:
        self.appeler("chat", {"model": "fake/ok", "prompt": "Bonjour", "language": "klingon"})
        systeme = self.lab.fake.derniere_charge["messages"][0]["content"]
        self.assertIn("Today is", systeme)

    def test_comparaison_transmet_la_langue(self) -> None:
        self.appeler(
            "compare", {"models": ["fake/ok"], "prompt": "Bonjour", "language": "fr"}
        )
        systeme = self.lab.fake.derniere_charge["messages"][0]["content"]
        self.assertIn("Nous sommes le", systeme)

    def test_declaree_dans_le_schema(self) -> None:
        for nom in ("chat", "compare"):
            schema = next(o for o in _schema_public() if o["name"] == nom)
            langue = schema["inputSchema"]["properties"]["language"]
            self.assertEqual(sorted(langue["enum"]), ["en", "fr"])


class TestLectureUrl(BaseMcp):
    """Le pont expose la lecture de page, avec les mêmes garde-fous que l'interface."""

    def test_adresse_locale_refusee(self) -> None:
        with self.assertRaises(OutilErreur) as cas:
            self.appeler("read_url", {"url": "http://127.0.0.1:1/"})
        # Le pont est anglais jusque dans ses refus.
        self.assertIn("private address", str(cas.exception))

    def test_url_obligatoire(self) -> None:
        with self.assertRaises(OutilErreur):
            self.appeler("read_url", {})

    def test_chat_refuse_une_url_interdite(self) -> None:
        with self.assertRaises(OutilErreur):
            self.appeler(
                "chat",
                {"model": "fake/ok", "prompt": "Résume.", "url": "http://192.168.0.1/"},
            )

    def test_outil_declare(self) -> None:
        noms = [outil["name"] for outil in _schema_public()]
        self.assertIn("read_url", noms)
        for nom in ("chat", "compare"):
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

    def test_reponse_de_modele_accentuee_intacte(self) -> None:
        # Les outils sont en anglais, mais ce qu'ils rapportent — réponse du
        # modèle, message du serveur — reste accentué : c'est là que l'échappement
        # compte désormais.
        sortie = io.StringIO()
        serveur = McpServeur(LabClient("http://127.0.0.1:1"), sortie=sortie)
        charge = {"model": "m", "answer": "prêt, déjà lu", "stats": {"finish_reason": "stop"}}
        serveur._envoyer(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {"content": [{"type": "text", "text": json.dumps(charge)}]},
            }
        )
        trame = sortie.getvalue()
        self.assertTrue(trame.isascii())
        texte = json.loads(trame)["result"]["content"][0]["text"]
        self.assertEqual(json.loads(texte)["answer"], "prêt, déjà lu")


class TestSchemas(unittest.TestCase):
    def test_schemas_exportables(self) -> None:
        """Les schémas partent tels quels au harnais : ils doivent être sérialisables."""
        json.dumps(_schema_public())

    def test_noms_compatibles_mcp(self) -> None:
        import re

        for outil in _schema_public():
            self.assertRegex(outil["name"], r"^[a-zA-Z0-9_-]{1,64}$")
            self.assertTrue(outil["description"].strip())

    def test_surface_publique_en_anglais(self) -> None:
        """Rien d'accentué dans ce que le harnais lit : noms, paramètres, textes."""
        for outil in _schema_public():
            rendu = json.dumps(outil, ensure_ascii=False)
            self.assertTrue(
                rendu.isascii(),
                f"l'outil {outil['name']} contient du texte non ASCII : {rendu}",
            )
            for parametre in outil["inputSchema"].get("properties", {}):
                self.assertRegex(parametre, r"^[a-z][a-z0-9_]*$")


if __name__ == "__main__":
    unittest.main()
