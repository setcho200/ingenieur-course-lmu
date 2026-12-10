"""Voix Kyutai et Voxtral : ordre des voix essayées, émotions, réglages des deux agents (sans réseau)."""

import base64
import io
import json
import os
import sys
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import voix as V  # noqa: E402


def voix_sans_son(moteur, kyutai="marius", cle=""):
    v = V.Voix.__new__(V.Voix)  # sans ouvrir de sortie audio
    v.moteur, v.voix_kyutai, v.expressivite, v.edge_en_pause_jusqua = moteur, kyutai, "normal", 0.0
    v.cle_voxtral, v.voxtral_en_pause_jusqua = cle, 0.0
    return v


def wav_base64(secondes=0.2, sr=24000):
    tampon = io.BytesIO()
    with wave.open(tampon, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.sin(np.arange(int(sr * secondes)) / 10) * 8000).astype(np.int16).tobytes())
    return base64.b64encode(tampon.getvalue()).decode()


class TestOrdreDesVoix(unittest.TestCase):
    def test_auto_kyutai_d_abord_sans_microsoft_ni_voxtral(self):
        ordre = voix_sans_son("auto", cle="abc").moteurs()
        self.assertEqual(ordre[0], "kyutai")
        self.assertNotIn("edge", ordre)
        self.assertNotIn("voxtral", ordre)

    def test_voxtral_seulement_si_choisie(self):
        self.assertEqual(voix_sans_son("voxtral", cle="abc").moteurs()[:2], ["voxtral", "kyutai"])

    def test_auto_sans_cle(self):
        self.assertEqual(voix_sans_son("auto").moteurs(), ["kyutai", "supertonic", "piper", "windows"])

    def test_kyutai_choisie(self):
        self.assertEqual(voix_sans_son("kyutai").moteurs()[0], "kyutai")

    def test_microsoft_seulement_si_choisie(self):
        self.assertEqual(voix_sans_son("edge").moteurs()[0], "edge")

    def test_voxtral_en_pause_apres_echecs(self):
        v = voix_sans_son("voxtral", cle="abc")
        v.voxtral_en_pause_jusqua = 10 ** 12
        self.assertNotIn("voxtral", v.moteurs())


class TestEmotions(unittest.TestCase):
    def test_urgent_sur_drapeau(self):
        self.assertEqual(V.balises_voxtral("Attention, drapeau jaune au virage 3."), "[emotion=urgent]")

    def test_normal_laisse_voxtral_deviner(self):
        self.assertEqual(V.balises_voxtral("Tes pneus sont à 90 degrés."), "")

    def test_vivant(self):
        self.assertEqual(V.balises_voxtral("Super tour, bravo !", "vivant"), "[emotion=excited]")
        self.assertEqual(V.balises_voxtral("Allez, attaque-le au freinage.", "vivant"), "[emotion=determined]")
        self.assertEqual(V.balises_voxtral("On rentre dans deux tours.", "vivant"), "[emotion=confident]")

    def test_calme_et_rythme(self):
        self.assertEqual(V.balises_voxtral("Drapeau jaune.", "calme", "+20%"), "[emotion=calm][pace=fast]")


class TestVoxtral(unittest.TestCase):
    def test_requete_et_decodage(self):
        import httpx
        vu = {}

        def repondre(requete):
            vu["corps"] = json.loads(requete.content)
            vu["cle"] = requete.headers["authorization"]
            return httpx.Response(200, json={"audio_data": wav_base64()})

        x, sr = V.synthese_voxtral("Box box, on rentre.", "voice_592", "abc", transport=httpx.MockTransport(repondre))
        self.assertEqual(sr, 24000)
        self.assertGreater(len(x), 1000)
        self.assertEqual(vu["cle"], "Bearer abc")
        self.assertEqual(vu["corps"]["model"], V.MODELE_VOXTRAL)
        self.assertEqual(vu["corps"]["input"], "[emotion=urgent]Box box, on rentre.")

    def test_quota(self):
        import httpx
        transport = httpx.MockTransport(lambda r: httpx.Response(429, json={}))
        with self.assertRaisesRegex(RuntimeError, "quota"):
            V.synthese_voxtral("Salut.", "voice_592", "abc", transport=transport)


class TestMaVoix(unittest.TestCase):
    def test_reconnaitre_un_enregistrement(self):
        self.assertTrue(V.est_enregistrement("C:/x/ma_voix_calme.wav"))
        self.assertFalse(V.est_enregistrement("marius"))

    def test_voix_urgente_sur_drapeau(self):
        vu = []  # voix demandées au modèle (simulé : pas de téléchargement)
        with mock.patch.object(V, "etat_voix_kyutai", side_effect=lambda nom, jeton="": vu.append(nom) or {}), \
                mock.patch.dict(V._kyutai, {"modele": mock.Mock(sample_rate=24000, generate_audio=mock.Mock(
                    return_value=mock.Mock(detach=lambda: mock.Mock(cpu=lambda: mock.Mock(
                        numpy=lambda: np.zeros(10, np.float32))))))}):
            V.synthese_kyutai("Attention, drapeau jaune.", "calme.wav", voix_urgente="urgent.wav")
            V.synthese_kyutai("Tes pneus sont bons.", "calme.wav", voix_urgente="urgent.wav")
        self.assertEqual(vu, ["urgent.wav", "calme.wav"])


class TestVoixLivrees(unittest.TestCase):
    def test_voix_livree_par_defaut(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ingenieur_calme.safetensors").write_bytes(b"x")
            with mock.patch.object(V, "dossier_voix_livrees", return_value=Path(d)), \
                    mock.patch.object(V.Voix, "__init__", return_value=None) as init:
                self.assertTrue(V.voix_livree("ingenieur").endswith("ingenieur_calme.safetensors"))
                self.assertEqual(V.voix_livree("strategie"), "")
                self.assertEqual(len(V.voix_livrees()), 1)
                V.Voix.depuis_config({"voix_kyutai": ""}, "ingenieur")
                self.assertTrue(init.call_args.args[9].endswith("ingenieur_calme.safetensors"))
                V.Voix.depuis_config({"voix_kyutai_strategie": ""}, "strategie")
                self.assertEqual(init.call_args.args[9], "estelle")

    def test_dossier_livre_dans_le_depot(self):
        self.assertTrue((V.dossier_voix_livrees() / "LISEZMOI.txt").exists())


class TestReglages(unittest.TestCase):
    def test_voix_des_deux_agents(self):
        reglages = {"moteur": "auto", "voix_kyutai": "jean", "voix_kyutai_strategie": "", "expressivite": "vivant",
                    "voix_voxtral": "voice_589", "voix_voxtral_strategie": "", "cle_voxtral": "abc"}
        with mock.patch.object(V.Voix, "__init__", return_value=None) as init:
            V.Voix.depuis_config(reglages, "ingenieur")
            self.assertEqual(init.call_args.args[-6:-2], ("jean", "vivant", "voice_589", "abc"))
            V.Voix.depuis_config(reglages, "strategie")
            self.assertEqual(init.call_args.args[-6:-2], ("estelle", "vivant", "voice_592", "abc"))

    def test_catalogues(self):
        self.assertIn("estelle", V.VOIX_KYUTAI.values())
        self.assertEqual(len(V.VOIX_VOXTRAL), 4)


if __name__ == "__main__":
    unittest.main()
