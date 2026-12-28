"""La fenêtre, sans fenêtre : ce que la page reçoit et ce qu'elle peut demander."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from ingenieur import config, fenetre


class FauxVolant:
    erreur = None

    def __init__(self, appareils=()):
        self.liste, self.rappel = list(appareils), None

    def appareils(self):
        return self.liste

    def capturer_sur(self, nom, rappel):
        self.rappel = rappel

    def annuler_capture(self):
        self.rappel = None


MOZA = {"nom": "MOZA R9", "marque": "Moza", "genre": "volant"}


class TestFenetre(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        for nom, valeur in (("FICHIER", Path(dossier.name) / "config.ini"), ("dossier", lambda: Path(dossier.name))):
            correctif = mock.patch.object(config, nom, valeur)
            correctif.start()
            self.addCleanup(correctif.stop)
        self.pont = fenetre.Pont("test", FauxVolant([MOZA]))
        self.addCleanup(self.attendre_recolte)

    def attendre_recolte(self):
        """La récolte écrit en arrière-plan : elle doit avoir fini avant qu'on efface le dossier du test."""
        fin = time.monotonic() + 10
        while "recolte" in self.pont._occupe and time.monotonic() < fin:
            time.sleep(0.01)
        self.assertNotIn("recolte", self.pont._occupe)

    def pretes(self, *sauf):
        for cle in fenetre.ORDRE:
            self.pont._lampe(cle, cle not in sauf, "")

    def test_etat_lisible_par_la_page(self):
        etat = json.loads(json.dumps(self.pont.etat()))
        self.assertEqual([l["cle"] for l in etat["lampes"]], list(fenetre.ORDRE))
        self.assertEqual(etat["radio"], "arret")

    def test_une_seule_chose_a_regler_a_la_fois(self):
        self.pretes("jeu", "volant")
        self.assertEqual(self.pont.etat()["manque"]["cle"], "jeu")
        self.pretes()
        self.assertIsNone(self.pont.etat()["manque"])

    def test_choisir_le_bouton_du_volant(self):
        self.pont._verifier_volant()
        self.assertFalse(self.pont._lampes["volant"]["ok"])
        self.assertIsNone(self.pont.agir("volant", "choisir_bouton"))
        self.assertTrue(self.pont.etat()["capture"])
        self.pont._manettes.rappel("MOZA R9", 6)
        self.assertFalse(self.pont.etat()["capture"])
        self.assertEqual(self.pont._lampes["volant"], {"ok": True, "attente": False, "texte": "Moza, bouton 7."})
        self.assertEqual(config.charger()["volant"]["bouton"], "6")

    def test_reglages_enregistres_et_valeurs_inconnues_refusees(self):
        self.assertIsNone(self.pont.agir("reglages", "reglage", ["annonces", "niveau", "critiques"]))
        self.assertEqual(config.charger()["annonces"]["niveau"], "critiques")
        self.assertTrue(self.pont.agir("reglages", "reglage", ["cerveau", "cle_api", "x"]))
        self.assertTrue(self.pont.agir("reglages", "reglage", ["annonces", "niveau", "n'importe quoi"]))

    def test_choisir_son_ia_et_coller_sa_cle(self):
        with mock.patch.object(fenetre.Pont, "_verifier_claude"):
            self.assertIsNone(self.pont.agir("claude", "ia", "gemini"))
            p = self.pont.panneau("claude")
            self.assertEqual(p["titre"], "Ton IA : Gemini")
            self.assertEqual([m[0] for m in p["menus"]], ["ia", "modele_ia"])  # Gemini : clé seulement
            self.assertIn("GRATUITE", p["aide"])
            self.assertTrue(self.pont.agir("claude", "mode_ia", "abonnement"))
            self.assertTrue(self.pont.agir("claude", "cle_ia", "abc"))
            self.assertIsNone(self.pont.agir("claude", "cle_ia", " AIzaSyTEST1234567890wxyz \n"))
            self.assertEqual(config.charger()["cerveau"]["cle_gemini"], "AIzaSyTEST1234567890wxyz")
            p = self.pont.panneau("claude")
            self.assertNotIn("AIzaSyTEST", json.dumps(p))  # la clé n'est jamais renvoyée à la page
            self.assertIn("wxyz", p["champs"][0][2])
            self.assertEqual(self.pont.etat()["lampes"][0]["nom"], "Gemini")
            self.assertIsNone(self.pont.agir("claude", "ia", "openai"))
            p = self.pont.panneau("claude")
            self.assertEqual(p["menus"][1][2], "abonnement")
            self.assertNotIn("champs", p)
            self.assertIsNone(self.pont.agir("claude", "modele_ia", "gpt-6.2-sol"))
            self.assertEqual(config.charger()["cerveau"]["modele_codex"], "gpt-6.2-sol")
            self.assertTrue(self.pont.agir("claude", "modele_ia", "n'importe quoi"))
            self.assertIsNone(self.pont.agir("claude", "mode_ia", "api"))
            self.assertIn("champs", self.pont.panneau("claude"))

    def test_reglage_fin_de_la_fenetre_classique_conserve(self):
        self.pont._modifier("voix", "effet_radio", "45")
        menu = next(m for m in self.pont.panneau("reglages")["menus"] if m[0] == "voix.effet_radio")
        self.assertEqual(menu[2], "45")
        self.assertIn("45", [v for v, _ in menu[3]])

    def test_question_puis_reponse_au_fil_de_la_voix(self):
        p = self.pont
        p._ecrire("On rentre quand ?   [0.8 s]", "pilote")
        self.assertEqual((p._question, p._reponse), ("On rentre quand ?", ""))
        p._au_fil("strategie", "Dans deux ")
        p._au_fil("strategie", "tours.")
        self.assertEqual((p.etat()["reponse"], p.etat()["qui"]), ("Dans deux tours.", "Stratège"))
        p._ecrire("Dans deux tours.   [Claude 0.8 s, voix 1.2 s]", "strategie")
        self.assertEqual(p.etat()["reponse"], "Dans deux tours.")
        p._au_fil("ingenieur", "Autre")
        self.assertEqual(p.etat()["reponse"], "Autre")

    def test_une_annonce_remplace_une_vieille_erreur(self):
        self.pont._ecrire("Télémétrie illisible : x", "erreur")
        self.pont._ecrire("Drapeau jaune secteur 2.", "annonce")
        etat = self.pont.etat()
        self.assertEqual((etat["erreur"], etat["reponse"]), ("", "Drapeau jaune secteur 2."))

    def test_radio_coupee_toute_seule_dit_pourquoi(self):
        self.pretes()
        self.pont._radio = mock.Mock(**{"arret.is_set.return_value": False})
        self.pont._ecrire("La radio s'est arrêtée : micro introuvable", "erreur")
        self.pont._radio_finie()
        self.assertEqual(self.pont.etat()["manque"]["aide"], "micro introuvable")
        self.pont._radio = mock.Mock(**{"arret.is_set.return_value": True})  # arrêt demandé : rien à expliquer
        self.pont._radio_finie()
        self.assertIsNone(self.pont.etat()["manque"])

    def test_effacer_mes_donnees_demande_un_deuxieme_clic(self):
        fiche = config.dossier() / "recolte" / "piste" / "x.json"
        fiche.parent.mkdir(parents=True)
        fiche.write_text("{}", encoding="utf-8")
        self.assertIsNone(self.pont.agir("reglages", "effacer_donnees"))
        self.assertTrue(fiche.exists())
        self.assertIn(["effacer_donnees", "Confirmer : tout effacer"], self.pont.panneau("reglages")["boutons"])
        self.assertIsNone(self.pont.agir("reglages", "effacer_donnees"))
        self.assertFalse(fiche.exists())
        self.assertIn(["effacer_donnees", "Effacer ces données"], self.pont.panneau("reglages")["boutons"])

    def test_page_complete(self):
        page = fenetre.dossier_page()
        for nom in ("index.html", "style.css", "outils.js", "endurance.js", "courses.js", "tuiles.js", "page.js", "polices/Saira.woff2"):
            self.assertTrue((page / nom).exists(), nom)

    def test_tache_en_echec_ne_bloque_pas(self):
        recu = []
        with mock.patch("traceback.print_exc"):
            self.pont._tache("x", lambda: 1 / 0, recu.append)
            for _ in range(100):
                if recu:
                    break
                time.sleep(0.01)
        self.assertIsInstance(recu[0], ZeroDivisionError)
        self.assertNotIn("x", self.pont._occupe)


if __name__ == "__main__":
    unittest.main()
