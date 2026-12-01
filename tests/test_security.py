"""Garde-fous du serveur local : liste blanche, Origin/Host, en-tête client, clé."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from nimlab import config, keyfile, upstream
from nimlab.keystore import KeyMissing, KeyStore, scrub

from .helpers import CLE_DE_TEST, LocalLab


class TestListeBlancheRelais(unittest.TestCase):
    def test_routes_autorisees(self) -> None:
        upstream.check_allowed("GET", "/models")
        upstream.check_allowed("POST", "/chat/completions")

    def test_routes_refusees(self) -> None:
        for methode, chemin in (
            ("POST", "/embeddings"),
            ("GET", "/chat/completions"),
            ("POST", "/models"),
            ("DELETE", "/models"),
            ("GET", "/../secret"),
            ("GET", "/models/evil"),
        ):
            with self.subTest(route=f"{methode} {chemin}"):
                with self.assertRaises(upstream.NotAllowed):
                    upstream.check_allowed(methode, chemin)

    def test_chemin_hors_norme_refuse(self) -> None:
        for chemin in ("models", "//evil.test/x", "/../models"):
            with self.subTest(chemin=chemin):
                with self.assertRaises(upstream.NotAllowed):
                    upstream.build_url("http://127.0.0.1:1/v1", chemin)

    def test_url_construite_depuis_la_base(self) -> None:
        self.assertEqual(
            upstream.build_url("https://integrate.api.nvidia.com/v1", "/models"),
            "https://integrate.api.nvidia.com/v1/models",
        )

    def test_relais_personnalise_distingue_du_faux_serveur(self) -> None:
        """Un NIM auto-hébergé est un usage légitime : seul un relais local alerte."""
        from nimlab.config import Settings

        cas = {
            "https://integrate.api.nvidia.com/v1": (True, False),
            "https://nim.mon-entreprise.test/v1": (False, False),
            "http://127.0.0.1:8999/v1": (False, True),
            "http://localhost:8999/v1": (False, True),
        }
        for base, (vrai_nim, local) in cas.items():
            with self.subTest(base=base):
                reglages = Settings(upstream_base=base)
                self.assertEqual(reglages.is_real_nim, vrai_nim)
                self.assertEqual(reglages.relais_en_boucle_locale, local)

    def test_base_par_defaut_est_nim(self) -> None:
        self.assertEqual(config.upstream_base_from_env({}), config.NIM_UPSTREAM_BASE)

    def test_base_invalide_refusee(self) -> None:
        for valeur in ("ftp://ailleurs/v1", "pas-une-url", "https://x/v1?a=1"):
            with self.subTest(valeur=valeur):
                with self.assertRaises(ValueError):
                    config.upstream_base_from_env({config.UPSTREAM_ENV: valeur})


class TestEnTetesHttp(unittest.TestCase):
    def test_entete_client_obligatoire(self) -> None:
        with LocalLab() as lab:
            refus = lab.requete("GET", "/api/state", avec_entete_client=False)
            self.assertEqual(refus.status, 403)
            self.assertEqual(refus.json()["error"]["code"], "missing_client_header")
            self.assertEqual(lab.requete("GET", "/api/state").status, 200)

    def test_entete_client_incorrect(self) -> None:
        with LocalLab() as lab:
            refus = lab.requete(
                "GET", "/api/state", headers={config.CLIENT_HEADER: "2"}, avec_entete_client=False
            )
            self.assertEqual(refus.status, 403)

    def test_host_etranger_refuse(self) -> None:
        with LocalLab() as lab:
            for hote in ("attaquant.test", "nimlab.example.com", "evil.test:8777"):
                with self.subTest(hote=hote):
                    refus = lab.requete("GET", "/api/state", headers={"Host": hote})
                    self.assertEqual(refus.status, 403)
                    self.assertEqual(refus.json()["error"]["code"], "bad_host")

    def test_host_local_mauvais_port_refuse(self) -> None:
        with LocalLab() as lab:
            refus = lab.requete("GET", "/api/state", headers={"Host": "127.0.0.1:1"})
            self.assertEqual(refus.status, 403)

    def test_host_local_accepte(self) -> None:
        with LocalLab() as lab:
            for hote in (f"127.0.0.1:{lab.port}", f"localhost:{lab.port}"):
                with self.subTest(hote=hote):
                    self.assertEqual(
                        lab.requete("GET", "/api/state", headers={"Host": hote}).status, 200
                    )

    def test_origine_etrangere_refusee(self) -> None:
        with LocalLab() as lab:
            refus = lab.requete(
                "POST",
                "/api/key",
                body={"key": "nvapi-intrus-0000"},
                headers={"Origin": "https://site-malveillant.test"},
            )
            self.assertEqual(refus.status, 403)
            self.assertEqual(refus.json()["error"]["code"], "bad_origin")

    def test_referer_etranger_refuse(self) -> None:
        with LocalLab() as lab:
            refus = lab.requete(
                "GET", "/api/state", headers={"Referer": "https://site-malveillant.test/page"}
            )
            self.assertEqual(refus.status, 403)

    def test_origine_locale_acceptee(self) -> None:
        with LocalLab() as lab:
            reponse = lab.requete(
                "GET", "/api/state", headers={"Origin": f"http://127.0.0.1:{lab.port}"}
            )
            self.assertEqual(reponse.status, 200)


class TestFichiersStatiques(unittest.TestCase):
    def test_page_servie_avec_csp(self) -> None:
        with LocalLab() as lab:
            page = lab.requete("GET", "/", avec_entete_client=False)
            self.assertEqual(page.status, 200)
            self.assertIn("default-src 'self'", page.headers["Content-Security-Policy"])
            self.assertIn("nosniff", page.headers["X-Content-Type-Options"])
            self.assertIn("NIM Lab", page.text)

    def test_pas_de_traversee_de_chemin(self) -> None:
        with LocalLab() as lab:
            for chemin in ("/../app.py", "/..%2fapp.py", "/web/../app.py", "/nimlab/server.py"):
                with self.subTest(chemin=chemin):
                    self.assertEqual(
                        lab.requete("GET", chemin, avec_entete_client=False).status, 404
                    )

    def test_methode_refusee_sur_statique(self) -> None:
        with LocalLab() as lab:
            self.assertEqual(lab.requete("POST", "/", avec_entete_client=False).status, 405)


class TestCle(unittest.TestCase):
    def test_la_cle_ne_sort_jamais(self) -> None:
        with LocalLab() as lab:
            etat = lab.json_ok("GET", "/api/state")
            brut = lab.requete("GET", "/api/state").text
            self.assertNotIn(CLE_DE_TEST, brut)
            self.assertTrue(etat["key"]["key_set"])
            self.assertEqual(etat["key"]["key_hint"], "nvapi-…ABCD")

    def test_indice_de_cle(self) -> None:
        magasin = KeyStore({})
        magasin.set("nvapi-abcdefgh9876")
        self.assertEqual(magasin.hint(), "nvapi-…9876")
        self.assertEqual(magasin.source, "ui")
        magasin.clear()
        self.assertIsNone(magasin.hint())
        self.assertFalse(magasin.is_set)

    def test_cle_depuis_environnement(self) -> None:
        magasin = KeyStore({config.API_KEY_ENV: "nvapi-depuis-env-4321"})
        self.assertTrue(magasin.is_set)
        self.assertEqual(magasin.source, "env")

    def test_cle_invalide_refusee(self) -> None:
        magasin = KeyStore({})
        for mauvaise in ("", "court", "avec espace dedans"):
            with self.subTest(valeur=mauvaise):
                with self.assertRaises(ValueError):
                    magasin.set(mauvaise)

    def test_masquage(self) -> None:
        self.assertEqual(scrub("fuite nvapi-ABCD1234efgh ici"), "fuite nvapi-*** ici")
        self.assertEqual(scrub("secret", "secret"), "nvapi-***")

    def test_masquage_identifiant_de_compte(self) -> None:
        """NIM renvoie l'identifiant du compte dans certains 404 : il ne doit pas être stocké."""
        brut = "Function 'abc12345': Not found for account 'qXNdWkzU3ryeT2xUMhY7keoXRRWpI'"
        propre = scrub(brut)
        self.assertNotIn("qXNdWkzU3ryeT2xUMhY7keoXRRWpI", propre)
        self.assertIn("account '***'", propre)
        self.assertEqual(scrub("le mot account tout seul"), "le mot account tout seul")

    def test_route_sans_cle(self) -> None:
        with LocalLab(cle=None) as lab:
            refus = lab.requete("GET", "/api/models")
            self.assertEqual(refus.status, 400)
            self.assertEqual(refus.json()["error"]["code"], "no_key")


