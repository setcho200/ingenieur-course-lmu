"""
Mémoire LONGUE de l'ingénieur : ce qu'il a appris sur chaque circuit, d'une session à l'autre.

suivi.py se souvient de la session en cours. Ici, on garde TOUT dans une petite base de
données SQLite (un seul fichier : %APPDATA%\\IngenieurCourseIA\\memoire.sqlite), pour que
l'ingénieur arrive à la course suivante en sachant déjà :
  - ton meilleur tour et ton rythme moyen ici, avec cette voiture et ces conditions ;
  - la conso d'essence et d'énergie par tour, la longueur maxi d'un relais ;
  - combien les pneus te font perdre par tour (dégradation), corrigé du poids d'essence ;
  - combien coûte un arrêt aux stands (médiane de tes arrêts mesurés) ;
  - la conso des voitures rivales (lue dans les fichiers de résultats du jeu) ;
  - tes erreurs qui reviennent dans certains virages (habitudes du coach) ;
  - des notes de circuit attachées à une distance (« au freinage du virage 6, bosse »).

Idées reprises (pas le code) :
  - Simulator Controller (« Session Database », « Race Strategist », « Strategy Workbench ») :
    une base par voiture × circuit × conditions, nourrie par chaque session ; la stratégie part
    de cet historique ; nettoyage des tours aberrants ; modèle « le temps au tour baisse quand
    la voiture s'allège et monte quand les pneus s'usent » ; notes libres par voiture/circuit.
  - TinyPedal (« Consumption history », « Track notes ») : historique de conso par circuit et
    classe, tours invalides écartés ; notes de circuit repérées par la distance dans le tour.

Clé de conditions : « sec_25 » = piste sèche, piste entre 25 et 30 °C ; « humide_15 » = piste
humide (humidité de piste ≥ seuil), 15-20 °C ; « sec_na » = température inconnue (fichiers XML).

Tout est calculé en Python, sans IA : les deux agents (stratège et ingénieur) n'ont plus qu'à lire
references() ou briefing_avant_course().
Python standard uniquement (sqlite3). Utilisable depuis plusieurs fils (un verrou).
"""

import atexit
import hashlib
import math
import os
import re
import sqlite3
import statistics
import sys
import threading
import time
import unicodedata
import weakref
from pathlib import Path

import edition

from . import resultats_xml, usure
from .circuits import identifiant, nom_circuit, trouver_circuit

SEUIL_HUMIDE_PCT = 5.0        # humidité de piste (%) à partir de laquelle la piste est « humide »
TRANCHE_TEMP_C = 5            # tranches de température de piste : 20-25, 25-30...
# Secondes perdues par litre d'essence à bord. Mesuré sur 14 GT3 rivales à Indianapolis (30 déc. 2026, pneus du même âge, réservoir
# léger contre lourd : médiane 0,010, la moitié entre 0,009 et 0,015) ; HYPOTHÈSE pour les autres voitures et circuits.
# L'ancienne valeur, 0,03, n'avait jamais été mesurée : elle gonflait d'autant l'usure des pneus.
EFFET_CARBURANT_DEFAUT = 0.01
HORS_GARAGE = "arrêt aux stands, pas au garage"   # noté sur les arrêts mesurés en direct
MIN_TOURS = 3                 # tours propres minimum pour qu'une référence soit jugée fiable
RAYON_DOUBLON_NOTE_M = 30     # une note identique à moins de 30 m n'est pas ajoutée deux fois
SUFFIXE_RESULTATS = Path("steamapps") / "common" / "Le Mans Ultimate" / "UserData" / "Log" / "Results"

ROUES = ("AVG", "AVD", "ARG", "ARD")

# Phrases du briefing pour les types d'erreurs connus du coach (sinon on lit son « constat »).
PHRASES_HABITUDES = {
    "blocage": "tu bloquais les roues au freinage",
    "freinage_tot": "tu freinais trop tôt",
    "freinage_tard": "tu freinais trop tard",
    "patinage": "tu patinais à la réaccélération",
    "sous_virage": "la voiture sous-virait",
    "survirage": "la voiture survirait",
    "limites": "tu sortais des limites de piste",
    "sortie": "tu sortais large",
    "vitesse_mini": "tu passais trop lentement",
    "acceleration_tard": "tu réaccélérais trop tard",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY, cle TEXT UNIQUE, source TEXT, circuit TEXT, circuit_nom TEXT,
    longueur_m REAL, voiture TEXT, voiture_nom TEXT, classe TEXT, type_session TEXT,
    debut REAL, fin REAL, capacite_l REAL, fichier TEXT);
CREATE TABLE IF NOT EXISTS tours (
    id INTEGER PRIMARY KEY, session_id INTEGER, num INTEGER, temps_s REAL, s1 REAL, s2 REAL, s3 REAL,
    conso_l REAL, conso_ve REAL, usure_avg REAL, usure_avd REAL, usure_arg REAL, usure_ard REAL,
    gomme_restante REAL, age_pneus INTEGER, temp_piste REAL, humidite REAL, carbu_l REAL, carbu_pct REAL,
    compose TEXT, propre INTEGER, stands INTEGER, relais INTEGER,
    circuit TEXT, voiture TEXT, conditions TEXT, date REAL, UNIQUE(session_id, num));
CREATE INDEX IF NOT EXISTS tours_cle ON tours(circuit, voiture, conditions);
CREATE TABLE IF NOT EXISTS arrets (
    id INTEGER PRIMARY KEY, session_id INTEGER, circuit TEXT, voiture TEXT, conditions TEXT, tour INTEGER,
    perte_s REAL, duree_arret_s REAL, essence_l REAL, energie_pct REAL, pneus INTEGER, reparation INTEGER,
    details TEXT, date REAL, UNIQUE(session_id, tour));
CREATE TABLE IF NOT EXISTS habitudes (
    circuit TEXT, voiture TEXT, session TEXT, virage TEXT, nom TEXT, type TEXT, tours INTEGER, sur INTEGER,
    perte_s REAL, phase TEXT, constat TEXT, version INTEGER, tours_session INTEGER, date REAL,
    PRIMARY KEY (circuit, voiture, session, virage, type));
CREATE TABLE IF NOT EXISTS rivaux (
    id INTEGER PRIMARY KEY, circuit TEXT, modele TEXT, modele_nom TEXT, classe TEXT, l_tour REAL,
    ve_tour REAL, source TEXT, session_cle TEXT, date REAL);
CREATE INDEX IF NOT EXISTS rivaux_cle ON rivaux(circuit, modele);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY, circuit TEXT, distance_m REAL, texte TEXT, source TEXT, cree_le REAL);
CREATE INDEX IF NOT EXISTS notes_cle ON notes(circuit, distance_m);
CREATE TABLE IF NOT EXISTS couts_arret (
    session_cle TEXT PRIMARY KEY, circuit TEXT, classe TEXT, voie_s REAL, fixe_s REAL, plein_s REAL, pneus_s REAL,
    arrets INTEGER, date REAL);
CREATE TABLE IF NOT EXISTS fichiers (
    empreinte TEXT PRIMARY KEY, chemin TEXT, session_cle TEXT, importe_le REAL);
"""


# ============================================================================ clés
def _normaliser(texte):
    texte = unicodedata.normalize("NFD", str(texte or "").lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


def cle_circuit(nom, longueur=None):
    """Nom de circuit donné par le jeu (ou le XML) -> clé stable : « le_mans », « bahrain_outer »... ou le nom simplifié."""
    return identifiant(nom, longueur)


def cle_voiture(nom):
    """« Ferrari AF Corse 2024 #50:LM » ou « Ferrari 499P » -> clé simplifiée (sans année, numéro, livrée)."""
    n = _normaliser(nom).split(":")[0]
    n = re.sub(r"#\s*\d+", " ", n)
    n = re.sub(r"\b(19|20)\d\d\b", " ", n)
    n = re.sub(r"[^a-z0-9]+", " ", n)
    return " ".join(n.split()) or "inconnue"


