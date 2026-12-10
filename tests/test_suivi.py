"""Tests du suivi de course, des analyses et du tableau de bord, sur la fausse course.

Lancement : python -m unittest discover tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur.cerveau import construire_message, options_vitesse  # noqa: E402
from ingenieur.contexte import construire_contexte  # noqa: E402
from ingenieur.simulateur import SimulateurCourse  # noqa: E402
from telemetrie.suivi import SuiviCourse, detecter_virages  # noqa: E402


def course(graine=4, minutes_en_plus=0):
    sim = SimulateurCourse(graine=graine)
    suivi = SuiviCourse(sim)
    sim.avance_rapide(suivi.ingerer)
    for _ in range(int(minutes_en_plus * 60 / 0.1)):
        sim._pas(0.1)
        suivi.ingerer(sim.lire(avancer=False))
    return sim, suivi


class TestSuivi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim, cls.suivi = course(minutes_en_plus=30)  # couvre au moins un arrêt aux stands
        cls.analyse = cls.suivi.analyse()

    def test_tours_et_conso(self):
        tours = [t for t in self.suivi.tours_joueur if t.get("temps")]
        self.assertGreater(len(tours), 10)
        cb = self.analyse["carburant"]
        self.assertAlmostEqual(cb["conso_moy"], 6.3, delta=0.3)       # simulateur : 6,3 L/tour
        self.assertAlmostEqual(cb["conso_ve_moy"], 7.15, delta=0.3)   # 7,15 % d'énergie/tour
        self.assertEqual(cb["limitant"], "énergie virtuelle")

    def test_arret_et_relais(self):
        self.assertGreaterEqual(len(self.suivi.relais), 2)
        self.assertGreaterEqual(self.suivi.instantane()["joueur"]["arrets"], 1)
        # le tour avec arrêt n'est pas compté dans la conso
        for t in self.suivi.tours_joueur:
            if t["sortie_stands"] or t["entree_stands"]:
                self.assertFalse(t.get("propre"))

    def test_strategie(self):
        st = self.analyse["strategie"]
        self.assertIn("arrets_necessaires", st)
        self.assertAlmostEqual(st["tours_par_relais_plein"], 100 / 7.15, delta=1)
        self.assertIn("un_tour_de_plus", st)

    def test_virages(self):
        self.assertGreaterEqual(len(self.suivi.zones), 8)  # le circuit simulé a 12 virages
        vg = self.analyse["virages"]
        self.assertTrue(vg["disponible"])
        self.assertTrue(vg["comparaisons"])

    def test_rivaux_et_secteurs(self):
        self.assertTrue(self.analyse["rivaux"]["classe"])
        self.assertTrue(all(self.analyse["secteurs"]["meilleurs_perso"]))

    def test_tableau_de_bord(self):
        texte = construire_contexte(self.suivi)
        for mot in ("CARBURANT", "STRATÉGIE", "PNEUS", "RIVAUX", "SECTEURS", "VIRAGES"):
            self.assertIn(mot, texte)
        self.assertLess(len(texte.split()), 2800)  # tableau COMPLET (sans agent) ; chaque agent reçoit moins (test_muret_stratege)
        message = construire_message("Combien de tours ?", texte, [("q", "r")])
        self.assertIn("<tableau_de_bord>", message)


class TestOutils(unittest.TestCase):
    def test_detection_virages(self):
        trace = []
        for d in range(0, 5000, 10):  # deux virages : creux à 1000 m et 3000 m
            v = 280 - max(0, 200 - abs(d - 1000) * 0.4) - max(0, 150 - abs(d - 3000) * 0.4)
            trace.append((d, v))
        zones = detecter_virages(trace, 5000)
        self.assertEqual([round(z[2] / 100) for z in zones], [10, 30])

    def test_options_vitesse(self):
        self.assertEqual(options_vitesse("claude-haiku-5-5", "low")["thinking"], {"type": "disabled"})
        self.assertNotIn("thinking", options_vitesse("claude-opus-5-5", "low"))


if __name__ == "__main__":
    unittest.main()


class TestBriefing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim, cls.suivi = course(graine=6, minutes_en_plus=10)

    def test_sujets(self):
        from ingenieur.contexte import sujets_question
        self.assertEqual(sujets_question("Combien de tours avec l'essence ?"), {"carburant"})
        self.assertEqual(sujets_question("Comment vont mes pneus ?"), {"pneus"})
        self.assertNotIn("meteo", sujets_question("Dans le dernier secteur, je suis plus rapide que les gens devant ?"))
        self.assertEqual(sujets_question("Fais-moi un point complet"), set())

    def test_tableau_reduit(self):
        from ingenieur.contexte import construire_contexte
        complet = construire_contexte(self.suivi)
        pneus = construire_contexte(self.suivi, "Comment vont mes pneus ?")
        self.assertIn("BRIEFING", pneus)
        self.assertIn("PNEUS", pneus)
        self.assertNotIn("SECTEURS", pneus)
        self.assertLess(len(pneus), len(complet) * 0.6)
        self.assertEqual(construire_contexte(self.suivi, "test, tu m'entends ?"), complet)