class TestJetonDAcces(unittest.TestCase):
    """Un serveur joignable à distance n'a que le jeton pour garder la porte."""

    JETON = "jeton-de-test-0123456789"

    def test_sans_jeton_refuse(self) -> None:
        with LocalLab(jeton=self.JETON) as lab:
            lab.jeton = ""  # on cesse de l'envoyer
            refus = lab.requete("GET", "/api/state")
            self.assertEqual(refus.status, 401)
            self.assertEqual(refus.json()["error"]["code"], "missing_token")

    def test_mauvais_jeton_refuse(self) -> None:
        with LocalLab(jeton=self.JETON) as lab:
            lab.jeton = "jeton-faux-0123456789"
            refus = lab.requete("GET", "/api/state")
            self.assertEqual(refus.status, 403)
            self.assertEqual(refus.json()["error"]["code"], "bad_token")

    def test_bon_jeton_accepte(self) -> None:
        with LocalLab(jeton=self.JETON) as lab:
            self.assertEqual(lab.requete("GET", "/api/state").status, 200)

    def test_jeton_jamais_renvoye(self) -> None:
        with LocalLab(jeton=self.JETON) as lab:
            etat = lab.json_ok("GET", "/api/state")
            self.assertNotIn(self.JETON, json.dumps(etat))
            self.assertTrue(etat["settings"]["jeton_requis"])

    def test_page_servie_sans_jeton(self) -> None:
        """La page n'a aucun secret : c'est l'API qui est gardée."""
        with LocalLab(jeton=self.JETON) as lab:
            lab.jeton = ""
            self.assertEqual(lab.requete("GET", "/", avec_entete_client=False).status, 200)

    def test_host_distant_accepte_avec_jeton(self) -> None:
        """Avec un jeton, le nom d'hôte dépend du domaine ou du proxy : on ne l'impose plus."""
        with LocalLab(jeton=self.JETON) as lab:
            reponse = lab.requete("GET", "/api/state", headers={"Host": "nimlab.exemple.test"})
            self.assertEqual(reponse.status, 200)

    def test_host_distant_refuse_sans_jeton(self) -> None:
        with LocalLab() as lab:
            refus = lab.requete("GET", "/api/state", headers={"Host": "nimlab.exemple.test"})
            self.assertEqual(refus.status, 403)
            self.assertEqual(refus.json()["error"]["code"], "bad_host")


