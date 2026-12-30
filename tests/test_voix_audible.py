"""La voix doit s'entendre : sortie rouverte après un silence, niveau régulier, ton énergique par défaut."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import config, kitten, voix as V  # noqa: E402


def voix(**k):
    with mock.patch.object(V.kitten, "disponible", return_value=False):
        return V.Voix(**k)


class TestReveil(unittest.TestCase):
    def test_sortie_rouverte_apres_un_silence_seulement(self):
        v = voix()
        with mock.patch.object(V, "ouvrir_sortie", wraps=V.ouvrir_sortie) as ouvrir:
            V._activite = time.monotonic() - V.INACTIVITE_S - 1
            v.reveiller()
            self.assertEqual(ouvrir.call_count, 1)
            self.assertTrue(V.pygame.mixer.get_busy())  # le souffle garde le casque éveillé
            v.reveiller()  # une réponse vient de commencer : on ne coupe rien
            self.assertEqual(ouvrir.call_count, 1)

    def test_casque_rebranche_retrouve(self):
        with mock.patch.object(V, "sorties_audio", return_value=["Haut-parleurs"]):
            v = voix(sortie="HyperX")
        self.assertFalse(v.sortie_trouvee)
        with mock.patch.object(V, "sorties_audio", return_value=["Haut-parleurs", "Casque HyperX"]), \
                mock.patch.object(V, "ouvrir_sortie", return_value=(44100, 2)) as ouvrir:
            V._activite = 0
            with mock.patch.object(V.time, "monotonic", return_value=1000.0):
                v.reveiller()
        ouvrir.assert_called_once_with("Casque HyperX")
        self.assertEqual(v.nom_sortie(), "Casque HyperX")

    def test_reveil_rate_ne_bloque_pas_la_reponse(self):
        v = voix()
        V._activite = time.monotonic() - 60
        with mock.patch.object(V, "ouvrir_sortie", side_effect=RuntimeError("débranché")):
            v.reveiller()

    def test_une_reponse_reveille_puis_se_joue(self):
        v = voix()
        V._activite = time.monotonic() - 60
        son = (0.1 * np.sin(np.arange(4800) / 10).astype(np.float32), 24000)
        with mock.patch.object(v, "synthetiser_brut", return_value=son), \
                mock.patch.object(V, "ouvrir_sortie", wraps=V.ouvrir_sortie) as ouvrir:
            self.assertFalse(v.dire("Box ce tour. On change les pneus."))
        self.assertEqual(ouvrir.call_count, 1)


class TestNiveau(unittest.TestCase):
    def test_meme_niveau_malgre_une_pointe(self):
        x = 0.05 * np.sin(np.arange(24000) / 20).astype(np.float32)
        pointe = x.copy()
        pointe[5000] = 0.9
        for y in (x, pointe):
            sortie = V.arrondir(V.egaliser(y, 24000) * 1.5)
            self.assertLessEqual(np.abs(sortie).max(), 1.0)
            self.assertAlmostEqual(float(np.sqrt((sortie ** 2).mean())), V.NIVEAU_VOIX * 1.5, delta=0.05)

    def test_silence_reste_silence(self):
        self.assertEqual(V.egaliser(np.zeros(2400, np.float32), 24000).max(), 0)


class TestTon(unittest.TestCase):
    def test_style_selon_le_ton(self):
        self.assertEqual(voix().style, kitten.ENERGIQUE)
        self.assertEqual(voix(ton="calme").style, V.JULIEN)

    def ton_apres(self, contenu):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "config.ini"
            f.write_text(contenu, encoding="utf-8")
            with mock.patch.object(config, "FICHIER", f):
                return config.charger()["ingenieur"]["ton"]

    def test_ancien_defaut_devient_energique(self):
        self.assertEqual(self.ton_apres("[ingenieur]\nton = calme\n"), "energique")
        self.assertEqual(self.ton_apres("[ingenieur]\nton = motivant\n"), "energique")
        self.assertEqual(self.ton_apres("[ingenieur]\nton = direct\n"), "direct")
        self.assertEqual(self.ton_apres("[ingenieur]\nton = calme\nton_choix = 2\n"), "calme")


if __name__ == "__main__":
    unittest.main()
