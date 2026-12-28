"""Répondre avec ton ABONNEMENT ChatGPT (Plus, Pro...), via Codex, le programme officiel d'OpenAI.

Même principe que claude_code.py : le pilote installe et connecte lui-même Codex à son compte ChatGPT
(« codex login », dans la fenêtre officielle d'OpenAI). L'application lance ensuite « codex exec »,
qu'OpenAI prévoit pour les scripts du propriétaire du compte, et lui pose la question de course.
Elle ne lit jamais les identifiants (le fichier auth.json de Codex n'est jamais ouvert).

Codex est un agent de programmation : on le lance dans un dossier vide, en lecture seule, sans
historique. Ses longues consignes de programmeur (≈ 6 000 jetons) et ses outils sont remplacés par les
nôtres (model_instructions_file, fonctions désactivées) : la question part presque aussi légère qu'avec
Claude, donc plus vite et sans user le quota de l'abonnement. Si la version de Codex installée ne connaît
pas ces options, on repasse aux options de base (consignes collées devant la question).
Modèle par défaut : GPT-6 Luna, le plus rapide ; si l'abonnement le refuse, Codex choisit le sien.
Codex ne renvoie le texte qu'à la fin de la réponse (pas mot à mot) : un peu plus lent que Claude Code.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ingenieur import config

SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DELAI_S = 90
MODELE_RAPIDE = "gpt-6-luna"
BASE = ["exec", "--json", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only"]
# Tout ce qui ne sert pas à répondre en texte : outils, recherche web, sous-agents, mémoire, config perso.
ALLEGER = ["--effort", "low", "--reasoning-summary", "none", "--web-search", "disabled", "--no-subagents",
           "--no-read-memories", "--ignore-user-config", "--ignore-rules",
           "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "view_image",
           "--disable", "image_generation", "--disable", "goals", "--disable", "apps", "--disable", "shell_snapshot",
           "-c", "include_environment_context=false", "-c", "include_permissions_instructions=false",
           "-c", "include_apps_instructions=false", "-c", "skills.include_instructions=false"]
CONSIGNE_CODEX = ("IMPORTANT : tu n'es pas ici pour programmer. N'exécute aucune commande, ne lis et ne modifie "
                  "aucun fichier. Réponds directement, en texte, en suivant les consignes ci-dessous.\n\n")


class ErreurCodex(Exception):
    pass


def trouver_codex():
    """Chemin de l'exécutable codex, ou None s'il n'est pas installé."""
    trouve = shutil.which("codex")
    if trouve:
        return trouve
    accueil = Path.home()
    candidats = [accueil / ".local" / "bin" / "codex"]
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA", accueil))
        local = Path(os.environ.get("LOCALAPPDATA", accueil))
        candidats = [appdata / "npm" / "codex.cmd", local / "Microsoft" / "WinGet" / "Links" / "codex.exe",
                     accueil / ".local" / "bin" / "codex.exe"] + candidats
    return next((str(c) for c in candidats if c.exists()), None)


def dossier_travail():
    d = config.dossier() / "codex"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _lancer(arguments, entree=None, delai=30):
    exe = trouver_codex()
    if not exe:
        raise ErreurCodex("Codex n'est pas installé. Clique sur « Installer Codex ».")
    return subprocess.run([exe, *arguments], input=entree, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=delai, cwd=dossier_travail(), creationflags=SANS_FENETRE,
                          stdin=None if entree is not None else subprocess.DEVNULL)