class TestMemorisationDeLaCle(unittest.TestCase):
    """Mémorisation facultative, chiffrée par le système, jamais en clair."""

    def setUp(self) -> None:
        self._dossier = tempfile.TemporaryDirectory(prefix="nimlab-cle-")
        self.chemin = Path(self._dossier.name) / "key.bin"

    def tearDown(self) -> None:
        self._dossier.cleanup()

    def test_rien_sur_disque_sans_chemin(self) -> None:
        """Un magasin sans fichier ne touche jamais au disque."""
        magasin = KeyStore({})
        with self.assertRaises(keyfile.StockageIndisponible):
            magasin.set("nvapi-en-memoire-9999", memoriser=True)
        self.assertTrue(magasin.is_set, "la clé reste utilisable en mémoire")
        self.assertFalse(magasin.est_memorisee)
        self.assertIsNone(magasin.public_dict()["storage_path"])

    @unittest.skipUnless(keyfile.disponible(), "chiffrement système indisponible ici")
    def test_aller_retour_chiffre(self) -> None:
        magasin = KeyStore({}, fichier=self.chemin)
        magasin.set(CLE_DE_TEST, memoriser=True)
        self.assertTrue(magasin.est_memorisee)

        brut = self.chemin.read_bytes()
        self.assertNotIn(CLE_DE_TEST.encode(), brut)
        self.assertNotIn(b"nvapi", brut)

        relu = KeyStore({}, fichier=self.chemin)
        self.assertEqual(relu.get(), CLE_DE_TEST)
        self.assertEqual(relu.source, "fichier")

    @unittest.skipUnless(keyfile.disponible(), "chiffrement système indisponible ici")
    def test_environnement_prioritaire_sur_le_fichier(self) -> None:
        KeyStore({}, fichier=self.chemin).set(CLE_DE_TEST, memoriser=True)
        magasin = KeyStore({config.API_KEY_ENV: "nvapi-depuis-env-4321"}, fichier=self.chemin)
        self.assertEqual(magasin.source, "env")
        self.assertEqual(magasin.get(), "nvapi-depuis-env-4321")

    @unittest.skipUnless(keyfile.disponible(), "chiffrement système indisponible ici")
    def test_oublier_supprime_le_fichier(self) -> None:
        magasin = KeyStore({}, fichier=self.chemin)
        magasin.set(CLE_DE_TEST, memoriser=True)
        magasin.clear()
        self.assertFalse(self.chemin.exists())
        self.assertFalse(KeyStore({}, fichier=self.chemin).is_set)

    @unittest.skipUnless(keyfile.disponible(), "chiffrement système indisponible ici")
    def test_fichier_corrompu_ignore(self) -> None:
        self.chemin.write_bytes(b"ceci n'est pas un blob DPAPI")
        magasin = KeyStore({}, fichier=self.chemin)
        self.assertFalse(magasin.is_set)

    def test_memoriser_sans_cle_refuse(self) -> None:
        magasin = KeyStore({}, fichier=self.chemin)
        with self.assertRaises(KeyMissing):
            magasin.memoriser()

    def test_route_memorise_sur_demande(self) -> None:
        """La route ne mémorise que si `remember` est demandé."""
        with LocalLab(cle=None) as lab:
            reponse = lab.json_ok("POST", "/api/key", body={"key": CLE_DE_TEST})
            self.assertTrue(reponse["key"]["key_set"])
            self.assertFalse(reponse["key"]["key_stored"])
            self.assertNotIn(CLE_DE_TEST, json.dumps(reponse))


