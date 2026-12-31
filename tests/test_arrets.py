"""Les arrêts des rivaux : pneus changés d'après le temps immobile, prochain arrêt, place en ressortant."""

import unittest
from types import SimpleNamespace as N

from ingenieur.simulateur import SimulateurCourse
from telemetrie import arrets, muret
from telemetrie.suivi import SuiviCourse


class Pneus(unittest.TestCase):
    def test_le_temps_de_l_energie_est_retire(self):
        def d(plein, immobile, **k):
            return arrets.deduire_pneus(k.pop("classe", "LMGT3"), {"plein_ajoute_pct": plein, "duree_arret_s": immobile, **k})
        self.assertIs(d(90, 36.5), False)          # 0,4 s par % : l'énergie explique tout
        self.assertIs(d(90, 48.5), True)           # 12 s de plus : quatre pneus
        self.assertIs(d(40, 28.5), True)           # arrêt plus court, mais peu d'énergie : pneus quand même
        self.assertIs(d(90, 40.5), True)           # un seul pneu
        self.assertIsNone(d(90, 39.0))             # entre les deux
        self.assertIsNone(d(90, 77))               # trop long : réparation ou pénalité
        self.assertIsNone(d(None, 30))
        self.assertIsNone(d(90, 48.5, reparation=True))
        self.assertIsNone(d(90, 48.5, classe="LMP2"))   # durées jamais relevées pour l'essence

    def arret(self, usures, energie=(10.0, 100.0), immobile=46.0, vue=False):
        v = N(_arret_en_cours=None, arrets_mesures=[], usure_vue=vue, tour_pneus_neufs=0)
        l = {"tours": 20, "classe": "LMGT3", "vitesse_kmh": 0, "compose_avant": "Medium", "distance_tour_m": 3900.0}
        for et, stand, i in ((0, True, 0), (immobile, True, 1), (immobile + 5, False, 1)):
            muret.suivre_arret(v, {**l, "aux_stands": stand, "energie_virtuelle_pct": energie[i],
                                   "usure_pneus_pct": [usures[i]] * 4}, et, 4000.0)
        return v, v.arrets_mesures[0]

    def test_l_usure_vue_passe_avant_le_calcul(self):
        self.assertEqual(arrets.pneus_changes(self.arret((80, 80), vue=True)[1]), (False, "vu"))
        self.assertEqual(arrets.pneus_changes(self.arret((98, 100), vue=True)[1]), (True, "vu"))   # relais court

    def test_usure_cachee(self):
        v, a = self.arret((100, 100))
        self.assertEqual(arrets.pneus_changes(a), (True, "calcul"))
        self.assertIsNone(a["pneus"])              # les moyennes d'arrêt n'apprennent que de ce qui est vu
        self.assertEqual((v.tour_pneus_neufs, a["rentree"]), (20, 21))
        v, a = self.arret((100, 100), immobile=34.0)
        self.assertEqual(arrets.pneus_changes(a), (False, "calcul"))
        self.assertEqual(v.tour_pneus_neufs, 0)


class Prochain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Course simulée : ce qui est prévu au milieu du relais, puis ce qui arrive vraiment."""
        cls.sim = SimulateurCourse(graine=2, debut_s=6200)
        cls.suivi = s = SuiviCourse(cls.sim)
        cls.prevu, cls.rentres, avant = None, {}, {}

        def rappel(e):
            s._ingerer_simulation(e)
            if cls.prevu is None:
                if e["session"]["temps_ecoule_s"] > 4300:
                    cls.prevu = arrets.prevoir(s)
                return
            for l in e["classement"]:
                k = l["_id"]
                if l["aux_stands"] and not avant.get(k):
                    cls.rentres.setdefault(k, l["tours"] + 1)
                avant[k] = l["aux_stands"]
        cls.sim.avance_rapide(rappel=rappel, pas=0.5)

    def test_tour_prevu(self):
        vus = [(p, self.rentres[k]) for k, p in self.prevu.items() if p["tour"] and k in self.rentres]
        self.assertGreaterEqual(len(vus), 6)
        for p, vrai in vus:
            self.assertLessEqual(p["tot"], p["tour"])
            self.assertLessEqual(p["tour"], p["tard"])
            self.assertLessEqual(abs(p["tour"] - vrai), 1)

    def test_forme(self):
        for p in self.prevu.values():
            self.assertEqual(set(p), {"tot", "tour", "tard", "restants", "pneus", "sortie", "derniers"})
            self.assertIn(p["pneus"], (True, False, None))
            self.assertTrue(all(len(d) == 4 for d in p["derniers"]))
        places = [p["sortie"] for p in self.prevu.values() if p["sortie"]]
        self.assertTrue(places and all(1 <= x <= len(self.prevu) for x in places))

    def test_plus_d_arret_s_il_va_au_bout(self):
        s, e = self.suivi, self.suivi.dernier
        reste = e["session"]["temps_restant_s"]
        e["session"]["temps_restant_s"] = 60.0
        s._memo = {}
        try:
            p = [x for x in arrets.prevoir(s).values() if x["restants"] is not None]
            self.assertTrue(p and any(x["restants"] == 0 and x["tour"] is None for x in p))
        finally:
            e["session"]["temps_restant_s"], s._memo = reste, {}

    def test_rien_hors_course(self):
        s = self.suivi.dernier["session"]
        s["est_course"] = False
        try:
            self.assertEqual(arrets.prevoir(self.suivi), {})
        finally:
            s["est_course"] = True


if __name__ == "__main__":
    unittest.main()
