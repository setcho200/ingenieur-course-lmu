"""« Signaler un problème » : prépare un rapport à envoyer au développeur, sans aucune clé ni identifiant.

Le rapport est un fichier zip (dans le dossier Téléchargements, sinon dans le dossier des réglages) qui contient :
- la fin du journal technique, avec les clés API et chemins personnels masqués ;
- les réglages (config.ini) avec toutes les clés remplacées par « *** » ;
- la version de l'application et de Windows.
Puis l'application ouvre un rapport de bug GitHub pré-rempli : il suffit d'y glisser le zip.
"""

import configparser
import io
import os
import platform
import re
import sys
import time
import urllib.parse
import zipfile
from pathlib import Path

from ingenieur import config

URL_DEPOT = "https://github.com/setcho200/ingenieur-course-lmu"
LIGNES_JOURNAL = 3000

# Tout ce qui ressemble à une clé ou à un jeton : masqué.
_SECRETS = re.compile(
    r"(sk-ant-[A-Za-z0-9_\-]{8,}|sk-[A-Za-z0-9_\-]{16,}|xai-[A-Za-z0-9_\-]{16,}|AIza[A-Za-z0-9_\-]{20,}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|hf_[A-Za-z0-9]{20,}"
    r"|discord(?:app)?\.com/api/webhooks/[A-Za-z0-9_\-/]+|[A-Za-z0-9_\-]{23,28}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-.]+|Bearer\s+[A-Za-z0-9_\-.]{12,})")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def masquer(texte):
    """Retire clés, jetons, adresses e-mail et nom d'utilisateur Windows d'un texte."""
    texte = _SECRETS.sub("***", texte)
    texte = _EMAIL.sub("***@***", texte)
    utilisateur = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if len(utilisateur) >= 3:
        texte = re.sub(rf"(?<!\w){re.escape(utilisateur)}(?!\w)", "<utilisateur>", texte, flags=re.IGNORECASE)
    return texte


def reglages_masques():
    """config.ini sans aucune valeur sensible (clés, prénom, noms d'appareils gardés car utiles)."""
    cfg = config.charger()
    copie = configparser.ConfigParser(interpolation=None)
    for section in cfg.sections():
        copie.add_section(section)
        for cle, valeur in cfg.items(section):
            if cle.startswith("cle") or any(m in cle for m in ("key", "token", "jeton", "secret", "passe", "prenom")):
                valeur = "***" if valeur else ""
            copie.set(section, cle, valeur)
    sortie = io.StringIO()
    copie.write(sortie)
    return masquer(sortie.getvalue())


def fin_journal(n=LIGNES_JOURNAL):
    chemin = config.dossier() / "journal.txt"
    if not chemin.exists():
        return "(pas de journal technique : il se crée quand l'application tourne en .exe)\n"
    lignes = chemin.read_text(encoding="utf-8", errors="replace").splitlines()
    return masquer("\n".join(lignes[-n:]) + "\n")


def infos_systeme(version):
    return (f"Application : {version}\n"
            f"Windows : {platform.platform()}\n"
            f"Python : {sys.version.split()[0]}\n"
            f"Date : {time.strftime('%Y-%m-%d %H:%M:%S')}\n")


def dernieres_erreurs(journal, n=12):
    """Les dernières lignes qui ressemblent à une erreur, pour le texte du rapport GitHub."""
    mots = ("error", "erreur", "traceback", "exception", "échec", "impossible")
    lignes = [l for l in journal.splitlines() if any(m in l.lower() for m in mots)]
    return "\n".join(lignes[-n:])


def dossier_sortie():
    telechargements = Path.home() / "Downloads"
    return telechargements if telechargements.is_dir() else config.dossier()


def preparer(version, description="", journal_appli=""):
    """Crée le zip et renvoie (chemin du zip, adresse du rapport GitHub pré-rempli)."""
    journal = fin_journal()
    systeme = infos_systeme(version)
    nom = f"rapport-ingenieur-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    chemin = dossier_sortie() / nom
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("systeme.txt", systeme)
        z.writestr("journal_technique.txt", journal)
        z.writestr("reglages_sans_cles.ini", reglages_masques())
        if journal_appli:
            z.writestr("journal_radio.txt", masquer(journal_appli))
        if description:
            z.writestr("description.txt", masquer(description))
    erreurs = dernieres_erreurs(journal + "\n" + (journal_appli or ""))
    corps = ("**Ce qui s'est passé** (décris en une ou deux phrases) :\n" + (masquer(description) or "\n") + "\n\n"
             f"**Fichier joint** : glisse ici le fichier `{nom}` (dans ton dossier Téléchargements).\n\n"
             "**Système**\n```\n" + systeme + "```\n"
             + ("**Dernières erreurs**\n```\n" + erreurs[-2500:] + "\n```\n" if erreurs else ""))
    url = f"{URL_DEPOT}/issues/new?" + urllib.parse.urlencode(
        {"title": f"[Bug] {version} : ", "body": corps, "labels": "bug"})
    return chemin, url
