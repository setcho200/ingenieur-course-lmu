"""L'édition « en équipe » a ses propres réglages. Au lancement, elle copie ce qui lui manque depuis l'édition hors
ligne du même PC (réglages, essais, mémoire) : les essais roulés avec l'une servent dans l'autre.

L'édition hors ligne n'est que lue, jamais modifiée. Un fichier déjà présent ici n'est jamais remplacé, sauf une session
de course que l'édition hors ligne a complétée depuis.
"""

import os
import shutil
import sqlite3
import traceback
from pathlib import Path

import edition
from ingenieur import config

HORS_LIGNE = "IngenieurCourseIA"
UNE_FOIS = ("config.ini", "pilote.json", "plannings.json", "dashboards.json", "tuiles.json")
DOSSIERS = ("courses", "historique", "circuits")
BASES = ("memoire.sqlite",)


def reprendre(source=None, ici=None):
    """Renvoie le nombre de fichiers copiés. Un problème de copie n'empêche jamais l'appli de s'ouvrir."""
    if edition.CODE == HORS_LIGNE and source is None:
        return 0
    ici = Path(ici or config.dossier())
    source = Path(source or ici.with_name(HORS_LIGNE))
    n = 0
    if not source.is_dir():
        return 0
    for f in [source / nom for nom in UNE_FOIS] + [f for d in DOSSIERS for f in sorted((source / d).glob("*")) if f.is_file()]:
        vers = ici / f.relative_to(source)
        try:
            if not f.exists() or f.suffix == ".tmp":
                continue
            if vers.exists() and (f.parent.name != "courses" or f.stat().st_mtime <= vers.stat().st_mtime):
                continue
            vers.parent.mkdir(parents=True, exist_ok=True)
            provisoire = vers.with_name(vers.name + ".tmp")
            shutil.copy2(f, provisoire)
            os.replace(provisoire, vers)
            n += 1
        except OSError:
            traceback.print_exc()
    for nom in BASES:
        try:
            if (source / nom).exists() and not (ici / nom).exists():
                ici.mkdir(parents=True, exist_ok=True)
                provisoire = ici / (nom + ".tmp")
                provisoire.unlink(missing_ok=True)
                a, b = sqlite3.connect(f"{(source / nom).as_uri()}?mode=ro", uri=True), sqlite3.connect(provisoire)
                try:
                    a.backup(b)         # correcte même si l'autre édition est en train d'y écrire
                finally:
                    a.close()
                    b.close()
                os.replace(provisoire, ici / nom)
                n += 1
        except (OSError, sqlite3.Error):
            traceback.print_exc()
    return n
