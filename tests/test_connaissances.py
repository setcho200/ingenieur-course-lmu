"""Tests du savoir LMU et des règles de ton (sans appeler Claude)."""

import configparser
import unittest

from ingenieur.cerveau import CONSIGNES, consignes_personnalisees, construire_message, prenom_recent
from ingenieur.connaissances import SESSIONS, detecter_session, fiche_pluie, savoir_pour


class TestSession(unittest.TestCase):
    def test_detection(self):
        self.assertEqual(detecter_session("SESSION : Qualification\nENJEUX : ..."), "qualification")
        self.assertEqual(detecter_session("SESSION : Essais"), "essais")
        self.assertEqual(detecter_session("BRIEFING : course 1 (SIMULATION DE TEST) à X"), "course")
        self.assertEqual(detecter_session("BRIEFING : warm-up à X"), "warm-up")
        self.assertIsNone(detecter_session("rien"))
        self.assertIsNone(detecter_session(None))

    def test_fiche_de_session_toujours_jointe(self):
        s = savoir_pour("test, tu m'entends ?", "SESSION : Qualification")
        self.assertIn(SESSIONS["qualification"], s)
        self.assertNotIn("ÉNERGIE", s)


class TestFiches(unittest.TestCase):
    def test_pluie_seuil_5_pour_cent(self):
        s = savoir_pour("il pleut, je passe en pneus pluie ?", "SESSION : Course")
        self.assertIn("dès environ 5 %", s)
        self.assertNotIn("PNEUS (LMU)", s)  # la fiche pluie suffit

    def test_seuil_reglable(self):
        cfg = configparser.ConfigParser()
        cfg.read_dict({"telemetrie": {"seuil_pluie_pct": "8"}})
        self.assertIn("dès environ 8 %", savoir_pour("pluie ?", "", cfg))
        self.assertIn("environ 5 %", fiche_pluie())

    def test_sujets(self):
        self.assertIn("lift and coast", savoir_pour("je peux faire du lift pour un tour de plus ?", ""))
        self.assertIn("RÈGLES", savoir_pour("j'ai combien de points de limites de piste ?", ""))
        self.assertIn("Drapeau bleu", savoir_pour("je laisse passer la voiture derrière ?", ""))
        self.assertEqual(savoir_pour("test", ""), "")


class TestTon(unittest.TestCase):
    def test_consignes(self):
        self.assertIn("jamais en kilomètres", CONSIGNES)
        self.assertIn("EXACTEMENT", CONSIGNES)
        self.assertIn("CHAQUE MOT SERT", CONSIGNES)

    def test_prenom_rare(self):
        cfg = configparser.ConfigParser()
        cfg.read_dict({"ingenieur": {"prenom": "Tancrède"}})
        self.assertIn("rarement", consignes_personnalisees(cfg))
        self.assertTrue(prenom_recent("Tancrède", [("q", "Bien joué, Tancrede.")]))
        self.assertFalse(prenom_recent("Tancrède", [("q", "Box ce tour.")]))
        self.assertFalse(prenom_recent("", [("q", "Tancrède")]))
        m = construire_message("ça va ?", "SESSION : Course", [("q", "Oui, Tancrède.")], "Tancrède")
        self.assertIn("Ne dis pas son prénom", m)
        self.assertIn("<savoir_lmu>", m)
        m = construire_message("ça va ?", "SESSION : Course", [("q", "Oui.")], "Tancrède")
        self.assertNotIn("Ne dis pas son prénom", m)


if __name__ == "__main__":
    unittest.main()
