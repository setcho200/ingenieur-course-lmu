"""Apprendre du pilote APRÈS la session : relire la radio, en tirer au plus trois leçons, les garder.

Pendant la session, chaque échange est noté dans radio/<date>.jsonl (dossier des réglages, sur le PC). Quand la
session se termine, ou au lancement suivant si l'appli a été fermée avant, l'IA relit ce journal et propose des
consignes durables. Chacune doit citer les mots EXACTS du pilote : l'appli vérifie que la citation existe vraiment
dans le journal, sinon la leçon est jetée. L'ingénieur dit à voix haute ce qu'il a retenu ; « oublie ça » l'efface.

Coût : un seul appel par session, et aucun si le pilote n'a presque pas parlé.
"""

import json
import re
import threading
import time
from pathlib import Path

from ingenieur.memoire_pilote import THEMES, _propre

MAX_LECONS = 3
MINI_PHRASES = 3          # en dessous, rien à apprendre
FICHIERS_GARDES = 20
MAX_LIGNES = 150          # les plus récentes, pour un appel court
COUPURES_MINI = 3         # annonces du même sujet coupées par le pilote avant d'en parler

CONSIGNES_LECONS = """Tu es l'ingénieur de course d'un pilote. La session est finie et tu relis votre radio pour mieux travailler avec LUI la prochaine fois.

Cherche seulement ce qu'il a exprimé sur TA façon de travailler avec lui ou sur ses habitudes durables : ce qui l'agace, ce qu'il redemande sans cesse parce que tu ne le dis pas, ce qu'il ne veut plus entendre, la façon de parler qu'il préfère, ce qu'il dit de lui-même.
- Rien d'évident ? Réponds []. C'est le cas le plus fréquent, et une leçon inventée est pire que pas de leçon.
- Une question sur la course, un juron ou une remarque sur un rival n'est pas une leçon.
- Ne répète pas une consigne qu'il a déjà donnée (liste DÉJÀ RETENU).
- Au plus 3 leçons, chacune en une phrase courte adressée à toi-même ("Donne-lui l'écart derrière sans attendre qu'il le demande.").

Réponds UNIQUEMENT par un tableau JSON :
[{"consigne": "...", "preuve": "les mots exacts du pilote, copiés du journal", "sujets_a_taire": []}]
sujets_a_taire : seulement s'il ne veut plus que tu en parles de toi-même, parmi """ + ", ".join(THEMES) + "."

QUESTION_LECONS = "Quelles leçons retiens-tu de cette radio ? Tableau JSON seulement."


class JournalRadio:
    """La radio de la session, une ligne JSON par événement. Ne doit jamais gêner la radio : erreurs avalées."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self.fichier = self.dossier / f"{time.strftime('%Y-%m-%d_%Hh%Mm%S')}.jsonl"
        self._verrou = threading.Lock()

    def noter(self, genre, texte, **plus):
        """genre : pilote, ingenieur, strategie, annonce."""
        try:
            with self._verrou:
                self.dossier.mkdir(parents=True, exist_ok=True)
                with open(self.fichier, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"h": time.strftime("%H:%M:%S"), "genre": genre, "texte": texte, **plus},
                                       ensure_ascii=False) + "\n")
        except OSError:
            pass

    def suivant(self):
        """Ferme ce journal (session finie) et en ouvre un autre. Renvoie l'ancien fichier."""
        with self._verrou:
            ancien = self.fichier
            nouveau = self.dossier / f"{time.strftime('%Y-%m-%d_%Hh%Mm%S')}.jsonl"
            self.fichier = nouveau if nouveau != ancien else ancien.with_name(ancien.stem + "b.jsonl")
            return ancien


def lire_journal(fichier):
    lignes = []
    try:
        for ligne in Path(fichier).read_text(encoding="utf-8").splitlines():
            try:
                x = json.loads(ligne)
            except ValueError:
                continue
            if isinstance(x, dict) and x.get("texte"):
                lignes.append(x)
    except OSError:
        pass
    return lignes


