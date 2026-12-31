"""Tests de la télémétrie rangée : carte des circuits, moyennes sur N tours, vitesses de pointe,
session et enjeux, météo, paquets par thème et analyse continue (veille).

Lancement : python -m unittest discover tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur import lecture, pretraitement  # noqa: E402
from ingenieur.contexte import construire_contexte  # noqa: E402
from ingenieur.veille import NIVEAUX, Veille, estimation, lire_reponse  # noqa: E402
from telemetrie.circuits import CarteCircuit, aligner, trouver_circuit  # noqa: E402
from telemetrie.themes import Changements, paquets, resume_affichage  # noqa: E402
from tests.test_suivi import course  # noqa: E402


class TestCircuits(unittest.TestCase):
    def test_trouver(self):
        self.assertEqual(trouver_circuit("Circuit de la Sarthe"), "le_mans")
        self.assertEqual(trouver_circuit("Circuit de Spa-Francorchamps"), "spa")
        self.assertEqual(trouver_circuit("Autódromo Internacional do Algarve"), "portimao")
        self.assertEqual(trouver_circuit("Losail International Circuit"), "lusail")
        self.assertIsNone(trouver_circuit("Nordschleife"))

    def test_aligner_respecte_l_ordre(self):
        refs = [100, 500, 900, 1300]
        # un virage en trop (700) et un virage de référence non détecté (1300)
        self.assertEqual(aligner([120, 480, 700, 930], refs, 1500, tolerance=0.06), [0, 1, None, 2])

    def test_carte_sans_reference(self):
        c = CarteCircuit("Circuit inconnu", 3000)
        self.assertEqual(c.virages, [])
        c.recaler([(100, 400, 300, 90), (800, 1200, 1000, 120)])
        self.assertEqual([v["nom"] for v in c.virages], ["1er freinage", "2e freinage"])

    def test_enregistrement(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            c = CarteCircuit("Circuit de la Sarthe", 13626, d)
            c.recaler([(800, 1300, 1050, 95), (9600, 10200, 9900, 120), (10200, 11000, 10450, 70)])
            c.noter_secteur(1, 2, 4560)
            c2 = CarteCircuit("Circuit de la Sarthe", 13626, d)
            self.assertTrue(c2.recale)
            self.assertEqual([v["nom"] for v in c2.virages], ["chicane Dunlop", "Indianapolis", "Arnage"])
            self.assertEqual(c2.bornes_secteurs[0], 4560)


class TestTelemetrieRangee(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim, cls.suivi = course(minutes_en_plus=10)
        cls.a = cls.suivi.analyse()

    def test_virages_nommes(self):
        noms = [v["nom"] for v in self.suivi.carte.virages]
        for nom in ("Tertre Rouge", "Mulsanne", "Indianapolis", "Arnage", "chicane Ford"):
            self.assertIn(nom, noms)
        self.assertEqual(self.suivi.carte.situer(10400), "dans le virage 15, Arnage")
        self.assertIn("Hunaudières", self.suivi.carte.situer(3000))
        self.assertTrue(all(b is not None for b in self.suivi.carte.bornes_secteurs))

    def test_plus_de_kilometres(self):
        texte = construire_contexte(self.suivi)
        self.assertNotIn("km dans le tour", texte)
        self.assertNotIn("(km ", texte)
        self.assertIn("Mulsanne", texte)
        self.assertTrue(texte.startswith("SESSION : Course"))
        bref = construire_contexte(self.suivi, "Comment vont mes pneus ?")
        self.assertTrue(bref.startswith("SESSION : Course."))

    def test_moyennes(self):
        m = self.a["moyennes"]
        self.assertEqual(m[5]["nb"], 5)
        self.assertAlmostEqual(m[5]["conso_l"], 6.3, delta=0.3)
        self.assertAlmostEqual(m[5]["temps"], 211, delta=3)
        self.assertEqual(len(m[5]["secteurs"]), 3)
        self.assertLessEqual(m[10]["nb"], 10)
        self.assertIn("5 tours :", construire_contexte(self.suivi))
        autre = next(v for v in self.suivi.voitures.values() if v.id != self.suivi.dernier["joueur"]["_id"])
        self.assertGreater(self.suivi.moyenne_tours(5, autre.id)["nb"], 0)

    def test_vitesses_de_pointe(self):
        v = self.a["vitesses"]
        self.assertGreater(v["moi"]["meilleure"], 250)
        self.assertTrue(v["voisins"])
        self.assertIn("classe", v)
        self.assertIn("VITESSE DE POINTE", construire_contexte(self.suivi, "Quelle est ma vitesse de pointe ?"))

    def test_session_et_enjeux(self):
        self.assertEqual(self.a["session"]["categorie"], "course")
        sauvegarde = self.suivi.dernier["session"]["type"]
        try:
            self.suivi.dernier["session"]["type"] = "qualification 1"
            self.suivi._memo = {}
            se = self.suivi.analyse_session()
            self.assertEqual(se["categorie"], "qualification")
            self.assertIn("un tour parfait", se["enjeux"])
            self.assertIsNotNone(se.get("tours_encore_possibles"))
        finally:
            self.suivi.dernier["session"]["type"] = sauvegarde
            self.suivi._memo = {}

    def test_meteo_pneus_pluie(self):
        m = self.suivi.dernier["meteo"]
        sauvegarde = m["humidite_piste_moy_pct"]
        try:
            m["humidite_piste_moy_pct"] = 6
            mt = self.suivi.analyse_meteo()
            self.assertTrue(mt["pneus_pluie_conseilles"])
            self.assertIn("pneus pluie sont plus rapides", mt["avis_pneus"])
            self.assertFalse(self.suivi.analyse_meteo(seuil_pluie_pct=10)["pneus_pluie_conseilles"])
        finally:
            m["humidite_piste_moy_pct"] = sauvegarde
        prev = self.a["meteo"]["previsions"]
        self.assertTrue(all("dans_s" in p for p in prev))
        meteo = construire_contexte(self.suivi, "il va pleuvoir ?")
        self.assertIn("(de 40 à 60 % de la session)", meteo)
        self.assertRegex(meteo, r"dans 1 h \d\d \(de 40 à 60 %")

    def test_pneus_pluie_deja_montes_et_prevision_fausse(self):
        """31 déc. 2026, essais en ligne : 5 % de pluie, 40 % d'eau, pneus pluie montés, et le jeu annonçait 0 % de risque. L'IA
        disait « les slicks tiennent encore », puis « bruine dans sept minutes » alors qu'il bruinait depuis vingt minutes."""
        s, e = self.suivi, self.suivi.dernier
        garde = {k: dict(e["meteo"]) if k == "meteo" else e["pneus"]["AVG"]["compose"] for k in ("meteo", "compose")}
        historique = list(s.meteo_historique)
        try:
            e["meteo"].update(pluie_pct=5, humidite_piste_moy_pct=40)
            for x in e["meteo"]["previsions"]:
                x["risque_pluie_pct"] = 99 if x["debut"] >= 0.8 else 0
            e["pneus"]["AVG"]["compose"] = "pluie"
            s.meteo_historique.clear()
            s.meteo_historique.extend((s.dernier_et - 30 * i, 5, 40, 19.0) for i in range(5, 0, -1))
            s._memo = {}
            a = s.analyse()
            self.assertEqual(a["meteo"]["pluie_stable_min"], 2)
            self.assertEqual(a["meteo"]["prevision_dementie"], {"risque_annonce_pct": 0})
            _, importance, phrase = lecture._meteo(a, e)
            self.assertEqual(importance, 0)
            self.assertNotIn("slicks", phrase)
            self.assertIn("GARDE LES PNEUS PLUIE", pretraitement.f_pluie(a, e, "")[0])
            t = construire_contexte(s, "la pluie va s'arrêter ?")
            self.assertIn("PRÉVISION DU JEU DÉMENTIE", t)
            self.assertNotIn("99 %", t)
            self.assertNotIn("slicks tiennent", t)
        finally:
            e["meteo"].clear()
            e["meteo"].update(garde["meteo"])
            e["pneus"]["AVG"]["compose"] = garde["compose"]
            s.meteo_historique.clear()
            s.meteo_historique.extend(historique)
            s._memo = {}

    def test_themes(self):
        p = paquets(self.suivi)
        for t in ("session", "piste_meteo", "rythme", "carburant", "pneus", "rivaux", "voiture"):
            self.assertIn(t, p)
        aff = resume_affichage(self.suivi)
        self.assertEqual(aff[0]["theme"], "session")
        self.assertTrue(all(isinstance(x["lignes"], list) and x["titre"] for x in aff))
        ch = Changements()
        nouveaux, sig = ch.nouveaux(self.suivi)
        self.assertIn("carburant", nouveaux)
        ch.marquer(sig, nouveaux)
        self.assertEqual(ch.nouveaux(self.suivi)[0], [])


