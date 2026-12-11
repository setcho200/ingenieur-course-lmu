"""Passe à la version suivante (0.9.2 -> 0.9.3) dans VERSION et app.py. Utilisé par l'atelier des voix."""

import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def suivante(version):
    morceaux = version.strip().split(".")
    morceaux[-1] = str(int(morceaux[-1]) + 1)
    return ".".join(morceaux)


def main():
    ancienne = (RACINE / "VERSION").read_text(encoding="utf-8").strip()
    nouvelle = suivante(ancienne)
    (RACINE / "VERSION").write_text(nouvelle + "\n", encoding="utf-8")
    app = RACINE / "app.py"
    texte, n = re.subn(r'^VERSION = "[^"]*"', f'VERSION = "{nouvelle}"', app.read_text(encoding="utf-8"), count=1,
                       flags=re.M)
    if n != 1:
        sys.exit("VERSION introuvable dans app.py")
    app.write_text(texte, encoding="utf-8")
    print(f"{ancienne} -> {nouvelle}")


if __name__ == "__main__":
    main()
