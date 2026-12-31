"""Ce que l'écran montre, l'IA le reçoit (essai du 31 déc. 2026 : « je n'ai pas ça » alors que c'était affiché)."""

import unittest

from ingenieur import preparation, tableau, tableau_bord
from ingenieur.discipline import tenir
from ingenieur.memoire_pilote import MemoirePilote


def ligne(i, pilote, classe, pos, d, joueur=False, **plus):
    return {"_id": i, "pilote": pilote, "voiture": f"Modèle {i} #{i}", "classe": classe, "position_classe": pos, "distance_tour_m": d,
            "est_joueur": joueur, "meilleur_tour_s": 95.0, "dernier_tour_s": 96.0, "aux_stands": False, "au_garage": False, **plus}


def tours(*temps):
    return [{"num": n, "temps": x, "secteurs": [x / 3] * 3, "stands": False, "complet": True} for n, x in enumerate(temps, 1)]


class Voiture:
    def __init__(self, t):
        self.tours = t


class SuiviFactice:
    longueur = 4000

    def __init__(self):
        self.classement = [ligne(1, "Moi Même", "GT3", 1, 1000, True, meilleur_tour_s=93.0), ligne(2, "Anna Kerville", "GT3", 5, 1030),
                           ligne(3, "Paul Ostrander", "Hyper", 2, 3950), ligne(4, "Marc Delaunoy", "GT3", 2, 900)]
        self.voitures = {1: Voiture(tours(93, 94, 95)), 2: Voiture(tours(97, 96, 95, 96, 95, 94)), 3: Voiture([]), 4: Voiture(tours(99))}
        self.tours_joueur = [{**t, "secteurs": s} for t, s in zip(tours(93, 94, 95), ([31, 31, 31], [30, 32, 32], [32, 32, 31]))]

    def instantane(self):
        return {"classement": self.classement, "joueur": {"distance_tour_m": 1000, "meilleur_tour_s": 93.0},
                "session": {"longueur_circuit_m": 4000}}

    def analyse(self):
        return {"muret": {"voitures": [{"voiture": "Modèle 2 #2", "pilote": "Anna Kerville", "ve_pct": 66.6, "autonomie_tours": 33.8}]}}


class TestTableauBord(unittest.TestCase):
    def setUp(self):
        self.s = SuiviFactice()

    def test_nom_deforme(self):
        """« Kerville » entendu « Quer ville », non ; « Kervil », « Kervile », oui. Un mot courant n'est pas un pilote."""
        for q in ("Il fait quoi comme chrono, Kervil ?", "les derniers tours de Kerviles"):
            self.assertEqual(tableau_bord.nommee(q, self.s.classement)["_id"], 2, q)
        for q in ("Il me reste combien d'essence ?", "Mes derniers secteurs sont comment ?"):
            self.assertIsNone(tableau_bord.nommee(q, self.s.classement), q)

    def test_ses_cinq_derniers_tours(self):
        b = tableau_bord.bloc(self.s, "Compare avec Kerviles, ses cinq derniers tours")
        self.assertIn("LA VOITURE DONT IL PARLE : GT3 Modèle 2 #2 (Anna Kerville)", b)
        self.assertIn("1:36.0, 1:35.0, 1:36.0, 1:35.0, 1:34.0", b)
        self.assertIn("la même voiture, à 0.7 s", b)

    def test_lui(self):
        """« Et lui ? », « si, tu les as » : la voiture de la question d'avant."""
        for q in ("Et secteur par secteur, lui et moi ?", "Si, t'as ces chronos normalement."):
            self.assertIn("LA VOITURE DONT IL PARLE", tableau_bord.bloc(self.s, q, ["Il tourne en combien, Kerville ?"]), q)
        self.assertNotIn("DONT IL PARLE", tableau_bord.bloc(self.s, "Combien d'essence ?", ["Il tourne en combien, Kerville ?"]))

    def test_devant_en_piste(self):
        """« Devant moi », c'est sur la piste : la P5 à 30 m, même s'il est P1."""
        self.assertEqual(tableau_bord.en_piste(self.s, "devant")[0]["_id"], 2)
        self.assertEqual(tableau_bord.en_piste(self.s, "derriere")[0]["_id"], 4)

    def test_classement_et_tour_ideal(self):
        b = tableau_bord.bloc(self.s, "Mon tour optimal ?")
        self.assertIn("1:32.0, 1.0 s de mieux", b)       # 30 + 31 + 31
        self.assertIn("énergie 67 %, autonomie 34 tours", b)

    def test_tour_ideal_jamais_plus_lent_que_le_meilleur(self):
        """L'écran donnait 1:33,3 de tour idéal pour un meilleur tour de 1:32,9, fait avec un jaune ailleurs sur le circuit."""
        t = tours(94, 93, 95)
        t[1]["secteur_jaune"] = True
        r = tableau._records(t, [])["tous"]
        self.assertLessEqual(sum(r["s"]), 93.001)
        self.assertEqual(r["t"], 93)

    def test_conteste(self):
        for q in ("Si, si, tu les as.", "C'est indiqué sur le dashboard !", "Normalement tu as ces infos", "Va piocher dans les tableaux"):
            self.assertTrue(tableau_bord.conteste(q), q)
        self.assertFalse(tableau_bord.conteste("Il me reste combien d'essence ?"))


class TestSimulation(unittest.TestCase):
    def test_dashboard_dans_chaque_question(self):
        from banc import scenarios
        suivi = scenarios.construire("course")[0]
        for agent in ("ingenieur", "strategie"):
            for q in ("Ça donne quoi en mettant tout bout à bout ?", "Combien d'essence ?", "Tu ne réponds pas à ma question."):
                b = preparation.tableau(suivi, q, agent)
                self.assertIn("DASHBOARD", b)
                self.assertIn("CLASSEMENT", b)
        self.assertNotIn("DASHBOARD", preparation.tableau(suivi, "Bien joué l'équipe.", "ingenieur"))


class TestConsignes(unittest.TestCase):
    def test_precision_pas_un_silence(self):
        """« Je m'en fiche de l'Hypercar, ce qui m'intéresse c'est les siens » coupait les rivaux pour toujours, sans répondre."""
        m = MemoirePilote()
        self.assertIsNone(m.entendre("Je m'en fiche des écarts de l'Hypercar. Ce qui m'intéresse, c'est ses cinq derniers tours devant."))
        self.assertEqual(m.muets, set())
        m.entendre("Je m'en fiche de l'écart derrière.")
        self.assertEqual(m.muets, {"rivaux"})

    def test_question_utile_gardee(self):
        t = tenir("J'ai mal compris. Tu veux les chronos de celui de devant ?", 30)
        self.assertIn("Tu veux", t)
        self.assertNotIn("Tu veux", tenir("Il est à 2 secondes. Tu veux son rythme ?", 30))
