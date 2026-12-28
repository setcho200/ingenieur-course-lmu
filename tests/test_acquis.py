"""Les essais servent en course (telemetrie/acquis.py) : python -m unittest tests.test_acquis"""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from banc import courses, essais  # noqa: E402
from ingenieur import config, contexte, fenetre, reponses_rapides  # noqa: E402
from telemetrie import muret, plan_course  # noqa: E402
from telemetrie.acquis import completer  # noqa: E402
from telemetrie.memoire_longue import MemoireLongue  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402

GRAINE = 3
CTX = {"circuit": "Circuit de la Sarthe", "cle_circuit": "le_mans", "voiture": "Ferrari 499P", "classe": "Hypercar",
       "type_session": "essais 1", "capacite_l": 90, "temp_piste_c": 27, "humidite_piste_pct": 0}


def remplir(memoire, session="essais", compose="medium", usure=1.0, conso=3.0, type_session="essais 1", n=8):
    for i in range(1, n + 1):
        memoire.enregistrer_tour({**CTX, "session": session, "type_session": type_session}, {
            "num": i, "temps": 210 + 0.05 * i, "conso_l": conso, "conso_ve_pct": 8.0, "propre": True, "compose": compose,
            "carbu_fin_l": 90 - conso * i, "age_pneus": i, "usure_pct": {r: usure for r in ("AVG", "AVD", "ARG", "ARD")}})


class TestCompleter(unittest.TestCase):
    def test_les_essais_comblent_puis_s_effacent(self):
        self.assertEqual(completer([], 3.0, 0.12), (3.0, True))
        v, essais_servent = completer([3.3], 3.0, 0.12)
        self.assertAlmostEqual(v, 3.1)
        self.assertTrue(essais_servent)
        self.assertEqual(completer([4.0, 3.0, 3.0, 3.0], 9.0, 0.12), (3.0, False))

    def test_la_course_a_le_dernier_mot(self):
        self.assertEqual(completer([6.0], 3.0, 0.12), (6.0, False))     # conso doublée sur le serveur

    def test_sans_essais(self):
        self.assertEqual(completer([], None, 0.12), (None, False))


class TestMemoire(unittest.TestCase):
    def test_ni_la_session_en_cours_ni_les_qualifs(self):
        m = MemoireLongue(":memory:")
        remplir(m)
        remplir(m, session="qualif", type_session="qualification 1", conso=5.0, n=30)
        remplir(m, session="course", type_session="course 1", conso=4.0, n=30)
        r = m.references("le_mans", "Ferrari 499P", sauf_session="course", sans_qualif=True)
        self.assertEqual((r["conso_l_tour"], r["tours_propres"]), (3.0, 8))

    def test_chaque_gomme_a_son_usure(self):
        m = MemoireLongue(":memory:")
        remplir(m, usure=1.0)
        remplir(m, session="tendres", compose="tendre", usure=2.0)
        self.assertEqual(m.references("le_mans", "Ferrari 499P", compose="tendre")["usure_par_roue"]["AVG"], 2.0)
        inconnue = m.references("le_mans", "Ferrari 499P", compose="dur")
        self.assertIsNone(inconnue["compose"])          # pas roulée : on prend tout, et on le dit

    def test_cout_d_un_arret(self):
        m = MemoireLongue(":memory:")
        self.assertEqual(m.cout_arret("Circuit de la Sarthe", "Hypercar"), {})
        c = {"voie_s": 40.0, "voie_mesuree": True, "fixe_s": 6.0, "plein_s": 28.0, "pneus_s": 9.0, "arrets_mesures": 4}
        m.enregistrer_cout_arret({**CTX, "session": "a"}, c)
        self.assertEqual(m.cout_arret("Circuit de la Sarthe", "Hypercar")["voie_s"], 40.0)
        ailleurs = m.cout_arret("Circuit de Spa-Francorchamps", "Hypercar")
        self.assertIsNone(ailleurs["voie_s"])           # la voie des stands dépend du circuit, pas le ravitaillement
        self.assertEqual(ailleurs["plein_s"], 28.0)
        self.assertEqual(m.cout_arret("Circuit de la Sarthe", "Hypercar", sauf_session="a"), {})

    def test_une_ancienne_memoire_s_ouvre_toujours(self):
        with tempfile.TemporaryDirectory() as d:
            m = MemoireLongue(Path(d) / "m.sqlite")
            remplir(m)
            m._cx.execute("DROP TABLE couts_arret")      # la base d'une version précédente
            m.fermer()
            m = MemoireLongue(Path(d) / "m.sqlite")
            self.assertEqual(m.cout_arret("Circuit de la Sarthe", "Hypercar"), {})
            self.assertEqual(m.references("le_mans", "Ferrari 499P")["tours_propres"], 8)
            m.fermer()


