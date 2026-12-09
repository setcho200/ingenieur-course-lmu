import sys
import types
import unittest

# faster_whisper n'est pas nécessaire pour tester la correction du texte.
sys.modules.setdefault("faster_whisper", types.SimpleNamespace(WhisperModel=object))

from ingenieur.ecoute import corriger  # noqa: E402


class TestCorrection(unittest.TestCase):
    def test_lift(self):
        self.assertEqual(corriger("Est-ce que je dois faire du livre ?"), "Est-ce que je dois faire du lift ?")
        self.assertEqual(corriger("Je fais du livre en côte"), "Je fais du lift and coast")
        self.assertEqual(corriger("livre and coast au virage 3"), "lift and coast au virage 3")

    def test_box_push(self):
        self.assertEqual(corriger("Boxe boxe ce tour"), "box box ce tour")
        self.assertEqual(corriger("pouche pouche"), "push push")

    def test_francais_intact(self):
        for phrase in ("J'ai lu un livre hier", "Combien de tours avec mon essence ?", "La pluie arrive quand ?"):
            self.assertEqual(corriger(phrase), phrase)


if __name__ == "__main__":
    unittest.main()
