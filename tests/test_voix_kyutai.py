"""Voix Kyutai : ordre des voix essayées et réglages des deux agents (sans télécharger le modèle)."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import voix as V  # noqa: E402


def voix_sans_son(moteur, kyutai="marius"):
    v = V.Voix.__new__(V.Voix)  # sans ouvrir de sortie audio
    v.moteur, v.voix_kyutai, v.expressivite, v.edge_en_pause_jusqua = moteur, kyutai, "normal", 0.0
    return v


class TestVoixKyutai(unittest.TestCase):
    def test_auto_prefere_kyutai_si_telechargee(self):
        with mock.patch.object(V, "kyutai_presente", return_value=True):
            self.assertEqual(voix_sans_son("auto").moteurs()[:2], ["kyutai", "edge"])
        with mock.patch.object(V, "kyutai_presente", return_value=False):
            self.assertEqual(voix_sans_son("auto").moteurs()[0], "edge")

    def test_kyutai_choisie_garde_des_secours(self):
        self.assertEqual(voix_sans_son("kyutai").moteurs(), ["kyutai", "edge", "supertonic", "piper", "windows"])

    def test_voix_des_deux_agents(self):
        reglages = {"moteur": "kyutai", "voix_kyutai": "jean", "voix_kyutai_strategie": "", "expressivite": "vivant"}
        with mock.patch.object(V.Voix, "__init__", return_value=None) as init:
            V.Voix.depuis_config(reglages, "ingenieur")
            self.assertEqual(init.call_args.args[-2:], ("jean", "vivant"))
            V.Voix.depuis_config(reglages, "strategie")
            self.assertEqual(init.call_args.args[-2:], ("estelle", "vivant"))

    def test_catalogue(self):
        self.assertIn("estelle", V.VOIX_KYUTAI.values())
        self.assertLess(V.EXPRESSIVITES["calme"], V.EXPRESSIVITES["vivant"])


if __name__ == "__main__":
    unittest.main()
