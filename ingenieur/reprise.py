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
            if (source / nom).exists() and (ici / nom).exists():
                n += _completer(source / nom, ici / nom)
            elif (source / nom).exists():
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


def _completer(source, ici):
    """Ajoute à la mémoire d'ici les sessions roulées avec l'édition hors ligne depuis la première copie.
    Renvoie 1 si quelque chose a été ajouté."""
    base = sqlite3.connect(ici, timeout=5)
    try:
        lue = sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            return int(_ajouter(lue, base))
        finally:
            lue.close()
    finally:
        base.close()


def _ajouter(lue, base):
    def colonnes(table):
        ici = [c[1] for c in base.execute(f"PRAGMA table_info({table})")]
        return [c[1] for c in lue.execute(f"PRAGMA table_info({table})") if c[1] in ici and c[1] != "id"]

    def copier(table, lignes, noms):
        base.executemany(f"INSERT OR IGNORE INTO {table} ({','.join(noms)}) VALUES ({','.join('?' * len(noms))})", lignes)

    avant = base.total_changes
    with base:                          # tout ou rien
        connues = {c for c, in base.execute("SELECT cle FROM sessions")}
        noms = colonnes("sessions")
        copier("sessions", lue.execute(f"SELECT {','.join(noms)} FROM sessions").fetchall(), noms)
        ou = dict(base.execute("SELECT cle, id FROM sessions"))
        ids = {i: ou[c] for i, c in lue.execute("SELECT id, cle FROM sessions") if c in ou}
        for table in ("tours", "arrets"):
            noms = colonnes(table)
            if "session_id" not in noms:    # table absente d'un côté : mémoire d'une autre version, on prend le reste
                continue
            k = noms.index("session_id")
            lignes = [(*x[:k], ids[x[k]], *x[k + 1:]) for x in lue.execute(f"SELECT {','.join(noms)} FROM {table}") if x[k] in ids]
            copier(table, lignes, noms)
        for table in ("habitudes", "couts_arret", "fichiers"):
            noms = colonnes(table)
            if not noms:
                continue
            copier(table, lue.execute(f"SELECT {','.join(noms)} FROM {table}").fetchall(), noms)
        noms = colonnes("rivaux")       # sans clé unique : seulement ceux des sessions nouvelles ici
        if "session_cle" in noms:
            k = noms.index("session_cle")
            copier("rivaux", [x for x in lue.execute(f"SELECT {','.join(noms)} FROM rivaux") if x[k] not in connues and x[k] in ou], noms)
    return base.total_changes > avant
