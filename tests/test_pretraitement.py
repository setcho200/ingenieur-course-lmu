import configparser
import unittest

from ingenieur import pretraitement


class TestPretraitement(unittest.TestCase):
    def test_coupe_par_defaut(self):
        self.assertFalse(pretraitement.actif(configparser.ConfigParser()))
        c = configparser.ConfigParser()
        c.read_dict({"cerveau": {"pretraitement": "oui"}})
        self.assertTrue(pretraitement.actif(c))

    def test_nature(self):
        self.assertEqual(pretraitement.nature("Combien de tours d'essence ?"), "precise")
        self.assertNotEqual(pretraitement.nature("Comment ça se passe ?"), "precise")


if __name__ == "__main__":
    unittest.main()