class TestGarage(unittest.TestCase):
    def test_un_retour_au_garage_n_est_pas_un_arret(self):
        v = mock.Mock(_arret_en_cours=None, arrets_mesures=[], usure_vue=True)
        for et, stands, garage in ((0, True, False), (30, True, True), (90, True, True), (100, False, False)):
            muret.suivre_arret(v, {"tours": 4, "aux_stands": stands, "au_garage": garage, "vitesse_kmh": 0}, et)
        self.assertTrue(v.arrets_mesures[0]["garage"])


class TestEnCourse(unittest.TestCase):
    """Des essais simulés, puis le départ de la course dans le même monde."""

    @classmethod
    def setUpClass(cls):
        cls.memoire = essais.rouler_essais(GRAINE)
        cls.avec, cls.sans = cls.partir(cls.memoire), cls.partir(None)

    @staticmethod
    def partir(memoire, usure=1.0, tours=0):
        c = courses.CourseJugee(GRAINE)
        c.m["usure"] *= usure
        s = SuiviCourse(c, memoire=memoire)
        while c.moi.tours < tours or c.moi.c % courses.LONGUEUR < 300 or c.moi.c < 0:
            c._pas(1.0)
            s.ingerer(c.lire())
        return s

    def test_le_plan_existe_des_le_depart(self):
        self.assertEqual(plan_course.analyse(self.sans), {})
        p = plan_course.analyse(self.avec)
        self.assertTrue(p["arrets"])
        self.assertFalse(p["box"])
        self.assertEqual(p["des_essais"], {"arret": True, "pneus": True, "conso": True})
        self.assertTrue(any("connu par ses essais" in x for x in plan_course.lignes(p)))

    def test_autonomie_et_usure_connues_avant_le_premier_tour(self):
        self.assertIsNone(reponses_rapides.repondre("combien de tours d'essence ?", self.sans))
        self.assertIsNotNone(reponses_rapides.repondre("combien de tours d'essence ?", self.avec))
        for r in self.avec.analyse_pneus()["roues"].values():
            self.assertGreater(r["usure_par_tour"], 0)
            self.assertLess(r["usure_fin_relais"], 100)

    def test_le_stratege_sait_d_ou_vient_le_chiffre(self):
        txt = contexte.construire_contexte(self.avec, "les pneus vont tenir ?", agent="strategie")
        self.assertIn("CE QUE SES ESSAIS ONT APPRIS", txt)
        self.assertIn("d'après ses essais", contexte.construire_contexte(self.avec, agent="strategie"))

    def test_apres_trois_tours_la_course_suffit(self):
        s = self.partir(self.memoire, tours=5)
        self.assertFalse(s.analyse_carburant()["conso_des_essais"])
        self.assertFalse(s.analyse_pneus()["usure_des_essais"])

    def test_usure_doublee_sur_le_serveur_les_essais_sont_oublies(self):
        s = self.partir(self.memoire, usure=2.0, tours=5)
        self.assertNotEqual(plan_course.pneus(s)[3], "essais")
        pire = max(r["usure_par_tour"] for r in s.analyse_pneus()["roues"].values())
        self.assertGreater(pire, 1.7 * max(s.acquis["usure"].values()))


class TestEnregistrementAutomatique(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for nom, valeur in (("FICHIER", Path(d.name) / "config.ini"), ("dossier", lambda: Path(d.name))):
            p = mock.patch.object(config, nom, valeur)
            p.start()
            self.addCleanup(p.stop)
        self.pont = fenetre.Pont("test", mock.Mock())
        self.pont._cfg["telemetrie"]["source"] = "lmu"
        self.pont._verifier_jeu = self.pont._verifier_volant = lambda: None
        self.suivi = mock.Mock(memoire=None)
        p = mock.patch("ingenieur.sources.ouvrir_suivi", return_value=self.suivi)
        self.ouvrir = p.start()
        self.addCleanup(p.stop)

    def tourner(self, tours=4):
        attentes = iter([False] * tours + [True])
        with mock.patch.object(self.pont, "_ferme") as f:
            f.wait.side_effect = lambda _: next(attentes)
            f.is_set.return_value = False
            self.pont._boucle()
            fin = time.monotonic() + 5
            while "suivi" in self.pont._occupe and time.monotonic() < fin:
                time.sleep(0.01)
            time.sleep(0.05)

    def test_le_jeu_repond_l_appli_enregistre(self):
        self.tourner()
        self.ouvrir.assert_not_called()             # jeu fermé : rien à lire
        self.pont._lampe("jeu", True, "")
        self.tourner()
        self.assertIs(self.pont._suivi_seul, self.suivi)

    def test_arrete_a_la_main_il_ne_repart_pas_seul(self):
        self.pont._lampe("jeu", True, "")
        self.tourner()
        self.pont.ne_plus_suivre()
        self.tourner()
        self.assertIsNone(self.pont._suivi_seul)
        self.assertEqual(self.ouvrir.call_count, 1)


if __name__ == "__main__":
    unittest.main()
