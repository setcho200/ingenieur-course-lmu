"""Répondre avec ton ABONNEMENT Claude (Pro, Max...), via Claude Code installé sur ton PC.

Ce que disent les règles d'Anthropic (décembre 2026) : une application n'a pas le droit de
récupérer ta connexion claude.ai pour s'en servir elle-même. En revanche, tu peux te connecter
toi-même à Claude Code (le programme officiel d'Anthropic, non modifié) avec ton abonnement.
C'est ce que fait ce module : il lance TON Claude Code, déjà connecté par toi, et lui pose la question.
Il ne lit jamais tes identifiants ; la connexion passe uniquement par « claude auth login » d'Anthropic.

Pour répondre vite, un seul Claude Code reste ouvert en arrière-plan (mode « stream-json ») :
on lui envoie chaque question sur son entrée, et on lit la réponse mot à mot sur sa sortie.
"""

import hashlib
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from ingenieur import config
from ingenieur.cerveau import CONSIGNES, construire_message

SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MODELES = {"claude-haiku-5-5": "haiku", "claude-sonnet-5-5": "sonnet", "claude-opus-5-5": "opus"}
# Une session neuve par question : la requête reste petite (consignes + tableau de bord + 3 derniers
# échanges) au lieu de grossir à chaque question. La session suivante est ouverte À L'AVANCE,
# pendant que la précédente répond : le démarrage de Claude Code ne coûte donc rien au pilote.
QUESTIONS_PAR_SESSION = 1
DELAI_REPONSE_S = 90


class ErreurClaudeCode(Exception):
    pass


def trouver_claude():
    """Chemin de l'exécutable claude, ou None s'il n'est pas installé."""
    trouve = shutil.which("claude")
    if trouve:
        return trouve
    accueil = Path.home()
    candidats = [accueil / ".local" / "bin" / "claude.exe", accueil / ".local" / "bin" / "claude"]
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA", accueil))
        local = Path(os.environ.get("LOCALAPPDATA", accueil))
        candidats += [appdata / "npm" / "claude.cmd", local / "Microsoft" / "WinGet" / "Links" / "claude.exe"]
    return next((str(c) for c in candidats if c.exists()), None)


def etat_connexion():
    """Renvoie (couleur, texte) : Claude Code installé ? connecté avec un abonnement ?"""
    exe = trouver_claude()
    if not exe:
        return "rouge", "Claude Code n'est pas installé. Clique sur « Installer Claude Code »."
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30, creationflags=SANS_FENETRE)
        infos = json.loads(r.stdout or "{}")
    except subprocess.TimeoutExpired:
        return "orange", "Claude Code ne répond pas. Réessaie dans un instant."
    except (OSError, ValueError) as err:
        return "rouge", f"Claude Code ne répond pas correctement : {err}"
    if not infos.get("loggedIn"):
        return "rouge", "Claude Code est installé mais pas connecté. Clique sur « Se connecter »."
    methode = infos.get("authMethod")
    if methode in ("claude.ai", "oauth_token"):
        return "vert", "Connecté avec ton abonnement Claude (via Claude Code)."
    if methode in ("api_key", "api_key_helper"):
        return "orange", "Claude Code est connecté avec une clé API, pas avec ton abonnement (facturé à l'usage)."
    return "orange", f"Claude Code est connecté ({methode})."


def tester_reponse(modele="claude-haiku-5-5"):
    """Pose une toute petite question à Claude Code : « auth status » peut dire connecté alors que
    la session a expiré. Renvoie (couleur, texte)."""
    exe = trouver_claude()
    dossier = config.dossier() / "claude"
    dossier.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run([exe, "-p", "Réponds seulement : OK", "--model", MODELES.get(modele, "haiku"),
                            "--tools", "", "--strict-mcp-config", "--no-session-persistence",
                            "--output-format", "json"],
                           cwd=dossier, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60, stdin=subprocess.DEVNULL, creationflags=SANS_FENETRE)
        resultat = json.loads(r.stdout or "{}")
    except subprocess.TimeoutExpired:
        return "orange", "Claude Code est connecté mais ne répond pas (Internet ?). Réessaie avec « Vérifier »."
    except OSError as err:
        return "rouge", f"Claude Code ne se lance pas : {err}"
    except ValueError:
        return "rouge", traduire((r.stderr or r.stdout or "réponse illisible").strip())
    if resultat.get("is_error") or r.returncode != 0:
        return "rouge", traduire(str(resultat.get("result") or r.stderr or "erreur inconnue"))
    return "vert", "Connecté avec ton abonnement Claude, et Claude répond."


def verifier_complet(modele="claude-haiku-5-5"):
    """État de la connexion, puis une vraie petite question si tout semble bon."""
    couleur, texte = etat_connexion()
    if couleur == "rouge":
        return couleur, texte
    c2, t2 = tester_reponse(modele)
    if c2 == "vert" and couleur == "orange":
        return couleur, texte  # répond, mais avec une clé API au lieu de l'abonnement
    return c2, t2


