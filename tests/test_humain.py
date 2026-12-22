"""Un ingénieur humain qui apprend : besoin derrière la question, lecture, mémoire du pilote, leçons d'après session."""

import json
import tempfile
import unittest
from pathlib import Path

from banc import regles, scenarios
from ingenieur import apprentissage, besoin, lecture, preparation, reponses_rapides
from ingenieur.cadence import Cadence
from ingenieur.cerveau import construire_message
from ingenieur.discipline import Discipline, tenir
from ingenieur.memoire_pilote import FiltreRetenir, MemoirePilote, lire_retenir, sans_retenir


class TestBesoin(unittest.TestCase):
    def test_nature(self):
        for q, attendu in {
            "Ça va les pneus ?": "avis", "Il me reste combien d'essence ?": "chiffre", "Je rentre ?": "decision",
            "Si je rentre, je perds combien de places ?": "chiffre", "Fais-moi le point.": "point",
            "Comment je suis, là ?": "point", "Bien joué l'équipe.": "emotion", "Putain, que des erreurs !": "emotion",
            "Putain, il me reste combien d'essence ?": "chiffre", "Où je perds du temps ?": "ou",
            "Pourquoi je perds du temps ?": "pourquoi", "Compare-moi secteur par secteur": "detail",
        }.items():
            with self.subTest(question=q):
                self.assertEqual(besoin.nature(q), attendu)

    def test_moment(self):
        for nom, attendu in (("course", "calme"), ("fin_de_relais", "urgence"), ("crevaison", "urgence"), ("bagarre", "bagarre")):
            with self.subTest(scenario=nom):
                self.assertEqual(besoin.moment(scenarios.construire(nom)[0]), attendu)

    def test_moins_de_chiffres_envoyes(self):
        suivi, _ = scenarios.construire("course")
        emotion = preparation.tableau(suivi, "Bien joué l'équipe.", "ingenieur")
        self.assertNotIn("83 %", emotion)
        self.assertLess(len(emotion), 1500)
        self.assertIn("LECTURE DE L'INGÉNIEUR", preparation.tableau(suivi, "Ça va les pneus ?", "ingenieur"))
        # Une question précise garde ses chiffres
        self.assertIn("ÉCART PAR SECTEUR", preparation.tableau(suivi, "Compare secteur par secteur avec devant", "ingenieur"))

    def test_besoin_juste_avant_la_question(self):
        suivi, _ = scenarios.construire("course")
        m = construire_message("Ça va les pneus ?", preparation.tableau(suivi, "Ça va les pneus ?", "ingenieur"), [])
        self.assertNotIn("=== PILOTE ===", m)
        self.assertGreater(m.index("BESOIN DU PILOTE"), m.index("</tableau_de_bord>"))


class TestLecture(unittest.TestCase):
    def test_le_plus_important(self):
        self.assertIn("rentrer à la fin de ce tour", lecture.bloc(scenarios.construire("fin_de_relais")[0]))
        self.assertIn("MAINTENANT : pneus, crevaison avant gauche", lecture.bloc(scenarios.construire("crevaison")[0]))
        self.assertNotIn("LE PLUS IMPORTANT", lecture.bloc(scenarios.construire("course")[0]))

    def test_rival_colle_sans_inventer_son_rythme(self):
        """« Laisse-le passer, il va plus vite » était faux : la lecture dit maintenant qui est le plus rapide."""
        def derriere(v, avant_moi=()):
            r = {"role": "derrière", "voiture": "Porsche 963 #5", "ecart_s": 0.2, "je_suis_plus_rapide_de_s_par_tour": v}
            return lecture._derriere({"rivaux": {"classe": [r]}, "muret": {"s_arretent_avant_moi": list(avant_moi)}}, {})[2]
        self.assertIn("plus lente que lui", derriere(0.5))
        self.assertIn("plus de rythme que lui", derriere(-0.5))
        self.assertIn("même rythme", derriere(0.0))
        self.assertNotIn("rythme", derriere(None))
        self.assertIn("s'arrête avant lui", derriere(0.5, ["Porsche 963 #5"]))
        self.assertNotIn("s'arrête", derriere(0.5))
        self.assertIn("à garder derrière", derriere(0.5, ["Porsche 963 #5"]))
        self.assertIn("laisser passer", derriere(-0.5, ["Porsche 963 #5"]))

    def test_vieille_moyenne_contredite(self):
        """Plus rapide sur 3 tours : « sur moi dans 1 tour », tiré des 5 tours, ne doit plus être envoyé."""
        from banc.ia import tableau
        s, _ = scenarios.construire("bagarre")
        self.assertNotIn(", sur moi dans", tableau(s, "Il va me doubler dans combien de tours ?", "strategie"))
        self.assertIn("ça colle", reponses_rapides.repondre("Écart avec celui derrière ?", s))

    def test_ou_suis_je_plus_rapide(self):
        self.assertEqual(besoin.nature("Je suis plus rapide où que lui ?"), "ou")

    def test_rien_ne_casse_sans_donnees(self):
        class Vide:
            def analyse(self):
                return {}

            def instantane(self):
                return {}
        self.assertIsInstance(lecture.bloc(Vide()), str)

    def test_noms(self):
        self.assertEqual(lecture.nom_rival("Porsche 963 #6"), "la Porsche")
        self.assertEqual(lecture.nom_rival("Alpine A424 #36"), "l'Alpine")


