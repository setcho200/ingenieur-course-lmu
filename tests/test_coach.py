"""Tests du coach par virage (V0.8), sur la fausse course et ses défauts de pilotage simulés.

La fausse course (ingenieur/simulateur.py) donne au joueur des erreurs RÉCURRENTES à des virages
précis (DEFAUTS_COACH) et note la perte exacte de chacune, tour par tour (sim.pertes_coach) :
on vérifie que le coach les retrouve au bon virage, dans la bonne phase, et chiffre la bonne perte.

Lancement : python -m unittest discover tests
"""

import ctypes
import json
import mmap
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur.simulateur import DEFAUTS_COACH, SimulateurCourse  # noqa: E402
from telemetrie import structures as S  # noqa: E402
from telemetrie.circuits import CarteCircuit  # noqa: E402
from telemetrie.coach import PHASES, Coach, dixiemes  # noqa: E402
from telemetrie.lecteur_lmu import SourceLMU  # noqa: E402

TOURS = 12
# Défaut simulé -> (n° du virage sur la carte, phase attendue, type d'erreur du coach)
ATTENDU = {
    "blocage_AVG": (2, "freinage", "blocage_AVG"),
    "roue_libre": (4, "entree", "roue_libre"),
    "freinage_tot": (7, "freinage", "freinage_tot"),
    "patinage_ar": (9, "sortie", "patinage_ar"),
    "sous_virage": (11, "entree", "sous_virage"),
    "abs": (12, "freinage", "abs"),
}
VIRAGES_AVEC_DEFAUT = {2, 4, 7, 9, 10, 11, 12}