def etat_connexion():
    """(couleur, texte) : Codex installé ? connecté avec ChatGPT ?"""
    if not trouver_codex():
        return "rouge", "Codex n'est pas installé. Clique sur « Installer Codex »."
    try:
        r = _lancer(["login", "status"])
    except subprocess.TimeoutExpired:
        return "orange", "Codex ne répond pas. Réessaie dans un instant."
    except OSError as err:
        return "rouge", f"Codex ne se lance pas : {err}"
    sortie = (r.stdout + r.stderr).lower()
    if r.returncode != 0 or "not logged in" in sortie:
        return "rouge", "Codex est installé mais pas connecté. Clique sur « Se connecter »."
    if "chatgpt" in sortie:
        return "vert", "Connecté avec ton abonnement ChatGPT (via Codex)."
    if "api key" in sortie:
        return "orange", "Codex est connecté avec une clé API, pas avec ton abonnement ChatGPT (facturé à l'usage)."
    return "vert", "Codex est connecté."


def ouvrir_terminal(commande_powershell):
    if sys.platform != "win32":
        raise RuntimeError("disponible seulement sous Windows")
    subprocess.Popen(["powershell", "-NoExit", "-NoProfile", "-Command", commande_powershell],
                     creationflags=subprocess.CREATE_NEW_CONSOLE)


def installer_codex():
    """Codex s'installe avec npm (Node.js). Si Node.js manque, on l'installe d'abord avec winget."""
    ouvrir_terminal(
        "Write-Host 'Installation de Codex (programme officiel d OpenAI)...';"
        "if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {"
        " Write-Host 'Installation de Node.js (nécessaire pour Codex)...';"
        " winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements;"
        " $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' +"
        " [Environment]::GetEnvironmentVariable('Path','User') };"
        "npm install -g @openai/codex;"
        "Write-Host ''; Write-Host 'Terminé. Ferme cette fenêtre puis clique sur Se connecter dans l application.'")


def connecter_codex():
    exe = trouver_codex() or "codex"
    ouvrir_terminal("Write-Host 'Connexion à ton compte ChatGPT : choisis « Sign in with ChatGPT » dans la page qui s ouvre.';"
                    f"& '{exe}' login;"
                    "Write-Host ''; Write-Host 'Terminé. Ferme cette fenêtre puis clique sur Vérifier dans l application.'")


def traduire(message):
    m = message.lower()
    if "not logged in" in m or "login" in m and "required" in m or "401" in m or "unauthorized" in m:
        return "Codex n'est pas connecté à ChatGPT : clique sur « Se connecter » (étape 1)."
    if "usage limit" in m or "rate limit" in m or "limit" in m and "reached" in m:
        return "Limite d'utilisation de ton abonnement ChatGPT atteinte pour le moment."
    if "model" in m and ("not supported" in m or "not found" in m or "does not exist" in m):
        return "Ce modèle n'est pas disponible avec ton abonnement ChatGPT : laisse « par défaut »."
    return f"Codex : {message.strip()[:200]}"


def _options_inconnues(texte):
    t = texte.lower()
    return any(x in t for x in ("unknown feature", "unexpected argument", "unrecognized", "found argument",
                                "invalid value", "unknown option", "error loading config"))


def _modele_refuse(texte):
    t = texte.lower()
    return "model" in t and any(x in t for x in ("not supported", "not found", "does not exist", "not available",
                                                 "unknown model", "no access"))


def _lire_sortie(r):
    """(réponses, usage, erreur) d'après les lignes JSON de « codex exec --json »."""
    reponses, usage, erreur = [], {}, ""
    for ligne in r.stdout.splitlines():
        try:
            ev = json.loads(ligne)
        except ValueError:
            continue
        genre = ev.get("type", "")
        item = ev.get("item") or {}
        if genre == "item.completed" and item.get("type") == "agent_message" and item.get("text"):
            reponses.append(item["text"])
        elif genre == "turn.completed":
            usage = ev.get("usage") or {}
        elif genre in ("turn.failed", "error"):
            e = ev.get("error") or ev
            erreur = e.get("message", str(e)) if isinstance(e, dict) else str(e)
    return reponses, usage, erreur