def ouvrir_terminal(commande_powershell):
    """Ouvre une fenêtre PowerShell visible qui exécute la commande (installation, connexion)."""
    if sys.platform != "win32":
        raise RuntimeError("disponible seulement sous Windows")
    subprocess.Popen(["powershell", "-NoExit", "-NoProfile", "-Command", commande_powershell],
                     creationflags=subprocess.CREATE_NEW_CONSOLE)


def installer_claude_code():
    ouvrir_terminal("Write-Host 'Installation de Claude Code (programme officiel d Anthropic)...';"
                    "irm https://claude.ai/install.ps1 | iex;"
                    "Write-Host ''; Write-Host 'Terminé. Ferme cette fenêtre puis clique sur Se connecter dans l application.'")


def connecter_claude_code():
    exe = trouver_claude() or "claude"
    ouvrir_terminal(f"Write-Host 'Connexion à ton compte Claude : une page va s ouvrir dans ton navigateur.';"
                    f"& '{exe}' auth login;"
                    "Write-Host ''; Write-Host 'Terminé. Ferme cette fenêtre puis clique sur Vérifier dans l application.'")


def fichier_consignes(dossier, texte):
    """Écrit les consignes dans un fichier (plus sûr qu'un long texte en argument) et renvoie son chemin.
    Un fichier par texte : l'ingénieur, le stratège et les tableaux lus par l'IA démarrent en même temps, et chacun doit lire
    les siennes."""
    cle = hashlib.sha256(texte.encode("utf-8")).hexdigest()[:16]
    fichier = dossier / f"consignes_{cle}.txt"
    if not fichier.exists():
        for vieux in dossier.glob("consignes*.txt"):  # anciennes versions : ménage au bout d'une semaine
            try:
                if time.time() - vieux.stat().st_mtime > 7 * 86400:
                    vieux.unlink()
            except OSError:
                pass
        provisoire = dossier / f"{cle}_{os.getpid()}_{threading.get_ident()}.tmp"
        provisoire.write_text(texte, encoding="utf-8")
        os.replace(provisoire, fichier)
    return fichier


