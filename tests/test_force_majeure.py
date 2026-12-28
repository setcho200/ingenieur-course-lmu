"""Force majeure (telemetrie/force_majeure.py) : python -m unittest tests.test_force_majeure"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import contexte  # noqa: E402
from ingenieur.cadence import Cadence  # noqa: E402
from ingenieur.reponses_rapides import repondre  # noqa: E402
from ingenieur.simulateur import SimulateurCourse  # noqa: E402
from telemetrie.force_majeure import duree_orale  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402

PAS = 0.5
NOS_ANNONCES = ("degats", "arret")


class Course:
    """Une course simulée, juste après un arrêt au stand (relais neuf), qu'on fait avancer à la main."""

    def __init__(self, tours=17):
        self.sim = sim = SimulateurCourse(graine=6, debut_s=0)
        sim.voitures = [v for v in sim.voitures if v.classe == "Hypercar"]
        sim._mods_coach = lambda: {}
        sim.rng.random = lambda: 0.5                  # ni petit contact, ni jaune, ni faute au hasard
        self.suivi = SuiviCourse(sim)
        self.retouche = None
        self.dit = []
        while sim.moi.tours < tours:
            self.avancer(PAS)
        self.dit.clear()

    def avancer(self, duree):
        fin = self.sim.et + duree
        while self.sim.et < fin - 1e-6:
            self.sim._pas(PAS)
            e = self.sim.lire(avancer=False)
            if self.retouche:
                self.retouche(e)
            self.suivi.ingerer(e)
            while (a := self.suivi.prendre_alerte(3, details=True)):
                self.dit.append(a)

    def nous(self):
        return [t for _, c, t in self.dit if c in NOS_ANNONCES]

    def box(self):
        self.sim.moi.va_aux_stands = True


class TestResterEnPiste(unittest.TestCase):
    def test_perte_mesuree_puis_decision(self):
        c = Course()
        c.avancer(20)
        c.sim.accident(aero=20, perte_s=2.0, reparation_s=40)
        c.avancer(10)
        self.assertEqual(c.nous(), ["Aéro touché. Reste en piste, je mesure la perte."])
        self.assertIn("ne pas en inventer", contexte.construire_contexte(c.suivi, "ça va la voiture ?"))
        self.assertEqual(repondre("Je reste en piste.", c.suivi), "OK, je mesure la perte.")
        self.assertEqual(repondre("Je perds combien au tour ?", c.suivi), "Je mesure encore.")
        c.avancer(260)
        self.assertAlmostEqual(c.suivi.urgence.perte_par_tour, 2.0, delta=0.8)
        self.assertEqual(len(c.nous()), 2)             # un constat, un verdict, et c'est tout
        self.assertRegex(c.nous()[1], r"^Tu perds .* au tour\. (On répare à l'arrêt, dans \d+ tours?|Box ce tour, on répare)\.$")
        self.assertRegex(repondre("Je perds combien au tour ?", c.suivi), "secondes? .*au tour|secondes au tour|seconde")
        self.assertEqual(repondre("Je rentre ou je reste ?", c.suivi), c.suivi.urgence.phrase_decision(c.suivi.urgence.calculer()))
        self.assertIn("FORCE MAJEURE", contexte.construire_contexte(c.suivi, "ça va la voiture ?"))
        n = len(c.nous())
        c.avancer(420)                                 # deux tours de plus : rien de neuf, rien à dire
        self.assertEqual(len(c.nous()), n)
        self.assertIsNone(c.suivi.urgence.erreur)

    def test_grosse_perte_fait_rentrer(self):
        c = Course()
        c.sim.accident(aero=45, perte_s=12.0, reparation_s=40)
        c.avancer(200)
        self.assertRegex(c.nous()[-1], r"^Tu perds 1\d secondes au tour\. Box ")
        self.assertEqual(c.dit[-1][0] if c.dit[-1][1] == "arret" else 1, 1)

    def test_petit_contact_sans_consequence_reste_muet(self):
        c = Course()
        c.sim.accident(aero=4, perte_s=0.0, reparation_s=3, force=4000)
        c.avancer(450)
        self.assertEqual(c.nous(), [])

    def test_gros_choc_sans_casse(self):
        c = Course()
        c.sim.accident(aero=0, perte_s=0.0, reparation_s=0)
        c.avancer(300)
        self.assertEqual(c.nous(), ["Rien de cassé."])
        self.assertFalse(c.suivi.urgence.active)

    def test_accident_au_premier_tour(self):
        """Aucun tour de référence : on ne promet pas une mesure impossible."""
        c = Course(tours=0)
        c.avancer(60)
        c.sim.accident(aero=30, perte_s=3.0)
        c.avancer(300)
        self.assertEqual(c.nous()[0], "Aéro touché. Dis-moi si elle reste conduisible.")
        self.assertIsNone(c.suivi.urgence.erreur)


    def test_reference_gardee_quand_plus_aucun_tour_propre(self):
        """Choc juste après un arrêt : les tours récents ne sont pas propres, et ceux d'après sont déjà abîmés."""
        c = Course()
        while not c.sim.moi.aux_stands:         # jusqu'au prochain arrêt
            c.box()
            c.avancer(5)
        c.avancer(150)
        c.sim.accident(aero=20, perte_s=9.0, reparation_s=60)
        c.avancer(120)
        c.sim.carrosserie["arrière"] = 1        # un petit contact de plus
        c.avancer(330)
        self.assertAlmostEqual(c.suivi.urgence.perte_par_tour, 9.0, delta=2.0)


