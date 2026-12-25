"""Pièges de lecture de LMU : unités, zéros qui ne veulent pas dire zéro, noms, écarts entre classes.

On remplit une vraie structure de mémoire partagée comme le ferait le jeu et on lit ce que l'appli en comprend."""

import time
import unittest
from unittest import mock

from ingenieur import contexte, lecture, reponses_rapides
from telemetrie import api_rest, ecarts, muret, plan_course, strategie
from telemetrie import structures as S
from telemetrie.lecteur_lmu import SourceLMU
from telemetrie.suivi import SuiviCourse

L = 5000.0
# (classe, équipe, modèle, tours, distance, temps dans le tour)
HYPER, MOI, GT3 = (("Hyper", "Hertz Team Jota #12", "Cadillac V-Series.R", 12, 1010.0, 18.0),
                   ("GT3", "Iron Lynx #63", "Mercedes-AMG LMGT3", 11, 1100.0, 22.0),
                   ("GT3", "Team WRT #31", "BMW M4 LMGT3", 11, 950.0, 19.0))


class Jeu(SourceLMU):
    """Lecteur branché sur une fausse mémoire au lieu du jeu."""

    def __init__(self, voitures=(HYPER, MOI, GT3), joueur=1, session=10):
        super().__init__(api_rest=False)
        self.m = m = S.MemoireLMU()
        self._mm = m
        m.generic.gameVersion = 1
        i = m.scoring.scoringInfo
        i.mTrackName, i.mSession, i.mNumVehicles = b"Imola", session, len(voitures)
        i.mCurrentET, i.mEndET, i.mLapDist, i.mGamePhase, i.mInRealtime = 1000.0, 5000.0, L, 5, True
        i.mTrackLimitsStepsPerPoint, i.mTrackLimitsStepsPerPenalty = 4, 20
        t = m.telemetry
        t.activeVehicles, t.playerVehicleIdx, t.playerHasVehicle = len(voitures), joueur, True
        for k, (classe, equipe, modele, tours, d, dans) in enumerate(voitures):
            v, x = m.scoring.vehScoringInfo[k], t.telemInfo[k]
            v.mID = x.mID = k + 1
            v.mPlace, v.mIsPlayer = k + 1, k == joueur
            v.mVehicleClass, v.mVehicleName, v.mDriverName = classe.encode(), equipe.encode(), f"Pilote {k}".encode()
            v.mTotalLaps, v.mLapDist, v.mTimeIntoLap, v.mLastLapTime, v.mBestLapTime = tours, d, dans, 100.0, 99.0 + k
            v.mLapsBehindLeader = voitures[0][3] - tours   # et mTimeBehindLeader reste à 0, comme dans le jeu
            x.mVehicleModel, x.mFuel, x.mFuelCapacity, x.mVirtualEnergy = modele.encode(), 50.0, 100.0, 0.5
            for r in x.mWheels:
                r.mWear, r.mPressure, r.mBrakeTemp, r.mTireLoad = 0.9, 180.0, 723.15, 3000.0
                r.mOptimalTemp = 90.0
                for c in range(3):
                    r.mTemperature[c] = r.mTireInnerLayerTemperature[c] = 360.0

    def _copie(self):
        return self.m

    @property
    def moi(self):
        return self.m.telemetry.telemInfo[self.m.telemetry.playerVehicleIdx]

    def avancer(self, s=0.1):
        self.m.scoring.scoringInfo.mCurrentET += s
        return self.lire()