def mouille(compose, eau_pct):
    """Un tour sous la pluie : pneus pluie montés, ou assez d'eau pour en vouloir. Il ne se compare qu'à un autre tour sous la pluie."""
    return compose == "pluie" or (eau_pct or 0) >= SEUIL_HUMIDE_PCT


def tour_mouille(t):
    return mouille(t.get("compose"), t.get("humidite_piste_pct"))


def cle_conditions(humidite_pct=None, temp_piste_c=None, seuil_humide_pct=SEUIL_HUMIDE_PCT, mouille=None):
    """Conditions -> « sec_25 » (piste sèche, 25 à 30 °C), « humide_15 », « sec_na » (température inconnue).

    mouille : forcer l'état (True/False) quand l'humidité est inconnue (ex. pneus pluie montés).
    """
    if humidite_pct is not None:
        etat = "humide" if humidite_pct >= seuil_humide_pct else "sec"
    else:
        etat = "humide" if mouille else "sec"
    if temp_piste_c is None:
        return f"{etat}_na"
    return f"{etat}_{int(math.floor(temp_piste_c / TRANCHE_TEMP_C) * TRANCHE_TEMP_C)}"


def decrire_conditions(cle):
    """« sec_25 » -> « piste sèche, 25 à 30 degrés »."""
    if not cle:
        return "toutes conditions"
    etat, _, t = str(cle).partition("_")
    texte = "piste sèche" if etat == "sec" else "piste humide"
    if t.lstrip("-").isdigit():
        texte += f", {int(t)} à {int(t) + TRANCHE_TEMP_C} degrés"
    return texte


def _conditions_depuis(conditions, seuil):
    """Accepte une clé « sec_25 », un dict {humidite_piste_pct / humidite_pct, temp_piste_c}, ou None."""
    if isinstance(conditions, dict):
        h = conditions.get("humidite_piste_pct", conditions.get("humidite_piste_moy_pct", conditions.get("humidite_pct")))
        return cle_conditions(h, conditions.get("temp_piste_c"), seuil)
    return conditions or None


# ============================================================================ calculs
def _mediane(valeurs):
    v = [x for x in valeurs if x is not None]
    return statistics.median(v) if v else None


def _r(x, n=2):
    return round(x, n) if isinstance(x, (int, float)) else None


def _centrer(lignes, champs):
    """Retire, dans chaque session, la moyenne de chaque champ (« effets fixes » par session).

    Ainsi on compare des tours de la MÊME session entre eux : l'évolution de la piste d'un jour à
    l'autre ou un réglage différent ne faussent pas la pente.
    """
    groupes = {}
    for l in lignes:
        groupes.setdefault(l.get("session"), []).append(l)
    res = []
    for g in groupes.values():
        if len(g) < 2:
            continue
        moy = {c: sum(l[c] for l in g) / len(g) for c in champs}
        res += [{c: l[c] - moy[c] for c in champs} for l in g]
    return res


def sans_anomalies(lignes, effet_carburant=None):
    """Les mêmes lignes sans les tours qui ne disent rien de l'usure (sortie de piste, erreur, gros trafic)."""
    k = EFFET_CARBURANT_DEFAUT if effet_carburant is None else effet_carburant
    groupes = {}
    for l in lignes:
        if l.get("temps") and l.get("age") is not None:
            groupes.setdefault(l.get("session"), []).append(l)
    gardes = usure.normaux([[(l["age"], l["temps"] - k * (l.get("carbu") or 0)) for l in g] for g in groupes.values()])
    ecartes = {id(l) for g, ok in zip(groupes.values(), gardes) for l, o in zip(g, ok) if not o}
    return [l for l in lignes if id(l) not in ecartes]


def _estimer_effets(lignes, effet_carburant=None):
    """Régression du temps au tour : temps = a + b × âge des pneus + k × litres à bord.

    lignes : dicts {temps, age (ou None), carbu (ou None), conso (ou None), session}.
    Renvoie {degradation (b, s/tour), effet_carburant (k, s/litre), methode, n}.

    Dans un relais, l'âge des pneus et l'essence varient ENSEMBLE (un tour de plus = des litres en
    moins) : on ne peut séparer les deux effets que si l'historique contient des relais où ils ne
    vont pas ensemble (double relais sans changer les pneus, ravitaillement partiel...). Sinon on
    prend l'effet de l'essence par défaut (EFFET_CARBURANT_DEFAUT) et on corrige la pente avec.
    """
    res = {"degradation": None, "effet_carburant": None, "methode": None, "n": 0}
    lignes = sans_anomalies(lignes, effet_carburant)
    avec_age = [l for l in lignes if l.get("temps") and l.get("age") is not None]
    avec_tout = [l for l in avec_age if l.get("carbu") is not None]
    # 1) Les deux effets d'un coup, si les données le permettent
    if effet_carburant is None and len(avec_tout) >= 10:
        c = _centrer(avec_tout, ("temps", "age", "carbu"))
        saa = sum(x["age"] ** 2 for x in c)
        scc = sum(x["carbu"] ** 2 for x in c)
        sac = sum(x["age"] * x["carbu"] for x in c)
        sat = sum(x["age"] * x["temps"] for x in c)
        sct = sum(x["carbu"] * x["temps"] for x in c)
        det = saa * scc - sac ** 2
        if saa > 0 and scc > 0 and det > 0 and abs(sac) / math.sqrt(saa * scc) < 0.9:
            b = (sat * scc - sct * sac) / det
            k = (sct * saa - sat * sac) / det
            if 0 <= k <= 0.2:   # garde-fou : un effet de l'essence négatif ou énorme = données douteuses
                return {"degradation": b, "effet_carburant": k, "methode": "regression", "n": len(c)}
    # 2) Effet de l'essence fixé (donné ou par défaut)
    k = EFFET_CARBURANT_DEFAUT if effet_carburant is None else effet_carburant
    res["effet_carburant"] = k
    if len(avec_tout) >= 6:
        c = _centrer([{**l, "corr": l["temps"] - k * l["carbu"]} for l in avec_tout], ("corr", "age"))
        saa = sum(x["age"] ** 2 for x in c)
        if saa > 0:
            res.update(degradation=sum(x["age"] * x["corr"] for x in c) / saa, n=len(c),
                       methode="essence corrigée (effet par défaut)" if effet_carburant is None else "essence corrigée")
            return res
    if len(avec_age) >= 6:
        c = _centrer(avec_age, ("temps", "age"))
        saa = sum(x["age"] ** 2 for x in c)
        if saa > 0:
            pente = sum(x["age"] * x["temps"] for x in c) / saa
            conso = _mediane([l.get("conso") for l in avec_age])
            # La voiture s'allège de « conso » litres par tour : la pente brute sous-estime l'usure.
            if conso:
                res.update(degradation=pente + k * conso, methode="pente brute + conso")
            else:
                res.update(degradation=pente, methode="pente brute (non corrigée)")
            res["n"] = len(c)
    return res


