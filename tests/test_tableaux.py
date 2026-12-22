"""Les tableaux d'endurance : sessions gardées sur le disque, chiffres des pages, assistant, et ce que la page demande."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from ingenieur import assistant, config, fenetre, simulateur, tableau
from telemetrie import archive
from telemetrie.suivi import SuiviCourse


def net(x):
    """Ce que la page reçoit vraiment : du JSON strict, sans NaN."""
    return json.loads(json.dumps(x, allow_nan=False))


class TestPassages(unittest.TestCase):
    def test_un_passage_rate_se_deduit_des_voisins(self):
        self.assertEqual(archive._combler([0.0, 1.0, None, 3.0, 4.0]), [0.0, 1.0, 2.0, 3.0, 4.0])

    def test_la_ligne_ratee_se_prolonge(self):
        self.assertEqual(archive._combler([None, 11.0, 12.0, 13.0])[0], 10.0)

    def test_un_vrai_trou_rend_le_tour_inutilisable(self):
        self.assertIsNone(archive.passages([0.0, None, None, None, None, 5.0, 6.0]))
        self.assertIsNone(archive.passages(None))

    def test_temps_dans_un_virage(self):
        p = archive.passages([float(i) for i in range(201)])
        self.assertAlmostEqual(archive.temps_entre(p, 0.25, 0.5), 50.0, delta=0.1)


class TestTableaux(unittest.TestCase):
    """Une vraie (fausse) course : 1 h 15 roulée en accéléré, avec un arrêt."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.dossier = Path(cls.temp.name)
        with mock.patch.object(simulateur, "DUREE_COURSE_S", 14400):
            cls.suivi = SuiviCourse(simulateur.SimulateurCourse(graine=3, debut_s=4500), dossier_historique=cls.dossier / "historique")
            cls.suivi.source.avance_rapide(cls.suivi._ingerer_simulation, pas=0.25)
        cls.archives = archive.Archives(cls.dossier / "courses").toutes()

    def test_la_session_est_gardee_sur_le_disque(self):
        self.assertEqual(len(self.archives), 1)
        c = self.archives[0][1]
        self.assertGreater(len(c["tours"]), 15)
        self.assertEqual(len(c["trace"]), 400)
        self.assertTrue(c["simulation"])
        self.assertFalse(list((self.dossier / "courses").glob("*.tmp")))

    def test_un_fichier_abime_est_ignore(self):
        d = self.dossier / "abime"
        d.mkdir()
        (d / "x.json").write_text("{pas du json", encoding="utf-8")
        self.assertEqual(archive.Archives(d).toutes(), [])

    def test_revoir(self):
        r = net(tableau.revoir(self.archives[0][1]))
        self.assertEqual(sum(p["n"] for p in r["pilotes"]), len(r["tours"]))
        self.assertTrue(r["arrets"])
        for p in r["pertes"]:
            self.assertGreater(p["s"], 0)
            jaunes = [t["num"] for t in self.archives[0][1]["tours"] if t.get("jaune")]
            self.assertNotIn(p["n"], jaunes)   # un drapeau jaune n'est pas une erreur du pilote

    def test_direct(self):
        d = net(tableau.direct(self.suivi))
        moi = [v for v in d["classement"] if v["moi"]]
        self.assertEqual(len(moi), 1)
        self.assertEqual(moi[0]["p"], d["position"])
        self.assertEqual([b["etat"] for b in d["blocs"]].count("en piste"), 1)

    def test_direct_suit_le_planning_de_l_equipe(self):
        plan = {"circuit": "le_mans", "T": 4, "pil": ["Léo", "Zoé"], "blocs": [[0, 0, 2], [1, 2, 4]]}
        d = tableau.direct(self.suivi, plan)
        self.assertIn("Zoé", d["pil"])

    def test_preparer(self):
        p = net(tableau.preparer(self.archives, "le_mans"))
        self.assertTrue(p["essais"])
        self.assertTrue(all(len(x) == 3 for e in p["essais"] for x in e["l"]))
        self.assertEqual(p["essais"][0]["plein"], 100)

    def test_preparer_sans_aucun_essai(self):
        p = net(tableau.preparer([], "le_mans"))
        self.assertEqual(p["essais"], [])
        self.assertEqual(p["cout"]["arrets_mesures"], 0)   # la page écrit « estimée »


class TestAssistant(unittest.TestCase):
    def test_proposition_separee_du_texte(self):
        t, a = assistant.separer('Échange-les.\nPLAN: {"echange": [1, 2]}')
        self.assertEqual((t, a), ("Échange-les.", {"echange": [1, 2]}))

    def test_proposition_absurde_ignoree(self):
        for x in ('{"echange": ["a", 2]}', '{"hypothese": {"tour": -5}}', '{"effacer": true}', "n'importe quoi"):
            self.assertIsNone(assistant.separer("Oui.\nPLAN: " + x)[1], x)

    def test_sans_proposition(self):
        self.assertEqual(assistant.separer("Tout va bien."), ("Tout va bien.", None))


class TestPagesDansLaFenetre(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        neuf = Path(dossier.name) / "jamais_cree"   # premier lancement : le dossier des réglages n'existe pas encore
        for nom, valeur in (("FICHIER", neuf / "config.ini"), ("dossier", lambda: neuf)):
            correctif = mock.patch.object(config, nom, valeur)
            correctif.start()
            self.addCleanup(correctif.stop)
        self.pont = fenetre.Pont("test", mock.Mock())

    def test_sans_aucune_donnee(self):
        self.assertEqual(self.pont.sessions(), [])
        self.assertIsNone(self.pont.direct())
        self.assertIsNone(self.pont.relief())
        self.assertIsNone(self.pont.revoir("inconnue"))
        self.assertGreater(len(self.pont.circuits()), 5)

    def test_les_plannings_survivent(self):
        p = [{"id": "p1", "circuit": "le_mans", "T": 6, "pil": ["Zoé"], "blocs": [[0, 0, 6]]}]
        self.pont.enregistrer_plans(p)
        self.assertEqual(fenetre.Pont("test", mock.Mock()).plans(), p)

    def attendre_reponse(self):
        for _ in range(200):
            d = self.pont.etat()["demande"]
            if d and d["fini"]:
                return d
            time.sleep(0.01)
        self.fail("pas de réponse")

    def test_question_a_l_assistant(self):
        ia = mock.Mock()
        ia.repondre.return_value = 'Oui.\nPLAN: {"echange": [1, 2]}'
        with mock.patch.object(self.pont, "_ia", return_value=ia):
            self.assertIsNotNone(self.pont.demander("preparer", "On échange ?", "Relais : 1. Zoé"))
            d = self.attendre_reponse()
        self.assertEqual((d["texte"], d["action"], d["erreur"]), ("Oui.", {"echange": [1, 2]}, False))
        self.assertIn("Zoé", ia.repondre.call_args[0][1])
        self.assertIsNone(self.pont.demander("inconnue", "x"))
        self.assertIsNone(self.pont.demander("preparer", "  "))

    def test_ia_en_panne(self):
        with mock.patch.object(self.pont, "_ia", side_effect=RuntimeError("Claude n'est pas connecté.")), mock.patch("traceback.print_exc"):
            self.pont.demander("revoir", "Où a-t-on perdu ?")
            d = self.attendre_reponse()
        self.assertTrue(d["erreur"])
        self.assertIn("connecté", d["texte"])


if __name__ == "__main__":
    unittest.main()