class TestUnites(unittest.TestCase):
    def test_freins_en_kelvins(self):
        self.assertEqual(Jeu().lire()["pneus"]["AVG"]["temp_frein_c"], 450)

    def test_limites_de_piste_en_points(self):
        j = Jeu()
        j.moi.mTrackLimitsSteps = 6
        e = j.lire()
        self.assertEqual(e["voiture"]["limites_piste_points"], 1.5)
        self.assertEqual(e["session"]["limites_piste_points_par_penalite"], 5)

    def test_jaune_seulement_a_un(self):
        j = Jeu()
        j.m.scoring.scoringInfo.mSectorFlag[0], j.m.scoring.scoringInfo.mSectorFlag[1] = 11, 1
        self.assertEqual(j.lire()["drapeaux"]["jaunes_par_secteur"], {"S1": False, "S2": True, "S3": False})

    def test_freins_uses_avant_zero(self):
        self.assertEqual(strategie.frein_restant_pct(30, 40, "GT3"), 0)
        self.assertEqual(strategie.frein_restant_pct(32.5, 40, "Hyper"), 50)
        self.assertNotIn("freins_epaisseur_mm",
                         api_rest.lire_reparation_et_ravitaillement({"wearables": {"brakes": [0, 0, 0, 0]}}))


class TestValeursAbsentes(unittest.TestCase):
    def test_valeur_illisible_ne_casse_pas_la_lecture(self):
        j = Jeu()
        j.moi.mWheels[0].mPressure = float("nan")
        j.moi.mFuel = float("nan")
        self.assertEqual(j.lire()["carburant"]["litres"], 0.0)

    def test_energie_vide_n_est_pas_absente(self):
        j = Jeu()
        j.moi.mVirtualEnergy = 0.004
        j.lire()
        j.moi.mVirtualEnergy = 0.0
        self.assertEqual(j.avancer()["carburant"]["energie_virtuelle_pct"], 0.0)

    def test_voiture_sans_energie(self):
        j = Jeu()
        j.moi.mVirtualEnergy = 0.0
        self.assertIsNone(j.lire()["carburant"]["energie_virtuelle_pct"])

    def test_zero_isole_n_est_pas_une_panne(self):
        j = Jeu()
        j.lire()
        j.moi.mFuel = 0.0
        self.assertEqual(j.avancer()["carburant"]["litres"], 50.0)
        vrai = time.monotonic
        with mock.patch("telemetrie.lecteur_lmu.time.monotonic", lambda: vrai() + 10):
            self.assertEqual(j.avancer()["carburant"]["litres"], 0.0)

    def test_pas_de_batterie_ni_d_abs(self):
        e = Jeu().lire()
        self.assertIsNone(e["carburant"]["batterie_pct"])
        s = SuiviCourse(Jeu())
        s.ingerer(e)
        texte = contexte.construire_contexte(s, None)
        self.assertIn("pas de ABS", texte)
        self.assertNotIn("ABS 0/0", texte)

    def test_crevaison_par_la_pression(self):
        j = Jeu()
        j.moi.mWheels[2].mPressure = 0.0
        self.assertEqual(j.lire()["degats"]["crevaisons"], ["ARG"])

    def test_jeu_ferme(self):
        j = Jeu()
        self.assertIsNone(j.lire()["fige_depuis_s"])
        vrai = time.monotonic
        with mock.patch("telemetrie.lecteur_lmu.time.monotonic", lambda: vrai() + 60):
            e = j.lire()
        self.assertEqual(e["fige_depuis_s"], 60)
        s = SuiviCourse(j)
        s.ingerer(e)
        self.assertIn("n'envoie plus rien", contexte.construire_contexte(s, None))
        self.assertIsNone(reponses_rapides.repondre("Quelle est ma position ?", s))


class TestNoms(unittest.TestCase):
    def test_modele_et_non_equipe(self):
        l = Jeu().lire()["classement"][1]
        self.assertEqual((l["voiture"], l["equipe"]), ("Mercedes-AMG LMGT3 #63", "Iron Lynx #63"))

    def test_sans_modele_pas_de_fausse_marque(self):
        j = Jeu()
        j.m.telemetry.telemInfo[2].mVehicleModel = b""
        self.assertEqual(lecture.nom_rival(j.lire()["classement"][2]["voiture"]), "la voiture")