class TestValidationDesEntrees(unittest.TestCase):
    def test_json_invalide(self) -> None:
        with LocalLab() as lab:
            reponse = lab.requete(
                "POST",
                "/api/key",
                headers={"Content-Type": "application/json"},
                body=None,
            )
            self.assertEqual(reponse.status, 400)

    def test_modeles_invalides(self) -> None:
        with LocalLab() as lab:
            for charge in ({"models": []}, {"models": "fake/ok"}, {"models": [123]}, {}):
                with self.subTest(charge=charge):
                    self.assertEqual(lab.requete("POST", "/api/runs", body=charge).status, 400)

    def test_bornes_des_reglages(self) -> None:
        with LocalLab() as lab:
            for charge in ({"rpm": 0}, {"rpm": 9999}, {"concurrency": -1}, {"probe_timeout": "vite"}):
                with self.subTest(charge=charge):
                    self.assertEqual(lab.requete("POST", "/api/settings", body=charge).status, 400)

    def test_messages_de_chat_invalides(self) -> None:
        with LocalLab() as lab:
            for charge in (
                {"model": "fake/ok"},
                {"model": "", "messages": [{"role": "user", "content": "x"}]},
                {"model": "fake/ok", "messages": [{"role": "root", "content": "x"}]},
                {"model": "fake/ok", "messages": [{"role": "user", "content": 42}]},
            ):
                with self.subTest(charge=charge):
                    self.assertEqual(lab.requete("POST", "/api/chat", body=charge).status, 400)

    def test_route_inconnue(self) -> None:
        with LocalLab() as lab:
            self.assertEqual(lab.requete("GET", "/api/inconnue").status, 404)


if __name__ == "__main__":
    unittest.main()
