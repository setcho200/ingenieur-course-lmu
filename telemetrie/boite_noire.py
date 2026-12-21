"""
Boîte noire : enregistre une session entière, puis la rejoue à l'identique.

Pourquoi : un bug vu en piste était impossible à reproduire, car on ne gardait qu'un résumé par tour.
Ici, on garde TOUT ce que le suivi de course a reçu du jeu : les lectures complètes (10 par seconde) et
la lecture rapide de ta voiture (50 par seconde, pour le coach).

- `SourceEnregistree(source, dossier)` entoure la vraie source : le suivi ne voit pas la différence.
- `rejouer(fichier, suivi)` redonne toute la session au suivi, le plus vite possible (tests, enquêtes).
- `SourceRejeu(fichier)` la rejoue en temps réel, comme si le jeu tournait (pour parler à l'ingénieur).

En ligne de commande : python -m telemetrie.boite_noire FICHIER   (résumé + tableau de bord final)

FORMAT (.jsonl.gz) : une ligne d'en-tête, puis une ligne [flux, instant, changement] par lecture ;
flux = "L" (complète) ou "R" (rapide). Seul ce qui a changé depuis la lecture précédente est écrit,
sinon une heure de course pèserait plus d'un gigaoctet. Un changement est :
  {"=": valeur}                   nouvelle valeur
  {"d": {clé: changement}, "x": [clés disparues]}   dictionnaire modifié
  {"l": {indice: changement}}     liste de même longueur modifiée
Un fichier coupé net (plantage, PC éteint) reste lisible jusqu'aux dernières secondes.
"""

import gzip
import json
import queue
import sys
import threading
import time
import zlib
from pathlib import Path

VERSION_FORMAT = 1
EXTENSION = ".jsonl.gz"
VIDAGE_S = 5.0               # au pire, on perd les 5 dernières secondes si le PC s'éteint
PLACE_MAX_MO = 2000          # au-delà, les plus vieux enregistrements sont effacés
_ABSENT = object()