class TestBox(unittest.TestCase):
    def test_bouton_box_apres_un_choc(self):
        c = Course()
        c.sim.accident(aero=20, perte_s=2.0, reparation_s=40)
        c.avancer(10)
        c.box()
        c.avancer(1)
        texte = c.nous()[-1]
        self.assertRegex(texte, r"^Reçu\. .*on répare\. \d+ secondes, tu ressors P\d+\.$")
        self.assertLessEqual(len(texte.split()), 20)
        attendu = c.suivi.urgence.arret_maintenant()
        self.assertGreaterEqual(attendu["perte_s"], 40)
        n = len(c.dit)
        c.avancer(330)                                 # pendant l'arrêt et après : plus de « box », rien à répéter
        self.assertFalse([t for _, _, t in c.dit[n:] if "Box" in t or "répar" in t])
        self.assertFalse(c.suivi.urgence.active)

    def test_bouton_annule_puis_rappuye(self):
        c = Course()
        c.box()
        c.avancer(1)
        self.assertEqual(len(c.nous()), 1)
        c.sim.moi.va_aux_stands = False
        c.avancer(2)
        self.assertFalse(c.suivi.urgence.arret_demande)
        self.assertEqual(len(c.nous()), 1)

    def test_a_la_voix(self):
        c = Course()
        for phrase in ("Box.", "Je rentre ce tour", "ok je rentre aux stands."):
            self.assertRegex(repondre(phrase, c.suivi), r"^Reçu\.")
        self.assertNotRegex(repondre("Je rentre", c.suivi), "ein|neufs|énergie")    # l'arrêt vient d'être détaillé
        for phrase in ("Je rentre ?", "Je reste dehors", "je rentre dans la Porsche", "si je rentre je perds combien de places ?"):
            self.assertIsNone(repondre(phrase, c.suivi), phrase)       # rien d'anormal : c'est à l'IA de répondre

    def test_reparation_inconnue_ou_decochee(self):
        c = Course()

        def sans_duree(e):
            e["degats"]["reparation_estimee_s"] = 0.0      # réparation décochée dans le menu
            e["carburant"]["menu_stands"] = {"damage": "Do Not Repair"}
        c.retouche = sans_duree
        c.sim.accident(aero=30, perte_s=2.0)
        c.avancer(10)
        texte = c.suivi.urgence.reponse_box()
        self.assertIn("Coche la réparation.", texte)
        self.assertIn("plus la réparation", texte)
        self.assertNotIn("P", texte.split("secondes")[1])   # pas de place inventée

    def test_la_reparation_ne_gonfle_pas_un_arret_normal(self):
        c = Course(tours=3)
        from telemetrie import plan_course
        avant = plan_course.cout_arret(c.suivi)
        c.suivi.dernier["carburant"]["arret_estime_s"] += 100
        c.suivi.dernier["degats"]["reparation_estimee_s"] = 100
        self.assertEqual(plan_course.cout_arret(c.suivi)["plein_s"], avant["plein_s"])


