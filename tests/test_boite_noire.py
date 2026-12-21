"""Tests de la boîte noire : une course rejouée doit redonner exactement les mêmes analyses.

Lancement : python -m unittest tests.test_boite_noire
"""

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur import sources  # noqa: E402
from ingenieur.contexte import construire_contexte  # noqa: E402
from ingenieur.simulateur import SimulateurCourse  # noqa: E402
from telemetrie.boite_noire import (Enregistreur, SourceEnregistree, SourceRejeu, _appliquer, _changement,  # noqa: E402
                                    faire_de_la_place, lectures, rejouer)
from telemetrie.suivi import SuiviCourse  # noqa: E402


def json_de(x):
    return json.dumps(x, default=str, ensure_ascii=False)


class FausseSource:
    """Source minimale, qui renvoie les états qu'on lui donne."""
    nom_jeu = "test"
    simulation = False

    def __init__(self, etats):
        self.etats = list(etats)

    def lire(self):
        return self.etats.pop(0)

    def lire_rapide(self):
        return {"t": 1.0}

    def fermer(self):
        pass


def etat(circuit="Spa", session="course 1", t=0.0, flux=()):
    return {"connecte": True, "session": {"circuit": circuit, "type": session, "temps_ecoule_s": t},
            "flux_evenements": list(flux)}


