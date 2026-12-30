"""Le texte des tableaux comparé aux valeurs du jeu : une différence se voit, un arrondi n'en est pas une."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ingenieur import affichage, config, fenetre, revue
from ingenieur.simulateur import SimulateurCourse
from telemetrie.suivi import SuiviCourse

LU = {"et": 100, "position": 5, "tour": 13, "dernier": 211.03, "meilleur": 209.966, "essence_l": 9.1, "energie_pct": 7.9,
      "piste_c": 30.3, "pluie_pct": 0, "gomme_pct": [78.2, 81.9, 81.0, 84.4], "course": True,
      "voitures": [{"num": "2", "position": 4, "dernier": 210.8, "arrets": 0, "ecart": -2.1, "moi": False},
                   {"num": "50", "position": 5, "dernier": 211.03, "arrets": 0, "ecart": 0, "moi": True}]}
# copié de la vraie page
TUILES = {
    "bandeau": "Fausse course, 14 h 45, Hypercar\nCircuit des 24 Heures du Mans\nPosition\nP5\nTour, sur 101\n13\nReste\n5 h 15\nDernier tour\n"
               "3:31,0\nMeilleur\n3:30,0\nDevant, n° 2\n2,0 s\nArrêt dans\nCe tour\nÉnergie\n8 %\nPiste\n30 °C",
    "Pneus": "Pneus\n12 tours, medium\nAvant gauche\n78 %170 kPa\n89 93 95 °C, frein 541\nAvant droit\n82 %168 kPa\nArrière gauche\n81 %167 kPa\n"
             "Arrière droit\n84 %165 kPa\n60 %\n80 %\n100 %",
    "Classement": "Classement\nHypercar\nP\tN°\tVoiture\tÉcart\tDernier\tÉnergie\tArrêt dans\tPneus\tArrêts\n"
                  "4\t2\tCadillac V-Series.R\t−2,0\t3:30,8\t8 %\t≈ 1 t\t12 t\t0\n5\t50\tNous\t\t3:31,0\t8 %\t1 t\t12 t\t0"}


def ecran(tuiles=TUILES, lu=LU):
    return {"genre": "affiche", "quand": "2027-01-02 15:00:00", "page": "direct", "lu": lu, "tuiles": tuiles}


class Comparer(unittest.TestCase):
    def faux(self, tuiles=TUILES, lu=LU):
        return {m for m, x in affichage.verifier([ecran(tuiles, lu)]).items() if x["faux"]}

    def test_ecran_juste(self):
        r = affichage.verifier([ecran()])
        self.assertEqual(self.faux(), set())
        self.assertEqual((r["Gomme restante"]["n"], r["Classement : écart"]["n"], r["Dernier tour"]["n"]), (4, 1, 1))

    def test_chaque_erreur_est_vue(self):
        for tuile, avant, apres, mesure in (
                ("bandeau", "P5", "P6", "Position"), ("bandeau", "\n13\n", "\n12\n", "Tour"), ("bandeau", "3:31,0", "3:32,0", "Dernier tour"),
                ("bandeau", "8 %", "n.c.", "Énergie"), ("bandeau", "30 °C", "22 °C", "Température de piste"),
                ("Pneus", "82 %", "18 %", "Gomme restante"), ("Classement", "−2,0", "+2,0", "Classement : écart"),
                ("Classement", "3:30,8", "3:28,8", "Classement : dernier tour"), ("Classement", "4\t2\t", "3\t2\t", "Classement : position"),
                ("Classement", "4\t2\t", "4\t9\t", "Voiture au classement")):
            self.assertEqual(self.faux({**TUILES, tuile: TUILES[tuile].replace(avant, apres)}), {mesure}, mesure)

    def test_essais_colonne_meilleur(self):
        t = {**TUILES, "Classement": "Classement\nP\tN°\tVoiture\tMeilleur\tÉcart\tDernier\tÉnergie\tAutonomie\tPneus\n"
                                     "4\t2\tCadillac\t3:30,100\t+0,134\t3:30,8\t8 %\t≈ 1 t\t12 t\n5\t50\tNous\t3:29,966\t\t3:31,0\t8 %\t1 t\t12 t"}
        r = affichage.verifier([ecran(t, {**LU, "course": False})])
        self.assertFalse([m for m, x in r.items() if x["faux"]])
        self.assertEqual(r["Classement : dernier tour"]["n"], 2)
        self.assertNotIn("Classement : arrêts", r)

    def test_non_connu_des_deux_cotes(self):
        self.assertEqual(self.faux({**TUILES, "bandeau": TUILES["bandeau"].replace("3:31,0", "n.c.")}, {**LU, "dernier": None}), set())

    def test_deux_voitures_au_meme_numero(self):
        lu = copy.deepcopy(LU)
        lu["voitures"].append({**lu["voitures"][0], "position": 9})
        self.assertEqual(self.faux(lu=lu), set())

    def test_bilan(self):
        faux = {**TUILES, "bandeau": TUILES["bandeau"].replace("P5", "P6")}
        texte = revue.rapport([ecran(), ecran(faux)], [])
        self.assertIn("| Position | 2 | 1 |", texte)
        self.assertIn("Position : affiché 6.0, jeu 5".replace("6.0", "6,0"), texte)
        self.assertIn("Aucun écran enregistré", revue.rapport([], []))


class Fenetre(unittest.TestCase):
    def test_la_fenetre_garde_l_ecran_et_le_jeu_du_meme_instant(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "dossier", lambda: Path(d)), \
                mock.patch.object(config, "FICHIER", Path(d) / "config.ini"):
            pont = fenetre.Pont("9.9", mock.Mock(erreur=None))
            source = SimulateurCourse(graine=3)
            suivi = SuiviCourse(source)
            suivi.ingerer(source.lire())
            with mock.patch.object(pont, "_suivi", lambda: suivi):
                lu = json.loads(json.dumps(pont.direct()))["lu"]
                pont.affiche("direct", "direct", lu, TUILES)            # carnet fermé : rien, sans erreur
                pont._ouvrir_carnet()
                pont.affiche("direct", "direct", lu, TUILES)
                pont.affiche("reglages", "x", None, {"a": "secret"})
                pont.affiche("direct", "direct", lu, {"a": "x" * affichage.MAXI})
            pont._carnet.fermer()
            gardes = [x for x in revue.lire_carnet((Path(d) / "carnet").glob("*.jsonl")) if x["genre"] == "affiche"]
        self.assertEqual([x["page"] for x in gardes], ["direct"])
        self.assertEqual(gardes[0]["tuiles"], TUILES)
        self.assertEqual((lu["position"], lu["energie_pct"]), (suivi.dernier["joueur"]["position_classe"],
                                                            suivi.dernier["carburant"]["energie_virtuelle_pct"]))


if __name__ == "__main__":
    unittest.main()
