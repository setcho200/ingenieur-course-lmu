"""« Télécharger les données pour améliorer l'expérience » : le dossier complet d'une course, pendant ou après.

Un dossier dans Téléchargements, au nom du pilote (à trois, on ne mélange pas les trois) :
  1-a-envoyer-<pilote>.zip      calculs, prévisions, réponses, radio, sessions, télémétrie allégée. Léger.
  2-enregistrement-complet-<pilote>.zip  la boîte noire du dernier jour roulé : tout ce que le jeu a envoyé. Lourd, donc préparé
                                seulement quand la course n'est plus suivie, pour ne pas la faire saccader.

Ici, RIEN n'est envoyé : le pilote transmet le fichier, ou choisit « Nettoyer mes données » (ingenieur/envoi.py). Les fichiers sont pris dans une liste fermée : un fichier
ajouté ailleurs dans l'appli (jeton, identifiant de connexion) n'y entre jamais tout seul, et les textes passent par
rapport.masquer (clés, jetons, adresses, nom du compte Windows). Les noms des pilotes en course, eux, y sont.
"""

import json
import os
import re
import sqlite3
import time
import zipfile
from contextlib import closing
from pathlib import Path

from ingenieur import carnet as C, config, rapport, revue, telemetrie_jeu
from ingenieur.contre_jeu import lire_resultats
from telemetrie.boite_noire import EXTENSION, lectures
from telemetrie.memoire_longue import dossier_resultats_lmu

JOURS = 14                 # ce qui a servi il y a plus longtemps n'aide plus à comprendre cette course
JOUR_S = 86400
ENREGISTREMENTS = 12       # fichiers de LMU lus au plus, les derniers
TEXTES = ("courses/*.json", "radio/*.jsonl", "historique/*", "circuits/*.json",
          "pilote.json", "plannings.json")
MORCEAU = 1 << 20

LISEZMOI = """Données de l'ingénieur de course, préparées le {date}
Pilote : {pilote}
Application : {version}
IA choisie : {ia}

Ce fichier ne part jamais tout seul : c'est toi qui l'envoies.
Il contient les noms des pilotes en course et tout ce que tu as dit à la radio (en texte, jamais ta voix),
et les questions que ton équipe a posées à ton IA.
Il ne contient ni clé, ni mot de passe.

bilan.md          à lire en premier : télémétrie bien lue ? prévisions justes ? délais des réponses ?
echanges.md       toutes les questions et réponses
previsions.csv    chaque prévision à côté de ce qui s'est passé (s'ouvre dans Excel)
carnet/           tout ce que l'appli a calculé, affiché, reçu de l'IA et dit, avec la télémétrie allégée (1 lecture sur 5 s)
courses/          chaque session, tour par tour
radio/            le journal de la radio
resultats_lmu/    les résultats officiels écrits par le jeu
telemetrie_lmu/   la télémétrie que LMU enregistre lui-même (1 valeur sur 5 s), sans nom de pilote
memoire*.json     ce que l'appli a appris des essais
reglages.ini, systeme.txt, journal_technique.txt
"""


def _recents(dossier, motif, depuis):
    res = []
    for f in sorted(Path(dossier).glob(motif)):
        try:
            if f.is_file() and f.stat().st_mtime >= depuis:
                res.append(f)
        except OSError:
            pass
    return res


def _texte(f):
    return rapport.masquer(f.read_text(encoding="utf-8", errors="replace"))


def _copier(z, f, nom, compression):
    """Copie un fichier peut-être encore en train de grossir : on s'arrête à sa taille du moment."""
    reste = f.stat().st_size
    info = zipfile.ZipInfo.from_file(f, nom)
    info.compress_type = compression
    with open(f, "rb") as lu, z.open(info, "w", force_zip64=True) as ecrit:
        while reste > 0 and (bloc := lu.read(min(MORCEAU, reste))):
            ecrit.write(bloc)
            reste -= len(bloc)