class TestEcarts(unittest.TestCase):
    def test_gt3_a_un_tour_du_leader(self):
        """Le jeu donne 0 à tous ceux qui ont un tour de retard : l'écart entre deux GT3 doit rester juste."""
        e = Jeu().lire()
        self.assertAlmostEqual(e["joueur"]["ecart_derriere_meme_classe_s"], 3.0, places=2)
        self.assertIsNone(e["joueur"]["ecart_devant_meme_classe_s"])

    def test_leader_entre_deux_gt3(self):
        """L'Hypercar de tête est entre nous : 0 tour de retard pour moi, 1 pour lui, mais 3 s d'écart en vrai."""
        e = Jeu().lire()
        moi, lui = e["classement"][1], e["classement"][2]
        self.assertNotEqual(moi["tours_derriere_leader"], lui["tours_derriere_leader"])
        s, tours = ecarts.ecart(moi, lui)
        self.assertAlmostEqual(s, 3.0, places=2)
        self.assertEqual(tours, 0)
        s, _ = ecarts.ecart(lui, moi)
        self.assertAlmostEqual(s, -3.0, places=2)

    def test_ligne_entre_les_deux(self):
        lui = ("GT3", "Team WRT #31", "BMW M4 LMGT3", 10, 4950.0, 99.0)
        moi = ("GT3", "Iron Lynx #63", "Mercedes-AMG LMGT3", 11, 50.0, 1.0)
        self.assertAlmostEqual(Jeu((HYPER, moi, lui)).lire()["joueur"]["ecart_derriere_meme_classe_s"], 2.0, places=2)

    def test_un_vrai_tour(self):
        lui = ("GT3", "Team WRT #31", "BMW M4 LMGT3", 9, 950.0, 19.0)
        j = Jeu((HYPER, MOI, lui))
        s = SuiviCourse(j)
        s.ingerer(j.lire())
        self.assertIsNone(j.lire()["joueur"]["ecart_derriere_meme_classe_s"])
        self.assertEqual("2 tours.", reponses_rapides.repondre("Quel est l'écart derrière ?", s))

    def test_grille(self):
        """Avant la ligne, une voiture est « au bout du tour 0 » : elle ne doit pas passer pour en avance d'un tour."""
        a = ("GT3", "A #1", "BMW M4 LMGT3", 0, 20.0, 1.0)
        b = ("GT3", "B #2", "BMW M4 LMGT3", 0, 4990.0, 0.0)
        s, tours = ecarts.ecart(*Jeu((a, b), joueur=0).lire()["classement"])
        self.assertEqual(tours, 0)
        self.assertGreater(s, 0)
        self.assertLess(s, 3)

    def test_qualification(self):
        j = Jeu(session=5)
        s = SuiviCourse(j)
        s.ingerer(j.lire())
        self.assertNotIn("échappements", lecture.bloc(s))
        r = s.analyse()["rivaux"]["classe"][0]
        self.assertIsNone(r["ecart_s"])
        self.assertEqual(r["ecart_meilleur_tour_s"], 1.0)


class TestRivaux(unittest.TestCase):
    def test_energie_non_transmise(self):
        j = Jeu()
        j.m.telemetry.telemInfo[2].mVirtualEnergy = 0.0
        s = SuiviCourse(j)
        s.ingerer(j.lire())
        v = s.voitures[3]
        v.conso.append({"num": 11, "conso_l": 3.0, "conso_pct": 3.0})
        f = muret.fiche_rival(s, s.dernier["classement"][2])
        self.assertNotIn("autonomie_tours", f)
        self.assertIsNone(f["litres"])

    def test_usure_figee_n_est_pas_un_double_relais(self):
        j = Jeu()
        s = SuiviCourse(j)
        s.ingerer(j.lire())
        v, l = s.voitures[3], dict(s.dernier["classement"][2])
        for et, stands in ((0, True), (30, True), (40, False)):
            muret.suivre_arret(v, {**l, "aux_stands": stands, "vitesse_kmh": 0}, et)
        self.assertIsNone(v.arrets_mesures[-1]["pneus"])
        f = muret.fiche_rival(s, l)
        self.assertNotIn("pneus_doubles", f)
        self.assertNotIn("tours_sur_pneus", f)
        self.assertNotIn("usure_pneus_min_pct", f)

    def test_appli_lancee_en_pleine_course(self):
        j = Jeu()
        j.m.scoring.vehScoringInfo[2].mNumPitstops = 1
        s = SuiviCourse(j)
        s.ingerer(j.lire())
        self.assertNotIn("tours_depuis_arret", s.analyse()["rivaux"]["classe"][0])
        self.assertIn("au moins 0 tours", contexte.construire_contexte(s, None))


