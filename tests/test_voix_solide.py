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


class FauxAudio:
    def __init__(self, x):
        self.x = x

    def detach(self):
        return self

    def cpu(self):
        return self

    def numpy(self):
        return self.x


class TestKyutaiQuiDeraille(unittest.TestCase):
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

    def generer(self, *sons):
        modele = mock.Mock(sample_rate=self.SR)
        temperatures = []
        reponses = iter(sons)

        def generer(etat, texte):
            temperatures.append(modele.temp)
            return FauxAudio(next(reponses))

        modele.generate_audio.side_effect = generer
        with mock.patch.object(V, "etat_voix_kyutai", return_value={}), mock.patch.dict(V._kyutai, {"modele": modele}):
            return V.synthese_kyutai("Box box, on rentre ce tour.", "marius", "vivant"), temperatures

    def test_deuxieme_essai_plus_calme(self):
        (x, sr), temperatures = self.generer(self.son(15.0), self.son(2.0))
        self.assertAlmostEqual(len(x) / sr, 2.0)
        self.assertEqual(temperatures, [V.EXPRESSIVITES["vivant"], V.TEMPERATURE_SECOURS])

    def test_deux_rates_voix_de_secours(self):
        with self.assertRaises(V.KyutaiIncoherente):
            self.generer(self.son(15.0), self.son(15.0))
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
