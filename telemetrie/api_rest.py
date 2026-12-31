"""
Données complémentaires lues sur l'API web LOCALE de Le Mans Ultimate (port 6397).

La mémoire partagée ne donne pas tout ce que le pilote voit dans le jeu. Le jeu ouvre
aussi un petit serveur web, uniquement sur ton PC (http://localhost:6397), utilisé par
son interface. On y trouve notamment :
  - les dégâts détaillés (aéro, suspension par roue) et l'usure des freins ;
  - l'énergie virtuelle maximale et ce qui est prévu au prochain arrêt ;
  - l'estimation du temps d'arrêt aux stands (dont le temps de réparation) ;
  - les prévisions météo de la session.

Mêmes adresses que TinyPedal (overlay libre, référence de la communauté). Tout est
FACULTATIF : si le jeu ne répond pas, ou change ses adresses, on continue sans.
Lecture dans un fil à part, toutes les 2 s, pour ne jamais ralentir le reste.
"""

import json
import threading
import time
import urllib.request

URL = "http://localhost:6397"
DELAI_S = 0.6
SESSIONS_PREVISION = {"essais": "PRACTICE", "qualification": "QUALIFY", "course": "RACE", "warm-up": "PRACTICE",
                      "journée de test": "PRACTICE"}
# Cinq blocs de même durée : malgré leurs noms, ils COMMENCENT à 0, 20, 40, 60 et 80 % de la session (comme les lit
# TinyPedal). Les croire à 25, 50, 75 et 100 % annonçait la pluie trop tard, jusqu'à 20 % de la course.
NOEUDS_PREVISION = (("de 0 à 20 %", "START", 0.0), ("de 20 à 40 %", "NODE_25", 0.2), ("de 40 à 60 %", "NODE_50", 0.4),
                    ("de 60 à 80 %", "NODE_75", 0.6), ("de 80 à 100 %", "FINISH", 0.8))

# Le ciel, même échelle que mCloudCoverage dans la mémoire partagée.
CIEL = {
    0: "dégagé", 1: "quelques nuages", 2: "partiellement nuageux", 3: "très nuageux",
    4: "couvert", 5: "nuageux et bruine", 6: "nuageux et pluie légère",
    7: "couvert et pluie légère", 8: "couvert et pluie", 9: "couvert et forte pluie", 10: "orage",
}


def _get(chemin):
    with urllib.request.urlopen(URL + chemin, timeout=DELAI_S) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def _chercher(donnees, *cles):
    for cle in cles:
        if not isinstance(donnees, dict) or cle not in donnees:
            return None
        donnees = donnees[cle]
    return donnees


def lire_reparation_et_ravitaillement(d):
    """Analyse /rest/garage/UIScreen/RepairAndRefuel."""
    res = {}
    aero = _chercher(d, "wearables", "body", "aero")
    if isinstance(aero, (int, float)):
        res["aero_degats_pct"] = round(aero * 100)  # 0 = intact, 100 = détruit
    susp = _chercher(d, "wearables", "suspension")
    if isinstance(susp, list) and len(susp) >= 4:
        res["suspension_degats_pct"] = [round(float(x) * 100) for x in susp[:4]]
    freins = _chercher(d, "wearables", "brakes")
    if isinstance(freins, list) and len(freins) >= 4:
        mm = [round(float(x) * 1000, 1) for x in freins[:4]]
        if all(x > 0 for x in mm):      # tout à zéro : le jeu n'a pas encore rempli la page
            res["freins_epaisseur_mm"] = mm
    ve_max = _chercher(d, "fuelInfo", "maxVirtualEnergy")
    if isinstance(ve_max, (int, float)) and ve_max > 0:
        res["energie_virtuelle_max"] = ve_max
    menu = _chercher(d, "pitMenu", "pitMenu")
    if isinstance(menu, list):
        prevu = {}
        for ligne in menu:
            if not isinstance(ligne, dict):
                continue
            nom = str(ligne.get("name", "")).strip().rstrip(":").lower()
            try:
                choix = ligne.get("settings", [])[ligne.get("currentSetting", 0)]
                prevu[nom] = choix.get("text") if isinstance(choix, dict) else ligne.get("currentSetting")
            except (IndexError, TypeError, AttributeError):
                prevu[nom] = ligne.get("currentSetting")
        if prevu:
            res["menu_stands"] = {k: v for k, v in prevu.items() if k and v not in (None, "")}
    return res