class _Processus:
    """Un Claude Code ouvert en arrière-plan, qui attend les questions."""

    def __init__(self, exe, modele, effort, options_completes=True, texte_consignes=CONSIGNES):
        dossier = config.dossier() / "claude"
        dossier.mkdir(parents=True, exist_ok=True)  # dossier à part : aucun projet ni réglage de dossier chargé
        consignes = fichier_consignes(dossier, texte_consignes)
        args = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                "--verbose", "--include-partial-messages", "--model", modele,
                "--system-prompt-file", str(consignes), "--tools", "", "--strict-mcp-config",
                "--no-session-persistence"]
        if options_completes:
            args += ["--disable-slash-commands", "--effort", effort]
        self.sortie = queue.Queue()
        self.erreurs = deque(maxlen=30)
        self.proc = subprocess.Popen(args, cwd=dossier, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                     bufsize=1, creationflags=SANS_FENETRE)
        threading.Thread(target=self._lire, args=(self.proc.stdout, self.sortie.put), daemon=True).start()
        threading.Thread(target=self._lire, args=(self.proc.stderr, self.erreurs.append), daemon=True).start()
        self.questions = 0

    @staticmethod
    def _lire(flux, ranger):
        for ligne in flux:
            ranger(ligne)
        ranger(None)

    def vivant(self):
        return self.proc.poll() is None

    def envoyer(self, texte):
        ligne = json.dumps({"type": "user", "message": {"role": "user", "content": texte}}, ensure_ascii=False)
        self.proc.stdin.write(ligne + "\n")
        self.proc.stdin.flush()
        self.questions += 1

    def evenements(self, delai):
        fin = time.monotonic() + delai
        while True:
            reste = fin - time.monotonic()
            if reste <= 0:
                raise ErreurClaudeCode("Claude met trop de temps à répondre.")
            try:
                ligne = self.sortie.get(timeout=reste)
            except queue.Empty:
                continue
            if ligne is None:
                raise ErreurClaudeCode(self.message_arret())
            try:
                yield json.loads(ligne)
            except ValueError:
                continue

    def message_arret(self):
        texte = " ".join(l.strip() for l in self.erreurs if l and l.strip())
        return f"Claude Code s'est arrêté. {texte[-300:]}".strip()

    def fermer(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.terminate()
        except OSError:
            pass


class IngenieurClaudeCode:
    """Même façon de s'utiliser que cerveau.IngenieurCourse, mais avec ton abonnement."""

    abonnement = True

    def __init__(self, modele="claude-haiku-5-5", effort="low", consignes=None, prenom="", cfg=None):
        self.consignes = consignes or CONSIGNES
        self.prenom = prenom
        self.cfg = cfg
        self.exe = trouver_claude()
        if not self.exe:
            raise ErreurClaudeCode("Claude Code n'est pas installé.")
        self.modele = modele
        self.alias = MODELES.get(modele, "haiku")
        self.effort = effort
        self.echanges = []
        self.cout_total = 0.0
        self.dernier_cout = 0.0
        self.options_completes = True
        self._proc = None
        self._suivant = None
        self._verrou = threading.Lock()
        self._ferme = False
        self._en_cours = set()  # sessions en train de répondre (deux si le pilote a coupé la première)
        self.premier_mot_s = None
        self.dernier_usage = {}

    # ------------------------------------------------------------------ processus
    def _nouveau(self):
        p = _Processus(self.exe, self.alias, self.effort, self.options_completes, self.consignes)
        time.sleep(0.3)
        if not p.vivant() and self.options_completes and "unknown option" in p.message_arret().lower():
            # Claude Code trop ancien pour certaines options : on réessaie sans elles.
            self.options_completes = False
            p = _Processus(self.exe, self.alias, self.effort, False, self.consignes)
        return p

    def prechauffer(self):
        """Ouvre Claude Code à l'avance, pour que la première question ne paie pas le démarrage."""
        with self._verrou:
            if not self._ferme and (self._suivant is None or not self._suivant.vivant()):
                self._suivant = self._nouveau()

    def _obtenir(self):
        with self._verrou:
            if self._ferme:
                raise ErreurClaudeCode("La radio est arrêtée.")
            if self._proc and self._proc.vivant() and self._proc.questions < QUESTIONS_PAR_SESSION:
                return self._proc
            if self._proc and self._proc not in self._en_cours:
                self._proc.fermer()  # si elle répond encore (le pilote a coupé), elle finit et se ferme seule
            if self._suivant and self._suivant.vivant():
                self._proc, self._suivant = self._suivant, None
            else:
                self._proc = self._nouveau()
        threading.Thread(target=self.prechauffer, daemon=True).start()  # la suivante, déjà prête
        return self._proc

    def oublier(self):
        self.echanges.clear()
        with self._verrou:
            if self._proc:
                self._proc.fermer()
                self._proc = None

    def fermer(self):
        with self._verrou:  # attend une ouverture en cours : aucun Claude Code ne reste ouvert derrière
            self._ferme = True
            for p in {self._proc, self._suivant, *self._en_cours} - {None}:
                p.fermer()
            self._proc = self._suivant = None

    # ------------------------------------------------------------------ question
    def repondre(self, question, telemetrie, afficher=print, au_fil=None):
        proc = self._obtenir()
        # Une session déjà ouverte se souvient des échanges : on ne les rappelle qu'à une session neuve.
        rappel = self.echanges if proc.questions == 0 else []
        debut = time.monotonic()
        self.premier_mot_s = None
        proc.envoyer(construire_message(question, telemetrie, rappel, self.prenom, self.cfg))
        morceaux, texte_final = [], ""
        self._en_cours.add(proc)
        try:
            for ev in proc.evenements(DELAI_REPONSE_S):
                t = ev.get("type")
                if t == "stream_event":
                    delta = (ev.get("event") or {}).get("delta") or {}
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        if self.premier_mot_s is None:
                            self.premier_mot_s = time.monotonic() - debut
                        morceaux.append(delta["text"])
                        (au_fil or (lambda x: afficher(x, end="", flush=True)))(delta["text"])
                elif t == "assistant" and not morceaux:
                    contenu = (ev.get("message") or {}).get("content") or []
                    texte_final = "".join(b.get("text", "") for b in contenu if b.get("type") == "text")
                elif t == "result":
                    self.dernier_usage = ev.get("usage") or {}  # jetons réellement utilisés (mesure de conso)
                    if ev.get("is_error"):
                        raise ErreurClaudeCode(traduire(ev.get("result") or texte_final or "erreur inconnue"))
                    texte_final = texte_final or ev.get("result") or ""
                    break
        except ErreurClaudeCode:
            proc.fermer()
            raise
        finally:
            self._en_cours.discard(proc)
        if proc.questions >= QUESTIONS_PAR_SESSION:
            proc.fermer()  # la session suivante est déjà prête
        reponse = ("".join(morceaux) or texte_final).strip()
        if not morceaux and reponse:
            (au_fil or (lambda x: afficher(x, end="", flush=True)))(reponse)
        if not au_fil:
            afficher()
        reponse = reponse or "Désolé, je n'ai pas de réponse là-dessus."
        self.echanges.append((question, reponse))
        return reponse


def traduire(message):
    m = message.lower()
    if "not logged in" in m or "/login" in m:
        return "Claude Code n'est pas connecté : clique sur « Se connecter » (étape 1)."
    if any(x in m for x in ("oauth", "expired", "authenticat", "401", "invalid api key")):
        return "Ta connexion à Claude a expiré : clique sur « Se connecter » (étape 1) pour te reconnecter."
    if "limit" in m:
        return "Limite d'utilisation de ton abonnement atteinte pour le moment."
    if "model" in m and ("not found" in m or "not available" in m):
        return "Ce modèle n'est pas disponible avec ton abonnement : choisis-en un autre."
    return f"Claude Code : {message[:200]}"
