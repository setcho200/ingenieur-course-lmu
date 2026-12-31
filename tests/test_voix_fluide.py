"""Pas de grosse pause dans la voix : silences retirés, pauses selon la ponctuation, longues phrases en deux morceaux."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import voix as V  # noqa: E402

SR = 24000


def son(*parties):
    """(durée, volume) -> un son qui alterne parole et silence."""
    return np.concatenate([v * np.sin(np.arange(int(d * SR)) / 20) for d, v in parties]).astype(np.float32)


class TestResserrer(unittest.TestCase):
    def test_silences_retires_et_pause_selon_la_ponctuation(self):
        x = son((0.32, 0), (1.0, 0.5), (0.6, 0))
        self.assertAlmostEqual(len(V.resserrer(x, SR, "Box ce tour.")) / SR, 1.0 + 2 * V.MARGE_S + V.PAUSE_PHRASE_S, delta=0.03)
        self.assertAlmostEqual(len(V.resserrer(x, SR, "Tu as raison,")) / SR, 1.0 + 2 * V.MARGE_S + V.PAUSE_VIRGULE_S, delta=0.03)

    def test_trou_au_milieu_raccourci_petite_pause_gardee(self):
        long = V.resserrer(son((1, 0.5), (0.5, 0), (1, 0.5)), SR, "a.")
        court = V.resserrer(son((1, 0.5), (0.1, 0), (1, 0.5)), SR, "a.")
        self.assertAlmostEqual((len(long) - len(court)) / SR, V.PAUSE_MAX_S - 0.1, delta=0.03)

    def test_toute_la_parole_est_gardee(self):
        x = son((0.3, 0), (0.5, 0.5), (0.4, 0), (0.05, 0.003), (0.5, 0))  # le « t » de « quarante »
        self.assertAlmostEqual(float((V.resserrer(x, SR, "a.") ** 2).sum()), float((x ** 2).sum()), delta=0.001)

    def test_son_vide_ou_silencieux(self):
        for x in (np.zeros(0, np.float32), np.zeros(SR, np.float32)):
            self.assertEqual(len(V.resserrer(x, SR, "a.")), len(x))


class TestCouperLongue(unittest.TestCase):
    def test_coupe_au_milieu_sans_rien_perdre(self):
        p = "Il pleut : les slicks tiennent encore, mais dès 5 pour cent d'humidité, il faut passer aux pneus pluie."
        morceaux = V.couper_longue(p)
        self.assertEqual(len(morceaux), 2)
        self.assertEqual(" ".join(morceaux), p)

    def test_phrase_courte_ou_sans_virgule_entiere(self):
        for p in ("Box ce tour, on change les pneus.", "Ce tour il faut absolument que tu rentres au stand pour changer les quatre pneus."):
            self.assertEqual(V.couper_longue(p), [p])


class TestDemarrage(unittest.TestCase):
    def test_julien_attendu_pendant_son_chargement(self):
        v = V.Voix.__new__(V.Voix)
        v.echecs_kitten = v.lenteurs_kitten = 0
        x = (np.zeros(SR, np.float32), SR)
        with mock.patch.object(v, "moteurs", return_value=["kitten"]), mock.patch.object(V.kitten, "disponible", return_value=True), \
                mock.patch.object(V, "synthese_kitten", return_value=x) as dire:
            for modele, attente in ((None, V.CHARGEMENT_KITTEN_S), (object(), V.ATTENTE_KITTEN_S)):
                with mock.patch.dict(V._kitten, {"modele": modele}):
                    v.synthetiser_brut("Radio OK.")
                self.assertEqual(dire.call_args.kwargs["attente"], attente)


if __name__ == "__main__":
    unittest.main()