class TestCourseEntiere(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dossier = tempfile.TemporaryDirectory()
        cls.fichier = Path(cls.dossier.name) / "course.jsonl.gz"
        sim = SimulateurCourse(graine=4)
        cls.suivi = SuiviCourse(sim)
        boite = Enregistreur(cls.fichier, {"circuit": "Le Mans", "session": "course 1"})
        sim.lire_rapide(avancer=False)
        for _ in range(9000):  # 15 minutes : quatre tours
            sim._pas(0.1)
            e = sim.lire(avancer=False)
            t = e["session"]["temps_ecoule_s"]
            boite.noter("L", e, t)
            cls.suivi.ingerer(e)
            r = sim.lire_rapide(avancer=False)
            if r:
                boite.noter("R", r, t)
                cls.suivi.ingerer_rapide(r)
        boite.fermer()
        cls.rejouee = rejouer(cls.fichier, SuiviCourse(None))

    @classmethod
    def tearDownClass(cls):
        cls.dossier.cleanup()

    def test_memes_analyses(self):
        self.assertGreaterEqual(len(self.suivi.tours_joueur), 3)
        self.assertEqual(json_de(self.suivi.analyse()), json_de(self.rejouee.analyse()))
        self.assertEqual(construire_contexte(self.suivi), construire_contexte(self.rejouee))
        self.assertEqual(json_de(self.suivi.analyse_coach()), json_de(self.rejouee.analyse_coach()))

    def test_memes_annonces(self):
        self.assertTrue(self.suivi.alertes)
        self.assertEqual(list(self.suivi.alertes), list(self.rejouee.alertes))

    def test_place_raisonnable(self):
        self.assertLess(self.fichier.stat().st_size * 4, 100e6)  # moins de 100 Mo par heure

    def test_fichier_coupe_net(self):
        coupe = Path(self.dossier.name) / "coupe.jsonl.gz"
        coupe.write_bytes(self.fichier.read_bytes()[:self.fichier.stat().st_size // 2])
        total = sum(1 for _ in lectures(self.fichier))
        lues = sum(1 for _ in lectures(coupe))
        self.assertGreater(lues, total * 0.3)
        self.assertLess(lues, total)


class TestChangements(unittest.TestCase):
    def test_aller_retour(self):
        suite = [{"a": 1, "l": [1, {"x": 2}], "s": {"k": None}}, {"a": 1.0, "l": [1, {"x": 3}], "s": {}},
                 {"l": [1], "s": {"k": None}, "n": (1, 2)}, {"a": True, "l": [], "s": None}, {"a": 1, "l": [], "s": {"d": 1}}]
        ref, lu = None, None
        for v in suite:
            avant = copy.deepcopy(lu)
            precedent = lu
            c, ref = _changement(ref, v)
            lu = _appliquer(lu, json.loads(json.dumps(c)))
            self.assertEqual(json.dumps(lu, sort_keys=True), json.dumps(v, sort_keys=True))
            self.assertEqual(precedent, avant)  # la lecture précédente n'est jamais modifiée


class TestSources(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dossier = Path(d.name)

    def fichiers(self):
        return sorted(self.dossier.glob("*.jsonl.gz"))

    def test_un_fichier_par_session(self):
        s = SourceEnregistree(FausseSource([{"connecte": False}, etat(t=1), etat(t=2), etat(session="qualification 1", t=3),
                                            etat(session="qualification 1", t=90),
                                            etat(session="qualification 1", t=0)]), self.dossier)
        self.assertFalse(hasattr(s, "avance_rapide"))
        for _ in range(6):
            s.lire()
            s.lire_rapide()
        s.fermer()
        self.assertEqual(len(self.fichiers()), 3)
        self.assertIsNone(s.erreur_boite_noire)
        self.assertEqual(sum(1 for f in self.fichiers() for x in lectures(f)), 10)

    def test_disque_impossible(self):
        obstacle = self.dossier / "fichier"
        obstacle.write_text("x")
        s = SourceEnregistree(FausseSource([etat(t=i) for i in range(3)]), obstacle)
        self.assertEqual([s.lire()["session"]["temps_ecoule_s"] for _ in range(3)], [0, 1, 2])
        s.enregistreur._fil.join(5)
        s.lire_rapide()
        self.assertTrue(s.erreur_boite_noire)

    def test_place(self):
        for i in range(4):
            f = self.dossier / f"{i}.jsonl.gz"
            f.write_bytes(b"0" * 1000)
            os.utime(f, (i, i))
        (self.dossier / "a_moi.txt").write_bytes(b"0" * 9000)
        faire_de_la_place(self.dossier, 0.0025)
        self.assertEqual([f.name for f in self.fichiers()], ["2.jsonl.gz", "3.jsonl.gz"])
        self.assertTrue((self.dossier / "a_moi.txt").exists())

    def test_rejeu_temps_reel(self):
        f = self.dossier / "r.jsonl.gz"
        b = Enregistreur(f)
        for i in range(5):
            b.noter("L", etat(t=i, flux=[{"n": i}]), i)
            b.noter("R", {"t": i}, i)
        b.fermer()
        heure = [100.0]
        r = SourceRejeu(f, horloge=lambda: heure[0])
        self.assertEqual(r.lire()["session"]["temps_ecoule_s"], 0)
        heure[0] += 2.5  # deux lectures d'un coup : aucun événement perdu ni répété
        e = r.lire()
        self.assertEqual((e["session"]["temps_ecoule_s"], [x["n"] for x in e["flux_evenements"]]), (2, [1, 2]))
        self.assertEqual(r.lire()["flux_evenements"], [])
        self.assertEqual(r.lire_rapide(), {"t": 2})
        heure[0] += 100
        self.assertEqual(r.lire()["session"]["temps_ecoule_s"], 4)
        self.assertTrue(r.termine)
        r.fermer()

    def test_reglages(self):
        with mock.patch.object(sources.config, "dossier", return_value=self.dossier):
            self.assertIsInstance(sources.ouvrir_source("lmu"), SourceEnregistree)
            f = self.dossier / "r.jsonl.gz"
            b = Enregistreur(f)
            b.noter("L", etat(), 0)
            b.fermer()
            cfg = sources.config.charger()
            cfg["telemetrie"].update({"boite_noire": "non", "rejeu": str(f)})
            with mock.patch.object(sources.config, "charger", return_value=cfg):
                self.assertNotIsInstance(sources.ouvrir_source("lmu"), SourceEnregistree)
                suivi = sources.ouvrir_suivi("rejeu", demarrer=False)
                self.assertIsNone(suivi.memoire)
                self.assertIsNone(suivi.dossier_historique)
                suivi.source.fermer()


if __name__ == "__main__":
    unittest.main()
