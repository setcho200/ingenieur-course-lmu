"""Mise à jour automatique : l'appli trouve la dernière version publiée sur GitHub, la télécharge et l'installe.

- Elle cherche peu après l'ouverture, puis toutes les 30 minutes, ou quand on clique sur « Rechercher une mise à jour ».
  Elle ne télécharge jamais pendant que LMU ou la radio tourne : 180 Mo gêneraient la connexion au jeu. Un téléchargement interrompu reprend où il en était.
- Le fichier est comparé à l'empreinte donnée par GitHub : un fichier abîmé n'est jamais lancé.
- Elle s'installe au lancement suivant de l'appli, sauf si LMU est ouvert (appli relancée en pleine course), ou tout de
  suite avec le bouton « Installer ». Une appli ouverte n'est jamais coupée toute seule.
- Une version n'est essayée toute seule qu'une fois : si l'installation rate, l'appli s'ouvre quand même.

L'adresse vient du nom du dépôt : un dépôt neuf au même nom, avec une « dernière version » plus récente, continue de
servir les applis déjà installées. Sans réponse de GitHub, l'appli marche comme d'habitude.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import edition
from ingenieur import config, diagnostic

DEPOT = "setcho200/ingenieur-course-lmu"
ADRESSE = f"https://api.github.com/repos/{DEPOT}/releases/latest"
FICHIERS = f"https://github.com/{DEPOT}/releases/download/"
PAGE = f"https://github.com/{DEPOT}/releases/latest"
DOSSIER = "mise_a_jour"
PREMIERE_S, PAUSE_S, OCCUPE_S = 10, 1800, 60    # première recherche, recherches suivantes, jeu ouvert ou réseau coupé
MORCEAU, CONTROLE_S = 1 << 18, 3
OUVERTE = f"{edition.CODE}-ouverte"     # l'installeur attend que ce repère disparaisse avant de remplacer les fichiers
_repere = None


class Interrompu(Exception):
    """Le jeu ou la radio vient de démarrer : on reprendra plus tard."""


def numero(texte):
    """« 0.12.2 » -> (0, 12, 2), ou None."""
    return tuple(int(x) for x in texte.split(".")) if re.fullmatch(r"\d+(\.\d+){1,3}", str(texte)) else None


def plus_recente(a, b):
    a, b = numero(a), numero(b)
    return bool(a and b) and a + (0,) * (4 - len(a)) > b + (0,) * (4 - len(b))


def installee():
    """Vrai pour l'appli posée par l'installeur ; faux pour le zip portable et pour le code lancé avec Python."""
    return bool(getattr(sys, "frozen", False)) and (Path(sys.executable).parent / "unins000.exe").exists()


def lire_annonce(r):
    """La réponse de GitHub -> {version, url, sha256, taille}, ou None si elle ne convient pas à cette édition."""
    etiquette = str(r.get("tag_name") or "")
    version = etiquette.removeprefix(edition.ETIQUETTE)
    if not etiquette.startswith(edition.ETIQUETTE) or not numero(version):
        return None
    for a in r.get("assets") or []:
        empreinte = re.fullmatch(r"sha256:([0-9a-f]{64})", str(a.get("digest") or ""))
        url = str(a.get("browser_download_url") or "")
        if a.get("name") == f"{edition.CODE}-Setup.exe" and empreinte and url.startswith(FICHIERS):
            return {"version": version, "url": url, "sha256": empreinte[1], "taille": int(a.get("size") or 0)}
    return None     # l'installeur n'est pas encore en ligne : on repassera


def _dossier():
    return config.dossier() / DOSSIER


def _empreinte(chemin):
    with open(chemin, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _noter(p):
    d = _dossier()
    d.mkdir(parents=True, exist_ok=True)
    (d / "etat.tmp").write_text(json.dumps(p), encoding="utf-8")
    os.replace(d / "etat.tmp", d / "etat.json")


def _lire():
    try:
        p = json.loads((_dossier() / "etat.json").read_text(encoding="utf-8"))
        return p if isinstance(p, dict) else {}
    except (OSError, ValueError):
        return {}


def _nettoyer(garder=()):
    for f in _dossier().glob("*"):
        if f.name not in garder and f.suffix in (".exe", ".part", ".json"):
            try:
                f.unlink()
            except OSError:
                pass        # encore tenu par Windows : la prochaine fois


def prete(version):
    """La mise à jour téléchargée, vérifiée et plus récente que cette appli : {version, sha256, fichier, essayee}, ou None."""
    p = _lire()
    if not plus_recente(p.get("version"), version) or not re.fullmatch(r"[\w.-]+\.exe", str(p.get("fichier"))):
        return None
    try:
        return p if _empreinte(_dossier() / p["fichier"]) == p.get("sha256") else None
    except OSError:
        return None


def marquer_ouverte():
    """Pose le repère « l'appli est ouverte » ; Windows l'enlève quand elle se ferme, même brutalement."""
    global _repere
    if sys.platform == "win32":
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.restype = ctypes.c_void_p
        _repere = k.CreateMutexW(None, False, OUVERTE)


def installer(p):
    """Lance l'installeur, qui attend la fermeture de l'appli puis la rouvre. Faux s'il n'a pas pu démarrer."""
    d = _dossier()
    _noter({**p, "essayee": True})      # avant de lancer : jamais deux essais automatiques de la même version
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}     # l'appli rouverte ne doit rien hériter de celle-ci
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        subprocess.Popen([str(d / p["fichier"]), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/RELANCER=1",
                          f"/LOG={d / 'installation.txt'}"], env=env, cwd=str(d), close_fds=True)
    except OSError:
        traceback.print_exc()
        return False
    print(f"Mise à jour vers {p['version']} lancée")
    return True


def au_lancement(version):
    """Au tout début de l'appli. Vrai : l'installeur a pris la main, il faut se fermer tout de suite."""
    try:
        if not installee() or _lire().get("essayee", True) or diagnostic.jeu_lance():
            return False
        p = prete(version)
        return bool(p) and installer(p)
    except Exception:       # une mise à jour ne doit jamais empêcher l'appli de s'ouvrir
        traceback.print_exc()
        return False


class MiseAJour:
    """La recherche en arrière-plan, pendant que l'appli est ouverte."""

    def __init__(self, version, occupe=lambda: False):
        self.version = version
        self._occupe = occupe           # vrai : la radio tourne
        self._arret, self._reveil = threading.Event(), threading.Event()
        self._demandee = False          # l'utilisateur a cliqué sur « Rechercher une mise à jour »
        self._fil = None
        # "" (pas encore cherché), recherche, a_jour, hors_ligne ; puis, une nouvelle version étant sortie :
        # attente (jeu ouvert), telechargement, echec, prete, ratee, a_la_main
        self.etape, self.nouvelle, self.recu_pct = "", "", 0
        p = _lire()
        self.faite = bool(p.get("essayee")) and p.get("version") == version    # on sort tout juste de l'installation

    def etat(self):
        return {"etape": self.etape, "version": self.nouvelle, "pct": self.recu_pct, "faite": self.faite}

    def demarrer(self):
        if getattr(sys, "frozen", False):       # le code lancé avec Python se met à jour avec git
            self._fil = threading.Thread(target=self._boucle, daemon=True, name="miseajour")
            self._fil.start()

    def arreter(self):
        self._arret.set()
        self._reveil.set()

    def rechercher(self):
        """Le bouton : cherche tout de suite, même si le jeu est ouvert (chercher ne pèse rien, télécharger si)."""
        if self._fil is None:
            return "Lancée depuis le code, l'appli ne se met pas à jour toute seule."
        if self.etape not in ("recherche", "telechargement"):
            self._demandee = True
            if not self.nouvelle:
                self.etape = "recherche"
            self._reveil.set()
        return None

    def _gene(self):
        return self._arret.is_set() or self._occupe() or diagnostic.jeu_lance()

    def _boucle(self):
        pause = PREMIERE_S
        while not self._arret.is_set():
            self._reveil.wait(pause)
            self._reveil.clear()
            if not self._arret.is_set():
                pause = self._passer()

    def _passer(self):
        """Une recherche ; renvoie le temps à attendre avant la suivante."""
        demandee, self._demandee = self._demandee, False
        if self.etape == "attente" and not demandee and self._gene():
            return OCCUPE_S         # version déjà connue : inutile de redemander à GitHub tant que le jeu est ouvert
        try:
            self.chercher()
        except Interrompu:
            self.etape = "attente"
        except Exception as err:    # pas de réseau, GitHub en panne, disque plein : on réessaiera
            print(f"Mise à jour : {type(err).__name__}: {err}")
            if self.etape not in ("prete", "ratee", "a_la_main"):     # déjà téléchargée : elle reste à installer
                self.etape = "echec" if self.nouvelle else "hors_ligne"
            return OCCUPE_S * 5
        return OCCUPE_S if self.etape == "attente" else PAUSE_S

    def chercher(self):
        import httpx
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            r = client.get(ADRESSE, headers={"Accept": "application/vnd.github+json"})
            if r.status_code != 404:    # 404 : dépôt en cours de remplacement
                r.raise_for_status()
            a = lire_annonce(r.json()) if r.status_code != 404 else None
            if a is None or not plus_recente(a["version"], self.version):
                self.etape, self.nouvelle = "a_jour", ""
                if a:
                    _nettoyer()
                return
            self.nouvelle = a["version"]
            if not installee():
                self.etape = "a_la_main"
                return
            p = prete(self.version)
            if not p or (p["version"], p["sha256"]) != (a["version"], a["sha256"]):
                if self._gene():
                    raise Interrompu
                self.recu_pct, self.etape = 0, "telechargement"
                p = self._telecharger(client, a)
            self.etape = "ratee" if p.get("essayee") else "prete"

    def _telecharger(self, client, a):
        d = _dossier()
        d.mkdir(parents=True, exist_ok=True)
        fichier = f"{edition.CODE}-{a['version']}-{a['sha256'][:8]}.exe"     # l'empreinte : une version refaite repart de zéro
        partiel = d / f"{fichier}.part"
        _nettoyer(garder=(partiel.name,))
        deja = partiel.stat().st_size if partiel.exists() else 0
        if not a["taille"] or deja < a["taille"]:
            with client.stream("GET", a["url"], headers={"Range": f"bytes={deja}-"} if deja else {}) as r:
                r.raise_for_status()
                with open(partiel, "ab" if r.status_code == 206 else "wb") as f:
                    controle, recu = 0.0, f.tell() if r.status_code == 206 else 0
                    for morceau in r.iter_bytes(MORCEAU):
                        f.write(morceau)
                        recu += len(morceau)
                        self.recu_pct = min(100, recu * 100 // max(1, a["taille"]))
                        if time.monotonic() > controle:     # chercher le jeu prend un instant : pas à chaque morceau
                            if self._gene():
                                raise Interrompu
                            controle = time.monotonic() + CONTROLE_S
        if _empreinte(partiel) != a["sha256"]:
            partiel.unlink()
            raise ValueError("fichier abîmé pendant le téléchargement, je recommence plus tard")
        os.replace(partiel, d / fichier)
        p = {"version": a["version"], "sha256": a["sha256"], "fichier": fichier, "essayee": False}
        _noter(p)
        return p
