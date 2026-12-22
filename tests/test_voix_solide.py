"""La voix ne doit ni planter l'appli ni laisser l'ingénieur muet."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import voix as V  # noqa: E402


def voix_sans_son(choix=""):
    v = V.Voix.__new__(V.Voix)  # sans ouvrir de sortie audio
    v.moteur, v.voix_kyutai = V.resoudre(choix, "ingenieur")
    v.voix_edge, v.vitesse, v.expressivite = "fr-FR-RemyMultilingualNeural", "+20%", "normal"
    v.echecs_edge = v.echecs_kyutai = v.lenteurs_kyutai = 0
    v.edge_en_pause_jusqua = v.kyutai_en_pause_jusqua = 0.0
    v.dernier_moteur = ""
    return v


class DossierTemporaire(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._patch = mock.patch.object(V, "dossier_kyutai", return_value=Path(self._tmp.name))
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()


class TestPremierLancementIsole(DossierTemporaire):
    def lancer(self, code_python):
        V.preparer_kyutai_isole(commande=[sys.executable, "-c", code_python], delai=60)

    def test_reussite(self):
        pret = Path(self._tmp.name) / "pret.txt"
        self.lancer(f"open(r'{pret}', 'w').write('ok')")
        self.assertTrue(V.kyutai_presente())

    def test_plantage_marque_incompatible(self):
        with self.assertRaises(RuntimeError):
            self.lancer("import os; os._exit(-1073741795)")  # comme une instruction processeur inconnue
        self.assertIn("planté", V.kyutai_incompatible())
        (Path(self._tmp.name) / "pret.txt").write_text("ok")
        self.assertFalse(V.kyutai_presente())  # plus jamais essayée en radio

    def test_erreur_internet_reessayee_plus_tard(self):
        with self.assertRaises(RuntimeError):
            self.lancer("import sys; print('ConnectionError : pas de réseau'); sys.exit(2)")
        self.assertEqual(V.kyutai_incompatible(), "")

    def test_mode_essai(self):
        with mock.patch.object(V, "telecharger_kyutai", side_effect=OSError("réseau")):
            self.assertEqual(V.essai_kyutai("marius,estelle"), 2)
        with mock.patch.object(V, "telecharger_kyutai") as t:
            self.assertEqual(V.essai_kyutai("jean"), 0)
            t.assert_called_once_with(["jean"])


class TestSecours(DossierTemporaire):
    def setUp(self):
        super().setUp()
        (Path(self._tmp.name) / "pret.txt").write_text("ok")

    def test_kyutai_en_panne_mise_de_cote(self):
        v = voix_sans_son("")
        son = (np.zeros(10, np.float32), 24000)
        with mock.patch.object(V, "synthese_kyutai", side_effect=MemoryError("plus de mémoire")), \
                mock.patch.object(V, "synthese_windows"), mock.patch.object(V, "lire_wav", return_value=son), \
                mock.patch.object(V, "synthese_edge", side_effect=OSError("hors ligne")):
            for _ in range(2):
                self.assertEqual(v.synthetiser_brut("Box box."), son)
                self.assertEqual(v.dernier_moteur, "windows")
        self.assertNotIn("kyutai", v.moteurs())  # deux pannes : de côté 5 min
        self.assertNotIn("edge", v.moteurs())

    def test_kyutai_occupee_pas_punie(self):
        v = voix_sans_son("")
        with mock.patch.object(V, "synthese_kyutai", side_effect=V.KyutaiOccupee("occupée")), \
                mock.patch.object(V, "synthese_windows"), \
                mock.patch.object(V, "lire_wav", return_value=(np.zeros(5, np.float32), 16000)), \
                mock.patch.object(V, "synthese_edge", side_effect=OSError("hors ligne")):
            for _ in range(3):
                v.synthetiser_brut("Box box.")
        self.assertIn("kyutai", v.moteurs())

    def test_kyutai_trop_lente(self):
        v = voix_sans_son("")
        for _ in range(3):
            v._noter_vitesse_kyutai(duree_calcul=6.0, duree_son=2.0)
        self.assertNotIn("kyutai", v.moteurs())
        v = voix_sans_son("")
        v._noter_vitesse_kyutai(6.0, 2.0)
        v._noter_vitesse_kyutai(1.0, 2.0)  # une phrase normale remet le compteur à zéro
        v._noter_vitesse_kyutai(6.0, 2.0)
        self.assertIn("kyutai", v.moteurs())

    def test_attente_limitee_si_modele_occupe(self):
        V._verrou_kyutai.acquire()  # le modèle se charge dans un autre fil
        try:
            with self.assertRaises(V.KyutaiOccupee):
                V.synthese_kyutai("Radio check.", "marius", attente=0.05)
        finally:
            V._verrou_kyutai.release()
        self.assertFalse(V._verrou_kyutai.locked())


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

    def test_aucune_sortie_message_clair(self):
        with mock.patch.object(V.pygame.mixer, "quit"), \
                mock.patch.object(V.pygame.mixer, "init", side_effect=Exception("no audio")):
            with self.assertRaisesRegex(RuntimeError, "aucune sortie audio"):
                V.ouvrir_sortie(None)


if __name__ == "__main__":
    unittest.main()
