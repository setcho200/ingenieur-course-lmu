"""Réglages de l'application, enregistrés dans un fichier config.ini propre à ton compte Windows.

Emplacement : %APPDATA%\\IngenieurCourseIA\\config.ini (jamais dans le dossier du projet,
pour que ta clé API ne finisse pas sur GitHub par erreur).
"""

import configparser
import os
import sys
from pathlib import Path

DEFAUTS = {
    "volant": {"manette": "", "bouton": "-1"},
    "micro": {"appareil": ""},
    "ecoute": {"modele": "small", "materiel": "cpu"},
    "voix": {"moteur": "edge", "voix_edge": "fr-FR-HenriNeural", "vitesse": "+10%", "sortie": ""},
    "cerveau": {"modele": "claude-haiku-5-5", "effort": "low", "cle_api": ""},
    "telemetrie": {"source": "simulation"},
}


def dossier():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
        return base / "IngenieurCourseIA"
    return Path.home() / ".config" / "ingenieur-course-ia"


FICHIER = dossier() / "config.ini"


def charger():
    config = configparser.ConfigParser(interpolation=None)
    config.read_dict(DEFAUTS)
    if FICHIER.exists():
        config.read(FICHIER, encoding="utf-8")
    return config


def enregistrer(config):
    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    with open(FICHIER, "w", encoding="utf-8") as f:
        f.write("; Réglages de l'ingénieur de course IA (modifiés par l'application).\n")
        config.write(f)


def modifier(section, cle, valeur):
    config = charger()
    config.set(section, cle, str(valeur))
    enregistrer(config)
    return config