def rythme_corrige_carburant(tours, effet_s_par_l=None):
    """Effet du poids de l'essence sur le temps au tour, et temps « à réservoir vide ».

    tours : liste de dicts avec « temps_s » (ou « temps »), « carbu_l » (ou « carbu_fin_l » : litres à
            bord), et si possible « age_pneus » et « session » (pour comparer dans une même session).
    Renvoie {effet_s_par_l, methode ("regression" ou "defaut"), n,
             temps_corriges: [temps - effet × litres, None si une donnée manque]}.
    """
    lignes = []
    for i, t in enumerate(tours):
        temps = t.get("temps_s", t.get("temps"))
        carbu = t.get("carbu_l", t.get("carbu_fin_l"))
        age = t.get("age_pneus")
        lignes.append({"temps": temps, "carbu": carbu, "age": age if age is not None else 0,
                       "session": t.get("session", 0), "_avec_age": age is not None})
    k, methode, n = effet_s_par_l, "donne", 0
    if k is None:
        if any(l["_avec_age"] for l in lignes):
            e = _estimer_effets([l for l in lignes if l["_avec_age"]])
            if e["methode"] == "regression":
                k, methode, n = e["effet_carburant"], "regression", e["n"]
        else:
            # Pas d'âge des pneus : régression simple du temps sur l'essence (dans chaque session).
            c = _centrer([l for l in lignes if l["temps"] and l["carbu"] is not None], ("temps", "carbu"))
            scc = sum(x["carbu"] ** 2 for x in c)
            if len(c) >= 6 and scc > 0:
                pente = sum(x["carbu"] * x["temps"] for x in c) / scc
                if 0 <= pente <= 0.2:
                    k, methode, n = pente, "regression", len(c)
        if k is None:
            k, methode = EFFET_CARBURANT_DEFAUT, "defaut"
    corriges = [round(l["temps"] - k * l["carbu"], 3) if l["temps"] and l["carbu"] is not None else None
                for l in lignes]
    return {"effet_s_par_l": round(k, 4), "methode": methode, "n": n, "temps_corriges": corriges}


# ============================================================================ dossiers
def dossier_par_defaut():
    """%APPDATA%\\IngenieurCourseIA sous Windows, ~/.IngenieurCourseIA ailleurs."""
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / edition.CODE
    return Path.home() / f".{edition.CODE}"


def _bibliotheques_steam():
    """Dossiers Steam possibles (registre Windows + libraryfolders.vdf + emplacements usuels)."""
    racines = []
    if sys.platform == "win32":
        try:
            import winreg
            for ruche, cle in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                               (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
                try:
                    with winreg.OpenKey(ruche, cle) as k:
                        for nom in ("SteamPath", "InstallPath"):
                            try:
                                racines.append(Path(winreg.QueryValueEx(k, nom)[0]))
                            except OSError:
                                pass
                except OSError:
                    pass
        except ImportError:
            pass
        racines += [Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam",
                    Path(r"C:\Program Files\Steam")]
        racines += [Path(f"{lettre}:\\SteamLibrary") for lettre in "CDEFG"]
    else:
        racines += [Path.home() / ".steam" / "steam", Path.home() / ".local" / "share" / "Steam"]
    toutes = []
    for r in racines:
        toutes.append(r)
        vdf = r / "steamapps" / "libraryfolders.vdf"
        try:
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="replace")):
                toutes.append(Path(m.group(1).replace("\\\\", "\\")))
        except OSError:
            pass
    vus, res = set(), []
    for r in toutes:
        if str(r).lower() not in vus:
            vus.add(str(r).lower())
            res.append(r)
    return res


def dossier_resultats_lmu(chemin=None):
    """Dossier des fichiers de résultats de LMU (…\\Le Mans Ultimate\\UserData\\Log\\Results), ou None.

    chemin : dossier donné par l'utilisateur (réglage [memoire] dossier_resultats) ; s'il existe, il gagne.
    """
    if chemin:
        p = Path(chemin)
        return p if p.is_dir() else None
    for racine in _bibliotheques_steam():
        p = racine / SUFFIXE_RESULTATS
        if p.is_dir():
            return p
    return None


