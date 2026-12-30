"""Autodiagnostic : il dit « bien lu » quand c'est vrai, et trouve les lectures décalées, vides ou figées.

Les pannes sont mises dans une vraie structure de mémoire partagée, puis lues par le vrai lecteur."""

import ctypes
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from ingenieur import config, fenetre
from ingenieur.simulateur import SimulateurCourse
from telemetrie import structures as S
from telemetrie.autodiagnostic import Autodiagnostic, Controle
from tests.test_fenetre import FauxVolant
from tests.test_lecture_jeu import GT3, HYPER, MOI, Jeu

V = 50.0    # m/s


def jeu_qui_roule(**options):
    j = Jeu(**options)
    i = j.m.scoring.scoringInfo
    i.mAmbientTemp, i.mTrackTemp = 21.0, 30.0
    for x in j.m.telemetry.telemInfo[:i.mNumVehicles]:
        x.mLocalVel.z, x.mEngineRPM, x.mGear, x.mEngineWaterTemp, x.mEngineOilTemp = -V, 7000.0, 4, 85.0, 95.0
    return j


def rouler(jeu, n=50, dt=0.2, panne=None, controle=None):
    c = controle or Controle()
    for k in range(n):
        for v in jeu.m.scoring.vehScoringInfo[:jeu.m.scoring.scoringInfo.mNumVehicles]:
            v.mLapDist = (v.mLapDist + V * dt) % 5000.0
            v.mTimeIntoLap += dt
        if panne:
            panne(jeu, k)
        c.noter(jeu.avancer(dt))
    return c


def etats(c):
    return {l["cle"]: l["etat"] for l in c.bilan()["lignes"]}


class TestControle(unittest.TestCase):
    def test_tout_va_bien(self):
        c = rouler(jeu_qui_roule())
        e = etats(c)
        self.assertEqual((c.bilan()["etat"], c.bilan()["phrase"]), ("ok", "La télémétrie est bien lue."), c.bilan())
        self.assertEqual(e.pop("garage"), "absent")     # l'API web du jeu n'est pas là : ce n'est pas une panne
        self.assertEqual(set(e.values()), {"ok"}, e)

    def test_chaque_panne_est_nommee(self):
        def pneus_vides(j, k):
            for r in j.moi.mWheels:
                for x in range(3):
                    r.mTemperature[x] = 0.0

        def freins(j, k):
            for r in j.moi.mWheels:
                r.mBrakeTemp = 5000.0

        def sans_energie(j, k):
            j.moi.mVirtualEnergy = 0.0

        def places(j, k):
            j.m.scoring.vehScoringInfo[2].mPlace = 1

        def vitesse(j, k):
            j.moi.mLocalVel.z = -V / 3.6    # des km/h pris pour des m/s

        def essence(j, k):
            j.moi.mFuel = float("nan")

        def chrono(j, k):
            j.m.scoring.vehScoringInfo[1].mLastLapTime = 2.0

        def meteo(j, k):
            j.m.scoring.scoringInfo.mTrackTemp = 303.15     # kelvins

        for cle, panne in (("pneus", pneus_vides), ("freins", freins), ("energie", sans_energie),
                           ("classement", places), ("position", vitesse), ("essence", essence), ("chronos", chrono),
                           ("meteo", meteo)):
            with self.subTest(cle):
                c = rouler(jeu_qui_roule(), n=150, panne=panne)
                self.assertEqual([k for k, v in etats(c).items() if v == "souci"], [cle], c.bilan())
                self.assertEqual(c.bilan()["etat"], "souci")

    def test_memoire_decalee_par_une_mise_a_jour(self):
        """Le jeu ajoute 8 octets au début de la télémétrie : le lecteur lit tout à côté."""
        jeu = jeu_qui_roule()
        vraie = jeu.m
        debut = S.MemoireLMU.telemetry.offset + S.DonneesTelemetrie.telemInfo.offset + S.TelemetrieVehicule.mPos.offset

        def lire_decale():
            brut = bytearray(bytes(vraie))
            taille = ctypes.sizeof(S.TelemetrieVehicule)
            for k in range(3):
                a, b = debut + k * taille, debut + k * taille + taille - S.TelemetrieVehicule.mPos.offset
                brut[a:b] = bytes(8) + brut[a:b - 8]
            return S.MemoireLMU.from_buffer_copy(brut)

        with mock.patch.object(jeu, "_copie", lire_decale):
            c = rouler(jeu)
        self.assertEqual(c.bilan()["etat"], "souci")
        self.assertGreaterEqual(sum(v == "souci" for v in etats(c).values()), 3, c.bilan())

    def test_une_valeur_folle_isolee_n_est_pas_une_panne(self):
        def hoquet(j, k):
            j.m.scoring.scoringInfo.mTrackTemp = 900.0 if k == 48 else 30.0

        self.assertEqual(etats(rouler(jeu_qui_roule(), panne=hoquet))["meteo"], "ok")

    def test_a_l_arret_il_attend_au_lieu_d_accuser(self):
        j = jeu_qui_roule()
        j.moi.mLocalVel.z = 0.0
        j.m.scoring.vehScoringInfo[1].mLastLapTime = j.m.scoring.vehScoringInfo[1].mBestLapTime = -1.0
        c = Controle()
        for _ in range(30):
            c.noter(j.avancer(0.2))
        e = etats(c)
        self.assertEqual((e["position"], e["chronos"], e["pneus"]), ("attente", "attente", "ok"))
        self.assertEqual(c.bilan()["etat"], "attente")
        self.assertFalse(c.complet())

    def test_jeu_fige_ne_prouve_rien(self):
        j, c = jeu_qui_roule(), Controle()
        for _ in range(30):
            c.noter(j.lire())
        self.assertEqual((c.bilan()["etat"], c.bilan()["lignes"]), ("attente", []))

    def test_lmp2_sans_energie_et_essais_sans_ecarts(self):
        lmp2 = ("LMP2", "United Autosports #22", "Oreca 07", 11, 1100.0, 22.0)
        j = jeu_qui_roule(voitures=(HYPER, lmp2, GT3), session=1)
        j.moi.mVirtualEnergy = 0.0
        e = etats(rouler(j))
        self.assertEqual((e["energie"], e["ecarts"]), ("absent", "attente"))

    def test_passage_de_la_ligne(self):
        j = jeu_qui_roule()
        for v in j.m.scoring.vehScoringInfo[:3]:
            v.mLapDist += 3700.0
        self.assertEqual(etats(rouler(j, n=150))["position"], "ok")

    def test_fausse_course(self):
        sim, c = SimulateurCourse(graine=3), Controle(simulation=True)
        sim.avance_rapide()
        for _ in range(400):
            sim._pas(0.2)
            c.noter(sim.lire(avancer=False))
            if c.complet():
                break
        self.assertEqual(c.bilan()["etat"], "ok", c.bilan())