class TestCausesImmediates(unittest.TestCase):
    def test_crevaison(self):
        c = Course()
        c.sim.accident(aero=12, perte_s=8, reparation_s=30, creve=["AVG"])
        c.avancer(15)
        self.assertEqual(c.nous(), ["Crevaison avant gauche. Roule doucement, box."])
        self.assertEqual(c.dit[0][0], 1)
        self.assertEqual(repondre("Je rentre ?", c.suivi), "Box maintenant.")
        self.assertIn("pneus neufs", c.suivi.urgence.arret_maintenant()["quoi"])

    def test_pression_nulle_un_instant(self):
        c = Course()
        c.retouche = lambda e: e["degats"].update(crevaisons=["ARD"])
        c.avancer(PAS)
        c.retouche = None
        c.avancer(5)
        self.assertEqual(c.nous(), [])

    def test_pluie_au_seuil(self):
        c = Course()
        c.retouche = lambda e: e["meteo"].update(humidite_piste_moy_pct=12)
        c.avancer(40)
        self.assertEqual(c.nous(), ["Piste trop mouillée. Box, pneus pluie."])
        c.box()
        c.avancer(1)
        self.assertIn("pneus pluie", c.nous()[-1])


class TestRadio(unittest.TestCase):
    def test_le_reste_se_tait_pendant_l_urgence(self):
        c = Course()
        c.box()
        c.avancer(1)
        cadence = Cadence(c.suivi)
        cadence.ajouter(3, "rivaux", "Ça revient derrière.")
        cadence.ajouter(1, "drapeau", "Voiture arrêtée devant.")
        self.assertEqual(cadence.prochaine(3)[2], "Voiture arrêtée devant.")
        self.assertIsNone(cadence.prochaine(3))

    def test_une_annonce_d_urgence_remplace_la_precedente(self):
        c = Course()
        cadence = Cadence(c.suivi)
        cadence.ajouter(2, "degats", "Aéro touché. Reste en piste, je mesure la perte.")
        c.suivi._alerte(("x",), 1, "arret", "Reçu. Plein.")
        self.assertEqual(cadence.prochaine(3)[2], "Reçu. Plein.")
        self.assertIsNone(cadence.prochaine(3))

    def test_une_erreur_ne_coupe_pas_le_suivi(self):
        c = Course(tours=2)
        with mock.patch.object(c.suivi.urgence, "_suivre_dommages", side_effect=ValueError("illisible")):
            c.avancer(5)
        self.assertIn("illisible", c.suivi.urgence.erreur)
        c.avancer(1)
        self.assertIsNone(c.suivi.urgence.erreur)

    def test_donnees_absentes(self):
        """Sans l'API web du jeu : ni aéro, ni suspension, ni durée de réparation."""
        c = Course()

        def sans_api(e):
            for cle in ("aero_degats_pct", "suspension_degats_pct", "reparation_estimee_s"):
                e["degats"].pop(cle)
            e["carburant"].pop("arret_estime_s")
        c.retouche = sans_api
        c.sim.accident(aero=20, perte_s=3.0)
        c.avancer(300)
        self.assertIsNone(c.suivi.urgence.erreur)
        self.assertEqual(c.nous()[0], "Carrosserie touchée. Reste en piste, je mesure la perte.")
        self.assertRegex(c.nous()[1], r"^Tu perds")

    def test_durees_dites(self):
        for s, attendu in ((0.04, "1 dixième"), (0.83, "8 dixièmes"), (0.97, "1 seconde"), (1.4, "1 seconde et demie"),
                           (2.9, "3 secondes"), (7.6, "8 secondes")):
            self.assertEqual(duree_orale(s), attendu)


if __name__ == "__main__":
    unittest.main()
