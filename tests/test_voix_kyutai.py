"""Voix : menu unique par agent, ordre des voix essayées, voix de l'appli, migration des anciens réglages."""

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


class DossierLivre(unittest.TestCase):
    """Un faux dossier voix_livrees/ avec des voix préparées par l'atelier."""
    noms = ()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        for nom in self.noms:
            (Path(self._tmp.name) / f"{nom}.safetensors").write_bytes(b"x")
        self._patch = mock.patch.object(V, "dossier_voix_livrees", return_value=Path(self._tmp.name))
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()


class TestOrdreDesVoix(unittest.TestCase):
    def test_kyutai_puis_en_ligne_puis_windows(self):
        self.assertEqual(voix_sans_son("").moteurs(), ["kyutai", "edge", "windows"])
        self.assertEqual(voix_sans_son("kyutai:jean").moteurs(), ["kyutai", "edge", "windows"])

    def test_en_ligne_choisie(self):
        self.assertEqual(voix_sans_son("en_ligne:fr-FR-RemyMultilingualNeural").moteurs(), ["edge", "kyutai", "windows"])

    def test_windows_seule(self):
        self.assertEqual(voix_sans_son("windows").moteurs(), ["windows"])

    def test_en_ligne_en_pause_apres_echecs(self):
        v = voix_sans_son("")
        v.edge_en_pause_jusqua = 10 ** 12
        self.assertEqual(v.moteurs(), ["kyutai", "windows"])


class TestMenuUnique(DossierLivre):
    noms = ("ingenieur", "Marc", "julie_la_strat")

    def test_catalogue_dans_l_ordre(self):
        choix = V.catalogue()
        libelles = list(choix)
        self.assertEqual(libelles[0], V.PAR_DEFAUT)
        self.assertEqual(libelles[1:4], ["Ingenieur (voix de l'appli)", "Julie la strat (voix de l'appli)",
                                         "Marc (voix de l'appli)"])
        self.assertEqual(choix["Marc (voix de l'appli)"], "appli:Marc")
        self.assertEqual(choix["Estelle (femme, française)"], "kyutai:estelle")
        self.assertEqual(choix["Rémy (en ligne, homme)"], "en_ligne:fr-FR-RemyMultilingualNeural")
        self.assertEqual(libelles[-1], V.WINDOWS)
        self.assertEqual(choix[V.WINDOWS], "windows")
        # Rien d'autre : pas de Voxtral, Supertonic, Piper ni « urgent »
        self.assertEqual(len(choix), 1 + 3 + len(V.VOIX_KYUTAI) + len(V.VOIX_EN_LIGNE) + 1)

    def test_resoudre(self):
        moteur, voix = V.resoudre("", "ingenieur")  # par défaut : la voix de l'appli « ingenieur »
        self.assertEqual(moteur, "kyutai")
        self.assertTrue(voix.endswith("ingenieur.safetensors"))
        self.assertEqual(V.resoudre("", "strategie"), ("kyutai", "estelle"))  # pas de voix « strategie » livrée
        self.assertTrue(V.resoudre("appli:Marc", "strategie")[1].endswith("Marc.safetensors"))
        self.assertEqual(V.resoudre("appli:Disparu", "strategie"), ("kyutai", "estelle"))  # voix retirée : défaut
        self.assertEqual(V.resoudre("kyutai:jean"), ("kyutai", "jean"))
        self.assertEqual(V.resoudre("en_ligne:fr-FR-VivienneMultilingualNeural"),
                         ("edge", "fr-FR-VivienneMultilingualNeural"))
        self.assertEqual(V.resoudre("windows"), ("windows", ""))

    def test_libelle(self):
        self.assertEqual(V.libelle("appli:Marc"), "Marc (voix de l'appli)")
        self.assertEqual(V.libelle("inconnu"), V.PAR_DEFAUT)

    def test_depuis_config(self):
        reglages = {"choix_ingenieur": "kyutai:jean", "choix_strategie": "appli:Marc", "effet_radio": "50",
                    "expressivite": "vivant"}
        with mock.patch.object(V.Voix, "__init__", return_value=None) as init:
            V.Voix.depuis_config(reglages, "ingenieur")
            self.assertEqual(init.call_args.args[:2], ("kyutai:jean", "ingenieur"))
            self.assertEqual(init.call_args.args[4:6], ("0", "aucun"))  # effet radio et bruits de micro retirés
            self.assertEqual(init.call_args.args[-1], "vivant")
            V.Voix.depuis_config(reglages, "strategie")
            self.assertEqual(init.call_args.args[:2], ("appli:Marc", "strategie"))
            self.assertEqual(init.call_args.args[4:6], ("0", "aucun"))
            with mock.patch.object(V, "EFFET_RADIO_ACTIF", True):  # le jour où il revient
                V.Voix.depuis_config(reglages, "strategie")
                self.assertEqual(init.call_args.args[4], "30")  # radio plus propre pour le stratège

    def test_dossier_livre_dans_le_depot(self):
        self._patch.stop()
        try:
            self.assertTrue((V.dossier_voix_livrees() / "LISEZMOI.txt").exists())
        finally:
            self._patch.start()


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
        self.assertEqual(v["choix_ingenieur"], "appli:Marc")
        self.assertEqual(v["choix_strategie"], "kyutai:jean")
        for vieille in ("moteur", "voix_kyutai", "jeton_hf", "voix_voxtral"):
            self.assertNotIn(vieille, v)

    def test_ma_voix_et_windows(self):
        v = self.migrer({"moteur": "kyutai", "voix_kyutai": "C:\\x\\ma_voix_calme.wav"})
        self.assertEqual(v["choix_ingenieur"], "")  # l'ancienne « ma voix » de l'appli n'existe plus : défaut
        v = self.migrer({"moteur": "windows"})
        self.assertEqual((v["choix_ingenieur"], v["choix_strategie"]), ("windows", "windows"))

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
