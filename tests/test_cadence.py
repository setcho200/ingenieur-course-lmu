"""Annonces : par défaut, plus d'attente de ligne droite (réglage [annonces] ligne_droite)."""

import configparser
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ingenieur.cadence import Cadence  # noqa: E402


class _Suivi:
    def __init__(self):
        self.joueur = {"accelerateur_pct": 0, "frein_pct": 100, "vitesse_kmh": 150, "tours_completes": 3}
        self.alertes = []

    def instantane(self):
        return {"joueur": self.joueur}

    def prendre_alerte(self, niveau_max, details=False):
        return self.alertes.pop(0) if self.alertes else None


class TestSansLigneDroite(unittest.TestCase):
    def test_annonce_tout_de_suite_au_freinage(self):
        suivi = _Suivi()
        c = Cadence(suivi, max_par_tour=10, horloge=lambda: 0.0)
        suivi.alertes.append((2, "rivaux", "Voiture derrière."))
        self.assertEqual(c.prochaine(2), (2, "rivaux", "Voiture derrière."))

    def test_limite_par_tour_toujours_active(self):
        suivi = _Suivi()
        c = Cadence(suivi, max_par_tour=1, horloge=lambda: 0.0)
        suivi.alertes += [(3, "rivaux", "info 1"), (3, "rivaux", "info 2")]
        self.assertIsNotNone(c.prochaine(3))
        self.assertIsNone(c.prochaine(3))

    def test_degats_dits_meme_si_la_limite_du_tour_est_atteinte(self):
        suivi = _Suivi()
        c = Cadence(suivi, max_par_tour=1, horloge=lambda: 0.0, espace_s=15)
        suivi.alertes += [(2, "rivaux", "info 1"), (2, "rivaux", "info 2")]
        self.assertEqual(c.prochaine(3)[2], "info 1")
        suivi.alertes.append((2, "degats", "Aéro touché."))
        self.assertEqual(c.prochaine(3)[2], "Aéro touché.")
        self.assertIsNone(c.prochaine(3))      # le reste attend toujours

    def test_reglage(self):
        cfg = configparser.ConfigParser()
        self.assertFalse(Cadence.depuis_config(cfg, _Suivi()).ligne_droite_seule)
        cfg["annonces"] = {"ligne_droite": "oui"}
        self.assertTrue(Cadence.depuis_config(cfg, _Suivi()).ligne_droite_seule)


if __name__ == "__main__":
    unittest.main()
