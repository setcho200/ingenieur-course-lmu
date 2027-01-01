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

    def est_appuye(self, nom, bouton):
        return (nom, bouton) == ("MOZA R9", 6)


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
        self.assertEqual(self.pont.etat()["appui"], {"radio": True, "strategie": False})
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

    def test_une_touche_du_clavier(self):
        self.pont.touche(70, "F")                       # sans capture en cours, taper au clavier ne règle rien
        self.assertEqual(self.pont._liaison("radio")[1], -1)
        self.pont.agir("volant", "choisir_bouton", "radio")
        self.pont.touche(27, "Échap")
        self.assertEqual((self.pont.etat()["capture"], self.pont._liaison("radio")[1]), ("", -1))
        self.pont.agir("volant", "choisir_bouton", "radio")
        self.pont.touche(70, "F")
        self.assertEqual(self.pont._liaison("radio"), ("Clavier", 70, "Touche F"))
        self.assertTrue(self.pont._lampes["volant"]["ok"])

    def test_un_bouton_ne_sert_qu_a_une_chose(self):
        for quoi in ("radio", "strategie"):
            self.pont.agir("volant", "choisir_bouton", quoi)
            self.pont.touche(70, "F")
        self.assertEqual((self.pont._liaison("radio")[1], self.pont._liaison("strategie")[1]), (-1, 70))
        self.pont.agir("volant", "effacer_bouton", "strategie")
        self.assertEqual(self.pont._liaison("strategie")[1], -1)

    def test_tous_les_reglages_sur_une_page(self):
        cartes = json.loads(json.dumps(self.pont.reglages()))
        self.assertEqual([c["cle"] for c in cartes], list(fenetre.CARTES))
        dans_la_page = {m[0] for c in cartes for m in c["menus"]}
        self.assertLessEqual({f"{r[2]}.{r[3]}" for r in fenetre.REGLAGES}, dans_la_page)

    def test_page_de_depart_une_seule_fois(self):
        self.assertFalse(self.pont.etat()["regle"])
        self.pont.agir("appli", "regle", True)
        self.assertTrue(fenetre.Pont("test", FauxVolant()).etat()["regle"])

    def test_course_simple_sans_planning(self):
        suivi = mock.MagicMock()
        with mock.patch.object(self.pont, "_suivi", return_value=suivi), mock.patch.object(self.pont, "_equipe") as equipe, \
                mock.patch.object(fenetre.tableau, "direct", return_value=None) as direct:
            self.pont.direct(False)
            equipe.assert_not_called()
            self.assertIsNone(direct.call_args.args[1])
            self.pont.direct()
            equipe.assert_called_once()

    def test_reglage_fait_a_la_main_conserve(self):
        self.pont._modifier("voix", "effet_radio", "45")
        menu = next(m for m in self.pont.panneau("voix")["menus"] if m[0] == "voix.effet_radio")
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
        self.assertIsNone(self.pont.agir("donnees", "effacer_donnees"))
        self.assertTrue(fiche.exists())
        self.assertIn(["effacer_donnees", "Confirmer (temps et arrêts gardés)"], self.pont.panneau("donnees")["boutons"])
        self.assertIsNone(self.pont.agir("donnees", "effacer_donnees"))
        self.assertFalse(fiche.exists())
        self.assertIn(["effacer_donnees", "Effacer ces données"], self.pont.panneau("donnees")["boutons"])

    def exporter(self, suivi=None):
        with tempfile.TemporaryDirectory() as sortie, mock.patch.object(self.pont, "_suivi", lambda: suivi), \
                mock.patch("ingenieur.rapport.dossier_sortie", lambda: Path(sortie)), \
                mock.patch.object(self.pont, "_ouvrir_fichier") as ouvert:
            self.assertIsNone(self.pont.agir("donnees", "exporter"))
            fin = time.monotonic() + 10
            while self.pont.etat()["export"] == "encours" and time.monotonic() < fin:
                time.sleep(0.01)
            return ouvert, [f.name for f in Path(sortie).rglob("*.zip")]

    def test_telecharger_pendant_et_apres_la_course(self):
        en_piste = mock.Mock(drapeau_a_damier=False, **{"pret.return_value": True})
        ouvert, fichiers = self.exporter(en_piste)
        self.assertEqual((self.pont.etat()["export"], fichiers), ("pret", ["1-a-envoyer.zip"]))
        ouvert.assert_not_called()                      # rien ne passe devant le jeu
        self.assertIn("Refais-le après la course", self.pont.panneau("donnees")["texte"])
        ouvert, _ = self.exporter()
        ouvert.assert_called_once()
        self.assertIn(["ouvrir_export", "Ouvrir le dossier"], self.pont.panneau("donnees")["boutons"])

    def test_telechargement_rate_se_dit(self):
        with mock.patch("ingenieur.dossier.preparer", side_effect=OSError("disque plein")), mock.patch("traceback.print_exc"):
            self.exporter()
        self.assertEqual(self.pont.etat()["export"], "rate")
        self.assertIn("disque plein", self.pont.panneau("donnees")["texte"])

    def test_ne_plus_garder_ferme_le_carnet(self):
        self.pont._ouvrir_carnet()
        self.assertIsNotNone(self.pont._carnet)
        self.pont.agir("donnees", "garder", "non")
        self.assertIsNone(self.pont._carnet)
        self.pont.agir("donnees", "garder", "oui")
        self.assertIsNotNone(self.pont._carnet)
        self.pont._carnet.fermer()

    def test_page_complete(self):
        page = fenetre.dossier_page()
        for nom in ("index.html", "style.css", "outils.js", "endurance.js", "arret.js", "pneus.js", "courses.js", "tuiles.js", "tours.js", "page.js", "polices/Saira.woff2"):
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