# ====================================================================== changements
def _copie(v):
    """Copie indépendante, telle que le JSON la rendra (les tuples deviennent des listes)."""
    if isinstance(v, dict):
        return {k: _copie(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_copie(x) for x in v]
    return v


def _changement(ancien, nouveau):
    """(changement ou None, valeur à retenir). `ancien` est notre copie : elle est mise à jour sur place."""
    if isinstance(nouveau, dict) and isinstance(ancien, dict):
        d = {}
        for k, v in nouveau.items():
            c, garde = _changement(ancien.get(k, _ABSENT), v)
            if c is not None:
                d[k] = c
                ancien[k] = garde
        disparues = [k for k in ancien if k not in nouveau]
        for k in disparues:
            del ancien[k]
        if not d and not disparues:
            return None, ancien
        return ({"d": d, "x": disparues} if disparues else {"d": d}), ancien
    if isinstance(nouveau, (list, tuple)) and isinstance(ancien, list) and len(nouveau) == len(ancien):
        changes = {}
        for i, v in enumerate(nouveau):
            c, garde = _changement(ancien[i], v)
            if c is not None:
                changes[i] = c
                ancien[i] = garde
        return ({"l": changes} if changes else None), ancien
    if type(ancien) is type(nouveau) and ancien == nouveau:
        return None, ancien
    garde = _copie(nouveau)
    return {"=": garde}, garde


def _appliquer(ancien, c):
    """Valeur suivante. Ne modifie jamais `ancien` : le suivi garde la lecture précédente pour comparer."""
    if c is None:
        return ancien
    if "=" in c:
        return c["="]
    if "l" in c:
        res = list(ancien)
        for i, x in c["l"].items():
            res[int(i)] = _appliquer(res[int(i)], x)
        return res
    res = dict(ancien)
    for k in c.get("x", ()):
        res.pop(k, None)
    for k, x in c["d"].items():
        res[k] = _appliquer(res.get(k), x)
    return res


# ====================================================================== enregistrement
class Enregistreur:
    """Écrit une session dans un fichier. L'écriture sur le disque se fait dans un fil à part."""

    def __init__(self, fichier, entete=None):
        self.fichier = Path(fichier)
        self.erreur = None
        self._refs = {"L": None, "R": None}
        self._debut = time.monotonic()
        self._verrou = threading.Lock()
        self._file = queue.SimpleQueue()
        self._file.put(json.dumps({"format": VERSION_FORMAT, **(entete or {})}, ensure_ascii=False))
        self._fil = threading.Thread(target=self._ecrire, daemon=True, name="boite-noire")
        self._fil.start()

    def noter(self, flux, lecture, instant=None):
        if self.erreur:
            return
        with self._verrou:
            t = time.monotonic() - self._debut if instant is None else instant
            c, self._refs[flux] = _changement(self._refs[flux], lecture)
            self._file.put(json.dumps([flux, round(t, 3), c], ensure_ascii=False, separators=(",", ":")))

    def fermer(self):
        self._file.put(None)
        self._fil.join(timeout=10)

    def _ecrire(self):
        try:
            self.fichier.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(self.fichier, "wb", compresslevel=5) as f:
                vidage = time.monotonic()
                while True:
                    ligne = self._file.get()
                    if ligne is None:
                        return
                    f.write(ligne.encode("utf-8") + b"\n")
                    if time.monotonic() - vidage > VIDAGE_S:
                        f.flush()
                        vidage = time.monotonic()
        except OSError as err:  # disque plein, dossier interdit... : la course continue sans boîte noire
            self.erreur = str(err)


def faire_de_la_place(dossier, place_max_mo=PLACE_MAX_MO):
    """Efface les plus vieux enregistrements (uniquement les nôtres) au-delà de la place autorisée."""
    fichiers = sorted(Path(dossier).glob(f"*{EXTENSION}"), key=lambda f: f.stat().st_mtime, reverse=True)
    total = 0
    for i, f in enumerate(fichiers):
        total += f.stat().st_size
        if i and total > place_max_mo * 1e6:  # le plus récent est toujours gardé
            try:
                f.unlink()
            except OSError:
                pass


class SourceEnregistree:
    """Entoure une source : mêmes fonctions, mais chaque lecture est aussi notée dans la boîte noire.
    Un fichier par session (nouveau circuit, nouvelle session ou session relancée)."""

    def __init__(self, source, dossier, place_max_mo=PLACE_MAX_MO):
        self._source = source
        self.dossier = Path(dossier)
        self.place_max_mo = place_max_mo
        self.enregistreur = None
        self.erreur_boite_noire = None
        self._cle = None
        self._et = None
        self._verrou_session = threading.Lock()

    def __getattr__(self, nom):  # tout le reste (nom_jeu, simulation, ouvrir...) vient de la vraie source
        return getattr(self._source, nom)

    def lire(self):
        etat = self._source.lire()
        self._noter("L", etat)
        return etat

    def lire_rapide(self):
        ech = self._source.lire_rapide()
        if ech:
            self._noter("R", ech)
        return ech

    def fermer(self):
        self._source.fermer()
        with self._verrou_session:
            self._fermer_fichier()

    def _fermer_fichier(self):
        if self.enregistreur is not None:
            self.enregistreur.fermer()
            self.enregistreur = None

    def _noter(self, flux, lecture):
        try:
            with self._verrou_session:
                if flux == "L":
                    if not lecture.get("connecte") or "session" not in lecture:
                        return
                    self._ouvrir_si_besoin(lecture)
                if self.enregistreur is not None:
                    self.enregistreur.noter(flux, lecture)
                    self.erreur_boite_noire = self.enregistreur.erreur
        except Exception as err:  # jamais bloquant pour la course, mais visible
            self.erreur_boite_noire = str(err)

    def _ouvrir_si_besoin(self, etat):
        s = etat["session"]
        cle, et = (s["circuit"], s["type"]), s["temps_ecoule_s"]
        # mêmes conditions que SuiviCourse.ingerer pour une nouvelle session
        if self.enregistreur is None or cle != self._cle or et < self._et - 5:
            self._fermer_fichier()
            faire_de_la_place(self.dossier, self.place_max_mo)
            nom = f"{time.strftime('%Y-%m-%d_%Hh%Mm%S')}_{cle[0]}_{cle[1]}".replace(" ", "_")
            nom = "".join(ch for ch in nom if ch.isalnum() or ch in "_-")
            fichier, n = self.dossier / f"{nom}{EXTENSION}", 2
            while fichier.exists():
                fichier, n = self.dossier / f"{nom}_{n}{EXTENSION}", n + 1
            self.enregistreur = Enregistreur(fichier, {
                "circuit": cle[0], "session": cle[1], "date": time.strftime("%Y-%m-%d %H:%M:%S"),
                "version_jeu": etat.get("version_jeu")})
            self._cle = cle
        self._et = et


# ====================================================================== relecture
def _lignes(fichier):
    with gzip.open(fichier, "rt", encoding="utf-8") as f:
        try:
            for ligne in f:
                yield json.loads(ligne)
        except (EOFError, zlib.error, gzip.BadGzipFile, UnicodeDecodeError, json.JSONDecodeError):
            return  # fichier coupé net : on garde tout ce qui précède


def lire_entete(fichier):
    entete = next(_lignes(fichier), None)
    if not isinstance(entete, dict) or entete.get("format") != VERSION_FORMAT:
        raise ValueError(f"Ce fichier n'est pas une boîte noire lisible par cette version : {fichier}")
    return entete


def lectures(fichier):
    """Toutes les lectures, dans l'ordre : (flux, instant en secondes, lecture)."""
    lire_entete(fichier)
    lignes = _lignes(fichier)
    next(lignes)
    refs = {"L": None, "R": None}
    for flux, t, c in lignes:
        refs[flux] = _appliquer(refs[flux], c)
        yield flux, t, refs[flux]


def rejouer(fichier, suivi, jusqua_s=None):
    """Redonne la session au suivi, sans attendre. jusqua_s : s'arrêter à cet instant. Renvoie le suivi."""
    for flux, t, lecture in lectures(fichier):
        if jusqua_s is not None and t > jusqua_s:
            break
        (suivi.ingerer if flux == "L" else suivi.ingerer_rapide)(lecture)
    return suivi


class SourceRejeu:
    """Rejoue un enregistrement en temps réel. S'utilise comme SourceLMU."""

    nom_jeu = "Rejeu d'une course enregistrée"
    simulation = False

    def __init__(self, fichier, vitesse=1.0, horloge=time.monotonic):
        lire_entete(fichier)  # erreur claire tout de suite si le fichier n'est pas bon
        self._suite = lectures(fichier)
        self._vitesse = vitesse
        self._horloge = horloge
        self._debut = None
        self._attente = None
        self._etat = {"connecte": False, "message": "Le rejeu démarre."}
        self._rapide = None
        self._flux = []
        self._verrou = threading.Lock()
        self.termine = False

    def _avancer(self):
        maintenant = self._horloge()
        if self._debut is None:
            self._debut = maintenant
        t = (maintenant - self._debut) * self._vitesse
        while not self.termine:
            if self._attente is None:
                self._attente = next(self._suite, None)
                if self._attente is None:
                    self.termine = True
                    return
            flux, instant, lecture = self._attente
            if instant > t:
                return
            self._attente = None
            if flux == "L":
                self._etat = lecture
                self._flux += lecture.get("flux_evenements") or []
            else:
                self._rapide = lecture

    def lire(self):
        with self._verrou:
            self._avancer()
            etat = dict(self._etat)
            if "flux_evenements" in etat:  # chaque événement est donné une fois, même si on saute une lecture
                etat["flux_evenements"], self._flux = self._flux, []
            return etat

    def lire_rapide(self):
        with self._verrou:
            self._avancer()
            return self._rapide

    def fermer(self):
        self._suite.close()


def main(arguments):
    if len(arguments) != 1:
        print("Utilisation : python -m telemetrie.boite_noire FICHIER")
        return 1
    from ingenieur.contexte import construire_contexte
    from telemetrie.suivi import SuiviCourse
    entete = lire_entete(arguments[0])
    nombre, duree = {"L": 0, "R": 0}, 0.0
    for flux, duree, _ in lectures(arguments[0]):
        nombre[flux] += 1
    print(f"{entete.get('session')} à {entete.get('circuit')}, le {entete.get('date')} : {duree / 60:.1f} minutes, "
          f"{nombre['L']} lectures complètes, {nombre['R']} lectures rapides.\n")
    suivi = rejouer(arguments[0], SuiviCourse(source=None))
    print(construire_contexte(suivi) if suivi.pret() else "Pas de voiture en piste à la fin de l'enregistrement.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
