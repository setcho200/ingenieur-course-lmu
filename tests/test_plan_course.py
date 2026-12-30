"""Plan de course (telemetrie/plan_course.py) : python -m unittest tests.test_plan_course"""

import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import contexte  # noqa: E402
from ingenieur.simulateur import SimulateurCourse  # noqa: E402
from telemetrie import plan_course as P  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402

ARRET = {"voie_s": 30.0, "fixe_s": 10.0, "plein_s": 30.0, "pneus_s": 8.0}


def decider(restant, autonomie, relais=12.0, age=5, deg=0.08, p_fcy=0.0, fcy=None, **k):
    return P.optimiser(restant, autonomie, relais, age, ARRET, deg, 0.05, 40, p_fcy, fcy, **k)


class TestOptimiseur(unittest.TestCase):
    def test_meme_resultat_que_tout_essayer(self):
        """Sans hasard, le plan doit faire aussi bien que la meilleure de TOUTES les suites d'arrêts possibles."""
        restant, autonomie, relais, deg, age = 13.1, 4.5, 8.0, 0.3, 4
        plein = ARRET["plein_s"] / relais

        def cout(suite):
            e, a, total = autonomie, age, 0.0
            for tour in range(14):
                if tour in suite:
                    vise, neufs = suite[tour]
                    if vise < e:
                        return None
                    total += 40 + plein * (vise - e) + (ARRET["pneus_s"] + P.PNEUS_FROIDS_S if neufs else 0)
                    e, a = vise, 0 if neufs else a
                besoin = 1 + P.MARGE_RELAIS if tour < 13 else 0.1 + P.MARGE_ARRIVEE
                if e < besoin:
                    return None
                if tour < 13:
                    total += deg * a
                e, a = e - 1, a + 1
            return total

        niveaux = [x / 2 for x in range(4, 17)]
        meilleur = min(c for t1, t2 in itertools.combinations(range(13), 2)
                       for v1 in niveaux for v2 in niveaux for n1 in (0, 1) for n2 in (0, 1)
                       if (c := cout({t1: (v1, n1), t2: (v2, n2)})) is not None)
        r = P.optimiser(restant, autonomie, relais, age, ARRET, deg, 0.0, 40, 0.0)
        self.assertLessEqual(r["cout_s"], meilleur + 0.01)      # au moins aussi bon que la recherche brute
        self.assertGreater(r["cout_s"], meilleur - 3)           # et pas « trop beau » : même façon de compter

    def test_va_au_bout_sans_arret(self):
        r = decider(5.1, 7.0)
        self.assertFalse(r["box"])
        self.assertEqual(r["arrets"], [])

    def test_arret_obligatoire(self):
        r = decider(30.1, 0.6)
        self.assertTrue(r["box"])
        self.assertTrue(r["obligatoire"])

    def test_dernier_arret_juste_ce_qu_il_faut(self):
        r = decider(6.1, 0.6)
        self.assertTrue(r["box"])
        self.assertLess(r["remettre_tours"], 7.0)
        self.assertGreater(0.6 + r["remettre_tours"], 6.1)
        self.assertFalse(r["pneus"])            # 6 tours avec des pneus de 5 tours : on ne les change pas

    def test_fcy_avance_l_arret(self):
        self.assertFalse(decider(18.1, 3.0)["box"])
        self.assertTrue(decider(12.1, 3.0, fcy=0.5)["box"])

    def test_leve_le_pied_plutot_qu_un_arret(self):
        r = decider(11.1, 11.2)                 # il manque 0,2 tour : on économise, on ne s'arrête pas
        self.assertFalse(r["box"])
        self.assertEqual(r["arrets"], [])
        self.assertGreater(r["economie_pct"], 0)
        self.assertLessEqual(r["economie_pct"], 4)

    def test_trop_court_pour_economiser(self):
        self.assertTrue(decider(11.1, 9.0)["arrets"])

    def test_chances(self):
        self.assertEqual(P.chances_tours(0.5, 0.8), (0.0, 1.0, 0.0))
        moins, _, plus = P.chances_tours(0.05, 20)
        self.assertGreater(plus, moins)
        self.assertAlmostEqual(sum(P.chances_tours(0.3, 40)), 1.0)


