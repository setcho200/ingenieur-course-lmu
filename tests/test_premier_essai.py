"""Ce que le premier essai dans LMU (Indianapolis, essais libres, 30 déc. 2026) a montré de faux ne doit pas revenir."""

import copy
import os
import unittest
from unittest import mock

from ingenieur import affichage, lecture, rapport, tableau
from ingenieur.contexte import construire_contexte
from ingenieur.simulateur import SimulateurCourse
from telemetrie import autodiagnostic, circuits, strategie
from telemetrie.suivi import SuiviCourse


class PremierEssai(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = SimulateurCourse(graine=3, debut_s=3600)
        cls.suivi = SuiviCourse(source)
        source.avance_rapide(cls.suivi.ingerer)
        cls.etat = copy.deepcopy(cls.suivi.dernier)

    def avec(self, **pneus):
        e = copy.deepcopy(self.etat)
        for p in e["pneus"].values():
            p.update(pneus)
        s = copy.copy(self.suivi)
        s.dernier, s._memo = e, {}
        return s

    def test_capteurs_a_zero_au_garage(self):
        s = self.avec(temp_surface_c=[0.0, 0.0, 0.0], temp_moy_c=0.0, temp_interne_c=0.0, pression_kpa=0.0, creve=False)
        s.dernier["voiture"].update(temp_eau_c=0.0, temp_huile_c=0.0)
        self.assertEqual(autodiagnostic._pneus(s.dernier)[0], "souci")      # en piste, ce serait une vraie erreur
        for l in s.dernier["classement"]:
            l["au_garage"] = l["est_joueur"]
        self.assertIsNone(autodiagnostic._pneus(s.dernier))
        self.assertIsNone(autodiagnostic._voiture(s.dernier))
        self.assertIsNone(s.analyse_pneus()["roues"]["AVG"]["temp_int_centre_ext"])
        self.assertIsNone(s.analyse_pneus()["roues"]["AVG"]["pression_kpa"])

    def test_pneus_juges_sur_le_coeur_pas_la_surface(self):
        roue = self.avec(temp_surface_c=[60, 62, 58], temp_moy_c=60.0, temp_interne_c=88.0, temp_optimale_c=92.0).analyse_pneus()["roues"]["AVG"]
        self.assertNotIn("ecart_optimum", roue)
        roue = self.avec(temp_surface_c=[60, 62, 58], temp_moy_c=60.0, temp_interne_c=70.0, temp_optimale_c=92.0).analyse_pneus()["roues"]["AVG"]
        self.assertEqual(roue["ecart_optimum"], -22)

    def test_freins_gt3_normaux_a_830(self):
        e = {"joueur": {"classe": "GT3"}}
        self.assertEqual(lecture._freins({"freins": {"dernier_av": 830}}, e)[1], 0)
        self.assertEqual(lecture._freins({"freins": {"dernier_av": 1050}}, e)[1], 2)

    def test_pas_d_undercut_en_essais(self):
        s = self.avec()
        s.dernier["session"]["est_course"] = False
        self.assertEqual(strategie.undercut(s, 30, {"s_par_tour": 0.2}), [])
        self.assertEqual(strategie.projection_arrivee(s), [])
        self.assertNotIn("arrivée estimée", construire_contexte(s, "", agent="strategie"))

    def test_sortie_du_garage_n_est_pas_un_arret(self):
        self.assertEqual(tableau._arrets({"arrets": [{"tour": 0, "garage": True}, {"tour": 9, "garage": False}]}),
                         [{"tour": 9, "garage": False}])

    def test_deux_virages_colles(self):
        c = circuits._le("virages 12 et 13")
        self.assertEqual(c, "les virages 12 et 13")

    def test_pneu_creve_a_l_ecran(self):
        lu = {"position": None, "tour": None, "dernier": None, "meilleur": None, "essence_l": None, "energie_pct": None, "piste_c": None,
              "gomme_pct": [94.3, 0, 93.7, 93.4], "voitures": []}
        t = {"Pneus": "Pneus\n94 %177 kPa\nCrevé0 kPa\n94 %176 kPa\n93 %173 kPa\n0 %\n50 %"}
        r = affichage.verifier([{"genre": "affiche", "quand": "x", "lu": lu, "tuiles": t}])
        self.assertEqual((r["Gomme restante"]["n"], r["Gomme restante"]["faux"]), (4, []))

    def test_nom_windows_au_milieu_d_un_nom(self):
        with mock.patch.dict(os.environ, {"USERNAME": "Mart"}):
            self.assertEqual(rapport.masquer(r"Martin, C:\Users\mart\x"), r"Martin, C:\Users\<utilisateur>\x")


if __name__ == "__main__":
    unittest.main()
