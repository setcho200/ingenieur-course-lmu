"""Face à ton rival : où je gagne et où je perds, morceau de piste par morceau de piste."""

import json
import unittest
from collections import deque
from types import SimpleNamespace

from ingenieur import tableau
from telemetrie import face_a_face as ff
from telemetrie.circuits import CarteCircuit
from test_tableaux import CourseRoulee

L = 4000.0
ZONES = [(0, 1000, "", "la ligne droite des stands", False), (1000, 2000, "1", "virage 1", True),
         (2000, 4000.0, "2-3", "virages 2 et 3", True)]


def voiture(vitesses, tours=6, bruit=(0,), stands=()):
    """Une voiture qui roule à vitesses[i] (m/s) dans chaque zone ; bruit : secondes ajoutées au virage 1, tour après tour."""
    v, t = SimpleNamespace(cp={}, cp_anciens={}, tours=deque()), 0.0
    for n in range(tours + 1):
        debut, passages = t, []
        for k in range(80):
            passages.append(t)
            i = next(i for i, z in enumerate(ZONES) if z[0] <= k * 50 < z[1])
            t += 50 / vitesses[i] + (bruit[n % len(bruit)] / 20 if i == 1 else 0) + (3 if n + 1 in stands else 0)
        (v.cp if n > tours - 4 else v.cp_anciens)[n] = passages
        v.tours.append({"num": n + 1, "temps": t - debut, "stands": n + 1 in stands})
    return v


class TestCalcul(unittest.TestCase):
    def test_le_gain_est_au_bon_endroit_et_dans_le_bon_sens(self):
        c = ff.comparer(voiture([50, 40, 50]), voiture([50, 39, 51]), ZONES, L)
        self.assertEqual(c["g"], [0.0, round(1000 / 39 - 25, 2), round(2000 / 51 - 40, 2)])
        self.assertEqual(c["net"], [False, True, True])
        self.assertEqual(ff.phrase(ZONES, c), "Tu gagnes surtout au virage 1. Tu perds surtout aux virages 2 et 3.")

    def test_un_ecart_noye_dans_l_irregularite_n_est_pas_annonce(self):
        c = ff.comparer(voiture([50, 40, 50], bruit=(0, 0.6, 0.2, 0.9)), voiture([50, 39.9, 50], bruit=(0.7, 0, 0.4)), ZONES, L)
        self.assertFalse(c["net"][1])

    def test_les_arrets_et_mes_tours_exclus_ne_comptent_pas(self):
        v = voiture([50, 40, 50], tours=7, stands=(5,))
        self.assertEqual(len(ff.tours_lances(v, L)), 6)
        self.assertEqual(len(ff.tours_lances(v, L, exclus={6, 7})), 4)

    def test_le_sec_et_la_pluie_ne_se_melangent_pas(self):
        moi, lui = voiture([50, 40, 50]), voiture([50, 39, 50])
        for t in [*moi.tours, *lui.tours]:
            t["mouille"] = t["num"] > 4       # la pluie arrive : trois tours chacun sur piste mouillée
        self.assertEqual(ff.comparer(moi, lui, ZONES, L)["n"], [3, 3])
        lui.tours[-1]["mouille"] = False
        self.assertIsNone(ff.comparer(moi, lui, ZONES, L))

    def test_il_faut_trois_tours_de_chacun(self):
        self.assertIsNone(ff.comparer(voiture([50, 40, 50]), voiture([50, 40, 50], tours=2), ZONES, L))


class TestMorceaux(unittest.TestCase):
    def test_indianapolis(self):
        z = ff.morceaux(CarteCircuit("Indianapolis Motor Speedway Road Course", 3905))
        self.assertEqual([x[2] for x in z if x[4]], ["1", "2-3", "4-6", "7", "8-9", "10-11", "12", "13-14"])
        self.assertEqual((z[0][0], z[-1][1]), (0.0, 3905.0))
        for a, b in zip(z, z[1:]):
            self.assertEqual(a[1], b[0])

    def test_pas_de_carte_sure_pas_de_morceaux(self):
        self.assertEqual(ff.morceaux(None), [])
        self.assertEqual(ff.morceaux(CarteCircuit("Circuit inconnu", 5000)), [])


class TestEcran(CourseRoulee):
    def test_la_page_recoit_le_face_a_face_de_toute_la_classe(self):
        d = json.loads(json.dumps(tableau.direct(self.suivi), allow_nan=False))
        F, i = d["face"], next(i for i, v in enumerate(d["classement"]) if v["moi"])
        for cle, pas in (("devant", -1), ("derriere", 1)):
            attendu = d["classement"][i + pas]["id"] if 0 <= i + pas < len(d["classement"]) else None
            self.assertEqual(F[cle], attendu)
        self.assertLessEqual(set(F["v"]), {str(v["id"]) for v in d["classement"] if not v["moi"]})
        self.assertGreater(len(F["v"]), 2)     # toute la classe, pas seulement mes voisins
        for x in F["v"].values():
            self.assertEqual(len(x["g"]), len(F["z"]))
        for a, b in zip(F["z"], F["z"][1:]):
            self.assertEqual(a[1], b[0])


if __name__ == "__main__":
    unittest.main()