class TestDansLaFenetre(unittest.TestCase):
    def attendre(self, condition):
        fin = time.monotonic() + 10
        while not condition() and time.monotonic() < fin:
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_il_s_arrete_seul_et_ferme_sa_lecture(self):
        j = jeu_qui_roule()
        lire, fermetures = j.lire, []

        def avancer():
            for v in j.m.scoring.vehScoringInfo[:3]:
                v.mLapDist += V * 0.2
            j.m.scoring.scoringInfo.mCurrentET += 0.2
            return lire()

        j.lire, j.fermer = avancer, lambda: fermetures.append(1)
        a = Autodiagnostic(lambda: j, lambda: "", periode_s=0.001)
        a.start()
        a.join(10)
        self.assertEqual((a.bilan()["etat"], a.bilan()["en_cours"], fermetures), ("ok", False, [1]))

    def test_jeu_absent_puis_lecture_impossible(self):
        muet = mock.Mock(simulation=False, **{"lire.return_value": {"connecte": False}})
        a = Autodiagnostic(lambda: muet, lambda: "Le Mans Ultimate n'est pas lancé.")
        a.start()
        self.attendre(lambda: "pas lancé" in a.bilan()["phrase"])
        a.arreter()
        a.join(5)
        self.assertFalse(a.is_alive())
        casse = Autodiagnostic(mock.Mock(side_effect=OSError("accès refusé")), lambda: "")
        casse.start()
        self.attendre(lambda: casse.bilan()["etat"] == "souci")
        self.assertIn("accès refusé", casse.bilan()["phrase"])
        casse.arreter()

    def test_bouton_du_panneau(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        with mock.patch.object(config, "FICHIER", Path(dossier.name) / "config.ini"):
            pont = fenetre.Pont("test", FauxVolant())
            pont._cfg["telemetrie"]["source"] = "lmu"
            self.assertIn(["controler", "Vérifier la télémétrie"], pont.panneau("jeu")["boutons"])
            muet = mock.Mock(simulation=False, **{"lire.return_value": {"connecte": False}})
            with mock.patch("telemetrie.lecteur_lmu.SourceLMU", return_value=muet):
                self.assertIsNone(pont.agir("jeu", "controler"))
                self.attendre(lambda: muet.lire.called)
            self.assertTrue(pont.etat()["controle"]["en_cours"])
            self.assertIn("ne_plus_controler", [b[0] for b in pont.panneau("jeu")["boutons"]])
            pont.agir("jeu", "ne_plus_controler")
            self.assertFalse(pont.etat()["controle"]["en_cours"])
            pont.agir("jeu", "source", "simulation")
            self.assertIsNone(pont.etat()["controle"])


if __name__ == "__main__":
    unittest.main()
