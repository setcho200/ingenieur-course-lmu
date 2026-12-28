"""Voix : un seul menu pour les deux agents, ordre des voix essayées, migration des anciens réglages."""

import configparser
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import config as C  # noqa: E402
from ingenieur import voix as V  # noqa: E402


def voix_sans_son(choix=""):
    v = V.Voix.__new__(V.Voix)  # sans ouvrir de sortie audio
    v.moteur = V.moteur_choisi(choix)
    v.edge_en_pause_jusqua = 0.0
    return v


class TestOrdreDesVoix(unittest.TestCase):
    def test_julien_puis_remy_puis_windows(self):
        self.assertEqual(voix_sans_son("").moteurs(), ["kitten", "edge", "windows"])

    def test_remy_choisi(self):
        self.assertEqual(voix_sans_son(V.SECOURS).moteurs(), ["edge", "kitten", "windows"])

    def test_remy_en_pause_apres_echecs(self):
        v = voix_sans_son("")
        v.edge_en_pause_jusqua = 10 ** 12
        self.assertEqual(v.moteurs(), ["kitten", "windows"])


class TestMenu(unittest.TestCase):
    def test_deux_choix_julien_d_abord(self):
        self.assertEqual(list(V.MENU.values()), ["", V.SECOURS])
        self.assertTrue(next(iter(V.MENU)).startswith("Julien"))
        self.assertTrue(V.libelle("inconnu").startswith("Julien"))
        self.assertTrue(V.libelle(V.SECOURS).startswith("Rémy"))

    def test_meme_voix_pour_les_deux_agents(self):
        for choix in ("", V.SECOURS):
            with mock.patch.object(V.Voix, "__init__", return_value=None) as init:
                for agent in ("ingenieur", "strategie"):
                    V.Voix.depuis_config({"choix": choix, "effet_radio": "50"}, agent)
                    self.assertEqual(init.call_args.args[0], choix)
                    self.assertEqual(init.call_args.args[3:5], ("0", "aucun"))  # effet radio et bruits de micro retirés

    def test_effet_radio_plus_propre_pour_le_stratege(self):    # le jour où il revient
        with mock.patch.object(V.Voix, "__init__", return_value=None) as init, mock.patch.object(V, "EFFET_RADIO_ACTIF", True):
            V.Voix.depuis_config({"effet_radio": "50"}, "strategie")
            self.assertEqual(init.call_args.args[3], "30")


class TestMigration(unittest.TestCase):
    def migrer(self, voix):
        lu = configparser.ConfigParser(interpolation=None)
        lu.read_dict({"voix": voix})
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read_dict(C.DEFAUTS)
        cfg.read_dict({"voix": voix})
        C.migrer_voix(lu, cfg)
        return cfg["voix"]

    def test_toutes_les_anciennes_voix_donnent_julien(self):
        for avant in ({"moteur": "auto", "voix_kyutai": "marius", "jeton_hf": "hf_secret"}, {"moteur": "windows"},
                      {"choix_ingenieur": "appli:Julien", "choix_strategie": "kitten:chloe"}):
            v = self.migrer(avant)
            self.assertEqual(v["choix"], "")
            for vieille in avant:
                self.assertNotIn(vieille, v)

    def test_nouveau_choix_garde(self):
        self.assertEqual(self.migrer({"choix": V.SECOURS, "sortie": "HyperX"})["choix"], V.SECOURS)


if __name__ == "__main__":
    unittest.main()