# ============================================================================ la mémoire
class MemoireLongue:
    """La base de données de l'ingénieur. MemoireLongue(":memory:") pour les tests."""

    def __init__(self, chemin=None, seuil_humide_pct=SEUIL_HUMIDE_PCT):
        if chemin is None:
            chemin = dossier_par_defaut() / "memoire.sqlite"
        self.chemin = str(chemin)
        if self.chemin != ":memory:":
            Path(self.chemin).parent.mkdir(parents=True, exist_ok=True)
        self.seuil_humide_pct = seuil_humide_pct
        self._verrou = threading.RLock()
        self._cx = sqlite3.connect(self.chemin, check_same_thread=False)
        self._cx.row_factory = sqlite3.Row
        if self.chemin != ":memory:":
            self._cx.execute("PRAGMA journal_mode=WAL")
            self._cx.execute("PRAGMA synchronous=NORMAL")
        self._cx.executescript(SCHEMA)
        self._cx.commit()
        self._en_attente = False
        self._sessions = {}          # clé de session -> id
        self._pneus = {}             # id de session -> (âge, gomme restante totale) pour deviner l'âge des pneus
        self._demarrage = time.strftime("%Y-%m-%d_%H%M%S")
        ref = weakref.ref(self)
        atexit.register(lambda: ref() and ref().fermer())

    # ------------------------------------------------------------------ écritures
    def _ecrit(self):
        """Valide tout de suite. Une écriture laissée en attente verrouillerait la base jusqu'au tour suivant : un
        second suivi (radio lancée pendant que l'enregistrement s'ouvre) attendrait ce verrou et figerait la radio."""
        self._en_attente = True
        self.vider()

    def vider(self):
        """Écrit tout de suite sur le disque ce qui est en attente."""
        with self._verrou:
            if self._en_attente and self._cx is not None:
                self._cx.commit()
                self._en_attente = False

    def fermer(self):
        with self._verrou:
            if self._cx is not None:
                self.vider()
                self._cx.close()
                self._cx = None

    def __del__(self):
        try:
            self.fermer()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()

    def _q(self, sql, params=()):
        return self._cx.execute(sql, params).fetchall()

    # ------------------------------------------------------------------ sessions
    def _session(self, contexte, source="direct", cle=None, date=None):
        circuit_nom = contexte.get("circuit") or "?"
        voiture_nom = contexte.get("voiture") or "?"
        if cle is None:
            ident = contexte.get("session") or f"{circuit_nom}|{voiture_nom}|{contexte.get('type_session')}|{self._demarrage}"
            cle = f"{source}|{ident}"
        maintenant = date or contexte.get("date") or time.time()
        sid = self._sessions.get(cle)
        if sid is None:
            ligne = self._q("SELECT id FROM sessions WHERE cle=?", (cle,))
            if ligne:
                sid = ligne[0]["id"]
            else:
                sid = self._cx.execute(
                    "INSERT INTO sessions (cle, source, circuit, circuit_nom, longueur_m, voiture, voiture_nom, classe,"
                    " type_session, debut, fin, capacite_l, fichier) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (cle, source, cle_circuit(circuit_nom, contexte.get("longueur_m")), circuit_nom, contexte.get("longueur_m"),
                     cle_voiture(voiture_nom), voiture_nom, contexte.get("classe"), contexte.get("type_session"),
                     maintenant, maintenant, contexte.get("capacite_l"), contexte.get("fichier"))).lastrowid
            self._sessions[cle] = sid
        if source == "direct":
            self._cx.execute("UPDATE sessions SET fin=?, capacite_l=COALESCE(capacite_l, ?) WHERE id=?",
                             (maintenant, contexte.get("capacite_l"), sid))
        return sid

    def _age_pneus(self, sid, tour, gomme):
        """Âge des pneus (tours) : donné par le tour, sinon deviné (la gomme restante remonte = pneus neufs)."""
        if tour.get("age_pneus") is not None:
            age = int(tour["age_pneus"])
        else:
            avant = self._pneus.get(sid)
            if avant is None or (gomme is not None and avant[1] is not None and gomme > avant[1] + 1.0):
                age = 1
            else:
                age = avant[0] + 1
        self._pneus[sid] = (age, gomme if gomme is not None else (self._pneus.get(sid) or (0, None))[1])
        return age

    # ------------------------------------------------------------------ enregistrements
    def enregistrer_tour(self, contexte, tour):
        """Enregistre un tour du pilote.

        contexte : {circuit, voiture, classe, type_session, session (identifiant, facultatif),
                    longueur_m, capacite_l, temp_piste_c, humidite_piste_pct, date (epoch)}
        tour     : un tour de suivi.py (num, temps, secteurs, conso_l, conso_ve_pct, carbu_fin_l,
                   usure_pct {AVG..}, usure_restante {AVG..}, temp_piste_c, humidite_piste_pct, propre,
                   sortie_stands, entree_stands, relais, compose) ; « temps_s », « s1 »..., « age_pneus »
                   sont aussi acceptés.
        Renvoie l'id de la session.
        """
        with self._verrou:
            sid = self._session(contexte)
            temps = tour.get("temps_s", tour.get("temps"))
            sect = tour.get("secteurs") or [tour.get("s1"), tour.get("s2"), tour.get("s3")]
            sect = (list(sect) + [None, None, None])[:3]
            usure = tour.get("usure_pct") or {}
            restante = tour.get("usure_restante") or {}
            gomme = (sum(restante[r] for r in ROUES if r in restante) / len([r for r in ROUES if r in restante])
                     if any(r in restante for r in ROUES) else None)
            age = self._age_pneus(sid, tour, gomme)
            temp = tour.get("temp_piste_c", contexte.get("temp_piste_c"))
            hum = tour.get("humidite_piste_pct", contexte.get("humidite_piste_pct"))
            compose = tour.get("compose") or ""
            cond = cle_conditions(hum, temp, contexte.get("seuil_humide_pct", self.seuil_humide_pct),
                                  mouille=any(m in compose.lower() for m in ("wet", "rain", "pluie")))
            propre = tour.get("propre")
            if propre is None:
                propre = bool(temps) and not (tour.get("sortie_stands") or tour.get("entree_stands")
                                              or tour.get("jaune") or tour.get("invalide"))
            stands = bool(tour.get("sortie_stands") or tour.get("entree_stands") or tour.get("aux_stands"))
            self._cx.execute(
                "INSERT OR REPLACE INTO tours (session_id, num, temps_s, s1, s2, s3, conso_l, conso_ve, usure_avg,"
                " usure_avd, usure_arg, usure_ard, gomme_restante, age_pneus, temp_piste, humidite, carbu_l, carbu_pct,"
                " compose, propre, stands, relais, circuit, voiture, conditions, date)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, tour.get("num"), temps, sect[0], sect[1], sect[2], tour.get("conso_l"),
                 tour.get("conso_ve_pct", tour.get("conso_ve")),
                 *(usure.get(r) for r in ROUES), gomme, age, temp, hum,
                 tour.get("carbu_fin_l", tour.get("carbu_l")), tour.get("carbu_pct"), compose or None,
                 int(bool(propre)), int(stands), tour.get("relais"),
                 cle_circuit(contexte.get("circuit"), contexte.get("longueur_m")), cle_voiture(contexte.get("voiture")), cond,
                 contexte.get("date") or time.time()))
            self._ecrit()
            return sid

    def enregistrer_arret(self, contexte, arret):
        """Enregistre un arrêt aux stands.

        arret : {tour, perte_s (temps perdu sur la course), duree_arret_s (immobile), essence_l,
                 energie_pct, pneus (True si changés), reparation (True/False), details (texte)}
        """
        with self._verrou:
            sid = self._session(contexte)
            cond = cle_conditions(contexte.get("humidite_piste_pct"), contexte.get("temp_piste_c"),
                                  self.seuil_humide_pct)
            self._cx.execute(
                "INSERT OR REPLACE INTO arrets (session_id, circuit, voiture, conditions, tour, perte_s, duree_arret_s,"
                " essence_l, energie_pct, pneus, reparation, details, date) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, cle_circuit(contexte.get("circuit"), contexte.get("longueur_m")), cle_voiture(contexte.get("voiture")), cond,
                 arret.get("tour"), arret.get("perte_s"), arret.get("duree_arret_s"), arret.get("essence_l"),
                 arret.get("energie_pct"), int(bool(arret.get("pneus"))), int(bool(arret.get("reparation"))),
                 arret.get("details"), contexte.get("date") or time.time()))
            self._ecrit()

    def enregistrer_cout_arret(self, contexte, cout):
        """Le détail mesuré d'un arrêt (plan_course.cout_arret) pour cette session : la dernière mesure remplace l'autre."""
        if not cout.get("arrets_mesures"):
            return
        with self._verrou:
            self._cx.execute(
                "INSERT OR REPLACE INTO couts_arret VALUES (?,?,?,?,?,?,?,?,?)",
                (contexte.get("session"), cle_circuit(contexte.get("circuit"), contexte.get("longueur_m")),
                 contexte.get("classe"), cout["voie_s"] if cout.get("voie_mesuree") else None, cout["fixe_s"],
                 cout["plein_s"], cout["pneus_s"], cout["arrets_mesures"], contexte.get("date") or time.time()))
            self._ecrit()

    def cout_arret(self, circuit, classe, longueur_m=None, sauf_session=None):
        """Ce que les sessions passées disent d'un arrêt : {voie_s (ce circuit), fixe_s, plein_s, pneus_s (cette
        classe, tous circuits), arrets}, ou {} si rien n'a été mesuré. Les plus récentes d'abord, cinq au plus."""
        with self._verrou:
            lignes = [dict(l) for l in self._q("SELECT * FROM couts_arret WHERE classe IS ? ORDER BY date DESC", (classe,))
                      if l["session_cle"] != sauf_session]
        c = cle_circuit(circuit, longueur_m)
        voies = [(l["voie_s"], l["arrets"]) for l in lignes if l["circuit"] == c and l["voie_s"] is not None][:5]
        recentes = lignes[:5]
        if not recentes:
            return {}
        poids = [min(10, l["arrets"]) for l in recentes]
        res = {k: _r(sum(l[k] * p for l, p in zip(recentes, poids)) / sum(poids), 1) for k in ("fixe_s", "plein_s", "pneus_s")}
        res["voie_s"] = _r(sum(v * min(10, n) for v, n in voies) / sum(min(10, n) for _, n in voies), 1) if voies else None
        res["arrets"] = sum(l["arrets"] for l in recentes)
        return res

    def enregistrer_habitudes(self, circuit, voiture, h, session=None):
        """Enregistre le bilan du coach (Coach.habitudes()) pour cette session.

        h : {version, tours, virages: {"6": {nom, erreurs: {type: {tours, sur, perte_s, phase, constat}}}}}
        On peut l'appeler plusieurs fois pendant la session : le bilan de la session est REMPLACÉ
        (pas additionné). session : identifiant de la session (par défaut, ce lancement de l'appli).
        """
        if not h:
            return
        with self._verrou:
            c, v = cle_circuit(circuit), cle_voiture(voiture)
            s = session or self._demarrage
            self._cx.execute("DELETE FROM habitudes WHERE circuit=? AND voiture=? AND session=?", (c, v, s))
            maintenant = time.time()
            for num, vir in (h.get("virages") or {}).items():
                for typ, e in (vir.get("erreurs") or {}).items():
                    self._cx.execute(
                        "INSERT INTO habitudes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (c, v, s, str(num), vir.get("nom"), typ, e.get("tours"), e.get("sur"), e.get("perte_s"),
                         e.get("phase"), e.get("constat"), h.get("version"), h.get("tours"), maintenant))
            self._ecrit()

    def habitudes(self, circuit, voiture=None):
        """Habitudes cumulées sur toutes les sessions, au même format que Coach.habitudes(), plus :
        par erreur « sessions » (nombre de sessions où on l'a vue) et « derniere » (date AAAA-MM-JJ).
        perte_s = moyenne pondérée par le nombre de tours fautifs ; constat/phase = les plus récents.
        """
        with self._verrou:
            sql, p = "SELECT * FROM habitudes WHERE circuit=?", [cle_circuit(circuit)]
            if voiture:
                sql += " AND voiture=?"
                p.append(cle_voiture(voiture))
            lignes = self._q(sql + " ORDER BY date", p)
        res = {"version": None, "sessions": 0, "tours": 0, "virages": {}}
        sessions = {}
        for l in lignes:
            sessions[(l["voiture"], l["session"])] = l["tours_session"] or 0
            res["version"] = l["version"]
            vir = res["virages"].setdefault(l["virage"], {"nom": l["nom"], "erreurs": {}})
            if l["nom"] and vir["nom"] and l["nom"] != vir["nom"]:      # virages renumérotés depuis : ces erreurs étaient ailleurs
                vir["erreurs"] = {}
            vir["nom"] = l["nom"] or vir["nom"]
            e = vir["erreurs"].setdefault(l["type"], {"tours": 0, "sur": 0, "perte_s": None, "phase": None,
                                                      "constat": None, "sessions": 0, "derniere": None, "_p": 0.0})
            n = l["tours"] or 0
            e["tours"] += n
            e["sur"] += l["sur"] or 0
            e["sessions"] += 1
            if l["perte_s"] is not None:
                e["_p"] += l["perte_s"] * max(n, 1)
                e["_np"] = e.get("_np", 0) + max(n, 1)
            e["phase"] = l["phase"] or e["phase"]
            e["constat"] = l["constat"] or e["constat"]
            e["derniere"] = time.strftime("%Y-%m-%d", time.localtime(l["date"]))
        for vir in res["virages"].values():
            for e in vir["erreurs"].values():
                p, n = e.pop("_p"), e.pop("_np", 0)
                e["perte_s"] = round(p / n, 3) if n else None
        res["sessions"] = len(sessions)
        res["tours"] = sum(sessions.values())
        return res

    def _top_habitudes(self, circuit, voiture, n=3):
        h = self.habitudes(circuit, voiture)
        liste = []
        for num, vir in h["virages"].items():
            for typ, e in vir["erreurs"].items():
                freq = e["tours"] / e["sur"] if e["sur"] else 0
                if not e["tours"]:
                    continue
                score = freq * max(e["perte_s"] or 0.05, 0.05) * (1 + 0.5 * (e["sessions"] - 1))
                liste.append({"virage": num, "nom": vir["nom"], "type": typ, "phase": e["phase"],
                              "constat": e["constat"], "tours": e["tours"], "sur": e["sur"],
                              "frequence_pct": round(freq * 100), "perte_s": e["perte_s"],
                              "sessions": e["sessions"], "derniere": e["derniere"], "_score": score})
        liste.sort(key=lambda x: -x["_score"])
        for x in liste:
            x.pop("_score")
        return liste[:n]

    def enregistrer_conso_rival(self, circuit, modele, classe, l_tour, ve_tour=None, source="direct", session_cle=None):
        """Conso par tour observée pour un modèle de voiture rival (litres, % d'énergie)."""
        if l_tour is None and ve_tour is None:
            return
        with self._verrou:
            if session_cle:  # une seule ligne par modèle et par session : la dernière mesure est la meilleure
                self._cx.execute("DELETE FROM rivaux WHERE circuit=? AND modele=? AND source=? AND session_cle=?",
                                 (cle_circuit(circuit), cle_voiture(modele), source, session_cle))
            self._cx.execute(
                "INSERT INTO rivaux (circuit, modele, modele_nom, classe, l_tour, ve_tour, source, session_cle, date)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (cle_circuit(circuit), cle_voiture(modele), modele, classe, l_tour, ve_tour, source, session_cle,
                 time.time()))
            self._ecrit()

    # ------------------------------------------------------------------ notes de circuit
    def ajouter_note(self, circuit, distance_m, texte, source="pilote"):
        """Note attachée à un endroit du circuit (distance depuis la ligne, en m). source : "auto" ou "pilote".
        Une note au même texte à moins de 30 m n'est pas ajoutée deux fois. Renvoie l'id de la note."""
        texte = " ".join(str(texte or "").split())
        if not texte:
            return None
        with self._verrou:
            c = cle_circuit(circuit)
            for l in self._q("SELECT id, texte FROM notes WHERE circuit=? AND distance_m BETWEEN ? AND ?",
                             (c, distance_m - RAYON_DOUBLON_NOTE_M, distance_m + RAYON_DOUBLON_NOTE_M)):
                if l["texte"].lower() == texte.lower():
                    return l["id"]
            nid = self._cx.execute("INSERT INTO notes (circuit, distance_m, texte, source, cree_le) VALUES (?,?,?,?,?)",
                                   (c, float(distance_m), texte, source, time.time())).lastrowid
            self._ecrit()
            return nid

    def supprimer_note(self, id_note):
        with self._verrou:
            self._cx.execute("DELETE FROM notes WHERE id=?", (id_note,))
            self._ecrit()

    def notes(self, circuit):
        """Toutes les notes du circuit, de la ligne vers la fin du tour :
        [{id, distance_m, texte, source, cree_le (AAAA-MM-JJ)}]."""
        with self._verrou:
            lignes = self._q("SELECT * FROM notes WHERE circuit=? ORDER BY distance_m", (cle_circuit(circuit),))
        return [{"id": l["id"], "distance_m": l["distance_m"], "texte": l["texte"], "source": l["source"],
                 "cree_le": time.strftime("%Y-%m-%d", time.localtime(l["cree_le"]))} for l in lignes]

    def note_proche(self, circuit, d, rayon=150, longueur_m=None):
        """La note la plus proche de la distance d (m) à moins de « rayon » m, ou None.
        longueur_m : longueur du tour, pour qu'une note à 13 600 m soit « proche » de 20 m (après la ligne)."""
        meilleure, ecart_min = None, None
        for n in self.notes(circuit):
            ecart = abs(n["distance_m"] - d)
            if longueur_m:
                ecart = min(ecart, longueur_m - ecart)
            if ecart <= rayon and (ecart_min is None or ecart < ecart_min):
                meilleure, ecart_min = dict(n, ecart_m=round(ecart)), ecart
        return meilleure

    # ------------------------------------------------------------------ fichiers de résultats du jeu
    def importer_resultats(self, chemin_xml, pilote=None):
        """Importe un fichier XML de résultats du jeu. Réimporter le même fichier ne crée aucun doublon.

        - Ton tour par tour (le pilote « isPlayer », ou celui nommé par « pilote ») -> tours et arrêts,
          sauf si cette session a déjà été enregistrée en direct (même circuit, voiture et horaire).
        - Toutes les voitures -> conso par tour de chaque modèle (rivaux).
        Renvoie {importe, raison, session, tours, arrets, rivaux, evenements}.
        """
        octets = Path(chemin_xml).read_bytes()
        empreinte = hashlib.sha1(octets).hexdigest()
        with self._verrou:
            if self._q("SELECT 1 FROM fichiers WHERE empreinte=?", (empreinte,)):
                return {"importe": False, "raison": "déjà importé"}
        r = resultats_xml.lire_fichier(chemin_xml)
        # Clé du circuit : le tracé (TrackCourse) s'il est reconnu, sinon le lieu (TrackVenue).
        circuit = " ".join(x for x in (r["lieu"], r["trace"]) if x)     # le tracé est parfois dit par un seul des deux
        if trouver_circuit(circuit) is None:
            circuit = r["trace"] or r["lieu"]
        c = cle_circuit(circuit, r["longueur_m"])
        cle_s = f"xml|{c}|{r['session']}|{r['date'] or empreinte}"
        bilan = {"importe": True, "raison": None, "session": cle_s, "tours": 0, "arrets": 0, "rivaux": 0,
                 "evenements": len(r["evenements"])}
        with self._verrou:
            if self._q("SELECT 1 FROM sessions WHERE cle=?", (cle_s,)) or \
                    self._q("SELECT 1 FROM fichiers WHERE session_cle=?", (cle_s,)):
                # Même session déjà importée depuis une copie du fichier.
                self._cx.execute("INSERT OR IGNORE INTO fichiers VALUES (?,?,?,?)",
                                 (empreinte, str(chemin_xml), cle_s, time.time()))
                self._ecrit()
                return {"importe": False, "raison": "session déjà importée"}
            joueurs = [v for v in r["voitures"] if (pilote and v["pilote"] == pilote) or (not pilote and v["joueur"])]
            moi = joueurs[0] if len(joueurs) == 1 else None
            date = r["date"] or time.time()
            for v in r["voitures"]:
                tours = _tours_xml(v)
                conso = _mediane([t["conso_l"] for t in tours if t["propre"]])
                conso_ve = _mediane([t["conso_ve"] for t in tours if t["propre"]])
                if conso or conso_ve:
                    self._cx.execute(
                        "INSERT INTO rivaux (circuit, modele, modele_nom, classe, l_tour, ve_tour, source, session_cle,"
                        " date) VALUES (?,?,?,?,?,?,?,?,?)",
                        (c, cle_voiture(v["voiture"]), v["voiture"], v["classe"], _r(conso, 3), _r(conso_ve, 3),
                         "xml", cle_s, date))
                    bilan["rivaux"] += 1
                if v is not moi:
                    continue
                deja = self._q(
                    "SELECT 1 FROM sessions WHERE source='direct' AND circuit=? AND voiture=?"
                    " AND ? BETWEEN debut - 1800 AND fin + 600", (c, cle_voiture(v["voiture"]), date))
                if deja:
                    bilan["raison"] = "tours déjà enregistrés en direct"
                    continue
                contexte = {"circuit": circuit, "voiture": v["voiture"], "classe": v["classe"],
                            "type_session": r["type_session"], "longueur_m": r["longueur_m"],
                            "capacite_l": _capacite(v["tours"]), "fichier": str(chemin_xml)}
                sid = self._session(contexte, source="xml", cle=cle_s, date=date)
                for t in tours:
                    cond = cle_conditions(None, None, mouille=any(m in (t["compose"] or "").lower()
                                                                 for m in ("wet", "rain", "pluie")))
                    self._cx.execute(
                        "INSERT OR IGNORE INTO tours (session_id, num, temps_s, s1, s2, s3, conso_l, conso_ve,"
                        " usure_avg, usure_avd, usure_arg, usure_ard, gomme_restante, age_pneus, carbu_l, carbu_pct,"
                        " compose, propre, stands, circuit, voiture, conditions, date)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (sid, t["num"], t["temps_s"], t["s1"], t["s2"], t["s3"], t["conso_l"], t["conso_ve"],
                         *t["usure"], t["gomme"], t["age"], t["carbu_l"], t["carbu_pct"], t["compose"],
                         int(t["propre"]), int(t["stands"]), c, cle_voiture(v["voiture"]), cond,
                         date + (t["debut_s"] or 0)))
                    bilan["tours"] += 1
                for a in _arrets_xml(tours):
                    self._cx.execute(
                        "INSERT OR IGNORE INTO arrets (session_id, circuit, voiture, conditions, tour, perte_s,"
                        " essence_l, pneus, details, date) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (sid, c, cle_voiture(v["voiture"]), None, a["tour"], a["perte_s"], a["essence_l"],
                         int(a["pneus"]), "importé du fichier de résultats", date))
                    bilan["arrets"] += 1
            if moi is None and len(joueurs) > 1:
                bilan["raison"] = "plusieurs pilotes humains : donne le nom du pilote pour importer ses tours"
            self._cx.execute("INSERT OR IGNORE INTO fichiers VALUES (?,?,?,?)",
                             (empreinte, str(chemin_xml), cle_s, time.time()))
            self._ecrit()
        return bilan

    def importer_dossier(self, dossier=None, pilote=None):
        """Importe tous les XML d'un dossier (par défaut celui des résultats de LMU, trouvé via Steam).
        Renvoie {dossier, fichiers, importes, deja, erreurs: [(nom, message)]}."""
        d = dossier_resultats_lmu(dossier)
        bilan = {"dossier": str(d) if d else None, "fichiers": 0, "importes": 0, "deja": 0, "erreurs": []}
        if d is None:
            return bilan
        for f in sorted(d.glob("*.xml")):
            bilan["fichiers"] += 1
            try:
                r = self.importer_resultats(f, pilote=pilote)
            except (OSError, ValueError) as err:
                bilan["erreurs"].append((f.name, str(err)))
                continue
            bilan["importes" if r["importe"] else "deja"] += 1
        return bilan

    # ------------------------------------------------------------------ ce que lisent les agents
    def references(self, circuit, voiture=None, conditions=None, longueur_m=None, sauf_session=None, compose=None,
                   sans_qualif=False):
        """Références apprises pour le stratège et l'ingénieur.

        conditions : clé « sec_25 », dict {humidite_piste_pct, temp_piste_c} ou None (toutes).
        Si les conditions exactes manquent de tours, on élargit : tranches de température voisines
        (± 5 °C), puis même état de piste (sec / humide) à toute température. Jamais sec et humide mêlés.
        sauf_session : identifiant (contexte["session"]) d'une session à ne pas compter, celle en cours.
        compose : ne garder que cette gomme, si elle a assez de tours ; sinon toutes ("compose" vaut alors None).
        sans_qualif : oublier les qualifications (réservoir vide, tour à fond : rien d'un relais de course).
        Renvoie {circuit, voiture, conditions, conditions_utilisees ("exactes", "voisines",
                 "meme_etat_piste", "toutes"), fiable, sessions, tours_propres, meilleur_tour_s,
                 meilleur_tour_date, tour_moyen_propre_s, conso_l_tour, conso_ve_tour,
                 degradation_s_par_tour, degradation_methode, effet_carburant_s_par_l,
                 usure_pct_par_tour, usure_max_pct_par_tour, perte_arret_s, arrets_mesures,
                 relais_max_tours, relais_max_observe, capacite_l, conso_rivaux {modele: l_tour},
                 conso_ve_rivaux {modele: %}, habitudes [top 3]}.
        """
        c = cle_circuit(circuit)
        cond = _conditions_depuis(conditions, self.seuil_humide_pct)
        with self._verrou:
            sql = ("SELECT t.*, s.capacite_l AS capacite, s.longueur_m AS longueur, s.cle AS cle_session,"
                   " s.type_session AS type_session FROM tours t"
                   " JOIN sessions s ON s.id=t.session_id WHERE t.circuit=?")
            p = [c]
            if voiture:
                sql += " AND t.voiture=?"
                p.append(cle_voiture(voiture))
            toutes = [dict(l) for l in self._q(sql + " ORDER BY t.session_id, t.num", p)]
            # En essais, un retour au garage ressemble à un arrêt : seuls comptent les arrêts vérifiés (HORS_GARAGE)
            sql_a, pa = ("SELECT a.perte_s FROM arrets a JOIN sessions s ON s.id=a.session_id WHERE a.circuit=?"
                         " AND a.perte_s IS NOT NULL AND (s.type_session LIKE 'course%' OR a.details=?)"), [c, HORS_GARAGE]
            if voiture:
                sql_a += " AND a.voiture=?"
                pa.append(cle_voiture(voiture))
            pertes = [l["perte_s"] for l in self._q(sql_a, pa)]
            rivaux = self._q("SELECT modele, modele_nom, l_tour, ve_tour FROM rivaux WHERE circuit=?", (c,))
        if longueur_m:
            toutes = [t for t in toutes if not t["longueur"] or abs(t["longueur"] - longueur_m) <= 0.01 * longueur_m]
        if sauf_session:
            toutes = [t for t in toutes if t["cle_session"] != f"direct|{sauf_session}"]
        if sans_qualif:
            toutes = [t for t in toutes if not (t["type_session"] or "").startswith("qualif")]
        gomme = None
        if compose:
            memes = [t for t in toutes if (t["compose"] or "").lower() == compose.lower()]
            if sum(1 for t in memes if t["propre"] and t["temps_s"]) >= MIN_TOURS:
                toutes, gomme = memes, compose
        lignes, niveau = _filtrer_conditions(toutes, cond)

        res = {"circuit": c, "voiture": cle_voiture(voiture) if voiture else None, "conditions": cond,
               "conditions_utilisees": niveau, "compose": gomme}
        propres = [t for t in lignes if t["propre"] and t["temps_s"]]
        if propres:
            meilleur = min(propres, key=lambda t: t["temps_s"])
            propres = [t for t in propres if t["temps_s"] <= meilleur["temps_s"] * 1.07]   # tours aberrants écartés
        res["sessions"] = len({t["session_id"] for t in lignes})
        res["tours_propres"] = len(propres)
        res["fiable"] = len(propres) >= MIN_TOURS
        res["meilleur_tour_s"] = _r(meilleur["temps_s"], 3) if propres else None
        res["meilleur_tour_date"] = time.strftime("%Y-%m-%d", time.localtime(meilleur["date"])) if propres else None
        res["tour_moyen_propre_s"] = _r(statistics.fmean(t["temps_s"] for t in propres), 3) if propres else None
        res["tour_median_propre_s"] = _r(_mediane([t["temps_s"] for t in propres]), 3)
        sans_stands = [t for t in lignes if not t["stands"]]
        res["conso_l_tour"] = _r(_mediane([t["conso_l"] for t in sans_stands]), 2)
        res["conso_ve_tour"] = _r(_mediane([t["conso_ve"] for t in sans_stands]), 2)
        # Dégradation : pente du temps au tour selon l'âge des pneus, corrigée de l'essence.
        eff = _estimer_effets([{"temps": t["temps_s"], "age": t["age_pneus"], "carbu": t["carbu_l"],
                                "conso": t["conso_l"], "session": t["session_id"]} for t in propres])
        res["degradation_s_par_tour"] = _r(eff["degradation"], 3)
        res["degradation_methode"] = eff["methode"]
        res["effet_carburant_s_par_l"] = _r(eff["effet_carburant"], 4)
        usures = [[t[f"usure_{r.lower()}"] for r in ROUES if t[f"usure_{r.lower()}"] is not None] for t in sans_stands]
        res["usure_pct_par_tour"] = _r(_mediane([sum(u) / len(u) for u in usures if u]), 2)
        res["usure_max_pct_par_tour"] = _r(_mediane([max(u) for u in usures if u]), 2)
        res["usure_par_roue"] = {r: _r(_mediane([t[f"usure_{r.lower()}"] for t in sans_stands]), 3) for r in ROUES}
        res["perte_arret_s"] = _r(_mediane(pertes), 1)
        res["arrets_mesures"] = len(pertes)
        # Relais maximum : réservoir plein / conso, 100 % d'énergie / conso d'énergie ; sinon le plus long vu.
        res["capacite_l"] = _r(_mediane([t["capacite"] for t in lignes]), 1)
        possibles = []
        if res["capacite_l"] and res["conso_l_tour"]:
            possibles.append(res["capacite_l"] / res["conso_l_tour"])
        if res["conso_ve_tour"]:
            possibles.append(100 / res["conso_ve_tour"])
        res["relais_max_observe"] = _relais_le_plus_long(toutes)
        res["relais_max_tours"] = (int(math.floor(min(possibles))) if possibles else res["relais_max_observe"]) or None
        conso_r, ve_r = {}, {}
        for l in rivaux:
            if l["l_tour"] is not None:
                conso_r.setdefault(l["modele_nom"] or l["modele"], []).append(l["l_tour"])
            if l["ve_tour"] is not None:
                ve_r.setdefault(l["modele_nom"] or l["modele"], []).append(l["ve_tour"])
        res["conso_rivaux"] = {m: _r(_mediane(v), 2) for m, v in conso_r.items()}
        res["conso_ve_rivaux"] = {m: _r(_mediane(v), 2) for m, v in ve_r.items()}
        res["habitudes"] = self._top_habitudes(circuit, voiture)
        return res

    def briefing_avant_course(self, circuit, voiture=None, conditions=None, duree_s=None):
        """Briefing radio d'avant-course, en français, 8 lignes au plus, calculé en local (pas d'IA)."""
        ref = self.references(circuit, voiture, conditions)
        nom_c = nom_circuit(ref["circuit"], circuit)
        if not ref["tours_propres"] and not ref["conso_l_tour"] and not ref["habitudes"]:
            return f"Première fois ici avec cette voiture ({nom_c}) : on apprend pendant la session."
        lignes = []
        cond_txt = decrire_conditions(ref["conditions"]) if ref["conditions"] else "toutes conditions"
        prudence = "" if ref["conditions_utilisees"] in ("exactes", "toutes") else " (conditions proches)"
        lignes.append(f"Ce que je sais de {nom_c}, {cond_txt}{prudence} : {ref['sessions']} session"
                      f"{'s' if ref['sessions'] > 1 else ''}, {ref['tours_propres']} tours propres.")
        if ref["meilleur_tour_s"]:
            date = ref["meilleur_tour_date"]
            date_txt = f" le {int(date[8:10])}/{int(date[5:7])}" if date else ""
            lignes.append(f"Ta référence : {_temps_radio(ref['meilleur_tour_s'])}{date_txt}, "
                          f"moyenne en tour propre {_temps_radio(ref['tour_moyen_propre_s'])}.")
        conso = []
        if ref["conso_l_tour"]:
            conso.append(f"{_fr(ref['conso_l_tour'], 1)} litres")
        if ref["conso_ve_tour"]:
            conso.append(f"{_fr(ref['conso_ve_tour'], 1)} % d'énergie")
        if conso:
            relais = f", soit {ref['relais_max_tours']} tours par relais au maximum" if ref["relais_max_tours"] else ""
            lignes.append(f"Conso : {' et '.join(conso)} par tour{relais}.")
        if duree_s and ref["tour_moyen_propre_s"]:
            nb_tours = duree_s / ref["tour_moyen_propre_s"]
            phrase = f"Sur {_duree_radio(duree_s)}, environ {int(round(nb_tours))} tours"
            if ref["relais_max_tours"]:
                arrets = max(0, math.ceil(nb_tours / ref["relais_max_tours"]) - 1)
                phrase += f" : {arrets} arrêt{'s' if arrets > 1 else ''} à prévoir"
            lignes.append(phrase + ".")
        pneus = []
        if ref["degradation_s_par_tour"] is not None:
            d = ref["degradation_s_par_tour"]
            pneus.append(f"tu perds environ {_fr(max(d, 0), 2)} seconde par tour d'usure" if d > 0.005
                         else "presque aucune perte de temps due à l'usure")
        if ref["usure_pct_par_tour"]:
            pneus.append(f"{_fr(ref['usure_pct_par_tour'], 1)} % de gomme par tour")
        if pneus:
            lignes.append("Pneus : " + ", ".join(pneus) + ".")
        if ref["perte_arret_s"]:
            lignes.append(f"Un arrêt aux stands coûte environ {int(round(ref['perte_arret_s']))} secondes.")
        for h in ref["habitudes"][:2]:
            if len(lignes) >= 8:
                break
            quoi = PHRASES_HABITUDES.get(h["type"]) or h["constat"] or h["type"].replace("_", " ")
            ou = h["nom"] or f"virage {h['virage']}"
            lignes.append(f"À surveiller, {ou} : la dernière fois, {quoi} ({h['tours']} tours sur {h['sur']}).")
        return "\n".join(lignes[:8])