def lire_stock_pneus(d):
    """Analyse /rest/garage/UIScreen/TireManagement : le total, et le reste de l'inventaire tel quel pour l'enregistrement."""
    inv = _chercher(d, "tireInventory")
    if not isinstance(inv, dict):
        return {}
    res = {"pneus_inventaire": inv} if len(json.dumps(inv)) < 4000 else {}
    n = inv.get("maxAvailableTires")
    if isinstance(n, (int, float)) and not isinstance(n, bool) and 4 <= n < 200:      # au-delà : pas de limite
        res["pneus_total"] = int(n)
    return res


def lire_previsions(d, type_session):
    cle = next((v for k, v in SESSIONS_PREVISION.items() if type_session.startswith(k)), "RACE")
    bloc = d.get(cle) if isinstance(d, dict) else None
    if not isinstance(bloc, dict):
        return None
    res = []
    for nom, noeud, debut in NOEUDS_PREVISION:
        try:
            n = bloc[noeud]
            res.append({
                "moment": nom, "debut": debut,
                "ciel": CIEL.get(int(n["WNV_SKY"]["currentValue"]), "?"),
                "temp_c": round(float(n["WNV_TEMPERATURE"]["currentValue"])),
                "risque_pluie_pct": round(float(n["WNV_RAIN_CHANCE"]["currentValue"])),
            })
        except (KeyError, TypeError, ValueError):
            return None
    return res


class ApiRestLMU(threading.Thread):
    """Interroge l'API locale du jeu en tâche de fond. donnees() renvoie la dernière lecture."""

    def __init__(self, periode_s=2.0):
        super().__init__(daemon=True, name="api-rest-lmu")
        self.periode_s = periode_s
        self.type_session = "course"
        self._donnees = {}
        self._verrou = threading.Lock()
        self._arret = threading.Event()
        self._derniere_meteo = 0.0
        self._stock, self._dernier_stock = {}, None
        self._session_meteo = None      # type de session des prévisions gardées
        self.disponible = False

    def arreter(self):
        self._arret.set()

    def donnees(self):
        with self._verrou:
            return dict(self._donnees)

    def run(self):
        while not self._arret.is_set():
            nouveau = {}
            try:
                nouveau.update(lire_reparation_et_ravitaillement(_get("/rest/garage/UIScreen/RepairAndRefuel")))
                self.disponible = True
            except Exception:
                self.disponible = False
            if self.disponible:
                try:
                    arret = _get("/rest/strategy/pitstop-estimate")
                    if isinstance(arret, dict):
                        if isinstance(arret.get("total"), (int, float)):
                            nouveau["arret_estime_s"] = round(arret["total"], 1)
                        if isinstance(arret.get("damage"), (int, float)):
                            nouveau["reparation_estimee_s"] = round(arret["damage"], 1)
                        # Le détail (énergie, pneus, pilote...) : gardé dans l'enregistrement pour vérifier arrets.py
                        nouveau["arret_detail_s"] = {k: round(x, 1) for k, x in arret.items()
                                                     if isinstance(x, (int, float)) and not isinstance(x, bool)}
                except Exception:
                    pass
                ancien, session = self.donnees().get("previsions"), self.type_session
                nouvelle = session != self._session_meteo
                if nouvelle:            # la météo des qualifications ne dit rien de celle de la course
                    ancien, self._session_meteo = None, session
                if nouvelle or time.monotonic() - self._derniere_meteo > 30:
                    self._derniere_meteo = time.monotonic()
                    try:
                        ancien = lire_previsions(_get("/rest/sessions/weather"), session) or ancien
                    except Exception:
                        pass
                if ancien:
                    nouveau["previsions"] = ancien
                if self._dernier_stock is None or time.monotonic() - self._dernier_stock > 30:
                    self._dernier_stock = time.monotonic()
                    try:
                        self._stock = lire_stock_pneus(_get("/rest/garage/UIScreen/TireManagement")) or self._stock
                    except Exception:
                        pass
                nouveau.update(self._stock)
            with self._verrou:
                self._donnees = nouveau
            self._arret.wait(self.periode_s)
