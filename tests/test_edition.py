"""Les deux éditions (hors ligne, en équipe) doivent rester séparées et publiées par la bonne branche."""

import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import edition  # noqa: E402
from ingenieur import config  # noqa: E402


class TestEdition(unittest.TestCase):
    def test_hors_ligne_et_equipe_ne_se_melangent_pas(self):
        """« IngenieurCourseIA » et son identifiant appartiennent à l'édition de main, déjà installée chez l'utilisateur."""
        principale = edition.BRANCHE == "main"
        self.assertEqual(edition.CODE == "IngenieurCourseIA", principale)
        self.assertEqual(edition.IDENTIFIANT == "6E2C4B1A-6A55-4C1E-9B7E-2B9F3E1D7A42", principale)
        self.assertEqual(edition.ETIQUETTE == "v", principale)
        self.assertEqual(edition.PRINCIPALE, edition.BRANCHE == "equipe")     # l'édition hors ligne est arrêtée : « dernière version » = équipe
        self.assertEqual(config.dossier().name, edition.CODE)

    def test_lisible_par_la_fabrication(self):
        sortie = subprocess.run([sys.executable, str(RACINE / "edition.py")], capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"}, check=True).stdout
        self.assertIn(f"EDITION_CODE={edition.CODE}\n", sortie)
        self.assertRegex(sortie, r"EDITION_PRINCIPALE=(true|false)\n")

    def test_meme_version_partout(self):
        version = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(re.search(r'^VERSION = "(.+)"', (RACINE / "app.py").read_text(encoding="utf-8"), re.M)[1], version)


if __name__ == "__main__":
    unittest.main()