class TestDansLaCourse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim = SimulateurCourse(graine=1, debut_s=3600)
        cls.suivi = SuiviCourse(cls.sim)
        cls.sim.avance_rapide(rappel=cls.suivi._ingerer_simulation, pas=0.5)

    def test_plan_mesure_les_arrets(self):
        p = self.suivi.analyse()["strategie_avancee"]["plan"]
        self.assertTrue(p["sources"]["arret"])
        c = p["cout_arret"]     # simulateur : 32 + 10,8 + 0 à 3 s, sans changement de pneus vu jusque-là
        self.assertAlmostEqual(c["fixe_s"] + c["plein_s"], 44.3, delta=4)
        self.assertAlmostEqual(c["pneus_s"], P.ARRET_DEFAUT[2], delta=1)
        tours = [a["tour"] for a in p["arrets"]]
        self.assertEqual(tours, sorted(set(tours)))
        self.assertLessEqual(tours[0], self.suivi.analyse_strategie()["dernier_tour_possible"] + 1)

    def test_le_stratege_recoit_une_seule_decision(self):
        txt = contexte.construire_contexte(self.suivi, "je rentre quand ?", agent="strategie")
        self.assertIn("PLAN DE COURSE", txt)
        self.assertEqual(contexte.construire_contexte(self.suivi, agent="strategie").count("DÉCISION :"), 1)
        self.assertNotIn("et si arrêt", txt)

    def test_leader_devant_change_le_dernier_tour(self):
        """Je passe la ligne juste avant le leader : il me reste un tour de plus que mon rythme seul ne le dit."""
        s = SuiviCourse(None)
        s.longueur = 1000.0
        s.dernier = {"session": {"temps_restant_s": 50.0}, "drapeaux": {},
                     "joueur": {"distance_tour_m": 400.0, "tours_completes": 9},
                     "classement": [{"_id": 1, "position": 1, "est_joueur": False, "distance_tour_m": 300.0,
                                     "meilleur_tour_s": 100.0, "voiture": "A", "pilote": "A", "classe": "Hypercar",
                                     "position_classe": 1, "tours": 11}]}
        r = P.fin_de_course(s, 100.0)
        self.assertEqual(r["tour_arrivee"], 11)          # à 60 s je passe, lui à 70 s : je refais un tour
        s.drapeau_a_damier = True
        self.assertEqual(P.fin_de_course(s, 100.0)["tour_arrivee"], 10)


class TestEnergieSeule(unittest.TestCase):
    """GT3 et Hypercar : le jeu ne montre que l'énergie virtuelle des rivaux, pas leur essence."""

    @classmethod
    def setUpClass(cls):
        cls.sim = SimulateurCourse(graine=1, debut_s=4300)
        cls.suivi = SuiviCourse(cls.sim)

        def rappel(e):
            for l in e["classement"]:
                if not l["est_joueur"]:
                    l["carburant_pct"] = 0.0
                    l.pop("litres", None)
            cls.suivi._ingerer_simulation(e)
        cls.sim.avance_rapide(rappel=rappel, pas=0.5)

    def test_le_plein_est_mesure_sur_l_energie(self):
        rivaux = [v for v in self.suivi.voitures.values() if v.classe == "LMGT3" and v.arrets_mesures]
        self.assertTrue(rivaux)
        self.assertGreater(rivaux[0].arrets_mesures[0]["plein_ajoute_pct"], 50)
        c = P.cout_arret(self.suivi)
        # Que des pleins complets : seule la somme fixe + plein est mesurable (simulateur : 32 + 10,8 + 0 à 3 s)
        self.assertAlmostEqual(c["fixe_s"] + c["plein_s"], 44.3, delta=4)
        self.assertGreater(c["arrets_mesures"], 5)

    def test_l_essence_d_un_rival_n_est_jamais_annoncee(self):
        proches = self.suivi.analyse()["muret"]["proches"]
        self.assertTrue(all(f.get("arret_dans_tours") is not None for f in proches))
        txt = contexte.construire_contexte(self.suivi, agent="strategie")
        bloc = txt[txt.index("MURET (énergie"):].split("PLAN DE COURSE")[0].split("\n", 1)[1]
        self.assertIn("énergie", bloc)
        self.assertNotIn("essence", bloc.split("INCIDENTS")[0])


if __name__ == "__main__":
    unittest.main()
