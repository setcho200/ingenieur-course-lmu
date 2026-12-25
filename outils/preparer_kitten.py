"""Récupère la voix livrée avec l'appli : le modèle Kitten (voix_kitten/) et eSpeak NG (espeak-ng/).

Lancé par GitHub Actions avant de fabriquer l'exe, et par 1_installer.bat pour ceux qui lancent le code.
Versions figées et empreintes vérifiées : un fichier changé ou abîmé arrête la fabrication.
Usage : python outils/preparer_kitten.py
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MODELE = "https://huggingface.co/KittenML/kitten-tts-2-mini/resolve/8e89ae2a718ee4bb893c67d67657e520e6112faf/"
ESPEAK = "https://github.com/espeak-ng/espeak-ng/releases/download/1.52.0/espeak-ng.msi"
LICENCE_ESPEAK = "https://raw.githubusercontent.com/espeak-ng/espeak-ng/1.52.0/COPYING"
LICENCE_MODELE = "https://www.apache.org/licenses/LICENSE-2.0.txt"
EMPREINTES = {
    "kitten_tts_2_mini.onnx": "fa821c1cdd8f7fbfdbd5d1cae0a767673871d62696b85af7db059a9bd26b42d2",
    "voices_fr.npz": "df2f679a9b3b73b6b3cf14003a782804db1a22985f68f3912859598249dcd79e",
    "vocab.json": "b007200ac2a7973ac25c509f8346815076b9d9f33758cb0bfe4de99e2f58f851",
    "espeak-ng.msi": "7f673c709ea5dd579d3b5ebb98688cc575328a6ab7438d2bc405b88cedaeafb9",
}


def empreinte(fichier):
    with open(fichier, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def telecharger(adresse, cible, essais=4):
    attendue = EMPREINTES.get(cible.name)
    if cible.exists() and (not attendue or empreinte(cible) == attendue):
        return
    partiel = cible.with_name(cible.name + ".partiel")
    for essai in range(essais):
        try:
            with urllib.request.urlopen(adresse, timeout=60) as r, open(partiel, "wb") as f:
                shutil.copyfileobj(r, f)
            if attendue and empreinte(partiel) != attendue:
                raise OSError(f"{cible.name} : fichier abîmé ou modifié")
            partiel.replace(cible)
            print(f"OK  {cible.name} ({cible.stat().st_size / 1e6:.1f} Mo)")
            return
        except OSError as err:
            if essai == essais - 1:
                raise
            print(f"nouvel essai pour {cible.name} : {err}")
            time.sleep(5 * 2 ** essai)


def preparer_modele(dossier):
    dossier.mkdir(exist_ok=True)
    for nom in ("kitten_tts_2_mini.onnx", "voices_fr.npz", "vocab.json"):
        telecharger(MODELE + nom, dossier / nom)
    telecharger(LICENCE_MODELE, dossier / "LICENCE.txt")


def preparer_espeak(dossier):
    """eSpeak NG officiel pour Windows, réduit au français (et à l'anglais, pour les mots empruntés)."""
    if (dossier / "COPYING.txt").exists():
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        msi, extrait = Path(tmp) / "espeak-ng.msi", Path(tmp) / "extrait"
        telecharger(ESPEAK, msi)
        subprocess.run(f'msiexec /a "{msi}" /qn TARGETDIR="{extrait}"', check=True, timeout=300)
        source = next(extrait.rglob("espeak-ng.exe")).parent
        shutil.rmtree(dossier, ignore_errors=True)
        shutil.copytree(source, dossier)
    for f in (dossier / "espeak-ng-data").glob("*_dict"):
        if f.name not in ("fr_dict", "en_dict"):
            os.remove(f)
    (dossier / "SOURCE.txt").write_text(
        "eSpeak NG 1.52.0, licence GPL v3 (voir COPYING.txt).\nProgramme officiel, non modifié ; seuls les "
        "dictionnaires français et anglais sont gardés.\n"
        "Code source : https://github.com/espeak-ng/espeak-ng/tree/1.52.0\n", encoding="utf-8")
    telecharger(LICENCE_ESPEAK, dossier / "COPYING.txt")
    print("OK  eSpeak NG")


if __name__ == "__main__":
    preparer_modele(RACINE / "voix_kitten")
    if sys.platform == "win32":
        preparer_espeak(RACINE / "espeak-ng")
    else:
        print("Hors Windows : installe eSpeak NG avec ton système (paquet espeak-ng).")
