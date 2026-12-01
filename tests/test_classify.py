"""Classification des réponses amont et catégorisation des modèles."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

from nimlab import classify


class TestClassificationHttp(unittest.TestCase):
    def test_succes(self) -> None:
        resultat = classify.classify_http(200, {}, "")
        self.assertEqual(resultat.verdict, classify.OK)

    def test_fin_de_vie_avec_date(self) -> None:
        corps = '{"detail": "Model X reached end of life on 2025-06-01 and is gone."}'
        resultat = classify.classify_http(410, {}, corps)
        self.assertEqual(resultat.verdict, classify.EOL)
        self.assertEqual(resultat.label, "RETIRÉ")
        self.assertEqual(resultat.eol_date, "2025-06-01")
        self.assertIn("end of life", resultat.message)

    def test_fin_de_vie_date_en_toutes_lettres(self) -> None:
        resultat = classify.classify_http(410, {}, '{"message": "retired on June 1, 2025"}')
        self.assertEqual(resultat.eol_date, "June 1, 2025")

    def test_fin_de_vie_sans_date(self) -> None:
        resultat = classify.classify_http(410, {}, "")
        self.assertEqual(resultat.verdict, classify.EOL)
        self.assertIsNone(resultat.eol_date)

    def test_introuvable(self) -> None:
        self.assertEqual(classify.classify_http(404, {}, "").verdict, classify.NOT_FOUND)

    def test_cle_refusee(self) -> None:
        for statut in (401, 403):
            with self.subTest(statut=statut):
                resultat = classify.classify_http(
                    statut, {}, '{"error": {"message": "Invalid API key"}}'
                )
                self.assertEqual(resultat.verdict, classify.AUTH)
                self.assertEqual(resultat.message, "Invalid API key")

    def test_limite_avec_retry_after(self) -> None:
        resultat = classify.classify_http(429, {"Retry-After": "12"}, "")
        self.assertEqual(resultat.verdict, classify.RATE_LIMITED)
        self.assertEqual(resultat.retry_after, 12.0)
        self.assertIn("12 s", resultat.message)

    def test_retry_after_insensible_a_la_casse(self) -> None:
        resultat = classify.classify_http(429, {"retry-after": "3"}, "")
        self.assertEqual(resultat.retry_after, 3.0)

    def test_erreurs_serveur(self) -> None:
        for statut in (500, 502, 503):
            with self.subTest(statut=statut):
                self.assertEqual(
                    classify.classify_http(statut, {}, "").verdict, classify.SERVER_ERROR
                )

    def test_autre_erreur_client(self) -> None:
        resultat = classify.classify_http(400, {}, '{"error": {"message": "max_tokens"}}')
        self.assertEqual(resultat.verdict, classify.BAD_REQUEST)

    def test_tous_les_verdicts_ont_un_libelle(self) -> None:
        for verdict in (
            classify.OK,
            classify.EOL,
            classify.NOT_FOUND,
            classify.AUTH,
            classify.RATE_LIMITED,
            classify.SILENT,
            classify.SERVER_ERROR,
            classify.NETWORK,
            classify.BAD_REQUEST,
            classify.BAD_STREAM,
            classify.STOPPED,
            classify.NO_KEY,
        ):
            self.assertIn(verdict, classify.VERDICT_LABELS)


class TestRetryAfter(unittest.TestCase):
    def test_secondes(self) -> None:
        self.assertEqual(classify.parse_retry_after("5"), 5.0)

    def test_negatif_ramene_a_zero(self) -> None:
        self.assertEqual(classify.parse_retry_after("-5"), 0.0)

    def test_date_http(self) -> None:
        futur = datetime.now(timezone.utc) + timedelta(seconds=30)
        valeur = classify.parse_retry_after(format_datetime(futur, usegmt=True))
        assert valeur is not None
        self.assertGreater(valeur, 20)
        self.assertLess(valeur, 40)

    def test_valeurs_invalides(self) -> None:
        for brut in (None, "", "bientôt"):
            with self.subTest(brut=brut):
                self.assertIsNone(classify.parse_retry_after(brut))


class TestMessages(unittest.TestCase):
    def test_message_imbrique(self) -> None:
        corps = '{"error": {"message": "pas de chance", "code": 42}}'
        self.assertEqual(classify.extract_message(corps), "pas de chance")

    def test_detail(self) -> None:
        self.assertEqual(classify.extract_message('{"detail": "retiré"}'), "retiré")

    def test_corps_texte(self) -> None:
        self.assertEqual(classify.extract_message("panne sèche"), "panne sèche")

    def test_corps_vide(self) -> None:
        self.assertEqual(classify.extract_message(""), "")


class TestCategorisation(unittest.TestCase):
    def test_modeles_de_chat(self) -> None:
        for identifiant in (
            "meta/llama-3.3-70b-instruct",
            "mistralai/mistral-small-24b-instruct",
            "deepseek-ai/deepseek-r1",
            "qwen/qwen2.5-coder-32b-instruct",
        ):
            with self.subTest(identifiant=identifiant):
                self.assertEqual(classify.categorize_model(identifiant).category, "chat")

    def test_modeles_non_chat(self) -> None:
        attendus = {
            "nvidia/nv-embedqa-e5-v5": "embeddings",
            "nvidia/nv-rerankqa-mistral-4b-v3": "rerank",
            "nvidia/llama-3.1-nemoguard-8b-content-safety": "garde-fou",
            "nvidia/nvclip": "vision",
            "stabilityai/stable-diffusion-xl": "image",
            "baidu/paddleocr": "document",
            "nvidia/parakeet-ctc-0.6b-asr": "audio",
            "mit/sana": "image",
        }
        for identifiant, famille in attendus.items():
            with self.subTest(identifiant=identifiant):
                categorie = classify.categorize_model(identifiant)
                self.assertEqual(categorie.category, "other")
                self.assertEqual(categorie.family, famille)

    def test_identifiant_vide(self) -> None:
        self.assertEqual(classify.categorize_model("").category, "chat")


if __name__ == "__main__":
    unittest.main()
