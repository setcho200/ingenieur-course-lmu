"""Voix : menu unique par agent, ordre des voix essayées, migration des anciens réglages."""

import configparser
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import config as C  # noqa: E402
from ingenieur import voix as V  # noqa: E402


def voix_sans_son(choix="", agent="ingenieur"):
    v = V.Voix.__new__(V.Voix)  # sans ouvrir de sortie audio
    v.moteur, _ = V.resoudre(choix, agent)
    v.edge_en_pause_jusqua = 0.0
    return v


class TestOrdreDesVoix(unittest.TestCase):
    def test_kitten_puis_en_ligne_puis_windows(self):
        self.assertEqual(voix_sans_son("").moteurs(), ["kitten", "edge", "windows"])
        self.assertEqual(voix_sans_son("kitten:louis").moteurs(), ["kitten", "edge", "windows"])

    def test_en_ligne_choisie(self):
        self.assertEqual(voix_sans_son("en_ligne:fr-FR-RemyMultilingualNeural").moteurs(), ["edge", "kitten", "windows"])

    def test_windows_seule(self):
        self.assertEqual(voix_sans_son("windows").moteurs(), ["windows"])

    def test_en_ligne_en_pause_apres_echecs(self):
        v = voix_sans_son("")
        v.edge_en_pause_jusqua = 10 ** 12
        self.assertEqual(v.moteurs(), ["kitten", "windows"])


class TestMenuUnique(unittest.TestCase):
    def test_catalogue_dans_l_ordre(self):
        choix = V.catalogue()
        libelles = list(choix)
        self.assertEqual(libelles[:2], [V.PAR_DEFAUT, "Julien (homme)"])
        self.assertEqual(choix["Julien (homme)"], "kitten:julien")
        self.assertEqual(choix["Camille (femme)"], "kitten:camille")
        self.assertEqual(choix["Rémy (en ligne, homme)"], "en_ligne:fr-FR-RemyMultilingualNeural")
        self.assertEqual((libelles[-1], choix[V.WINDOWS]), (V.WINDOWS, "windows"))
        self.assertEqual(len(choix), 1 + 8 + 2 + 1)  # rien d'autre dans le menu

    def test_resoudre(self):
        self.assertEqual(V.resoudre("", "ingenieur"), ("kitten", "julien"))
        self.assertEqual(V.resoudre("", "strategie"), ("kitten", "camille"))
        self.assertEqual(V.resoudre("kitten:louis", "strategie"), ("kitten", "louis"))
        self.assertEqual(V.resoudre("en_ligne:fr-FR-VivienneMultilingualNeural"),
                         ("edge", "fr-FR-VivienneMultilingualNeural"))
        self.assertEqual(V.resoudre("windows"), ("windows", ""))

    def test_anciennes_voix_kyutai_donnent_la_voix_par_defaut(self):
        for ancien in ("appli:Marc", "kyutai:marius", "kitten:inconnu"):
            self.assertEqual(V.resoudre(ancien, "strategie"), ("kitten", "camille"))
            self.assertEqual(V.libelle(ancien), V.PAR_DEFAUT)

    def test_depuis_config(self):
        reglages = {"choix_ingenieur": "kitten:louis", "choix_strategie": "kitten:manon", "effet_radio": "50"}
        with mock.patch.object(V.Voix, "__init__", return_value=None) as init:
            V.Voix.depuis_config(reglages, "ingenieur")
            self.assertEqual(init.call_args.args[:2], ("kitten:louis", "ingenieur"))
            self.assertEqual(init.call_args.args[4:6], ("0", "aucun"))  # effet radio et bruits de micro retirés
            V.Voix.depuis_config(reglages, "strategie")
            self.assertEqual(init.call_args.args[:2], ("kitten:manon", "strategie"))
            self.assertEqual(init.call_args.args[4:6], ("0", "aucun"))
            with mock.patch.object(V, "EFFET_RADIO_ACTIF", True):  # le jour où il revient
                V.Voix.depuis_config(reglages, "strategie")
                self.assertEqual(init.call_args.args[4], "30")  # radio plus propre pour le stratège


class TestMigration(unittest.TestCase):
    def migrer(self, voix):
        lu = configparser.ConfigParser(interpolation=None)
        lu.read_dict({"voix": voix})
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read_dict(C.DEFAUTS)
        cfg.read_dict({"voix": voix})
        C.migrer_voix(lu, cfg)
        return cfg["voix"]

    def test_anciens_reglages(self):
        v = self.migrer({"moteur": "auto", "voix_kyutai": "C:\\Prog\\voix_livrees\\Marc.safetensors",
                         "voix_kyutai_strategie": "jean", "jeton_hf": "hf_secret", "voix_voxtral": "voice_592"})
        self.assertEqual((v["choix_ingenieur"], v["choix_strategie"]), ("", ""))
        for vieille in ("moteur", "voix_kyutai", "jeton_hf", "voix_voxtral"):
            self.assertNotIn(vieille, v)

    def test_voix_kyutai_du_menu_precedent(self):
        v = self.migrer({"choix_ingenieur": "appli:Julien", "choix_strategie": "kyutai:estelle", "expressivite": "vivant"})
        self.assertEqual((v["choix_ingenieur"], v["choix_strategie"]), ("", ""))
        self.assertNotIn("expressivite", v)

    def test_windows_et_en_ligne_gardes(self):
        v = self.migrer({"moteur": "windows"})
        self.assertEqual((v["choix_ingenieur"], v["choix_strategie"]), ("windows", "windows"))
        v = self.migrer({"choix_ingenieur": "en_ligne:fr-FR-RemyMultilingualNeural", "choix_strategie": "kitten:chloe"})
        self.assertEqual(v["choix_ingenieur"], "en_ligne:fr-FR-RemyMultilingualNeural")
        self.assertEqual(v["choix_strategie"], "kitten:chloe")

    def test_choix_deja_fait_garde(self):
        v = self.migrer({"choix_ingenieur": "windows", "choix_strategie": "", "voix_kyutai": "jean"})
        self.assertEqual(v["choix_ingenieur"], "windows")


class TestAtelier(unittest.TestCase):
    def test_voix_a_preparer(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "outils"))
        import preparer_voix as P
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as out:
            for nom in ("Marc.m4a", "LISEZMOI.md", "Léa.mp3"):
                (Path(src) / nom).write_bytes(b"x")
            (Path(out) / "Léa.safetensors").write_bytes(b"x")
            self.assertEqual([c.name for _, c in P.a_preparer(src, out)], ["Marc.safetensors"])

    def test_version_suivante(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "outils"))
        import version_suivante as VS
        self.assertEqual(VS.suivante("0.9.2"), "0.9.3")
        self.assertEqual(VS.suivante("1.0.9"), "1.0.10")


if __name__ == "__main__":
    unittest.main()
