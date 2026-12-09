"""Réponses immédiates en local et démarrage rapide de la voix."""

import unittest

from ingenieur.reponses_rapides import repondre, trouver


class SuiviFactice:
    def analyse(self):
        return {
            "carburant": {"litres": 45.2, "conso_moy": 6.3, "ve_pct": 49.1, "conso_ve_moy": 7.15,
                          "tours_restants_essence": 7.2, "tours_restants_ve": 6.9, "tours_restants": 6.9,
                          "limitant": "énergie virtuelle"},
            "strategie": {"dernier_tour_possible": 14, "arrets_necessaires": 7, "tours_avant_arrivee": 95.9,
                          "tour_arrivee": 103},
            "rythme": {"dernier": 210.87, "meilleur": 210.29},
            "moyennes": {3: {"temps": 210.74, "nb": 3}, 5: {"temps": 210.76, "nb": 4}, 10: {"temps": None}},
            "rivaux": {"classe": [
                {"role": "devant (classe)", "voiture": "Porsche 963 #6", "ecart_s": -1.53, "ecart_tours": 0,
                 "je_suis_plus_rapide_de_s_par_tour": 0.8},
                {"role": "derrière (classe)", "voiture": "BMW M Hybrid V8 #15", "ecart_s": 0.4, "ecart_tours": 0,
                 "je_suis_plus_rapide_de_s_par_tour": -0.3}]},
            "session": {"temps_restant_s": 20100},
            "vitesses": {"moi": {"dernier_tour": 304.0}},
        }

    def instantane(self):
        return {"joueur": {"position_classe": 6, "position": 6, "classe": "Hypercar"}, "session": {}}


S = SuiviFactice()


class TestReponsesRapides(unittest.TestCase):
    def test_simples(self):
        self.assertEqual(repondre("Combien de tours d'essence il me reste ?", S),
                         "6,9 tours, l'énergie limite. Box au plus tard fin du tour 14.")
        self.assertEqual(repondre("il me reste combien d'essence", S), "45 litres, 6,3 par tour : 7,2 tours.")
        self.assertEqual(repondre("je suis en quelle position ?", S), "P6 en Hypercar.")
        self.assertEqual(repondre("quel est l'écart avec la voiture devant ?", S),
                         "1 seconde 5 sur la Porsche 963 numéro 6, tu reprends 8 dixièmes au tour.")
        self.assertIn("elle revient de 3 dixièmes", repondre("écart derrière ?", S))
        self.assertEqual(repondre("combien de temps il reste ?", S), "Encore 5 heures 35.")
        self.assertEqual(repondre("mon dernier tour ?", S), "3 minutes 30 et 9.")
        self.assertEqual(repondre("ma moyenne sur 5 tours ?", S), "Sur 4 tours : 3 minutes 30 et 8.")
        self.assertEqual(repondre("ma vitesse de pointe ?", S), "304 kilomètres heure au dernier tour.")
        self.assertIn("96 tours", repondre("combien de tours avant la fin ?", S))

    def test_laisse_l_ia_repondre(self):
        for q in ("Quelle est ma vitesse de pointe par rapport à celle des autres ?",
                  "Est-ce que c'est intéressant que je fasse du lift, actuellement ?",
                  "écart devant et derrière ?",
                  "Avec ma moyenne sur les 5 derniers tours, est-ce que je risque de me faire rattraper ?",
                  "Compare mon temps avec la voiture devant, secteur par secteur.",
                  "Est-ce qu'il va pleuvoir ?",
                  "ma moyenne sur 7 tours ?",
                  "test, tu m'entends ?",
                  "combien de tours il reste ?"):
            self.assertIsNone(trouver(q), q)

    def test_donnee_absente(self):
        class Vide(SuiviFactice):
            def analyse(self):
                return {}
        self.assertIsNone(repondre("combien d'essence il me reste ?", Vide()))


class TestCoupeVoix(unittest.TestCase):
    def setUp(self):
        try:
            from ingenieur.voix import couper_debut
        except ImportError:  # pygame absent (hors Windows) : testé par la CI
            self.skipTest("pygame absent")
        self.couper = couper_debut

    def test_coupe(self):
        self.assertEqual(self.couper("Secteur 1, tu gagnes 1 dixième, sec"), ("Secteur 1, tu gagnes 1 dixième,", "sec"))
        self.assertEqual(self.couper("Six tours neuf, l"), ("Six tours neuf,", "l"))
        self.assertEqual(self.couper("Oui, il faut"), ("", "Oui, il faut"))
        self.assertEqual(self.couper("La Porsche à 6,9"), ("", "La Porsche à 6,9"))


if __name__ == "__main__":
    unittest.main()
