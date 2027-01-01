"""Le nombre de pneus de la course : lu, compté, réglé à la main, et respecté par le plan."""
import json
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from telemetrie import plan_course as P, stock_pneus as S, usure
from telemetrie.api_rest import lire_stock_pneus
from telemetrie.circuits import identifiant

ARRET = {"voie_s": 39.0, "fixe_s": 0.7, "plein_s": 39.3, "pneus_s": 12.0, "froid_s": 2.1}


def faux_suivi(course=True, total=None, regle=None):
    c = {"circuit": "Indianapolis Motor Speedway", "longueur_circuit_m": 3900}
    return types.SimpleNamespace(dernier={"session": {**c, "est_course": course}, "pneus_total": total}, pneus_montes=0, pneus_comptes=False, _gomme_vue=None,
                                 pneus_regles={identifiant(c["circuit"], c["longueur_circuit_m"]): regle} if regle else {})


class Lecture(unittest.TestCase):
    def test_page_du_jeu(self):
        page = {"tireInventory": {"maxAvailableTires": 20, "bestConditionsUsed": [[0, 0], [1, 1]]}}
        self.assertEqual(lire_stock_pneus(page)["pneus_total"], 20)
        self.assertIn("pneus_inventaire", lire_stock_pneus(page))

    def test_illisible_ou_sans_limite(self):
        self.assertEqual(lire_stock_pneus({}), {})
        for n in (None, 0, -1, True, 9999, "20"):
            self.assertNotIn("pneus_total", lire_stock_pneus({"tireInventory": {"maxAvailableTires": n}}))


class Compte(unittest.TestCase):
    def test_un_train_puis_deux_pneus(self):
        s = faux_suivi(total=20)
        S.compter(s, 0, "medium", [100] * 4)
        for u in (99, 90, 70):
            S.compter(s, 5, "medium", [u] * 4)
        self.assertEqual(s.pneus_montes, 4)
        S.compter(s, 20, "medium", [100] * 4)
        S.compter(s, 40, "medium", [60] * 4)
        S.compter(s, 40, "medium", [100, 60, 100, 60])
        x = S.stock(s)
        self.assertEqual((x["montes"], x["restants"], x["trains"], x["source"], x["complet"]), (10, 10, 2, "jeu", True))

    def test_les_pneus_de_la_session_d_avant_ne_comptent_pas(self):
        """Course du 30 décembre 2026 : à la première lecture, le jeu montrait encore les pneus usés des essais."""
        s = faux_suivi()
        S.compter(s, 0, "medium", [87.5, 89.1, 83.9, 81.6])
        S.compter(s, 0, "medium", [100] * 4)
        self.assertEqual((s.pneus_montes, s.pneus_comptes), (4, True))
        S.compter(s, 0, "medium", [99.5] * 4)         # il roule, puis crève dès le premier tour
        S.compter(s, 0, "medium", [90] * 4)
        S.compter(s, 0, "medium", [100] * 4)
        self.assertEqual(s.pneus_montes, 8)
        s = faux_suivi()          # départ sous la pluie
        S.compter(s, 0, "medium", [87] * 4)
        S.compter(s, 0, "pluie", [100] * 4)
        self.assertEqual(s.pneus_montes, 0)

    def test_pluie_hors_du_compte(self):
        s = faux_suivi(total=20)
        S.compter(s, 0, "medium", [100] * 4)
        S.compter(s, 9, "medium", [80] * 4)
        S.compter(s, 9, "pluie", [100] * 4)
        S.compter(s, 12, "pluie", [98] * 4)
        S.compter(s, 12, "medium", [80] * 4)      # on remonte le train déjà roulé
        self.assertEqual(s.pneus_montes, 4)
        S.compter(s, 15, "pluie", [97] * 4)
        S.compter(s, 15, "medium", [100] * 4)
        self.assertEqual(s.pneus_montes, 8)

    def test_pris_en_route_et_valeurs_absentes(self):
        s = faux_suivi(total=20)
        S.compter(s, 30, "medium", [None] * 4)
        S.compter(s, 30, "medium", [0] * 4)
        self.assertIsNone(s._gomme_vue)
        S.compter(s, 30, "medium", [75] * 4)
        self.assertFalse(S.stock(s)["complet"])

    def test_regle_a_la_main_et_inconnu(self):
        x = S.stock(faux_suivi(total=20, regle={"total": 32, "avant": 4}))
        self.assertEqual((x["total"], x["source"], x["restants"], x["jeu"]), (32, "toi", 28, 20))
        x = S.stock(faux_suivi())
        self.assertIsNone(x["trains"])
        self.assertIn("inconnu", S.lignes(x))

    def test_en_essais_rien_n_est_decompte(self):
        s = faux_suivi(course=False, total=20)
        S.compter(s, 0, "medium", [100] * 4)
        self.assertEqual(S.stock(s)["trains"], 5)


