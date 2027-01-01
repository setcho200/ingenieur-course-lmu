"""N'importe quel tour peut s'ouvrir dans « Vitesse sur un tour » : sa courbe vient de la séance ou de la boîte noire."""

import gzip
import json
import tempfile
import unittest
from pathlib import Path

from ingenieur import tableau
from telemetrie import courbes

L, DEBUT = 4000.0, "2026-12-30 16:05:33"


def tour(num, temps, **plus):
    return {"num": num, "temps": temps, "secteurs": None, "complet": True, "propre": True, "pilote": "Zoé", "relais": 1, "genre": "normal", **plus}


def seance(*tours, debut=DEBUT, **plus):
    return {"v": 1, "debut": debut, "circuit": "Test", "type": "essais 1", "longueur_m": L, "voiture": "GT3 #1", "tours": list(tours), **plus}


def points(vitesse, depart=0.0, decale=0.0):
    """Un tour à vitesse constante (km/h), lu 50 fois par seconde."""
    m, t, res = vitesse / 3.6, 0.0, []
    while decale + m * t < L:
        res.append((decale + m * t, vitesse, depart + t))
        t += 0.02
    return res


def boite(dossier, tours, nom="2026-12-30_16h05m33_Test_essais_1.jsonl.gz"):
    lignes, h = [{"format": 1}], 100.0
    for num, v in tours:
        P = points(v, h)
        lignes += [["R", t, {"=": {"t": t, "tour": num, "d": d, "vitesse_kmh": v}} if i == 0 else {"d": {"t": {"=": t}, "d": {"=": d}}}] for i, (d, v, t) in enumerate(P)]
        h = P[-1][2] + 0.02
    with gzip.open(Path(dossier) / nom, "wt", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(x) for x in lignes))


class Courbe(unittest.TestCase):
    def test_temps_et_vitesse(self):
        c = courbes.courbe(points(180), L)            # 50 m/s : 80 s
        self.assertEqual((len(c["v"]), c["v"][10], c["t"][0]), (400, 180, 0.0))
        self.assertAlmostEqual(c["t"][200], 40, delta=0.02)

    def test_premiere_lecture_apres_la_ligne(self):
        self.assertAlmostEqual(courbes.courbe(points(180, decale=5), L)["t"][200], 40, delta=0.02)

    def test_tour_vu_en_partie(self):
        self.assertIsNone(courbes.courbe(points(180)[1000:], L))
        self.assertIsNone(courbes.courbe([], L))


class Retrouver(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dossier = Path(d.name)
        self.K = courbes.Courbes(self.dossier)

    def test_dans_la_boite_noire(self):
        boite(self.dossier, [(1, 180), (2, 200), (3, 160)])
        c = seance(tour(1, 80.0), tour(2, 72.0), tour(3, 95.0))
        self.assertEqual(self.K.dessinables(c, self.K.boites()), {1, 2, 3})
        self.assertEqual(self.K.tour(c, 2)["v"][5], 200)
        self.assertIsNone(self.K.tour(c, 3))          # 90 s lues, 95 s au chrono : ce n'est pas ce tour

    def test_une_autre_seance_ne_sert_pas(self):
        boite(self.dossier, [(1, 180)])
        c = seance(tour(1, 80.0), debut="2026-12-30 17:05:33")
        self.assertEqual(self.K.dessinables(c, self.K.boites()), set())
        self.assertIsNone(self.K.tour(c, 1))

    def test_gardee_dans_la_seance(self):
        c = seance(tour(1, 80.0), tour(2, 81.0), courbes={"1": {"v": [1], "t": [0]}}, vitesses={"1": {"tour": 2, "temps": 81.0, "v": [2]}})
        self.assertEqual(self.K.dessinables(c, []), {1, 2})
        self.assertEqual([self.K.tour(c, n)["v"] for n in (1, 2)], [[1], [2]])

    def test_boite_noire_abimee(self):
        (self.dossier / "2026-12-30_16h05m33_Test.jsonl.gz").write_bytes(b"rien")
        self.assertIsNone(self.K.tour(seance(tour(1, 80.0)), 1))


class AVoir(unittest.TestCase):
    def test_tous_les_tours_de_la_meme_voiture(self):
        a = seance(tour(1, 95.0, sortie_stands=True), tour(2, 80.0), tour(3, 79.0, invalide=True), tour(4, 90.0, mouille=True))
        b = seance(tour(2, 78.0), debut="2026-12-29 10:00:00")
        autre = seance(tour(2, 70.0), debut="2026-12-28 10:00:00", voiture="LMP2 #9")
        r = tableau.tours_a_voir([a, b, autre], lambda c: {t["num"] for t in c["tours"]})
        self.assertEqual([(s["date"][:10], [(t[0], t[3]) for t in s["tours"]]) for s in r],
                         [("2026-12-30", [(2, True), (3, False), (4, True)]), ("2026-12-29", [(2, True)])])

    def test_sans_courbe_pas_propose(self):
        self.assertEqual(tableau.tours_a_voir([seance(tour(1, 80.0))], lambda c: set()), [])


if __name__ == "__main__":
    unittest.main()
