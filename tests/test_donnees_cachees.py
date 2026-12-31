"""Ce que le jeu ne dit pas : témoins, dépassements, écart à trois tours, paris sur les rivaux et tableaux lus par l'IA."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur import config, contexte, tableau, tableaux_ia  # noqa: E402
from telemetrie import depassements, ecart_prevu, paris, temoins  # noqa: E402
from tests.test_suivi import course  # noqa: E402


def voiture(id_, temps, classe="GT3", arrets=(), base=0.0):
    tours, et = [], base
    for i, t in enumerate(temps, 1):
        et += t
        tours.append({"num": i, "temps": t, "stands": i in arrets, "fin_et": et, "mouille": False})
    return N(id=id_, classe=classe, tours=tours, tours_vus=len(tours), aux_stands=False, arrets_mesures=[], voiture=f"V{id_}")


def suivi(voitures, est_course=True):
    return N(voitures={v.id: v for v in voitures}, tours_joueur=[], dernier={"joueur": {"_id": 0}, "session": {"est_course": est_course}},
             dernier_et=max(v.tours[-1]["fin_et"] for v in voitures), drapeau_a_damier=False)


class TestTemoins(unittest.TestCase):
    def test_c_est_moi_ou_c_est_la_piste(self):
        stable, lent = [90.0] * 12, [90.0] * 6 + [91.0] * 6
        moi_seul = temoins.analyser(suivi([voiture(0, lent)] + [voiture(i, stable) for i in range(1, 6)]))
        self.assertAlmostEqual(moi_seul["moi"], 1.0, 1)
        self.assertAlmostEqual(moi_seul["eux"], 0.0, 1)
        self.assertIn("pas les autres", moi_seul["dit"])
        tous = temoins.analyser(suivi([voiture(i, lent) for i in range(6)]))
        self.assertIn("toi aussi", tous["dit"])

    def test_sans_temoins_il_le_dit(self):
        x = temoins.analyser(suivi([voiture(0, [90.0] * 9)]))
        self.assertIsNone(x["eux"])
        self.assertIn("Pas assez de voitures", x["dit"])


class TestCourseSimulee(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim, cls.suivi = course(minutes_en_plus=30)

    def test_calculs_sur_une_course(self):
        x = ecart_prevu.prevoir(self.suivi)
        if x["q"]:
            for bas, haut in x["q"]:
                self.assertLessEqual(bas, haut)
        for v in x["v"].values():
            for b in v["b"] or ():
                self.assertLessEqual(b[0], b[1])
        d = tableau.direct(self.suivi)
        self.assertTrue(d["dans3"] and d["ia"])
        self.assertEqual(d["ia"]["situation"], None)          # aucune lecture demandée : aucune inventée
        from telemetrie import face_a_face
        c = depassements.carte(self.suivi, face_a_face.morceaux(self.suivi.carte))
        self.assertEqual(sum(c["z"]), c["n"])

    def test_une_lecture_complete(self):
        s = self.suivi
        demandes, avant = [], list(s.alertes)

        class IA:
            def repondre(self, question, texte, afficher=None, au_fil=None):
                demandes.append(texte)
                return "S|titre|Tout va bien pour toi.\nS|point|Tu gagnes 987,6 s par tour.\nR|A|normal|60|Rien ne change.\nR|B|baisse|70|Elle faiblit."

            def fermer(self):
                pass
        lecteur = tableaux_ia.Lecteur(IA)
        self.assertTrue(lecteur.a_lire(s))
        self.assertEqual(lecteur.actualiser(s), "")
        self.assertIn("[SITUATION]", demandes[0])
        self.assertIn("[RIVAL A]", demandes[0])
        self.assertNotIn("None", demandes[0])
        e = tableaux_ia.pour_ecran(s)
        self.assertEqual(e["situation"]["titre"], "Tout va bien pour toi.")
        self.assertEqual((e["situation"]["points"], e["retires"]), ([], 1))      # le chiffre inventé n'arrive jamais à l'écran
        self.assertRegex(e["situation"]["heure"], r"^\d\d:\d\d$")
        self.assertEqual(sum(e["rivaux"]["score"]), len(s.paris.paris))
        self.assertIn(tableaux_ia.TA_LECTURE, contexte.construire_contexte(s))
        self.assertNotIn(tableaux_ia.TA_LECTURE, tableaux_ia.texte_situation(s))   # elle ne se cite pas elle-même
        self.assertEqual(list(s.alertes), avant)                                   # rien à la radio
        # même tour : l'automatique ne repart pas, même une minute plus tard
        lecteur._essai = -1e9
        self.assertFalse(lecteur.a_lire(s))

    def test_ia_en_panne(self):
        def ouvrir():
            raise RuntimeError("Claude n'est pas connecté.")
        lecteur = tableaux_ia.Lecteur(ouvrir)
        self.assertEqual(lecteur.actualiser(self.suivi), "Claude n'est pas connecté.")
        self.assertEqual(lecteur.etat(), {"lit": False, "erreur": "Claude n'est pas connecté."})
        self.assertFalse(lecteur.a_lire(self.suivi))
        self.assertTrue(tableau.direct(self.suivi))


class TestLire(unittest.TestCase):
    DONNEES = {"S": "écart 3,02 s, tour 27, dernier 3:32.9", "A": "énergie 7,14 % par tour", "codes": {"A": ["attaque", "normal"]}}

    def test_chiffres(self):
        for bon in ("à 3 s", "à 3,0 s", "au tour 27.", "en 3:32,9", "aucun chiffre"):
            self.assertTrue(tableaux_ia.chiffres_connus(bon, self.DONNEES["S"]), bon)
        for faux in ("à 3,5 s", "au tour 28", "en 3:33,1"):
            self.assertFalse(tableaux_ia.chiffres_connus(faux, self.DONNEES["S"]), faux)

    def test_reponse_mal_ecrite(self):
        x = tableaux_ia.lire("Voici :\n```\nS|choix|Seule option|a|b\nS|conseil|1|oui\nR|A|economise|90|non permis\nR|Z|normal|50|x\nR|A|attaque|150|vite\n```", self.DONNEES)
        self.assertIsNone(x["situation"])                                # un seul choix n'en est pas un
        self.assertEqual(x["rivaux"], {"A": [("attaque", 95, "vite")]})   # code interdit et rival inconnu ignorés
        for rien in ("", None, "RAS", "|||", "S|"):
            self.assertEqual(tableaux_ia.lire(rien, self.DONNEES)["rivaux"], {})

    def test_conseil_suit_l_option(self):
        x = tableaux_ia.lire("S|titre|Bien\nS|choix|Rentrer au tour 99|a|b\nS|choix|Rester|c|d\nS|choix|Doubler|e|f\nS|conseil|3|vas-y", self.DONNEES)
        self.assertEqual([c[0] for c in x["situation"]["choix"]], ["Rester", "Doubler"])
        self.assertEqual(x["situation"]["conseil"], [1, "vas-y"])


class TestParis(unittest.TestCase):
    def pari(self, code, avant, apres, arret=None, prevu=20, autres=None):
        v = voiture(1, avant)
        s = suivi([voiture(0, [90.0] * len(avant)), v] + (autres or []))
        c = paris.Carnet()
        c.noter(s, 1, [(code, 60, "")], {"tour": prevu})
        c.noter(s, 1, [(code, 60, "")], {"tour": prevu})          # le même pari, encore en cours : compté une fois
        w = voiture(1, avant + apres)
        w.arrets_mesures = arret or []
        s.voitures[1] = w
        c.verifier(s)
        return c.score()

    def test_rythme(self):
        self.assertEqual(self.pari("attaque", [90.0] * 6, [90.0, 89, 89, 89]), [1, 0, 0])
        self.assertEqual(self.pari("attaque", [90.0] * 6, [90.0] * 4), [0, 1, 0])
        self.assertEqual(self.pari("baisse", [90.0] * 6, [90.0, 91, 91, 91]), [1, 0, 0])
        self.assertEqual(self.pari("baisse", [90.0] * 6, [91.0, 91]), [0, 0, 1])      # trop tôt

    def test_arrets(self):
        a = lambda tour: [{"tour": tour - 1, "rentree": tour, "duree_arret_s": 40, "usure_vue": True}]
        self.assertEqual(self.pari("arret", [90.0] * 6, [90.0] * 3, a(9)), [1, 0, 0])
        self.assertEqual(self.pari("arret", [90.0] * 6, [90.0] * 5), [0, 1, 0])
        self.assertEqual(self.pari("economise", [90.0] * 6, [90.0] * 6, a(10), prevu=10), [0, 1, 0])
        self.assertEqual(self.pari("economise", [90.0] * 6, [90.0] * 7, a(12), prevu=10), [1, 0, 0])
        self.assertEqual(self.pari("attaque", [90.0] * 6, [90.0] * 4, a(8)), [0, 0, 0])   # arrêté en route : annulé
        self.assertEqual(self.pari("normal", [90.0] * 6, [90.0] * 4), [0, 0, 0])          # pas un pari


class TestBouton(unittest.TestCase):
    """Sans IA reliée rien ne part ; toute seule seulement s'il l'a choisi."""

    def test_quand_ca_part(self):
        from ingenieur import fenetre
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "FICHIER", Path(d) / "config.ini"), \
                mock.patch.object(config, "dossier", lambda: Path(d)):
            p = fenetre.Pont("test", mock.MagicMock())
            p._suivi_seul = mock.MagicMock()
            p._lecteur = mock.MagicMock()
            p._lecteur.a_lire.return_value = True
            faits = []
            p._tache = lambda nom, f, fin=None: faits.append(nom)
            p.lire_tableaux(3)
            p._lire_toute_seule()
            self.assertEqual(faits, [])                      # IA pas reliée
            p._lampes["claude"]["ok"] = True
            p._lire_toute_seule()
            self.assertEqual(faits, [])                      # réglage d'origine : le bouton seulement
            p.lire_tableaux(3)
            self.assertEqual((faits, p._rival_choisi), (["tableaux"], 3))
            self.assertIsNone(p._agir("ingenieur", "reglage", ["tableaux_ia", "auto", "oui"]))
            p._lire_toute_seule()
            self.assertEqual(faits, ["tableaux"] * 2)


class TestAncienReglage(unittest.TestCase):
    def test_l_analyse_continue_ne_revient_pas(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "FICHIER", Path(d) / "config.ini"):
            config.FICHIER.write_text("[veille]\nniveau = intense\nmodele = x\n", encoding="utf-8")
            c = config.charger()
            self.assertFalse(c.has_section("veille"))
            self.assertEqual(c.get("tableaux_ia", "auto"), "non")


if __name__ == "__main__":
    unittest.main()