class TestCoach(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Une fausse course de 12 tours, lue à 50 Hz (et à 10 Hz par un 2e coach), sans attendre."""
        cls.sim = sim = SimulateurCourse(graine=1, debut_s=0)
        cls.carte = CarteCircuit("Circuit de la Sarthe (simulation)", 13626)
        cls.coach = Coach(cls.carte)
        cls.coach_10hz = Coach(cls.carte)
        cls.coach_sans_carte = Coach()
        cls.apres_un_tour = None
        cls.lignes_droites = []
        duree_ingerer, n = 0.0, 0
        while sim.moi.tours < TOURS:
            sim._pas(0.02)
            e = sim.lire_rapide(avancer=False)
            a = time.perf_counter()
            cls.coach.ingerer(e)
            duree_ingerer += time.perf_counter() - a
            n += 1
            if n % 5 == 0:
                cls.coach_10hz.ingerer(e)
            cls.coach_sans_carte.ingerer(e)
            if cls.apres_un_tour is None and cls.coach._tours:
                # premier tour complet analysé
                cls.apres_un_tour = (len(cls.coach._tours), cls.coach.priorite(), cls.coach._recurrents(),
                                     cls.coach.analyse()["conseils"])
            if sim.moi.tours == TOURS - 1 and n % 25 == 0:
                cls.lignes_droites.append((e["d"], cls.coach.ligne_droite()))
        cls.ingerer_ms = duree_ingerer / n * 1000
        cls.analyse = cls.coach.analyse()
        cls.derniers = sorted(cls.coach.historique_virages(5))

    # ------------------------------------------------------------------ vérité du simulateur
    def _actif(self, defaut, tour):
        return defaut in self.sim._plan_coach(tour)

    def _recurrent_simule(self, defaut):
        return sum(self._actif(defaut, t) for t in self.derniers) >= 3

    # ------------------------------------------------------------------ tests
    def test_format_et_quatre_phases(self):
        json.dumps(self.analyse)
        self.assertEqual(len(self.analyse["par_virage"]), 12)
        hist = self.coach.historique_virages(10)
        self.assertGreaterEqual(len(hist), 8)
        for tour in hist.values():
            self.assertEqual(len(tour), 12)
            for v in tour.values():
                self.assertEqual(set(v["phases"]), set(PHASES))
                self.assertAlmostEqual(v["temps_s"], sum(v["phases"].values()), delta=0.01)
        for v in self.analyse["par_virage"].values():
            self.assertEqual(set(v["phases"]), set(PHASES))
            for cle in ("freinage_m", "trail_braking_pct", "vitesse_mini", "roue_libre_s", "remise_gaz_m",
                        "blocages", "patinage", "abs_pct", "tc_pct", "sous_virage", "survirage", "sorties",
                        "limites", "regularite_s", "recurrents"):
                self.assertIn(cle, v)
        self.assertEqual(self.carte.virage(7)["court"], "virage 10, Mulsanne")
        meilleur = self.analyse["reference"]["meilleur_tour_s"]
        self.assertLess(self.analyse["tour_theorique_s"], meilleur)
        self.assertGreater(self.analyse["tour_theorique_s"], meilleur - 2)

    def test_erreurs_simulees_trouvees(self):
        """(a) chaque erreur simulée récurrente est trouvée au bon virage, dans la bonne phase."""
        for coach in (self.coach, self.coach_10hz):
            rec = {(e["virage"], e["type"]): e for e in coach._recurrents()}
            for defaut, (virage, phase, typ) in ATTENDU.items():
                if not self._recurrent_simule(defaut):
                    continue
                with self.subTest(defaut=defaut, coach=coach is self.coach):
                    self.assertIn((virage, typ), rec)
                    self.assertEqual(rec[(virage, typ)]["phase"], phase)
            # aucune erreur récurrente inventée ailleurs
            for e in coach._recurrents():
                self.assertIn(e["virage"], VIRAGES_AVEC_DEFAUT, e)

    def test_blocages_par_roue(self):
        v2 = self.analyse["par_virage"][2]
        self.assertGreaterEqual(v2["blocages"]["AVG"], 5)
        self.assertEqual(v2["blocages"]["AVD"], 0)
        self.assertGreaterEqual(self.analyse["roues"]["AVG"]["blocages"], 5)
        self.assertGreaterEqual(self.analyse["par_virage"][9]["patinage"]["ARG"], 5)
        self.assertGreater(self.analyse["par_virage"][12]["abs_pct"], 20)
        self.assertGreater(self.analyse["par_virage"][9]["tc_pct"], 20)
        types = {s["type"] for s in self.coach.symptomes()}
        self.assertTrue({"blocage_av", "patinage_ar", "sous_virage"} <= types)

    def test_priorite_plus_grosse_perte(self):
        """(b) priorité = la plus grosse perte simulée (moyenne par tour), chiffrée à ± 0,05 s."""
        moyenne = {}
        for defaut in ATTENDU:
            pertes = [self.sim.pertes_coach.get(t, {}).get(defaut, 0.0) for t in self.derniers]
            moyenne[defaut] = sum(pertes) / len(pertes)
        pire = max(moyenne, key=moyenne.get)
        p = self.coach.priorite()
        self.assertIsNotNone(p)
        self.assertEqual((p["virage"], p["phase"], p["type"]), ATTENDU[pire])
        par_occurrence = [self.sim.pertes_coach[t][pire] for t in self.derniers if pire in self.sim.pertes_coach[t]]
        self.assertAlmostEqual(p["perte_s"], sum(par_occurrence) / len(par_occurrence), delta=0.05)
        self.assertIn("sur 5", p["recurrence"])
        self.assertIn("Mulsanne", p["conseil"])
        self.assertEqual(self.analyse["conseils"][0], p["conseil"])
        # sans carte, même cause (virage numéroté dans l'ordre de détection)
        p2 = self.coach_sans_carte.priorite()
        self.assertEqual((p2["virage"], p2["type"]), (7, "freinage_tot"))

    def test_conseils_radio(self):
        for e in self.coach._recurrents():
            with self.subTest(cle=e["cle"]):
                self.assertLessEqual(len(e["conseil"].split()), 20)
                self.assertNotIn("km", e["conseil"].lower())
                self.assertNotIn("km", e["constat"].lower())
        self.assertLessEqual(len(self.analyse["conseils"]), 3)
        self.assertEqual(dixiemes(0.25), "deux dixièmes")
        self.assertEqual(dixiemes(0.04), "moins d'un dixième")

    def test_rien_apres_un_seul_tour(self):
        """(c) aucun conseil récurrent sur un tour isolé ; l'herbe (1 tour sur 4) n'est pas annoncée."""
        nb, priorite, recurrents, conseils = self.apres_un_tour
        self.assertEqual(nb, 1)
        self.assertIsNone(priorite)
        self.assertEqual(recurrents, [])
        self.assertEqual(conseils, [])
        self.assertGreaterEqual(self.analyse["par_virage"][10]["sorties"], 1)   # vue...
        self.assertFalse([e for e in self.coach._recurrents() if e["virage"] == 10])   # ... mais pas répétée

    def test_rapidite(self):
        """(d) un appel à ingerer prend en moyenne moins d'une milliseconde."""
        self.assertLess(self.ingerer_ms, 1.0)

    def test_effet_en_chaine(self):
        effets = self.analyse["effets_chaine"]
        self.assertTrue(effets)
        self.assertEqual((effets[0]["virage"], effets[0]["vers"]), (9, 10))
        self.assertIn("Arnage", effets[0]["texte"])

    def test_ligne_droite(self):
        hunaudieres = [ld for d, ld in self.lignes_droites if 2600 < d < 3700]
        self.assertTrue(hunaudieres)
        for ld in hunaudieres:
            self.assertTrue(ld["en_ligne_droite"])
            self.assertEqual(ld["nom"], "ligne droite des Hunaudières")
            self.assertGreater(ld["reste_m"], 50)
        mulsanne = [ld for d, ld in self.lignes_droites if 7300 < d < 7400]
        self.assertTrue(mulsanne)
        self.assertFalse(any(ld["en_ligne_droite"] for ld in mulsanne))

    def test_carte_en_ligne_droite(self):
        c = CarteCircuit("Circuit inconnu", 3000)
        self.assertEqual(c.en_ligne_droite(500), (False, None))     # pas recalée : on ne sait pas
        c.recaler([(100, 900, 800, 90), (900, 2500, 2000, 120)])
        self.assertEqual(c.en_ligne_droite(1200), (True, 550.0))   # zone du virage 2 : 1750 -> 2150
        self.assertEqual(c.en_ligne_droite(2000)[0], False)
        self.assertEqual(c.en_ligne_droite(2900), (True, 650.0))   # bouclage : virage 1 commence à 550

    def test_annonce_et_progres(self):
        """Une erreur annoncée n'est pas répétée ; quand elle disparaît : « c'est mieux au... »."""
        sim = SimulateurCourse(graine=1, debut_s=0)
        coach = Coach(self.carte)
        while sim.moi.tours < 7:
            sim._pas(0.05)
            coach.ingerer(sim.lire_rapide(avancer=False))
        p = coach.priorite()
        self.assertEqual(p["type"], "freinage_tot")
        coach.marquer_annonce(p["cle"])
        self.assertNotEqual(coach.priorite()["cle"], p["cle"])
        sim._plans_coach["freinage_tot"] = set()     # le pilote corrige son freinage
        progres = []
        while sim.moi.tours < 10 and not progres:
            sim._pas(0.05)
            coach.ingerer(sim.lire_rapide(avancer=False))
            progres = coach.progres()
        self.assertEqual(progres[0]["texte"], "C'est mieux au virage 10, Mulsanne.")

    def test_habitudes(self):
        h = json.loads(json.dumps(self.coach.habitudes()))
        self.assertIn("freinage_tot", h["virages"]["7"]["erreurs"])
        neuf = Coach(self.carte)
        neuf.charger_habitudes(h)
        self.assertTrue(neuf.rappels_habitudes()[0].startswith("La dernière fois"))
        self.coach.charger_habitudes(h)
        try:
            p = self.coach.priorite()
            self.assertTrue(p["deja_vu"])
            self.assertTrue(p["rappel"].startswith("Comme la dernière fois, tu freines"))
        finally:
            self.coach.charger_habitudes({})

    def test_simulateur_coherent(self):
        e = self.sim.lire_rapide(avancer=False)
        for cle in ("t", "tour", "d", "longueur", "vitesse_kmh", "gaz", "frein", "embrayage", "volant", "volant_pct",
                    "rapport", "regime", "abs_actif", "tc_actif", "accel_lat_g", "accel_long_g", "lacet",
                    "limites_points", "roues", "aux_stands", "tour_invalide"):
            self.assertIn(cle, e)
        self.assertEqual(set(e["roues"]), {"AVG", "AVD", "ARG", "ARD"})
        self.assertIn("volant_pct", self.sim.lire(avancer=False)["joueur"])
        # lire_rapide n'avance pas la simulation plus vite que lire()
        et = self.sim.et
        self.sim.lire_rapide(avancer=False)
        self.assertEqual(self.sim.et, et)
        self.assertEqual({d[0] for d in DEFAUTS_COACH} - set(ATTENDU), {"herbe"})


class TestLectureRapideLMU(unittest.TestCase):
    def test_lire_rapide_fausse_memoire(self):
        """SourceLMU.lire_rapide() sur une fausse mémoire partagée (sans le jeu)."""
        m = S.MemoireLMU()
        m.scoring.scoringInfo.mNumVehicles = 2
        m.scoring.scoringInfo.mLapDist = 13626
        m.telemetry.activeVehicles = 2
        m.telemetry.playerHasVehicle = True
        m.telemetry.playerVehicleIdx = 0       # faux indice : le lecteur doit retrouver la bonne voiture
        j = m.scoring.vehScoringInfo[1]
        j.mIsPlayer, j.mID, j.mLapDist, j.mTotalLaps = True, 7, 1234.5, 3
        t = m.telemetry.telemInfo[1]
        t.mID = 7
        t.mLocalVel.z = -50.0                   # 180 km/h en marche avant
        t.mUnfilteredThrottle, t.mUnfilteredBrake, t.mUnfilteredSteering = 0.0, 0.8, -0.2
        t.mWheels[0].mStaticUndeflectedRadius = 34          # 34 cm
        t.mWheels[0].mRotation = -50 / 0.34 * 0.7            # roue à 70 % de la vitesse : bloquée
        t.mWheels[0].mSurfaceType = 2
        t.mTrackLimitsSteps = 2
        mm = mmap.mmap(-1, ctypes.sizeof(S.MemoireLMU))
        mm.write(bytes(m))
        src = SourceLMU(api_rest=False)
        src._mm = mm
        e = src.lire_rapide()
        self.assertEqual((e["tour"], e["d"], e["longueur"]), (4, 1234.5, 13626.0))
        self.assertEqual(e["vitesse_kmh"], 180.0)
        self.assertEqual((e["frein"], e["volant_pct"], e["limites_points"]), (0.8, 20, 2))
        self.assertAlmostEqual(e["roues"]["AVG"]["glisse_long"], -0.3, places=3)
        self.assertEqual(e["roues"]["AVG"]["surface"], "herbe")
        self.assertEqual(e["roues"]["AVD"]["surface"], "asphalte")
        coach = Coach()
        coach.ingerer(e)            # le format est accepté
        mm.close()


if __name__ == "__main__":
    unittest.main()
