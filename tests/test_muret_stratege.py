"""V0.7 Muret, V0.9 Stratège, contexte par agent (stratège / ingénieur), intégration coach + mémoire.
Sur la fausse course : python -m unittest tests.test_muret_stratege"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import contexte  # noqa: E402
from ingenieur.simulateur import SimulateurCourse  # noqa: E402
from telemetrie import structures as S  # noqa: E402
from telemetrie import strategie  # noqa: E402
from telemetrie.lecteur_lmu import SourceLMU  # noqa: E402
from telemetrie.memoire_longue import MemoireLongue  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402


def course_complete(minutes=60, graine=1):
    """Fausse course rejouée jusqu'à `minutes`, avec flux d'incidents, lecture rapide (coach) et mémoire."""
    sim = SimulateurCourse(graine=graine, debut_s=minutes * 60)
    suivi = SuiviCourse(sim, memoire=MemoireLongue(":memory:"))

    def rappel(e):
        e["flux_evenements"] = sim._flux_evenements()
        suivi._ingerer_simulation(e)
    sim.avance_rapide(rappel=rappel, pas=0.1)
    return sim, suivi


class TestMuretStratege(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim, cls.suivi = course_complete(60)
        cls.a = cls.suivi.analyse()

    # ------------------------------------------------------------------ muret
    def test_conso_et_autonomie_des_rivaux(self):
        mu = self.a["muret"]
        self.assertTrue(mu["voitures"])
        avec_conso = [f for f in mu["voitures"] if f.get("conso_ve")]
        self.assertGreaterEqual(len(avec_conso), 5)
        for f in avec_conso:
            self.assertAlmostEqual(f["conso_ve"], 7.15, delta=0.6)   # conso simulée des Hypercar
            self.assertIn("arret_dans_tours", f)
            self.assertIn("tours_sur_pneus", f)

    def test_qui_economise(self):
        # La Toyota #8 roule en économie dans la fausse course
        self.assertIn("Toyota GR010 #8", self.a["muret"]["economisent"])
        self.assertNotIn("Porsche 963 #6", self.a["muret"]["economisent"])

    def test_arrets_des_rivaux_mesures(self):
        avec = [v for v in self.suivi.voitures.values() if v.arrets_mesures]
        self.assertGreaterEqual(len(avec), 10)
        a = avec[0].arrets_mesures[0]
        self.assertGreater(a["duree_arret_s"], 25)
        self.assertGreater(a["essence_ajoutee_pct"], 50)

    def test_flux_incidents(self):
        fx = self.a["flux"]
        self.assertGreater(fx["total"], 5)
        types = {e["type"] for e in self.suivi.flux}
        self.assertIn("limites", types)
        self.assertIn("incident", types)

    # ------------------------------------------------------------------ stratège
    def test_strategie_avancee(self):
        sa = self.a["strategie_avancee"]
        self.assertTrue(sa["perte_arret_s"])
        self.assertGreater(sa["degradation"]["s_par_tour"], 0)
        self.assertTrue(sa["projection_arrivee"])
        for u in sa["undercut"]:
            self.assertIn("verdict", u)
            self.assertLess(u["gain_undercut_s"], 15)   # un undercut réaliste se joue en quelques secondes

    def test_et_si(self):
        st = self.suivi.analyse_strategie()
        fen = st["fenetre_prochain_arret"]
        r = strategie.et_si(self.suivi, arret_au_tour=fen["au_plus_tard"])
        self.assertFalse(r["panne_seche"])
        self.assertGreaterEqual(r["position_classe_projetee"], 1)
        self.assertEqual(len(r["arrets"]), st["arrets_necessaires"])
        trop_tard = strategie.et_si(self.suivi, arret_au_tour=fen["au_plus_tard"] + 3)
        self.assertTrue(trop_tard["panne_seche"])

    # ------------------------------------------------------------------ coach + lignes droites + mémoire
    def test_coach_integre(self):
        co = self.a["coach"]
        self.assertIsNotNone(co["priorite"])
        self.assertNotIn("km", co["priorite"]["conseil"])
        ld = self.suivi.ligne_droite()
        self.assertIn("en_ligne_droite", ld)

    def test_ligne_droite_sur_les_hunaudieres(self):
        vus = []
        for _ in range(900):   # 90 s de course : on passe forcément par une ligne droite
            self.sim._pas(0.1)
            self.suivi._ingerer_simulation(self.sim.lire(avancer=False))
            vus.append(self.suivi.ligne_droite()["en_ligne_droite"])
        self.assertTrue(any(vus))
        self.assertFalse(all(vus))

    def test_memoire_longue(self):
        refs = self.a["memoire"]
        self.assertTrue(refs and refs["tours_propres"] >= 3)
        b = self.suivi.briefing_avant_course()
        self.assertTrue(b)
        self.assertNotIn("km", b)

    # ------------------------------------------------------------------ contexte par agent
    def test_contexte_par_agent(self):
        strat = contexte.construire_contexte(self.suivi, agent="strategie")
        ing = contexte.construire_contexte(self.suivi, agent="ingenieur")
        tout = contexte.construire_contexte(self.suivi)
        self.assertIn("MURET", strat)
        self.assertIn("CALCULS DU STRATÈGE", strat)
        self.assertNotIn("COACHING", strat)
        self.assertIn("COACHING", ing)
        self.assertNotIn("MURET", ing)
        self.assertIn("MURET", tout)
        self.assertIn("COACHING", tout)
        self.assertEqual(contexte.construire_contexte(self.suivi, role="strategie"), strat)
        for txt in (strat, ing):
            self.assertLess(len(txt.split()), 1900)
            self.assertTrue(txt.startswith("SESSION : "))

    def test_question_par_agent(self):
        q = contexte.construire_contexte(self.suivi, "quand est-ce que la Toyota s'arrête ?", agent="strategie")
        self.assertIn("MURET", q)
        self.assertNotIn("PILOTAGE PAR VIRAGE", q)
        q = contexte.construire_contexte(self.suivi, "où je perds du temps ?", agent="ingenieur")
        self.assertIn("COACHING", q)
        self.assertNotIn("MURET", q)
        self.assertIn("COACHING", contexte.briefing(self.suivi, agent="ingenieur"))


class TestLecteurRivaux(unittest.TestCase):
    def test_rival_depuis_la_telemetrie(self):
        t = S.TelemetrieVehicule()
        t.mFuel, t.mFuelCapacity, t.mVirtualEnergy = 42.5, 90.0, 0.613
        t.mFrontTireCompoundName = b"Medium"
        for r in t.mWheels:
            r.mWear = 0.8
        t.mDentSeverity[0] = 1
        f = SourceLMU(api_rest=False)._rival(t)
        self.assertEqual(f["litres"], 42.5)
        self.assertAlmostEqual(f["energie_virtuelle_pct"], 61.3, places=1)
        self.assertEqual(f["compose_avant"], "Medium")
        self.assertEqual(f["usure_pneus_pct"], [80.0] * 4)
        self.assertEqual(f["degats_carrosserie"], 1)
        self.assertEqual(SourceLMU(api_rest=False)._rival(None), {})


if __name__ == "__main__":
    unittest.main()
