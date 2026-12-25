"""La voix ne doit ni planter l'appli ni laisser l'ingénieur muet."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import voix as V  # noqa: E402


def voix_sans_son(choix=""):
    v = V.Voix.__new__(V.Voix)  # sans ouvrir de sortie audio
    v.moteur, v.voix_kitten = V.resoudre(choix, "ingenieur")
    v.voix_edge, v.vitesse = "fr-FR-RemyMultilingualNeural", "+20%"
    v.echecs_edge = v.echecs_kitten = v.lenteurs_kitten = 0
    v.edge_en_pause_jusqua = v.kitten_en_pause_jusqua = 0.0
    v.dernier_moteur = ""
    return v


class TestSecours(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(V.kitten, "disponible", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_kitten_en_panne_mise_de_cote(self):
        v = voix_sans_son("")
        son = (np.zeros(10, np.float32), 24000)
        with mock.patch.object(V, "synthese_kitten", side_effect=MemoryError("plus de mémoire")), \
                mock.patch.object(V, "synthese_windows"), mock.patch.object(V, "lire_wav", return_value=son), \
                mock.patch.object(V, "synthese_edge", side_effect=OSError("hors ligne")):
            for _ in range(2):
                self.assertEqual(v.synthetiser_brut("Box box."), son)
                self.assertEqual(v.dernier_moteur, "windows")
        self.assertNotIn("kitten", v.moteurs())  # deux pannes : de côté 5 min
        self.assertNotIn("edge", v.moteurs())

    def test_kitten_occupee_pas_punie(self):
        v = voix_sans_son("")
        with mock.patch.object(V, "synthese_kitten", side_effect=V.KittenOccupee("occupée")), \
                mock.patch.object(V, "synthese_windows"), \
                mock.patch.object(V, "lire_wav", return_value=(np.zeros(5, np.float32), 16000)), \
                mock.patch.object(V, "synthese_edge", side_effect=OSError("hors ligne")):
            for _ in range(3):
                v.synthetiser_brut("Box box.")
        self.assertIn("kitten", v.moteurs())

    def test_kitten_trop_lente(self):
        v = voix_sans_son("")
        for _ in range(3):
            v._noter_vitesse_kitten(duree_calcul=6.0, duree_son=2.0)
        self.assertNotIn("kitten", v.moteurs())
        v = voix_sans_son("")
        v._noter_vitesse_kitten(6.0, 2.0)
        v._noter_vitesse_kitten(1.0, 2.0)  # une phrase normale remet le compteur à zéro
        v._noter_vitesse_kitten(6.0, 2.0)
        self.assertIn("kitten", v.moteurs())

    def test_attente_limitee_si_modele_occupe(self):
        V._verrou_kitten.acquire()  # le modèle se charge dans un autre fil
        try:
            with self.assertRaises(V.KittenOccupee):
                V.synthese_kitten("Radio check.", "julien", attente=0.05)
        finally:
            V._verrou_kitten.release()
        self.assertFalse(V._verrou_kitten.locked())


class TestSonQuiDeraille(unittest.TestCase):
    SR = 24000

    def son(self, secondes):
        """Une fausse phrase : voix à 120 Hz avec ses harmoniques, découpée en syllabes (4 par seconde)."""
        t = np.arange(int(self.SR * secondes)) / self.SR
        voix = sum(np.sin(2 * np.pi * 120 * k * t) / k for k in range(1, 6))
        syllabes = np.clip(np.sin(2 * np.pi * 4 * t), 0, None)
        return (0.2 * voix * syllabes).astype(np.float32)

    def test_reconnaitre_un_son_incoherent(self):
        texte = "Box box, on rentre ce tour."  # ≈ 2 s de parole
        self.assertEqual(V.son_incoherent(self.son(2.0), self.SR, texte), "")
        self.assertIn("s de son", V.son_incoherent(self.son(12.0), self.SR, texte))  # ronflement sans fin
        self.assertEqual(V.son_incoherent(np.zeros(0, np.float32), self.SR, texte), "son vide ou abîmé")
        self.assertEqual(V.son_incoherent(np.zeros(self.SR, np.float32), self.SR, texte), "silence")
        rng = np.random.default_rng(0)
        grésillement = rng.normal(0, 0.1, self.SR * 2).astype(np.float32)  # bruit de rails à la place des mots
        self.assertIn("bruit au lieu de paroles", V.son_incoherent(grésillement, self.SR, texte))
        t = np.arange(self.SR * 2) / self.SR
        moteur = (sum(np.sin(2 * np.pi * 133 * k * t) / k for k in range(1, 8)) * 0.1).astype(np.float32)
        self.assertIn("ronflement", V.son_incoherent(moteur, self.SR, texte))
        abime = self.son(1.0)
        abime[10] = np.nan
        self.assertEqual(V.son_incoherent(abime, self.SR, texte), "son vide ou abîmé")

    def test_son_abime_refuse(self):
        modele = mock.Mock()
        with mock.patch.object(V, "charger_kitten", return_value=modele):
            modele.dire.return_value = self.son(2.0)
            self.assertEqual(V.synthese_kitten("Box box, on rentre ce tour.")[1], self.SR)
            modele.dire.return_value = self.son(15.0)
            with self.assertRaises(V.SonIncoherent):
                V.synthese_kitten("Box box, on rentre ce tour.")
        self.assertFalse(V._verrou_kitten.locked())

    def test_nombres_en_lettres(self):
        modele = mock.Mock()
        modele.dire.return_value = self.son(2.0)
        with mock.patch.object(V, "charger_kitten", return_value=modele):
            V.synthese_kitten("On rentre dans 12 tours.", "julien")
        modele.dire.assert_called_once_with("On rentre dans douze tours.", "julien")


class TestSortieAudio(unittest.TestCase):
    def test_casque_debranche_sortie_par_defaut(self):
        appels = []

        def init(**kw):
            appels.append(kw.get("devicename"))
            if kw.get("devicename"):
                raise Exception("No such device")

        with mock.patch.object(V.pygame.mixer, "quit"), mock.patch.object(V.pygame.mixer, "init", side_effect=init), \
                mock.patch.object(V.pygame.mixer, "get_init", return_value=(44100, -16, 2)):
            self.assertEqual(V.ouvrir_sortie("HyperX Cloud III"), (44100, 2))
        self.assertEqual(appels, ["HyperX Cloud III", None])

    def test_tampon_plus_grand(self):
        vus = {}
        with mock.patch.object(V.pygame.mixer, "quit"), \
                mock.patch.object(V.pygame.mixer, "init", side_effect=lambda **kw: vus.update(kw)), \
                mock.patch.object(V.pygame.mixer, "get_init", return_value=(44100, -16, 2)):
            V.ouvrir_sortie(None)
        self.assertEqual(vus["buffer"], 2048)

    def test_aucune_sortie_message_clair(self):
        with mock.patch.object(V.pygame.mixer, "quit"), \
                mock.patch.object(V.pygame.mixer, "init", side_effect=Exception("no audio")):
            with self.assertRaisesRegex(RuntimeError, "aucune sortie audio"):
                V.ouvrir_sortie(None)


if __name__ == "__main__":
    unittest.main()