# ============================================================================ outils internes
def _filtrer_conditions(lignes, cond):
    """Choisit les tours des conditions demandées, en élargissant s'il y en a trop peu."""
    if not cond:
        return lignes, "toutes"
    etat, _, t = cond.partition("_")
    niveaux = [("exactes", lambda c: c == cond)]
    if t.lstrip("-").isdigit():
        voisines = {f"{etat}_{int(t) + d}" for d in (-TRANCHE_TEMP_C, 0, TRANCHE_TEMP_C)}
        niveaux.append(("voisines", lambda c: c in voisines))
    niveaux.append(("meme_etat_piste", lambda c: (c or "").startswith(etat + "_")))
    selections = [(nom, [l for l in lignes if test(l["conditions"])]) for nom, test in niveaux]
    for nom, sel in selections:
        if sum(1 for l in sel if l["propre"] and l["temps_s"]) >= MIN_TOURS:
            return sel, nom
    # Trop peu partout : le niveau le plus précis qui a au moins un tour propre, sinon le plus large.
    for nom, sel in selections:
        if any(l["propre"] and l["temps_s"] for l in sel):
            return sel, nom
    return selections[-1][1], selections[-1][0]


def _relais_le_plus_long(lignes):
    """Le plus grand nombre de tours d'affilée sans passer aux stands, dans une même session."""
    meilleur, n, session = 0, 0, None
    for t in lignes:
        if t["session_id"] != session:
            session, n = t["session_id"], 0
        n = 0 if t["stands"] else n + 1
        meilleur = max(meilleur, n)
    return meilleur or None