def a_relire(dossier, sauf=None):
    """Les journaux pas encore relus (les relus finissent par .lu.jsonl). Garde les plus récents, efface les vieux."""
    dossier = Path(dossier)
    if not dossier.exists():
        return []
    for vieux in sorted(dossier.glob("*.lu.jsonl"))[:-FICHIERS_GARDES]:
        try:
            vieux.unlink()
        except OSError:
            pass
    return [f for f in sorted(dossier.glob("*.jsonl")) if not f.name.endswith(".lu.jsonl") and f != sauf]


def marquer_lu(fichier):
    fichier = Path(fichier)
    try:
        fichier.replace(fichier.with_name(fichier.stem + ".lu.jsonl"))
    except OSError:
        pass


def texte_journal(lignes, memoire):
    noms = {"pilote": "PILOTE", "annonce": "TOI (annonce)", "strategie": "TOI (stratège)", "ingenieur": "TOI"}
    corps = "\n".join(f"{noms.get(x['genre'], 'TOI')} : {x['texte']}" + (" [le pilote t'a coupé]" if x.get("coupe") else "")
                      for x in lignes[-MAX_LIGNES:])
    deja = "\n".join(f"- {c['texte']}" for c in memoire.lister()) or "- rien"
    return f"DÉJÀ RETENU\n{deja}\n\nLA RADIO DE LA SESSION\n{corps}"


def lire_lecons(texte, lignes):
    """Les leçons valables de la réponse de l'IA : une preuve qui n'est pas dans les mots du pilote = leçon jetée."""
    m = re.search(r"\[.*\]", texte or "", flags=re.S)
    try:
        brut = json.loads(m.group(0)) if m else []
    except ValueError:
        return []
    dits = [_propre(x["texte"]) for x in lignes if x["genre"] == "pilote"]
    res = []
    for x in brut if isinstance(brut, list) else []:
        if not isinstance(x, dict) or not str(x.get("consigne") or "").strip():
            continue
        preuve = _propre(str(x.get("preuve") or ""))
        if len(preuve.split()) < 2 or not any(preuve in d for d in dits):
            continue
        sujets = x.get("sujets_a_taire") if isinstance(x.get("sujets_a_taire"), list) else []
        res.append((str(x["consigne"]).strip(), [t for t in sujets if t in THEMES]))
    return res[:MAX_LECONS]


def sujet_coupe(lignes):
    """Le thème d'annonces que le pilote coupe sans arrêt (au moins 3 fois et plus d'une fois sur deux), ou None.
    Couper n'est pas forcément se plaindre : on le lui signale, on ne tait rien tout seul."""
    for theme, (_, categories, _) in THEMES.items():
        siennes = [x for x in lignes if x["genre"] == "annonce" and x.get("categorie") in categories]
        coupees = sum(1 for x in siennes if x.get("coupe"))
        if coupees >= COUPURES_MINI and coupees * 2 > len(siennes):
            return theme
    return None


def apprendre(fichier, memoire, creer_ia):
    """Relit un journal. Renvoie les phrases à dire au pilote. creer_ia() : un cerveau aux consignes CONSIGNES_LECONS.
    Le journal n'est marqué relu que si l'IA a répondu : sans Internet, on réessaiera au prochain lancement."""
    lignes = lire_journal(fichier)
    phrases = []
    if sum(1 for x in lignes if x["genre"] == "pilote") >= MINI_PHRASES:
        ia = creer_ia()
        try:
            reponse = ia.repondre(QUESTION_LECONS, texte_journal(lignes, memoire), au_fil=lambda morceau: None)
        finally:
            if hasattr(ia, "fermer"):
                ia.fermer()
        gardees = [c for texte, muets in lire_lecons(reponse, lignes)
                   if (c := memoire.ajouter(texte, muets=muets, origine="appris"))]
        if gardees:
            phrases.append("En réécoutant notre radio, je retiens : " + " ".join(c["texte"].rstrip(".") + "." for c in gardees)
                           + " Si je me trompe, dis « oublie ça ».")
    theme = sujet_coupe(lignes)
    if theme and theme not in memoire.muets:
        nom = THEMES[theme][2]
        phrases.append(f"Tu me coupes souvent quand je parle de {nom}. Si tu n'en veux plus, dis-le-moi.".replace("de les ", "des "))
    marquer_lu(fichier)
    return phrases
