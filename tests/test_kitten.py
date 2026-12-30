"""Voix Kitten : préparation du texte, découpe, et (si le modèle est là) vraies phrases."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import kitten as K  # noqa: E402


class TestDecoupe(unittest.TestCase):
    def test_phrase_courte_entiere(self):
        self.assertEqual(list(K.couper("bˈɒks, bˈɒks.")), ["bˈɒks, bˈɒks."])

    def test_trop_long_coupe_sans_rien_perdre(self):
        for motif in ("abc. ", "abc, ", "abc ", "abc"):
            texte = (motif * 400).strip()
            morceaux = list(K.couper(texte))
            self.assertTrue(all(0 < len(m) <= K.MAX_PHONEMES for m in morceaux))
            self.assertEqual("".join(morceaux).replace(" ", ""), texte.replace(" ", ""))


class TestStyleEnergique(unittest.TestCase):
    def test_timbre_garde_et_intonation_melangee(self):
        import numpy as np
        a, b = np.zeros((3, 256), np.float32), np.ones((3, 256), np.float32)
        m = K.melanger(a, b, 0.5)
        self.assertEqual((m[:, :128].max(), m[:, 128:].min(), a.max()), (0, 0.5, 0))


class TestEspeakAPart(unittest.TestCase):
    def test_plantage_d_espeak_devient_une_erreur(self):
        """eSpeak NG est un autre programme : s'il plante, l'appli reçoit une erreur et prend la voix de secours."""
        with mock.patch.object(K, "commande_espeak", return_value=[sys.executable, "-c", "import os; os._exit(3)"]):
            with self.assertRaises(RuntimeError):
                K.phonetique("Box ce tour.")

    def test_rien_a_dire(self):
        self.assertEqual(K.phonetique("... !"), "")


@unittest.skipUnless(K.commande_espeak(), "eSpeak NG absent")
class TestPhonetique(unittest.TestCase):
    def test_comme_le_modele_d_origine(self):
        # Résultats de kittenml 0.9.9 sur les mêmes phrases.
        for texte, attendu in {
            "Box, box, box.": "bˈɒks, bˈɒks, bˈɒks.",
            "Safety car déployée, garde ta distance.": "sˈAfti kaʁ deplwajˈe, ɡˈaʁd ta distˈɑ̃s.",
            "Encore douze tours, le rythme est bon.": "ɑ̃kˌɔʁ dˈuz tˈuʁ, lə ɹˈɪθm ɛ bˈɔ̃.",
        }.items():
            self.assertEqual(K.phonetique(texte), attendu)

    def test_mots_de_course(self):
        self.assertEqual(K.phonetique("On fait l'Undercut."), "ɔ̃ fˈɛ løndœʁkˈœt.")
        self.assertIn("nymeʁˈo", K.phonetique("La n° sept."))
        self.assertEqual(K.phonetique("Ford"), K.phonetique("forde"))

    def test_allons_y_n_est_pas_i_grec(self):
        for texte, attendu in {"Allons-y.": "alɔ̃zˈi.", "Allons y !": "alɔ̃zˈi !", "Allons\u2011y, box.": "alɔ̃zˈi, bˈɒks.",
                               "Vas-y": "vazˈi", "Allez-y": "alezˈi", "Penses-y": "pɑ̃szˈi"}.items():
            self.assertEqual(K.phonetique(texte), attendu)
        self.assertEqual(K.phonetique("On y va"), "ɔ̃n i vˈa")
        self.assertTrue(K.phonetique("Le virage Y").endswith("iɡʁˈɛk"))  # là, c'est bien la lettre


@unittest.skipUnless(K.disponible(), "modèle Kitten absent (outils/preparer_kitten.py)")
class TestVraieVoix(unittest.TestCase):
    def test_julien_parle(self):
        from ingenieur import voix as V
        modele = K.Kitten()
        texte = "Radio check. On fait l'undercut dans deux tours."
        self.assertEqual(V.son_incoherent(modele.dire(texte, V.JULIEN), K.FREQUENCE, texte), "")


if __name__ == "__main__":
    unittest.main()