class TestMeteo(unittest.TestCase):
    def test_blocs_de_vingt_pour_cent(self):
        noeud = {"WNV_SKY": {"currentValue": 0}, "WNV_TEMPERATURE": {"currentValue": 20}, "WNV_RAIN_CHANCE": {"currentValue": 0}}
        pluie = {**noeud, "WNV_RAIN_CHANCE": {"currentValue": 90}}
        prev = api_rest.lire_previsions({"RACE": {"START": noeud, "NODE_25": pluie, "NODE_50": noeud, "NODE_75": pluie,
                                                  "FINISH": noeud}}, "course 1")
        j = Jeu()
        e = j.lire()                         # 1000 s écoulées sur 5000 : le bloc 20-40 % commence
        e["meteo"]["previsions"] = prev
        s = SuiviCourse(j)
        s.ingerer(e)
        p = s.analyse()["meteo"]["previsions"]
        self.assertEqual([x["dans_s"] for x in p], [-1000, 0, 1000, 2000, 3000])
        self.assertTrue(p[0]["fini"])
        self.assertTrue(p[1]["en_cours"])
        self.assertIn("d'un moment à l'autre", lecture.bloc(s))


class TestMenuStands(unittest.TestCase):
    def test_niveau_calcule_a_l_arrivee_au_stand(self):
        """20 % à mi-tour, 6 % par tour : 17 % en arrivant au stand ; 8 tours à remettre = régler 65 %, pas 48."""
        j = Jeu()
        j.m.scoring.vehScoringInfo[1].mLapDist = L / 2
        s = SuiviCourse(j)
        s.ingerer(j.lire())
        cb = {"fraction_tour": 0.5, "conso_ve_moy": 6.0, "ve_pct": 20.0, "conso_moy": None, "litres": None}
        plan = {"arret": {"remettre_tours": 8, "plein": False, "pneus": True, "dans_tours": 0},
                "arrets": [{"dans_tours": 0, "remettre_tours": 8, "plein": False, "pneus": True},
                           {"dans_tours": 7, "remettre_tours": 3, "plein": False, "pneus": True}]}
        with mock.patch.object(s, "analyse_strategie", lambda: {"tours_avant_arrivee": 11.5, "tours_par_relais_plein": 16}), \
                mock.patch.object(s, "analyse_carburant", lambda: cb), \
                mock.patch.object(s, "analyse_rythme", lambda: {"moyenne_3": 100.0, "tendance_relais_s_par_tour": None}), \
                mock.patch.object(s, "autonomie_precise", lambda: 3.3), \
                mock.patch.object(plan_course, "optimiser", lambda *a: plan):
            a = plan_course._analyse(s)["arrets"]
        self.assertEqual([x["niveau_energie_pct"] for x in a], [65, 41])   # 65 - 7 tours x 6 = 23, + 18

    def test_niveau_et_non_ajout(self):
        a = {"plein": False, "energie_pct": 62, "niveau_energie_pct": 70, "essence_l": 40, "pneus": True}
        self.assertEqual(plan_course.quoi_faire(a), "règle l'énergie à 70 pour cent, pneus neufs")
        a = {"plein": False, "essence_l": 40, "niveau_essence_l": 47, "pneus": False}
        self.assertEqual(plan_course.quoi_faire(a), "règle l'essence à 47 litres, garde les pneus")


if __name__ == "__main__":
    unittest.main()
