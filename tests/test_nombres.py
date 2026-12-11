"""Nombres écrits en lettres avant la voix Kyutai (elle bafouille sur les chiffres)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur.nombres import en_toutes_lettres as lettres, entier, ordinal  # noqa: E402


class TestEntiers(unittest.TestCase):
    def test_regles_du_francais(self):
        attendu = {0: "zéro", 17: "dix-sept", 21: "vingt et un", 71: "soixante et onze", 77: "soixante-dix-sept",
                   80: "quatre-vingts", 81: "quatre-vingt-un", 91: "quatre-vingt-onze", 200: "deux cents",
                   201: "deux cent un", 1000: "mille", 1200: "mille deux cents", 80000: "quatre-vingt mille",
                   2500000: "deux millions cinq cent mille"}
        for n, mots in attendu.items():
            self.assertEqual(entier(n), mots)

    def test_ordinaux(self):
        self.assertEqual([ordinal(n) for n in (1, 2, 5, 9, 21, 80)],
                         ["premier", "deuxième", "cinquième", "neuvième", "vingt et unième", "quatre-vingtième"])


class TestPhrasesRadio(unittest.TestCase):
    def test_temps_au_tour(self):
        self.assertEqual(lettres("Meilleur tour 1:32.4."), "Meilleur tour une minute trente-deux virgule quatre.")
        self.assertEqual(lettres("Arrêt à 14:30."), "Arrêt à quatorze heures trente.")

    def test_decimales_unites_pourcents(self):
        self.assertEqual(lettres("Pneus à 92°C, 26,5 psi, essence 35 %."),
                         "Pneus à quatre-vingt-douze degrés, vingt-six virgule cinq PSI, essence trente-cinq pour cent.")
        self.assertEqual(lettres("Écart +1.2s, -0.3 s."), "Écart plus un virgule deux secondes, moins zéro virgule trois secondes.")
        self.assertEqual(lettres("Il reste 12 L."), "Il reste douze litres.")

    def test_reperes_et_positions(self):
        self.assertEqual(lettres("Tu es P3, tu perds au T12 et en S2."),
                         "Tu es P trois, tu perds au virage douze et en secteur deux.")
        self.assertEqual(lettres("La #7 rentre au 14e tour."), "La numéro sept rentre au quatorzième tour.")

    def test_feminin(self):
        self.assertEqual(lettres("1 voiture, 21 secondes, 1 tour."), "une voiture, vingt et une secondes, un tour.")

    def test_liste_avec_virgules_pas_decimale(self):
        self.assertEqual(lettres("Box dans 3, 2, 1."), "Box dans trois, deux, un.")

    def test_texte_sans_nombre_intact(self):
        self.assertEqual(lettres("Box box, on rentre."), "Box box, on rentre.")


if __name__ == "__main__":
    unittest.main()