class TestMemoire(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.fichier = Path(self.dossier.name) / "pilote.json"
        self.m = MemoirePilote(self.fichier)

    def tearDown(self):
        self.dossier.cleanup()

    def test_parle_moins(self):
        self.assertEqual(self.m.entendre("Parle moins.").reponse, "Reçu.")
        self.assertTrue(self.m.autorise(1, "carburant"))
        self.assertTrue(self.m.autorise(2, "carburant"))
        self.assertFalse(self.m.autorise(3, "rivaux"))
        self.assertEqual(self.m.max_par_tour(10), 2)
        self.assertEqual(MemoirePilote(self.fichier).volume, "moins")  # retenu à la session suivante

    def test_sujet_a_taire_sauf_urgence(self):
        self.m.entendre("Pas besoin de me dire les écarts avec les autres.")
        self.assertFalse(self.m.autorise(2, "rivaux"))
        self.assertTrue(self.m.autorise(2, "meteo"))
        self.m.entendre("arrête de me parler de l'essence")
        self.assertFalse(self.m.autorise(2, "carburant"))
        self.assertTrue(self.m.autorise(1, "carburant"))  # « box ce tour » passe toujours
        self.m.entendre("reparle-moi des rivaux")
        self.assertTrue(self.m.autorise(2, "rivaux"))
        self.assertFalse(self.m.autorise(2, "carburant"))

    def test_silence_pour_une_session(self):
        self.m.entendre("tais-toi")
        self.assertFalse(self.m.autorise(2, "carburant"))
        self.m.nouvelle_session()
        self.assertTrue(self.m.autorise(2, "carburant"))

    def test_stop_est_obei_en_un_mot(self):
        for q in ("Stop.", "Ok stop.", "Chut.", "Ça suffit.", "Arrête.", "Stop, c'est bon.", "Tais-toi."):
            with self.subTest(phrase=q):
                m = MemoirePilote()
                r = m.entendre(q)
                self.assertEqual((r.reponse, r.silence, r.continuer), ("Reçu.", True, False))
                self.assertFalse(m.autorise(2, "carburant"))
                self.assertTrue(m.autorise(1, "carburant"))         # box, crevaison : toujours
                self.assertFalse(m.autorise(1, "analyse"))          # l'IA ne décide pas seule de l'urgence
        for q in ("Stop and go, je dois le faire ?", "Je stoppe quand ?", "On s'arrête quand ?", "Arrêt dans combien de tours ?"):
            with self.subTest(phrase=q):
                self.assertIsNone(MemoirePilote().entendre(q))

    def test_stop_sur_un_sujet(self):
        self.assertEqual(self.m.entendre("Stop les écarts.").reponse, "Reçu.")
        self.assertEqual((self.m.muets, self.m.volume), ({"rivaux"}, "normal"))

    def test_parle_moins_se_redit_et_se_defait(self):
        for q, attendu in (("parle moins", "moins"), ("parle moins", "minimum"), ("stop", "urgences"), ("parle moins", "urgences"),
                           ("tu peux parler", "minimum"), ("parle plus", "moins"), ("parle plus", "normal"), ("parle plus", "plus")):
            self.assertEqual(self.m.entendre(q).reponse, "Reçu.")
            self.assertEqual(self.m.volume, attendu, q)

    def test_consigne_avec_question_repond_sans_accuse(self):
        r = self.m.entendre("Parle moins, il me reste combien d'essence ?")
        self.assertEqual((r.reponse, r.continuer, self.m.volume), ("", True, "moins"))

    def test_parle_moins_raccourcit_les_reponses(self):
        mots = [besoin.comprendre("Ça va les pneus ?", None, v).mots_max for v in ("plus", "normal", "moins", "minimum")]
        self.assertEqual(mots, sorted(mots, reverse=True))
        self.assertEqual(len(set(mots)), 4)
        self.assertEqual(besoin.comprendre("Détaille.", None, "minimum").mots_max, 60)

    def test_sens_contraires(self):
        self.m.entendre("ne me parle plus")
        self.assertEqual(self.m.volume, "urgences")
        self.m.entendre("tu peux me reparler")
        self.assertEqual(self.m.volume, "normal")
        self.assertIsNone(self.m.entendre("tu ne me dis plus rien sur la pluie ?"))

    def test_consigne_et_question(self):
        r = self.m.entendre("Ne me donne plus ma position, et dis-moi combien d'essence il me reste.")
        self.assertTrue(r.continuer)
        self.assertEqual(self.m.muets, {"position"})

    def test_ne_promet_pas_ce_qu_il_ne_surveille_pas(self):
        self.assertIn("ne sais pas", self.m.entendre("préviens-moi quand la Porsche s'arrête").reponse)
        self.assertEqual(self.m.lister(), [])
        self.assertEqual(self.m.entendre("préviens-moi quand il pleut").reponse, "Reçu.")

    def test_objectif_et_oubli(self):
        r = self.m.entendre("Mon objectif c'est de finir devant la Porsche.")
        self.assertTrue(r.continuer)
        self.assertIn("SON OBJECTIF", self.m.texte_ia())
        self.m.entendre("sois plus court")
        self.assertIn("plus courtes", self.m.entendre("Oublie ça.").note)
        self.assertEqual(len(self.m.lister()), 1)
        self.m.entendre("oublie toutes mes consignes")
        self.assertEqual(self.m.texte_ia(), "")

    def test_questions_du_banc_jamais_prises_pour_des_consignes(self):
        from banc.questions import toutes
        for _, q in toutes():
            with self.subTest(question=q["q"]):
                self.assertIsNone(self.m.entendre(q["q"]))

    def test_fichier_abime(self):
        self.fichier.write_text("{pas du json", encoding="utf-8")
        self.assertEqual(MemoirePilote(self.fichier).lister(), [])
        self.assertTrue(self.fichier.with_suffix(".abime.json").exists())

    def test_cadence_obeit(self):
        class Suivi:
            alertes = [(2, "rivaux", "Ça revient derrière."), (1, "carburant", "Box, box, box.")]

            def instantane(self):
                return {"joueur": {}}

            def prendre_alerte(self, niveau, details=False):
                return self.alertes.pop(0) if self.alertes else None
        self.m.entendre("arrête de me parler des rivaux")
        c = Cadence(Suivi())
        c.pilote = self.m
        self.assertEqual(c.prochaine(2)[2], "Box, box, box.")
        self.assertIsNone(c.prochaine(2))


class TestDiscipline(unittest.TestCase):
    def test_au_fil_comme_en_bloc(self):
        for texte, maxi, attendu in (
            ("Alors, tes pneus tiennent bien. La Porsche devant est une 963 pilotée par Campbell. Dis-moi si tu veux plus.", 8,
             "Tes pneus tiennent bien."),
            ("Reçu. Quatre places.", 12, "Quatre places."),
            ("Reçu.", 12, "Reçu."),
            ("Bon relais.", 12, "Bon relais."),
            ("Tes freins vont bien, ils sont dans la bonne plage. Box ce tour, crevaison avant gauche.", 6,
             "Tes freins vont bien, ils sont dans la bonne plage. Box ce tour, crevaison avant gauche."),
            ("8 dixièmes devant. 1,5 seconde derrière.", 12, "8 dixièmes devant. 1,5 seconde derrière."),
        ):
            with self.subTest(texte=texte):
                self.assertEqual(tenir(texte, maxi), attendu)
                for taille in (1, 7):
                    dits = []
                    d = Discipline(dits.append, maxi)
                    for i in range(0, len(texte), taille):
                        d(texte[i:i + taille])
                    d.terminer()
                    self.assertEqual("".join(dits).strip(), attendu)

    def test_premiere_phrase_part_sans_attendre(self):
        dits = []
        Discipline(dits.append, 12)("Tu perds deux dixièmes au virage dix")
        self.assertTrue(dits)

    def test_deux_annonces_ne_se_suivent_pas(self):
        class Suivi:
            alertes = [(2, "meteo", "A."), (2, "carburant", "B."), (1, "degats", "C.")]

            def instantane(self):
                return {"joueur": {}}

            def prendre_alerte(self, niveau, details=False):
                return self.alertes.pop(0) if self.alertes else None
        t = [100.0]
        c = Cadence(Suivi(), horloge=lambda: t[0], espace_s=15)
        self.assertEqual(c.prochaine(2)[2], "C.")
        self.assertIsNone(c.prochaine(2))
        t[0] += 16
        self.assertEqual(c.prochaine(2)[2], "A.")
        self.assertIsNone(c.prochaine(2))


class TestRetenir(unittest.TestCase):
    def test_ligne_cachee(self):
        reponse = "Ça marche.\n[RETENIR toujours | limites, rivaux | Il prend les vibreurs exprès.]"
        self.assertEqual(sans_retenir(reponse), "Ça marche.")
        self.assertEqual(lire_retenir(reponse), [("toujours", ["rivaux", "limites"], "Il prend les vibreurs exprès.")])
        for taille in (1, 3, 200):  # quel que soit le découpage du flux, la voix ne lit jamais la consigne
            dit = []
            f = FiltreRetenir(dit.append)
            for i in range(0, len(reponse), taille):
                f(reponse[i:i + taille])
            self.assertEqual("".join(dit).strip(), "Ça marche.")


class FausseIA:
    def __init__(self, reponse):
        self.reponse = reponse

    def repondre(self, question, texte, au_fil=None):
        return self.reponse


class TestApprentissage(unittest.TestCase):
    def test_lecons_prouvees_seulement(self):
        with tempfile.TemporaryDirectory() as d:
            j = apprentissage.JournalRadio(Path(d) / "radio")
            for t in ("Il est où celui derrière ?", "Et derrière ? Tu pourrais me le dire tout seul.", "Merci."):
                j.noter("pilote", t)
            m = MemoirePilote(Path(d) / "pilote.json")
            fini = j.suivant()
            self.assertEqual(apprentissage.a_relire(j.dossier, sauf=j.fichier), [fini])
            ia = FausseIA(json.dumps([
                {"consigne": "Donne-lui l'écart derrière sans attendre.", "preuve": "tu pourrais me le dire tout seul"},
                {"consigne": "Il déteste la pluie.", "preuve": "je déteste la pluie"}]))
            phrases = apprentissage.apprendre(fini, m, lambda: ia)
            self.assertEqual([c["texte"] for c in m.lister()], ["Donne-lui l'écart derrière sans attendre."])
            self.assertIn("oublie ça", phrases[0])
            self.assertEqual(apprentissage.a_relire(j.dossier), [])  # relu une seule fois

    def test_echec_reessaye(self):
        with tempfile.TemporaryDirectory() as d:
            j = apprentissage.JournalRadio(d)
            for _ in range(3):
                j.noter("pilote", "une question")

            def en_panne():
                raise RuntimeError("pas d'Internet")
            with self.assertRaises(RuntimeError):
                apprentissage.apprendre(j.fichier, MemoirePilote(), en_panne)
            self.assertEqual(len(apprentissage.a_relire(d)), 1)

    def test_annonces_coupees(self):
        lignes = [{"genre": "annonce", "categorie": "rivaux", "texte": "x", "coupe": True}] * 3
        self.assertEqual(apprentissage.sujet_coupe(lignes), "rivaux")
        self.assertIsNone(apprentissage.sujet_coupe(lignes[:2]))


class TestDefautsDuDuel(unittest.TestCase):
    """Les erreurs relevées par le duel avant/après du 21 déc. 2026."""

    def pilote(self, scenario, question):
        return preparation.separer(preparation.tableau(scenarios.construire(scenario)[0], question, "strategie"))

    def test_urgence_deja_annoncee_reste_en_tete_du_bilan(self):
        _, pilote = self.pilote("crevaison", "Fais-moi un bilan.")
        self.assertIn("crevaison avant gauche", pilote)

    def test_point_sur_un_sujet(self):
        tableau, pilote = self.pilote("pluie", "Fais-moi un point météo.")
        self.assertIn("CE sujet", pilote)
        self.assertIn("PISTE ET MÉTÉO", tableau)

    def test_pas_de_rythme_des_rivaux_sous_fcy(self):
        themes = {t for t, _, _ in lecture.lire(scenarios.construire("fcy")[0])}
        self.assertFalse(themes & {"devant", "derrière"})

    def test_voiture_a_sept_dixiemes_reste_une_menace(self):
        phrase = next(p for t, _, p in lecture.lire(scenarios.construire("course")[0]) if t == "derrière")
        self.assertIn("à portée", phrase)


class TestDosage(unittest.TestCase):
    def codes(self, reponse, type_):
        return {c for c, _, _ in regles.verifier_forme(reponse, {"type": type_})}

    def test_recitation_sanctionnee(self):
        recite = "Oui. Avant gauche le plus usé, 83 pour cent, extérieur à 96 degrés, optimum 90."
        self.assertIn("trop_de_chiffres", self.codes(recite, "etat"))
        self.assertNotIn("trop_de_chiffres", self.codes("Ils tiennent bien, tu peux y aller.", "etat"))
        self.assertIn("trop_de_chiffres", self.codes("Merci. La Porsche est à 7 dixièmes.", "emotion"))
        self.assertIn("tours_decimaux", self.codes("Encore 6,9 tours.", "combien"))
        self.assertNotIn("trop_de_chiffres", self.codes("P7, virage 10, box au tour 13.", "etat"))


if __name__ == "__main__":
    unittest.main()
