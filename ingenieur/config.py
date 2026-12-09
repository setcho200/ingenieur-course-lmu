"""Lecture et écriture du fichier de réglages config.ini."""

import configparser
import shutil
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "config.ini"
EXEMPLE = RACINE / "config.exemple.ini"


def charger():
    """Renvoie les réglages. Crée config.ini à partir de l'exemple s'il n'existe pas."""
    if not FICHIER.exists():
        shutil.copy(EXEMPLE, FICHIER)
    config = configparser.ConfigParser(inline_comment_prefixes=(";",))
    config.read(FICHIER, encoding="utf-8")
    return config


def modifier(section, cle, valeur):
    """Change une seule valeur dans config.ini en gardant les commentaires."""
    charger()  # crée le fichier si besoin
    lignes = FICHIER.read_text(encoding="utf-8").splitlines()
    dans_section, fait = False, False
    for i, ligne in enumerate(lignes):
        propre = ligne.strip()
        if propre.startswith("["):
            dans_section = propre == f"[{section}]"
        elif dans_section and not propre.startswith(";") and propre.split("=")[0].strip() == cle:
            lignes[i] = f"{cle} = {valeur}"
            fait = True
            break
    if not fait:
        raise KeyError(f"Réglage [{section}] {cle} introuvable dans config.ini")
    FICHIER.write_text("\n".join(lignes) + "\n", encoding="utf-8")