def _capacite(tours):
    """Capacité du réservoir (L) déduite du XML : litres consommés / fraction du réservoir consommée."""
    estim = []
    for a, b in zip(tours, tours[1:]):
        if a["carburant_pct"] is not None and b["carburant_pct"] is not None and b["carburant_utilise"]:
            baisse = a["carburant_pct"] - b["carburant_pct"]
            if 0.2 < baisse < 50 and not b["aux_stands"]:
                estim.append(b["carburant_utilise"] / (baisse / 100))
    cap = _mediane(estim)
    return round(cap, 1) if cap and 10 < cap < 400 else None


def _tours_xml(v):
    """Tours d'une voiture du XML -> lignes prêtes pour la base (conso, usure, âge des pneus, propre)."""
    xml = v["tours"]
    cap = _capacite(xml)
    valides = [t["temps_s"] for t in xml if t["temps_s"] and not t["aux_stands"]]
    ref = min(valides) if valides else None
    res, age = [], 0
    for i, t in enumerate(xml):
        prec = xml[i - 1] if i > 0 else None
        gomme = (sum(t["usure_pneus"]) / 4 if t["usure_pneus"] and None not in t["usure_pneus"] else None)
        gomme_prec = res[-1]["gomme"] if res else None
        neufs = gomme is not None and gomme_prec is not None and gomme > gomme_prec + 1.0
        age = 1 if (not res or neufs) else age + 1
        usure = [None] * 4
        if t["usure_pneus"] and prec and prec["usure_pneus"] and not neufs:
            usure = [(_r(a - b, 3) if a is not None and b is not None and 0 <= a - b < 30 else None)
                     for a, b in zip(prec["usure_pneus"], t["usure_pneus"])]
        ravito = prec and prec["carburant_pct"] is not None and t["carburant_pct"] is not None \
            and t["carburant_pct"] > prec["carburant_pct"] + 0.5
        conso = None
        if t["carburant_utilise"] and not ravito:
            conso = t["carburant_utilise"]
        elif cap and prec and prec["carburant_pct"] is not None and t["carburant_pct"] is not None and not ravito:
            conso = (prec["carburant_pct"] - t["carburant_pct"]) / 100 * cap
        conso_ve = None
        if prec and prec["energie_pct"] is not None and t["energie_pct"] is not None:
            d = prec["energie_pct"] - t["energie_pct"]
            conso_ve = d if 0 < d < 60 else None
        elif t["energie_utilisee"] is not None:
            # HYPOTHÈSE : veUsed est une fraction (0..1) si < 1, sinon déjà en %.
            conso_ve = t["energie_utilisee"] * 100 if t["energie_utilisee"] < 1 else t["energie_utilisee"]
        sortie = bool(prec and prec["aux_stands"])
        propre = bool(t["temps_s"] and not t["aux_stands"] and not sortie and (t["num"] or 0) > 1
                      and ref and t["temps_s"] <= ref * 1.07)
        res.append({
            "num": t["num"], "temps_s": t["temps_s"], "s1": t["s1"], "s2": t["s2"], "s3": t["s3"],
            "conso_l": _r(conso, 3) if conso and 0 < conso < 60 else None, "conso_ve": _r(conso_ve, 3),
            "usure": usure, "gomme": gomme, "age": age,
            "carbu_l": _r(t["carburant_pct"] / 100 * cap, 2) if cap and t["carburant_pct"] is not None else None,
            "carbu_pct": t["carburant_pct"], "compose": t["compose"], "propre": propre,
            "stands": bool(t["aux_stands"] or sortie), "debut_s": t["debut_s"],
            "_pit": t["aux_stands"], "_ravito": bool(ravito), "_neufs": neufs,
        })
    return res