class FauxIngenieur:
    def __init__(self, reponse):
        self.reponse = reponse
        self.recu = []

    def repondre(self, question, texte, au_fil=None):
        self.recu.append(texte)
        self.dernier_usage = {"input_tokens": 1000, "output_tokens": 12}
        return self.reponse


class TestVeille(unittest.TestCase):
    def test_lire_reponse(self):
        self.assertIsNone(lire_reponse("RAS"))
        self.assertIsNone(lire_reponse("ras."))
        self.assertEqual(lire_reponse("2|La Toyota revient."), (2, "La Toyota revient."))
        self.assertEqual(lire_reponse("1 : Box ce tour."), (1, "Box ce tour."))
        self.assertIsNone(lire_reponse("Je pense que tout va bien."))

    def test_estimation(self):
        self.assertEqual(estimation("arret")["jetons_par_heure"], 0)
        eco, normal, intense = (estimation(n)["jetons_par_heure"] for n in ("eco", "normal", "intense"))
        self.assertLess(eco, normal)
        self.assertLess(normal, intense)

    def test_tour_de_veille(self):
        sim, suivi = course(minutes_en_plus=0)
        ing = FauxIngenieur("2|La Toyota 7 revient de 4 dixièmes par tour.")
        v = Veille(suivi, ing, "normal")
        lu = v.tour_de_veille(NIVEAUX["normal"])
        self.assertEqual(lu[0], 2)
        self.assertIn("CE QUI A CHANGÉ", ing.recu[0])
        self.assertTrue(ing.recu[0].startswith("SESSION : Course."))
        self.assertEqual(len(suivi.notes_veille), 1)
        self.assertEqual(suivi.prendre_alerte(3), "La Toyota 7 revient de 4 dixièmes par tour.")
        self.assertIn("ANALYSE CONTINUE", construire_contexte(suivi))
        # rien de neuf juste après : aucun appel
        self.assertIsNone(v.tour_de_veille(NIVEAUX["normal"]))
        self.assertEqual(v.appels, 1)
        self.assertEqual(v.stats()["jetons"], 1012)


if __name__ == "__main__":
    unittest.main()
