"""Garde-fou des traductions : rien ne doit partir à la dérive.

L'interface se traduit par clés (`data-i18n` dans le HTML, `t("…")` dans le JS)
et par codes stables venus du serveur (verdict, raison, message). Ces tests
échouent dès qu'une clé est employée sans exister, qu'une langue prend de
l'avance sur l'autre, ou qu'un code posé en Python n'a pas de traduction.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from nimlab import classify, probe

RACINE = Path(__file__).resolve().parent.parent
WEB = RACINE / "web"

#: Clés de l'interface construites à l'exécution (`t("prefixe." + code)`).
#: Elles sont vérifiées par les tests de codes, pas par le test de littéraux.
PREFIXES_DYNAMIQUES = ("verdict.", "raison.", "famille.", "outil.verdict.", "msg.", "erreur.", "source.", "fin.")

#: Clés d'erreur qui ne correspondent à aucun code d'API locale.
ERREURS_GENERIQUES = {
    "erreur.http",
    "erreur.inconnue",
    "erreur.generique",
    "erreur.eol.annoncee",
    "erreur.reessayer",
}

MOTIF_CLE = re.compile(r'^\s{6}"([^"]+)":', re.MULTILINE)
#: Une paire cle / valeur, la valeur pouvant passer a la ligne suivante.
MOTIF_PAIRE = re.compile(
    r'^ {6}"([^"]+)":[ \n]*"((?:[^"\\]|\\.)*)"', re.MULTILINE
)
MOTIF_CHAMP = re.compile(r"\{(\w+)\}")
MOTIF_CODE = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$")


def _lire(chemin: Path) -> str:
    return chemin.read_text(encoding="utf-8")


def _dictionnaires() -> dict[str, list[str]]:
    """Les clés de chaque langue, dans l'ordre du fichier."""
    source = _lire(WEB / "i18n.js")
    debut_fr = source.index("    fr: {")
    debut_en = source.index("    en: {")
    fin_en = source.index("\n  };", debut_en)
    return {
        "fr": MOTIF_CLE.findall(source[debut_fr:debut_en]),
        "en": MOTIF_CLE.findall(source[debut_en:fin_en]),
    }


def _valeurs() -> dict[str, dict[str, str]]:
    """Les textes de chaque langue, pour comparer ce qu'ils substituent."""
    source = _lire(WEB / "i18n.js")
    debut_fr = source.index("    fr: {")
    debut_en = source.index("    en: {")
    fin_en = source.index("\n  };", debut_en)
    return {
        "fr": dict(MOTIF_PAIRE.findall(source[debut_fr:debut_en])),
        "en": dict(MOTIF_PAIRE.findall(source[debut_en:fin_en])),
    }


def _codes_url() -> set[str]:
    """Codes de refus poses dans webfetch.py : des litteraux `url.…`."""
    return set(re.findall(r'"(url\.[a-z.]+)"', _lire(RACINE / "nimlab/webfetch.py")))


def _codes_python() -> set[str]:
    """Codes de message posés dans le code Python, par `code=` ou `message_code=`."""
    codes: set[str] = set()
    for nom in ("nimlab/classify.py", "nimlab/probe.py", "nimlab/server.py", "nimlab/keystore.py"):
        for ligne in _lire(RACINE / nom).splitlines():
            if "code=" not in ligne and "code =" not in ligne:
                continue
            for litteral in re.findall(r'"([^"]*)"', ligne):
                if litteral and MOTIF_CODE.match(litteral):
                    codes.add(litteral)
    return codes


class DictionnairesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tables = _dictionnaires()

    def test_les_deux_langues_ont_les_memes_cles(self) -> None:
        fr = set(self.tables["fr"])
        en = set(self.tables["en"])
        self.assertEqual(
            fr - en, set(), "clés présentes en français mais pas en anglais"
        )
        self.assertEqual(
            en - fr, set(), "clés présentes en anglais mais pas en français"
        )

    def test_aucune_cle_en_double(self) -> None:
        for langue, cles in self.tables.items():
            doublons = {cle for cle in cles if cles.count(cle) > 1}
            self.assertEqual(doublons, set(), f"clés dupliquées en {langue}")

    def test_les_memes_champs_sont_substitues_dans_les_deux_langues(self) -> None:
        # Un {ip} oublie dans une traduction donne une phrase amputee de
        # l'information qui la rend utile, sans que rien ne plante.
        textes = _valeurs()
        self.assertEqual(
            len(textes["fr"]),
            len(self.tables["fr"]),
            "des valeurs n'ont pas pu etre relues : le motif de paire a derive",
        )
        for cle, valeur_fr in textes["fr"].items():
            valeur_en = textes["en"].get(cle, "")
            self.assertEqual(
                set(MOTIF_CHAMP.findall(valeur_fr)),
                set(MOTIF_CHAMP.findall(valeur_en)),
                f"champs substitues differents entre fr et en pour {cle}",
            )

    def test_le_dictionnaire_n_est_pas_vide(self) -> None:
        # Un parsing cassé donnerait deux listes vides, et tous les autres
        # tests passeraient sans rien vérifier.
        self.assertGreater(len(self.tables["fr"]), 150)


class ClesEmployeesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.connues = set(_dictionnaires()["fr"])

    def test_les_cles_du_html_existent(self) -> None:
        html = _lire(WEB / "index.html")
        attributs = re.findall(
            r'data-i18n(?:-placeholder|-title|-aria-label)?="([^"]+)"', html
        )
        self.assertTrue(attributs, "aucune clé trouvée dans index.html")
        self.assertEqual(
            sorted(set(attributs) - self.connues), [], "clés du HTML sans traduction"
        )

    def test_les_cles_du_js_existent(self) -> None:
        js = _lire(WEB / "app.js")
        litteraux = set(re.findall(r'\bt\("([^"]+)"', js))
        litteraux |= set(re.findall(r'\bexiste\("([^"]+)"', js))
        litteraux = {cle for cle in litteraux if not cle.endswith(".")}
        self.assertTrue(litteraux, "aucun appel t(\"…\") trouvé dans app.js")
        self.assertEqual(
            sorted(litteraux - self.connues), [], "clés du JS sans traduction"
        )

    def test_les_prefixes_dynamiques_ont_au_moins_une_cle(self) -> None:
        for prefixe in PREFIXES_DYNAMIQUES:
            self.assertTrue(
                any(cle.startswith(prefixe) for cle in self.connues),
                f"aucune clé sous le préfixe {prefixe}",
            )


class CodesDuServeurTest(unittest.TestCase):
    def setUp(self) -> None:
        self.connues = set(_dictionnaires()["fr"])

    def test_chaque_verdict_a_un_libelle(self) -> None:
        manquants = [v for v in classify.VERDICT_LABELS if f"verdict.{v}" not in self.connues]
        self.assertEqual(manquants, [], "verdicts sans traduction")

    def test_chaque_raison_a_un_libelle(self) -> None:
        manquantes = [c for c in classify.REASON_LABELS if f"raison.{c}" not in self.connues]
        self.assertEqual(manquantes, [], "codes de raison sans traduction")

    def test_chaque_motif_pointe_une_raison_connue(self) -> None:
        inconnus = [
            code
            for _motif, _famille, code in classify.NON_CHAT_PATTERNS
            if code not in classify.REASON_LABELS
        ]
        self.assertEqual(inconnus, [], "motifs dont le code de raison n'existe pas")

    def test_chaque_famille_a_un_libelle(self) -> None:
        familles = {famille for _m, famille, _c in classify.NON_CHAT_PATTERNS}
        familles |= {"chat", "autre"}
        manquantes = [f for f in sorted(familles) if f"famille.{f}" not in self.connues]
        self.assertEqual(manquantes, [], "familles sans traduction")

    def test_chaque_verdict_d_outil_a_un_libelle(self) -> None:
        manquants = [v for v in probe.TOOL_LABELS if f"outil.verdict.{v}" not in self.connues]
        self.assertEqual(manquants, [], "verdicts d'outil sans traduction")

    def test_chaque_code_de_message_a_un_libelle(self) -> None:
        manquants = sorted(
            code for code in _codes_python() if f"msg.{code}" not in self.connues
        )
        self.assertEqual(manquants, [], "codes de message sans traduction")

    def test_chaque_refus_d_adresse_est_traduit(self) -> None:
        codes = _codes_url()
        self.assertGreaterEqual(len(codes), 11, "les refus de webfetch.py ont disparu")
        manquants = sorted(c for c in codes if f"erreur.{c}" not in self.connues)
        self.assertEqual(manquants, [], "refus d'adresse sans traduction")

    def test_aucune_traduction_de_refus_orpheline(self) -> None:
        codes = _codes_url()
        orphelines = sorted(
            cle
            for cle in self.connues
            if cle.startswith("erreur.url.") and cle[len("erreur.") :] not in codes
        )
        self.assertEqual(orphelines, [], "traductions de refus sans code correspondant")

    def test_les_codes_d_erreur_traduits_existent_vraiment(self) -> None:
        source = _lire(RACINE / "nimlab/server.py")
        reels = set(re.findall(r'"([a-z_]+)"\)', source))
        reels |= set(re.findall(r'"([a-z_]+)",\s*$', source, re.MULTILINE))
        reels |= _codes_url()
        traduits = {
            cle[len("erreur.") :]
            for cle in self.connues
            if cle.startswith("erreur.") and cle not in ERREURS_GENERIQUES
        }
        self.assertEqual(
            sorted(traduits - reels),
            [],
            "codes d'erreur traduits mais absents du serveur",
        )


class ServiceDesFichiersTest(unittest.TestCase):
    def test_i18n_est_servi(self) -> None:
        from nimlab import server

        self.assertIn("/i18n.js", server.STATIC_FILES)
        self.assertTrue((WEB / "i18n.js").exists())

    def test_la_page_charge_le_dictionnaire_avant_le_reste(self) -> None:
        html = _lire(WEB / "index.html")
        self.assertLess(
            html.index('src="i18n.js"'),
            html.index('src="app.js"'),
            "i18n.js doit être chargé avant app.js",
        )


if __name__ == "__main__":
    unittest.main()