def _arrets_xml(tours):
    """Arrêts mesurés dans le XML : tour d'entrée + tour de sortie - 2 tours normaux (médiane des tours propres)."""
    ref = _mediane([t["temps_s"] for t in tours if t["propre"]])
    res = []
    for i, t in enumerate(tours[:-1]):
        suivant = tours[i + 1]
        if t["_pit"] and t["temps_s"] and suivant["temps_s"] and ref:
            perte = t["temps_s"] + suivant["temps_s"] - 2 * ref
            if 5 < perte < 300:
                essence = None
                if suivant["_ravito"] and t["carbu_l"] is not None and suivant["carbu_l"] is not None:
                    essence = _r(suivant["carbu_l"] - t["carbu_l"] + (suivant["conso_l"] or 0), 1)
                res.append({"tour": t["num"], "perte_s": round(perte, 1), "essence_l": essence,
                            "pneus": suivant["_neufs"]})
    return res


def _fr(x, n=1):
    """Nombre à la française : 7.94 -> « 7,9 »."""
    return f"{x:.{n}f}".replace(".", ",")


def _temps_radio(s):
    """208.43 -> « 3 min 28,4 » ; 58.3 -> « 58,3 secondes »."""
    if s is None:
        return "?"
    m, r = divmod(s, 60)
    return f"{int(m)} min {_fr(r, 1).zfill(4)}" if m else f"{_fr(r, 1)} secondes"


def _duree_radio(s):
    """21600 -> « 6 heures » ; 2700 -> « 45 minutes » ; 5400 -> « 1 heure 30 »."""
    h, m = divmod(int(round(s / 60)), 60)
    if h and m:
        return f"{h} heure{'s' if h > 1 else ''} {m:02d}"
    if h:
        return f"{h} heure{'s' if h > 1 else ''}"
    return f"{m} minutes"