def _arguments(modele, consignes, leger):
    a = list(BASE)
    if leger:
        a += ALLEGER
        if consignes:
            from ingenieur.claude_code import fichier_consignes
            chemin = str(fichier_consignes(dossier_travail(), consignes)).replace("\\", "/")
            a += ["-c", f"model_instructions_file={chemin}"]  # sans guillemets : lu tel quel par Codex
    else:
        a += ["-c", "model_reasoning_effort=low"]
    if modele:
        a += ["-m", modele]
    return a + ["-"]  # la question arrive sur l'entrée standard


_leger = {"ok": True}  # passe à False si la version de Codex installée refuse les options d'allègement


def demander(texte, modele="", delai=DELAI_S, consignes=""):
    """Une question à Codex. consignes : remplacent celles de programmeur de Codex. Renvoie (réponse, usage)."""
    essais = [(modele, _leger["ok"])]
    for _ in range(3):
        m, leger = essais[-1]
        question = texte if (leger or not consignes) else (
            CONSIGNE_CODEX + "<consignes>\n" + consignes + "\n</consignes>\n\n" + texte)
        try:
            r = _lancer(_arguments(m, consignes, leger), entree=question, delai=delai)
        except subprocess.TimeoutExpired as err:
            raise ErreurCodex("Codex ne répond pas (délai dépassé). Vérifie Internet.") from err
        except OSError as err:
            raise ErreurCodex(f"Codex ne se lance pas : {err}") from err
        reponses, usage, erreur = _lire_sortie(r)
        if reponses:
            return reponses[-1].strip(), usage
        detail = erreur or r.stderr or "pas de réponse"
        if leger and _options_inconnues(detail):
            _leger["ok"] = False
            essais.append((m, False))
        elif m and _modele_refuse(detail):
            essais.append(("", leger))  # le modèle de Codex par défaut pour cet abonnement
        else:
            break
    raise ErreurCodex(traduire(detail))


def tester_reponse(modele=""):
    """(couleur, texte) après une toute petite vraie question."""
    try:
        reponse, _ = demander("Réponds seulement : OK", modele or MODELE_RAPIDE, delai=60)
    except ErreurCodex as err:
        return "rouge", str(err)
    return "vert", f"Connecté avec ton abonnement ChatGPT, et Codex répond ({reponse[:20]})."


def verifier_complet(modele=""):
    couleur, texte = etat_connexion()
    if couleur == "rouge":
        return couleur, texte
    c2, t2 = tester_reponse(modele)
    return (couleur, texte) if c2 == "vert" and couleur == "orange" else (c2, t2)


class IngenieurCodex:
    """S'utilise comme cerveau.IngenieurCourse, avec ton abonnement ChatGPT via Codex."""

    abonnement = True

    def __init__(self, modele="", consignes=None, prenom="", cfg=None):
        from ingenieur.cerveau import CONSIGNES
        self.modele = modele or MODELE_RAPIDE
        self.consignes = consignes or CONSIGNES
        self.prenom = prenom
        self.cfg = cfg
        self.echanges = []
        self.cout_total = 0.0
        self.dernier_usage = {}
        self.premier_mot_s = None
        self.dernier_cout = 0.0  # compris dans l'abonnement

    def oublier(self):
        self.echanges.clear()

    def fermer(self):
        pass  # un Codex par question : rien ne reste ouvert

    def repondre(self, question, telemetrie, afficher=print, au_fil=None):
        from ingenieur.cerveau import construire_message
        message = construire_message(question, telemetrie, self.echanges, self.prenom, self.cfg)
        debut = time.monotonic()
        reponse, usage = demander(message, self.modele, consignes=self.consignes)
        self.premier_mot_s = time.monotonic() - debut
        self.dernier_usage = {"input_tokens": usage.get("input_tokens") or 0,
                              "output_tokens": usage.get("output_tokens") or 0}
        reponse = reponse or "Désolé, je n'ai pas de réponse là-dessus."
        (au_fil or (lambda x: afficher(x, end="", flush=True)))(reponse)
        if not au_fil:
            afficher()
        self.echanges.append((question, reponse))
        return reponse
