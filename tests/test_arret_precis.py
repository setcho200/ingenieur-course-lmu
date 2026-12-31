"""Tri des tours et arrêt à la seconde (telemetrie/tours.py, arret_precis.py) : python -m unittest tests.test_arret_precis"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telemetrie import arret_precis as A, tours as T  # noqa: E402


def roule(temps, age=1, carbu=100.0, eau=0, **k):
    """Des tours qui se suivent sur le même train : temps au tour, essence qui baisse de 2,87 L."""
    return [{"num": i + 1, "temps": t, "complet": True, "age_pneus": age + i, "carbu_fin_l": carbu - 2.87 * i,
             "secteurs": [t / 3] * 3, "humidite_piste_pct": eau, "eau_pct": eau, **k} for i, t in enumerate(temps)]


def genres(tours):
    return [r["genre"] for r in T.classer(tours)]


class Tri(unittest.TestCase):
    def test_chaque_tour_a_son_genre(self):
        t = roule([140, 96.6, 96.0, 95.0, 95.0, 94.9, 95.1, 105.0, 95.0, 95.0, 118.0])
        t[0]["sortie_stands"], t[10]["entree_stands"] = True, True
        g = genres(t)
        self.assertEqual((g[0], g[1], g[2], g[7], g[10]), ("sortie", "chauffe", "chauffe", "erreur", "entrée"))
        self.assertEqual({g[i] for i in (3, 4, 5, 6, 8, 9)}, {"normal"})

    def test_la_voiture_qui_s_allege_ne_chauffe_pas_ses_pneus(self):
        """0,086 s de mieux à chaque tour, c'est l'essence brûlée : personne n'est en chauffe pendant dix tours."""
        self.assertEqual(genres(roule([95 - 0.086 * i for i in range(12)]))[1:], ["normal"] * 11)

    def test_cout_de_la_chauffe_et_fourchette(self):
        def session(faute):
            t = roule([130, 96.0, 95.0, 95.0, 95.0, 95.0, 95.0, 95.0], carbu=60)
            for x in t:
                x["carbu_fin_l"] = 60
            t[0].update(sortie_stands=True, secteurs=[64.0, 95 / 3 + 1 + faute, 95 / 3 + 1])
            for x in t[1:]:
                x["secteurs"] = [x["temps"] / 3] * 3
            return t
        c = T.chauffe([session(0), session(0), session(6)], False)
        self.assertEqual((c["trains"], c["tours"], c["sortie_vue"], c["fautes"]), (3, 2, True, 1))
        self.assertAlmostEqual(c["cout_s"], 3.0, delta=0.15)             # 2 s au tour de sortie, 1 s au suivant
        self.assertAlmostEqual(c["haut_s"], 9.0, delta=0.3)              # la même avec la faute de 6 s
        self.assertEqual(T.chauffe([session(0)], True), {})              # rien vu sous la pluie : rien d'inventé

    def test_ratio_brule(self):
        t = [{"conso_l": 2.87, "conso_ve_pct": 2.44, "complet": True}] * 5
        self.assertAlmostEqual(T.ratio_consomme(t), 1.1762, places=3)
        self.assertIsNone(T.ratio_consomme([]))


class Arret(unittest.TestCase):
    def test_ratio_a_mettre(self):
        """Mesuré chez lui : 1,177 au sec, 1,198 sous la pluie, réservoir de 120 L."""
        self.assertEqual(A.ratio_a_mettre(1.177, 100, 120)["ratio"], 1.19)
        self.assertEqual(A.ratio_a_mettre(1.177, 50, 120)["ratio"], 1.19)
        pluie = A.ratio_a_mettre(1.198, 60, 120)
        self.assertEqual((pluie["ratio"], pluie["litres"], pluie["limite"]), (1.21, 72.6, False))
        plein = A.ratio_a_mettre(1.198, 100, 120)
        self.assertEqual((plein["ratio"], plein["limite"]), (1.2, False))
        self.assertTrue(A.ratio_a_mettre(1.25, 100, 120)["limite"])
        self.assertIsNone(A.ratio_a_mettre(None, 100, 120))

    def test_duree_du_plein(self):
        """L'essence et l'énergie se remettent ensemble : la plus longue des deux compte."""
        self.assertAlmostEqual(A.duree_ravitaillement(100, 118), 40.0)
        self.assertAlmostEqual(A.duree_ravitaillement(10, 60), 2.0 + 0.294 * 60)
        self.assertEqual(A.duree_ravitaillement(0, 0), 0)

    def test_reparations_piece_par_piece(self):
        r = A.reparations({"aero_degats_pct": 30, "suspension_degats_pct": [0, 24, 0, 5], "reparation_estimee_s": 43.7}, 20, 3.0)
        self.assertEqual([(p["piece"], p["duree_s"], p["sur"]) for p in r], [("Carrosserie et aéro", 30.0, True), ("Suspension", 13.7, True)])
        self.assertEqual({p["verdict"] for p in r}, {"réparer"})
        self.assertEqual(r[0]["seuil_s"], 1.5)                           # 30 s sur 20 tours
        self.assertEqual({p["verdict"] for p in A.reparations({"aero_degats_pct": 8}, 20, 1.0)}, {"laisser"})
        self.assertEqual(A.reparations({"aero_degats_pct": 8}, 20)[0]["verdict"], "à mesurer")
        self.assertEqual(A.reparations({"suspension_degats_pct": [7, 0, 0, 0]}, 20, 1.0)[0]["verdict"], "gratuit")
        self.assertEqual(A.reparations({}), [])

    def test_energie(self):
        self.assertEqual(A.energie_a_avoir(20, 2.44), 50)
        self.assertEqual(A.energie_a_avoir(60, 2.44), 100)
        self.assertEqual(A.seuil_de_rentree(2.44), 5.6)

    def test_menu_mal_regle(self):
        etat = {"carburant": {"menu_stands": {"virtual energy": "61% 26 tours", "fuel ratio": "1.19"}}}
        a = {"niveau_energie_pct": 80, "ratio": 1.21}
        self.assertEqual(A.ecart_menu(etat, a, True, False), [["Énergie", "61 %", "80 %"], ["Ratio", "1,19", "1,21"]])
        self.assertEqual(A.ecart_menu(etat, {"niveau_energie_pct": 61, "ratio": 1.19}, True, False), [])


if __name__ == "__main__":
    unittest.main()
