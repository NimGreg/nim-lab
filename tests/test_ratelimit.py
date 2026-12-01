"""Limiteur de débit : concurrence, budget par fenêtre, pause Retry-After."""

from __future__ import annotations

import threading
import time
import unittest

from nimlab.ratelimit import RateLimiter


class TestBudget(unittest.TestCase):
    def test_budget_respecte(self) -> None:
        """Avec rpm=3, un 4e appel attend la sortie du premier de la fenêtre."""
        limiteur = RateLimiter(rpm=3, concurrency=3, window=0.5)
        debut = time.monotonic()
        for _ in range(3):
            self.assertTrue(limiteur.acquire())
            limiteur.release()
        self.assertLess(time.monotonic() - debut, 0.2, "les 3 premiers passent sans attendre")
        self.assertTrue(limiteur.acquire())
        limiteur.release()
        self.assertGreaterEqual(time.monotonic() - debut, 0.45)

    def test_compteur_fenetre_glissante(self) -> None:
        limiteur = RateLimiter(rpm=10, concurrency=5, window=0.3)
        for _ in range(4):
            limiteur.acquire()
            limiteur.release()
        self.assertEqual(limiteur.sent_last_minute(), 4)
        time.sleep(0.4)
        self.assertEqual(limiteur.sent_last_minute(), 0)

    def test_jamais_plus_que_le_budget(self) -> None:
        """Sur une fenêtre complète, le nombre d'envois ne dépasse pas rpm."""
        limiteur = RateLimiter(rpm=5, concurrency=4, window=1.0)
        arret = threading.Event()
        envois = []

        def travailleur() -> None:
            while not arret.is_set():
                if limiteur.acquire(arret, timeout=0.2):
                    envois.append(time.monotonic())
                    limiteur.release()

        fils = [threading.Thread(target=travailleur, daemon=True) for _ in range(6)]
        debut = time.monotonic()
        for fil in fils:
            fil.start()
        time.sleep(0.8)
        arret.set()
        for fil in fils:
            fil.join(timeout=2)
        dans_la_fenetre = [t for t in envois if t - debut <= 1.0]
        self.assertLessEqual(len(dans_la_fenetre), 5, f"envois : {len(dans_la_fenetre)}")


class TestConcurrence(unittest.TestCase):
    def test_plafond_de_concurrence(self) -> None:
        limiteur = RateLimiter(rpm=100, concurrency=2, window=60)
        self.assertTrue(limiteur.acquire())
        self.assertTrue(limiteur.acquire())
        self.assertEqual(limiteur.snapshot()["active"], 2)
        self.assertFalse(limiteur.acquire(timeout=0.3), "le 3e appel doit attendre")
        limiteur.release()
        self.assertTrue(limiteur.acquire(timeout=1))

    def test_file_d_attente_visible(self) -> None:
        limiteur = RateLimiter(rpm=100, concurrency=1, window=60)
        limiteur.acquire()
        bloque = threading.Thread(target=lambda: limiteur.acquire(timeout=0.6), daemon=True)
        bloque.start()
        time.sleep(0.2)
        self.assertEqual(limiteur.snapshot()["queued"], 1)
        bloque.join(timeout=2)


class TestArretEtPause(unittest.TestCase):
    def test_arret_demande(self) -> None:
        limiteur = RateLimiter(rpm=1, concurrency=1, window=60)
        self.assertTrue(limiteur.acquire())
        limiteur.release()
        arret = threading.Event()
        threading.Timer(0.2, arret.set).start()
        debut = time.monotonic()
        self.assertFalse(limiteur.acquire(arret))
        self.assertLess(time.monotonic() - debut, 2.0)

    def test_pause_retry_after(self) -> None:
        limiteur = RateLimiter(rpm=100, concurrency=5, window=60)
        limiteur.note_retry_after(0.4)
        self.assertGreater(limiteur.snapshot()["paused_for"], 0.1)
        debut = time.monotonic()
        self.assertTrue(limiteur.acquire(timeout=3))
        self.assertGreaterEqual(time.monotonic() - debut, 0.3)

    def test_pause_prend_la_plus_longue(self) -> None:
        limiteur = RateLimiter(rpm=100, concurrency=5, window=60)
        limiteur.note_retry_after(5)
        limiteur.note_retry_after(1)
        self.assertGreater(limiteur.snapshot()["paused_for"], 4)


class TestReglages(unittest.TestCase):
    def test_reconfiguration_a_chaud(self) -> None:
        limiteur = RateLimiter(rpm=1, concurrency=1, window=0.5)
        limiteur.acquire()
        limiteur.release()
        limiteur.configure(rpm=10, concurrency=4)
        self.assertTrue(limiteur.acquire(timeout=0.3))
        instantane = limiteur.snapshot()
        self.assertEqual(instantane["rpm"], 10)
        self.assertEqual(instantane["concurrency"], 4)

    def test_valeurs_invalides_refusees(self) -> None:
        with self.assertRaises(ValueError):
            RateLimiter(rpm=0, concurrency=1)
        with self.assertRaises(ValueError):
            RateLimiter(rpm=1, concurrency=0)

    def test_contexte_libere_le_jeton(self) -> None:
        limiteur = RateLimiter(rpm=10, concurrency=1, window=60)
        with limiteur.slot() as obtenu:
            self.assertTrue(obtenu)
            self.assertEqual(limiteur.snapshot()["active"], 1)
        self.assertEqual(limiteur.snapshot()["active"], 0)


if __name__ == "__main__":
    unittest.main()
