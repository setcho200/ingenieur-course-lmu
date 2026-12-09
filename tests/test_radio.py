"""Tests de l'effet radio et des bruits d'ouverture / fermeture du micro."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import radio_fx  # noqa: E402

SR = 44100


class TestRadio(unittest.TestCase):
    def setUp(self):
        t = np.arange(SR) / SR
        # Un grave (100 Hz) et un médium (1 kHz) : la radio doit garder le médium et couper le grave.
        self.x = (0.4 * np.sin(2 * np.pi * 100 * t) + 0.4 * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)

    def energie(self, x, f):
        spectre = np.abs(np.fft.rfft(x))
        freqs = np.fft.rfftfreq(len(x), 1 / SR)
        return spectre[np.argmin(np.abs(freqs - f))]

    def test_zero_pour_cent_ne_change_rien(self):
        np.testing.assert_array_equal(radio_fx.appliquer_effet(self.x, SR, 0), self.x)

    def test_effet_coupe_les_graves(self):
        y = radio_fx.appliquer_effet(self.x, SR, 100)
        self.assertEqual(len(y), len(self.x))
        self.assertTrue(np.isfinite(y).all())
        self.assertLessEqual(float(np.max(np.abs(y))), 1.0)
        rapport_avant = self.energie(self.x, 100) / self.energie(self.x, 1000)
        rapport_apres = self.energie(y, 100) / self.energie(y, 1000)
        self.assertLess(rapport_apres, rapport_avant / 10)

    def test_bruits_du_micro(self):
        for son in (radio_fx.son_ouverture(SR), radio_fx.son_fermeture(SR), radio_fx.bip(SR)):
            self.assertTrue(0.05 < len(son) / SR < 0.4)
            self.assertTrue(np.isfinite(son).all())
            self.assertLessEqual(float(np.max(np.abs(son))), 1.0)


if __name__ == "__main__":
    unittest.main()
