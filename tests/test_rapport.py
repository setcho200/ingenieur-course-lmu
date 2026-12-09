import os
import tempfile
import unittest
import zipfile
from unittest import mock


class TestRapport(unittest.TestCase):
    def test_masquer(self):
        from ingenieur.rapport import masquer
        t = masquer("cle sk-ant-api03-abcdefghijklmnop et AIzaSyA1234567890123456789012 mail a.b@c.fr Bearer abcdefghijklmnopq")
        for secret in ("sk-ant-api03", "AIzaSy", "a.b@c.fr", "abcdefghijklmnopq"):
            self.assertNotIn(secret, t)

    def test_zip_sans_cles(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"APPDATA": d}):
            from ingenieur import config, rapport
            base = __import__("pathlib").Path(d) / "IA"
            base.mkdir()
            with mock.patch.object(config, "dossier", return_value=base), \
                    mock.patch.object(config, "FICHIER", base / "config.ini"):
                config.modifier("cerveau", "cle_api", "sk-ant-secret-1234567890")
                (config.dossier() / "journal.txt").write_text("Erreur : sk-ant-secret-1234567890\n", encoding="utf-8")
                with mock.patch.object(rapport, "dossier_sortie", return_value=config.dossier()):
                    chemin, url = rapport.preparer("V0.0.0", "ça plante")
                with zipfile.ZipFile(chemin) as z:
                    tout = "".join(z.read(n).decode("utf-8") for n in z.namelist())
                self.assertNotIn("secret-1234567890", tout)
                self.assertNotIn("secret-1234567890", url)
                self.assertIn("issues/new", url)


if __name__ == "__main__":
    unittest.main()