def memoire_en_texte(fichier):
    """La base de l'appli en JSON lisible, table par table, sans la bloquer. None si elle est illisible."""
    try:
        with closing(sqlite3.connect(f"{fichier.resolve().as_uri()}?mode=ro", uri=True, timeout=5)) as b:
            b.row_factory = sqlite3.Row
            tables = [r[0] for r in b.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            return json.dumps({t: [dict(r) for r in b.execute(f'SELECT * FROM "{t}"')] for t in tables},
                              ensure_ascii=False, default=str)
    except sqlite3.Error:
        return None


def _pilote(lignes, cfg):
    for x in reversed(lignes):
        if x["genre"] == "calculs" and x.get("pilote"):
            return x["pilote"]
    return cfg.get("ingenieur", "prenom", fallback="").strip()


def _dernier_jour(dossier):
    """Les enregistrements complets des dernières 24 heures ROULÉES (pas des 24 dernières heures)."""
    tous = _recents(Path(dossier) / "boite_noire", f"*{EXTENSION}", 0)
    if not tous:
        return []
    fin = max(f.stat().st_mtime for f in tous)
    return [f for f in tous if f.stat().st_mtime >= fin - JOUR_S]


def _telemetrie_du_jeu(resultats, carnets, erreurs):
    """Les enregistrements de LMU des sessions de ces carnets, comparés à nos lectures : (lignes du bilan, fichiers à joindre)."""
    allegees = [f for f in carnets if f.name.endswith(C.ALLEGEE)]
    source = telemetrie_jeu.dossier(resultats)
    if not allegees or source is None:
        return telemetrie_jeu.en_francais([], {})
    depuis = min(f.stat().st_mtime for f in allegees) - JOUR_S / 2      # une session finit au plus 12 h après son début
    fichiers = _recents(source, "*.duckdb", depuis)
    fichiers = sorted(fichiers, key=lambda f: f.stat().st_mtime)[-ENREGISTREMENTS:]
    sessions = {}
    for f in allegees if fichiers else []:
        try:
            for flux, _, e in lectures(f):
                s = e.get("session") if flux == "L" else None
                if s:
                    # seulement ce qui est comparé : 8 h de lectures entières prendraient trop de mémoire
                    sessions.setdefault((s.get("circuit") or "?", s.get("type") or "?", f.name[:19]), []).append(
                        {"session": {"temps_ecoule_s": s.get("temps_ecoule_s")}, "meteo": dict(e.get("meteo") or {}),
                         "joueur": {"vitesse_kmh": (e.get("joueur") or {}).get("vitesse_kmh")},
                         "pneus": {r: dict(p) for r, p in (e.get("pneus") or {}).items()}})
        except Exception as err:        # un enregistrement coupé par un plantage : ce qui précède reste comparé
            erreurs.append(f"{f.name} : {type(err).__name__} : {err}")
    return telemetrie_jeu.en_francais(fichiers, sessions)


def preparer(version, dossier=None, sortie=None, en_course=False, controle=None, carnets=None, avec_jeu=None):
    """Crée le dossier. Renvoie {dossier, leger, leger_mo, carnets (ceux qui y sont), complet (ou None), complet_mo}.
    en_course : sans la boîte noire. carnets : ceux à prendre, à la place des plus récents.
    avec_jeu : lire la télémétrie enregistrée par LMU (plusieurs secondes de calcul, donc pas en roulant)."""
    dossier = Path(dossier or config.dossier())
    cfg = config.charger()
    depuis = time.time() - JOURS * JOUR_S
    if carnets is None:
        carnets = _recents(dossier, "carnet/*.jsonl", depuis) + _recents(dossier, f"carnet/*{C.ALLEGEE}", depuis)
    lignes = revue.lire_carnet([f for f in carnets if f.suffix == ".jsonl"])
    pilote = _pilote(lignes, cfg)
    nom = re.sub(r"[^\w-]+", "-", pilote).strip("-")
    cible = Path(sortie or rapport.dossier_sortie()) / "-".join(x for x in ("donnees-course", nom, time.strftime("%Y-%m-%d_%Hh%Mm%S")) if x)
    cible.mkdir(parents=True, exist_ok=True)

    erreurs = []

    def sans_risque(quoi, fonction):
        """Un morceau illisible ne doit pas priver du reste : il est signalé dans le dossier."""
        try:
            return fonction()
        except Exception as err:
            erreurs.append(f"{quoi} : {type(err).__name__} : {err}")
            return None

    suffixe = f"-{nom}" if nom else ""       # les fichiers de trois amis arrivent au même endroit
    resultats = dossier_resultats_lmu(cfg.get("memoire", "dossier_resultats", fallback="").strip() or None)
    officiels = _recents(resultats, "*.xml", depuis) if resultats else []
    leger = cible / f"1-a-envoyer{suffixe}.zip"
    provisoire = leger.with_suffix(".tmp")
    with zipfile.ZipFile(provisoire, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("LISEZMOI.txt", LISEZMOI.format(date=time.strftime("%Y-%m-%d %H:%M"), pilote=pilote or "inconnu", version=version,
                                                   ia=revue.nom_ia(C.quelle_ia(cfg))))
        comparees = sans_risque("prévisions", lambda: revue.bilans(lignes, dossier)) or []
        face_a_lmu, joints = [], {}
        if avec_jeu if avec_jeu is not None else not en_course:
            face_a_lmu, joints = sans_risque("télémétrie de LMU", lambda: _telemetrie_du_jeu(resultats, carnets, erreurs)) or ([], {})
        for nom_joint, texte in joints.items():
            z.writestr(nom_joint, texte)
        for fichier, contenu in (("bilan.md", lambda: revue.rapport(lignes, comparees, lire_resultats(officiels), face_a_lmu)),
                                 ("echanges.md", lambda: revue.conversation(lignes)),
                                 ("previsions.csv", lambda: revue.en_csv(comparees)), ("reglages.ini", rapport.reglages_masques),
                                 ("journal_technique.txt", rapport.fin_journal)):
            texte = sans_risque(fichier, contenu)
            if texte is not None:
                z.writestr(fichier, rapport.masquer(texte))
        if controle:
            z.writestr("verification_telemetrie.json", json.dumps(controle, ensure_ascii=False, indent=1))
        for motif in TEXTES:
            for f in _recents(dossier, motif, depuis if "/" in motif else 0):
                sans_risque(f.name, lambda f=f: z.writestr(f.relative_to(dossier).as_posix(), _texte(f)))
        pris = []
        for f in carnets:
            avant = len(erreurs)
            if f.suffix == ".jsonl":
                sans_risque(f.name, lambda f=f: z.writestr(f"carnet/{f.name}", _texte(f)))
            else:
                sans_risque(f.name, lambda f=f: _copier(z, f, f"carnet/{f.name}", zipfile.ZIP_STORED))
            if len(erreurs) == avant:
                pris.append(f)
        for f in _recents(dossier, "memoire*.sqlite", 0):
            texte = memoire_en_texte(f)
            if texte:
                z.writestr(f"{f.stem}.json", rapport.masquer(texte))
        for f in officiels:
            sans_risque(f.name, lambda f=f: _copier(z, f, f"resultats_lmu/{f.name}", zipfile.ZIP_DEFLATED))
        bruts = _dernier_jour(dossier)
        z.writestr("systeme.txt", rapport.infos_systeme(version) + "\nEnregistrements complets sur ce PC :\n"
                   + "".join(f"  {f.name} : {f.stat().st_size / 1e6:.0f} Mo\n" for f in bruts)
                   + ("\nMorceaux illisibles :\n" + "\n".join(rapport.masquer(e) for e in erreurs) + "\n" if erreurs else ""))
    os.replace(provisoire, leger)
    res = {"dossier": cible, "leger": leger, "leger_mo": leger.stat().st_size / 1e6, "carnets": pris,
           "complet": None, "complet_mo": 0}

    if bruts and not en_course:
        complet = cible / f"2-enregistrement-complet{suffixe}.zip"
        provisoire = complet.with_suffix(".tmp")
        try:
            with zipfile.ZipFile(provisoire, "w", zipfile.ZIP_STORED) as z:     # déjà compressés
                for f in bruts:
                    _copier(z, f, f.name, zipfile.ZIP_STORED)
            os.replace(provisoire, complet)
            res.update(complet=complet, complet_mo=complet.stat().st_size / 1e6)
        except OSError as err:      # disque plein : le fichier léger, lui, est déjà prêt
            provisoire.unlink(missing_ok=True)
            res["erreur"] = f"L'enregistrement complet n'a pas pu être copié : {err}"
    return res