class Plan(unittest.TestCase):
    def plan(self, trains, **k):
        return P.optimiser(160, 40, 40.9, 0, ARRET, 0.086, 0.086, 75, 0.004, None, 0, (0.2, 0.6, 0.2), trains=trains, **k)

    def test_assez_de_pneus_ne_change_rien(self):
        libre, large = self.plan(None), self.plan(50)
        self.assertEqual(libre["arrets"], large["arrets"])
        self.assertFalse(large["pneus_limites"])

    def test_jamais_plus_que_le_stock(self):
        n = sum(a["pneus"] for a in self.plan(None)["arrets"])
        self.assertGreater(n, 2)
        couts = []
        for trains in (n, 2, 1, 0):
            r = self.plan(trains)
            self.assertLessEqual(sum(a["pneus"] for a in r["arrets"]), trains)
            self.assertFalse(r["infaisable"])
            couts.append(r["cout_s"])
        self.assertEqual(couts, sorted(couts))              # moins de pneus : jamais plus rapide
        self.assertLess(couts[0], couts[-1])

    def test_aucun_train_oublie(self):
        for trains in range(1, 5):
            r = self.plan(trains)
            self.assertEqual(sum(a["pneus"] for a in r["arrets"]), min(trains, len(r["arrets"])), trains)

    def test_le_prix_garde_evite_de_tout_refaire(self):
        r = self.plan(2)
        self.assertEqual(self.plan(2, rarete=r["rarete_s"])["arrets"], r["arrets"])


class Qualification(unittest.TestCase):
    def test_les_pneus_de_la_qualification_suivent_en_course(self):
        s = types.SimpleNamespace(cle_session=("Spa", "qualification 1"), pneus_avant=0, pneus_montes=8)
        self.assertEqual(S.reporter(s, "Spa", "course 1"), 8)
        self.assertEqual(S.reporter(s, "Spa", "qualification 1"), 0)     # la même, recommencée
        self.assertEqual(S.reporter(s, "Monza", "course 1"), 0)
        self.assertEqual(S.reporter(s, "Spa", "essais 1"), 0)
        s.cle_session, s.pneus_avant = ("Spa", "échauffement"), 8
        self.assertEqual(S.reporter(s, "Spa", "course 1"), 8)            # l'échauffement ne s'ajoute pas
        s.cle_session, s.pneus_avant = ("Spa", "essais 1"), 0
        self.assertEqual(S.reporter(s, "Spa", "course 1"), 0)

    def test_le_nombre_ecrit_passe_avant(self):
        for regle, avant, source in ((None, 8, "compté"), ({"avant": 4}, 4, "toi"), ({"avant": 0}, 0, "toi")):
            s = faux_suivi(total=26, regle=regle)
            s.pneus_avant, s.pneus_montes = 8, 4
            x = S.stock(s)
            self.assertEqual((x["avant"], x["avant_source"], x["restants"]), (avant, source, 22 - avant))


class Usure(unittest.TestCase):
    def test_la_perte_s_aplatit_apres_les_tours_roules(self):
        p = [float(usure.perte(a, 0.03, 18)) for a in range(80)]
        self.assertAlmostEqual(p[18], 0.54)
        pas = [b - a for a, b in zip(p, p[1:])]
        self.assertTrue(all(x > 0 for x in pas) and all(b <= a + 1e-12 for a, b in zip(pas, pas[1:])))
        self.assertLess(p[60], 0.75 * 0.03 * 60)

    def test_la_page_et_la_course_calculent_pareil(self):
        source = (Path(__file__).parents[1] / "fenetre" / "endurance.js").read_text(encoding="utf-8")
        ligne = next(x for x in source.splitlines() if x.startswith("const perteAge"))
        r = json.loads(subprocess.run(["node", "-e", ligne + "console.log(JSON.stringify([5, 18, 40, 70].map((a) => perteAge(a, 0.03, 18))))"], capture_output=True, text=True, check=True).stdout)
        for a, x in zip((5, 18, 40, 70), r):
            self.assertAlmostEqual(x, float(usure.perte(a, 0.03, 18)))


class Page(unittest.TestCase):
    def test_repartition(self):
        source = (Path(__file__).parents[1] / "fenetre" / "pneus.js").read_text(encoding="utf-8")
        essais = """
        const f = (L, n, prix, g, vie) => [...repartirTrains(L, n, prix, (t) => g * t * (t + 1) / 2, vie)];
        console.log(JSON.stringify([f([40,40,40,40,40,40], 3, 14, 0.086, 1e9), f([40,40,40], 9, 14, 0.086, 1e9), f([40,40,40], 9, 14, 0.001, 1e9), f([40,40,40,40], 1, 14, 0.1, 50), f([10,40,40,10], 2, 1, 0.05, 1e9)]))"""
        r = json.loads(subprocess.run(["node", "-e", source + essais], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(r[0], [0, 2, 4])       # trois trains pour six pleins : deux pleins chacun
        self.assertEqual(r[1], [0, 1, 2])       # assez de trains et une usure chère : à chaque arrêt
        self.assertEqual(r[2], [0])             # une usure presque nulle : changer coûte plus que garder
        self.assertEqual(r[3], [0])
        self.assertEqual(r[4], [0, 2])

    def test_reglage_range_par_circuit(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(S.reglages(Path(d)), {})
            (Path(d) / S.FICHIER).write_text('{"x": {"total": 20}}', encoding="utf-8")
            self.assertEqual(S.reglages(Path(d))["x"]["total"], 20)


if __name__ == "__main__":
    unittest.main()
