"""Chaque vraie question du pilote reçoit-elle les données exactes pour y répondre ?

Lancement : python -m unittest discover tests
Pour voir le tableau envoyé pour une question : python tests/test_questions.py --voir 4
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur.contexte import construire_contexte, estimer_jetons, sujets_question  # noqa: E402
from tests.questions_pilote import QUESTIONS  # noqa: E402
from tests.test_suivi import course  # noqa: E402


class TestQuestionsPilote(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim, cls.suivi = course(minutes_en_plus=10)

    def test_sujets(self):
        for q in QUESTIONS:
            with self.subTest(question=q["question"]):
                trouves = sujets_question(q["question"])
                if q["sujets"]:
                    self.assertTrue(q["sujets"] <= trouves, f"attendu {q['sujets']}, trouvé {trouves}")
                else:
                    self.assertEqual(trouves, set())

    def test_donnees_presentes(self):
        for q in QUESTIONS:
            with self.subTest(question=q["question"]):
                texte = construire_contexte(self.suivi, q["question"])
                self.assertTrue(texte.startswith("SESSION : "))
                self.assertNotIn("kilomètre", texte)
                for morceau in q["doit_contenir"]:
                    self.assertIn(morceau, texte)

    def test_taille(self):
        """Une question précise envoie nettement moins qu'un point complet."""
        complet = estimer_jetons(construire_contexte(self.suivi))
        for q in QUESTIONS:
            if q["sujets"] and len(q["sujets"]) == 1:
                with self.subTest(question=q["question"]):
                    self.assertLess(estimer_jetons(construire_contexte(self.suivi, q["question"])), complet * 0.8)


if __name__ == "__main__":
    if "--voir" in sys.argv:
        n = int(sys.argv[sys.argv.index("--voir") + 1])
        _, suivi = course(minutes_en_plus=10)
        q = QUESTIONS[n]["question"]
        texte = construire_contexte(suivi, q)
        print(q, sujets_question(q), estimer_jetons(texte), "jetons\n")
        print(texte)
    else:
        unittest.main()
