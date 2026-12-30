"""
Autodiagnostic : est-ce que la télémétrie est bien lue ?

L'outil ouvre sa propre lecture du jeu et regarde chaque famille de données (session, chronos, pneus...).
Il ne demande pas « est-ce que j'ai reçu quelque chose ? » mais « est-ce que ça tient debout ? » : un pneu à
-270 °C ou une voiture à 200 km/h qui n'avance pas veulent dire que la lecture est décalée, même si le jeu répond.

Une famille a quatre états possibles :
  "ok"       lue, et crédible
  "souci"    lue de travers
  "attente"  pas encore vérifiable (à l'arrêt, premier tour pas fini...)
  "absent"   le jeu ne la donne pas ; ce n'est pas une erreur de lecture

Le pilote ne peut pas rouler et regarder l'écran : le contrôle continue donc tout seul en arrière-plan,
jusqu'à ce qu'un tour chronométré soit bouclé, et le résultat reste affiché au retour au stand.
"""

import threading
import time
from collections import deque

from .ecarts import classe_a_energie

PERIODE_S = 0.2
FENETRE = 25                # dernières lectures regardées (5 secondes)
MIN_LECTURES = 5
ROUES = {"AVG": "Avant gauche", "AVD": "Avant droit", "ARG": "Arrière gauche", "ARD": "Arrière droit"}
PART_SOUCI = 0.2            # le jeu écrit parfois une valeur folle pendant quelques images : ce n'est pas une panne
PART_SOUCI_TOTAL, MIN_SOUCIS_TOTAL = 0.05, 10   # ... sauf si ça revient tout au long du contrôle
DISTANCE_PREUVE_M = 300     # distance roulée pour comparer la vitesse et l'avancée sur la piste
VITESSE_MINI_KMH = 30
DUREE_MAX_S = 45 * 60

NOMS = (
    ("jeu", "Le jeu"), ("session", "Circuit et session"), ("classement", "Classement"), ("chronos", "Temps au tour"),
    ("voiture", "Vitesse et moteur"), ("position", "Avancée sur la piste"), ("essence", "Essence"),
    ("energie", "Énergie virtuelle"), ("pneus", "Pneus"), ("freins", "Freins"), ("meteo", "Météo"),
    ("ecarts", "Écarts"), ("rivaux", "Énergie des rivaux"), ("garage", "Prévisions et stands"),
)
ATTENTE = {
    "chronos": "Il faut boucler un tour complet.",
    "position": "Il faut rouler un peu.",
    "ecarts": "Se vérifie en course, avec d'autres voitures.",
    "rivaux": "Pas de rival Hypercar ou GT3 en piste.",
}


def _nb(x, unite="", decimales=0):
    return f"{x:.{decimales}f}".replace(".", ",") + (f" {unite}" if unite else "")


# ====================================================================== un contrôle par famille
# Chacun reçoit une lecture complète et renvoie (état, ce qui a été lu), ou None s'il n'y a rien à juger.
def _session(e):
    s = e["session"]
    longueur = s.get("longueur_circuit_m") or 0
    if not s.get("circuit"):
        return "souci", "Nom du circuit vide."
    if not 500 <= longueur <= 30000:
        return "souci", f"{s['circuit']} mesurerait {_nb(longueur)} m."
    if s["type"].startswith("inconnue"):
        return "souci", f"Type de session {s['type']}."
    return "ok", f"{s['circuit']}, {s['type']}, {_nb(longueur / 1000, 'km', 2)}"


def _classement(e):
    lignes = e.get("classement") or []
    if not lignes:
        return None
    n = len(lignes)
    if sum(1 for l in lignes if l.get("est_joueur")) != 1:
        return "souci", "Je ne retrouve pas ta voiture dans la liste."
    if sorted(l["position"] for l in lignes) != list(range(1, n + 1)):
        return "souci", "Des places manquent ou sont en double."
    if any(not l.get("pilote") or not l.get("classe") for l in lignes):
        return "souci", "Des pilotes n'ont pas de nom ou pas de classe."
    moi = next(l for l in lignes if l["est_joueur"])
    return "ok", f"P{moi['position']} sur {n}, {moi['voiture']}"


def _chronos(e):
    j = e.get("joueur") or {}
    t, longueur = j.get("dernier_tour_s") or j.get("meilleur_tour_s"), e["session"].get("longueur_circuit_m") or 0
    if not t or longueur <= 0:
        return None
    moyenne = longueur / t * 3.6
    minutes, reste = divmod(round(t, 1), 60)
    lu = f"{int(minutes)}:{reste:04.1f}".replace(".", ",")
    if not 15 <= moyenne <= 330:   # un tour avec un long arrêt au stand reste crédible
        return "souci", f"{lu}, soit {_nb(moyenne)} km/h de moyenne."
    return "ok", f"Dernier tour en {lu}" if j.get("dernier_tour_s") else f"Meilleur tour en {lu}"


def _au_garage(e):
    """Au garage, avant de monter dans la voiture, le jeu met tous ses capteurs à 0 (vu dans LMU le 30 déc. 2026)."""
    moi = next((l for l in e.get("classement") or [] if l.get("est_joueur")), {})
    return bool(moi.get("au_garage"))


def _voiture(e):
    j, v = e.get("joueur") or {}, e.get("voiture") or {}
    if "vitesse_kmh" not in j or "temp_eau_c" not in v or _au_garage(e):
        return None
    for nom, x, mini, maxi, unite in (
            ("Vitesse", j["vitesse_kmh"], 0, 420, "km/h"), ("Régime", j["regime_tr_min"], -50, 22000, "tr/min"),
            ("Rapport", j["rapport"], -1, 10, ""), ("Accélérateur", j["accelerateur_pct"], -1, 101, "%"),
            ("Frein", j["frein_pct"], -1, 101, "%"), ("Eau", v["temp_eau_c"], -20, 170, "°C"),
            ("Huile", v["temp_huile_c"], -20, 220, "°C")):
        if not mini <= x <= maxi:
            return "souci", f"{nom} à {_nb(x, unite)}."
    if v["temp_eau_c"] == 0 and v["temp_huile_c"] == 0:
        return "souci", "Eau et huile à 0 °C."
    return "ok", f"{_nb(j['vitesse_kmh'], 'km/h')}, {_nb(j['regime_tr_min'], 'tr/min')}, eau à {_nb(v['temp_eau_c'], '°C')}"


def _essence(e):
    c = e.get("carburant") or {}
    if "litres" not in c:
        return None
    litres, capacite = c["litres"], c.get("capacite_l")
    if not capacite or not 10 <= capacite <= 250:
        return "souci", f"Réservoir de {_nb(capacite or 0, 'L')}."
    if not 0 < litres <= capacite * 1.02:
        return "souci", f"{_nb(litres, 'L', 1)} dans un réservoir de {_nb(capacite, 'L')}."
    return "ok", f"{_nb(litres, 'L', 1)} sur {_nb(capacite, 'L')}"


def _energie(e):
    c, classe = e.get("carburant") or {}, (e.get("joueur") or {}).get("classe")
    if "litres" not in c:
        return None
    pct = c.get("energie_virtuelle_pct")
    if pct is None:
        if classe_a_energie(classe):
            return "souci", f"Rien reçu, alors qu'une voiture {classe} en a."
        return "absent", "Ta voiture n'en utilise pas."
    if not 0 <= pct <= 100.5:
        return "souci", f"{_nb(pct, '%')}."
    return "ok", _nb(pct, "%")


def _pneus(e):
    pneus = e.get("pneus")
    if not pneus or _au_garage(e):
        return None
    for roue, p in pneus.items():
        nom = ROUES.get(roue, roue)
        if p.get("creve") or p.get("roue_detachee"):
            continue
        if not -20 <= p["temp_moy_c"] <= 250 or p["temp_moy_c"] == 0:
            return "souci", f"{nom} à {_nb(p['temp_moy_c'], '°C')}."
        if not 50 <= p["pression_kpa"] <= 400:
            return "souci", f"{nom} gonflé à {_nb(p['pression_kpa'], 'kPa')}."
        if not 0 <= p["usure_restante_pct"] <= 100.5 or not any(x["usure_restante_pct"] for x in pneus.values()):   # un seul à 0 : vraiment usé
            return "souci", f"{nom} : {_nb(p['usure_restante_pct'], '%')} de gomme restante."
    temps, gomme = [p["temp_moy_c"] for p in pneus.values()], [p["usure_restante_pct"] for p in pneus.values()]
    return "ok", f"{_nb(min(temps))} à {_nb(max(temps), '°C')}, il reste au moins {_nb(min(gomme), '%')} de gomme"


def _freins(e):
    pneus = e.get("pneus")
    if not pneus:
        return None
    t = [p["temp_frein_c"] for p in pneus.values() if not p.get("roue_detachee")]
    if not t:
        return None
    if min(t) < -20 or max(t) > 1400 or not any(t):
        return "souci", f"Disques entre {_nb(min(t))} et {_nb(max(t), '°C')}."
    return "ok", f"{_nb(min(t))} à {_nb(max(t), '°C')}"


def _meteo(e):
    m = e.get("meteo")
    if not m:
        return None
    air, piste = m["temp_air_c"], m["temp_piste_c"]
    if not (-20 <= air <= 60 and -20 <= piste <= 90) or air == piste == 0:
        return "souci", f"Air à {_nb(air, '°C')}, piste à {_nb(piste, '°C')}."
    if not (0 <= m["pluie_pct"] <= 100 and 0 <= m["humidite_piste_moy_pct"] <= 100):
        return "souci", f"Pluie à {_nb(m['pluie_pct'], '%')}, piste humide à {_nb(m['humidite_piste_moy_pct'], '%')}."
    return "ok", f"Air {_nb(air, '°C')}, piste {_nb(piste, '°C')}, humidité {_nb(m['humidite_piste_moy_pct'], '%')}"


def _ecarts(e):
    if not e["session"].get("est_course") or (e["session"].get("temps_ecoule_s") or 0) < 60:
        return None
    rivaux = [l for l in e.get("classement") or [] if l["position"] > 1 and l.get("statut") == "en course"
              and not l.get("au_garage")]
    if not rivaux:
        return None
    sans = sum(1 for l in rivaux if not l.get("ecart_leader_s") and not l.get("tours_derriere_leader"))
    if sans > len(rivaux) / 2:
        return "souci", f"{sans} voitures sur {len(rivaux)} seraient collées au leader."
    return "ok", f"Reçus pour {len(rivaux) - sans} voitures sur {len(rivaux)}"


def _rivaux(e):
    rivaux = [l for l in e.get("classement") or [] if not l.get("est_joueur") and not l.get("au_garage")
              and classe_a_energie(l.get("classe"))]
    if not rivaux:
        return None
    recus = sum(1 for l in rivaux if l.get("energie_virtuelle_pct") is not None)
    if not recus:
        return "absent", "Le jeu ne la donne pas : l'ingénieur ne peut pas prévoir leurs arrêts avec."
    return "ok", f"Reçue pour {recus} voitures sur {len(rivaux)}"


def _garage(e):
    if not e.get("api_rest_ok"):
        return "absent", "Le jeu ne répond pas à cette partie. Le reste marche sans."
    morceaux = (("prévisions", (e.get("meteo") or {}).get("previsions")),
                ("menu des stands", (e.get("carburant") or {}).get("menu_stands")),
                ("épaisseur des freins", any("frein_epaisseur_mm" in p for p in (e.get("pneus") or {}).values())))
    manque = [n for n, v in morceaux if not v]
    if manque:
        return "absent", f"Pas reçu : {', '.join(manque)}."
    return "ok", "Prévisions, menu des stands et épaisseur des freins reçus"


CONTROLES = {"session": _session, "classement": _classement, "chronos": _chronos, "voiture": _voiture,
             "essence": _essence, "energie": _energie, "pneus": _pneus, "freins": _freins, "meteo": _meteo,
             "ecarts": _ecarts, "rivaux": _rivaux, "garage": _garage}


# ====================================================================== accumulation et verdict
class Controle:
    """Reçoit les lectures une par une (noter) et dit où on en est (bilan)."""

    def __init__(self, simulation=False):
        self.simulation = simulation
        self._vus = {cle: deque(maxlen=FENETRE) for cle, _ in NOMS}
        self._total = {cle: [0, 0] for cle, _ in NOMS}      # [lectures jugées, lectures de travers]
        self._dernier_souci = {}
        self._avant = None          # (temps du jeu, distance dans le tour, vitesse)
        self._attendu_m = self._roule_m = 0.0
        self._figee = False
        self._en_piste = False
        self._message = "Je regarde ce que le jeu envoie..."
        self._connecte = False
        self._panne = False
        self._et_depart = None      # horloge du jeu à la première lecture
        self._bouge = False

    def _juger(self, cle, verdict):
        if verdict is None:
            return
        self._vus[cle].append(verdict)
        self._total[cle][0] += 1
        if verdict[0] == "souci":
            self._total[cle][1] += 1
            self._dernier_souci[cle] = verdict

    def echec(self, message):
        """La lecture elle-même a échoué."""
        self._connecte, self._panne = False, True
        self._message = message

    def sans_donnees(self, message):
        self._connecte = self._panne = self._bouge = False
        self._et_depart = self._avant = None
        self._message = message

    def noter(self, etat):
        """Une lecture complète, avec le jeu connecté et une session ouverte."""
        self._connecte, self._panne, self._en_piste = True, False, bool(etat.get("en_piste"))
        # En pause ou jeu fermé, la mémoire garde de vieilles valeurs : elles ne prouvent rien. On ne juge donc
        # qu'une fois l'horloge du jeu vue en train d'avancer.
        self._figee, et = bool(etat.get("fige_depuis_s")), etat["session"].get("temps_ecoule_s")
        if self._figee:
            self._bouge, self._et_depart, self._avant = False, et, None
            return
        if not self._bouge:
            if self._et_depart is None:
                self._et_depart = et
            self._bouge = et != self._et_depart
            if not self._bouge:
                return
        self._juger("jeu", ("ok", "Fausse course" if self.simulation else "Il répond et ses données bougent"))
        for cle, controle in CONTROLES.items():
            try:
                self._juger(cle, controle(etat))
            except (KeyError, TypeError, ValueError, AttributeError) as err:
                self._juger(cle, ("souci", f"Lecture incomplète ({type(err).__name__} : {err})."))
        self._avancee(etat)

    def _avancee(self, etat):
        """La vitesse et la place sur la piste viennent de deux endroits différents de la mémoire du jeu :
        si la voiture avance bien de ce que dit sa vitesse, les deux sont lus au bon endroit."""
        j = etat.get("joueur") or {}
        t, d, v = etat["session"].get("temps_ecoule_s"), j.get("distance_tour_m"), j.get("vitesse_kmh")
        if None in (t, d, v):
            return
        avant, self._avant = self._avant, (t, d, v)
        if avant is None:
            return
        dt, avance = t - avant[0], d - avant[1]
        if dt == 0:                 # le classement n'a pas encore été rafraîchi : on garde l'ancien repère
            self._avant = avant
            return
        longueur = etat["session"].get("longueur_circuit_m") or 0
        if not 0 < dt <= 2 or min(v, avant[2]) < VITESSE_MINI_KMH or avance < -longueur / 2:
            return                  # trou de lecture, voiture presque arrêtée, ou passage de la ligne
        self._attendu_m += (v + avant[2]) / 2 / 3.6 * dt
        self._roule_m += avance
        if self._attendu_m >= DISTANCE_PREUVE_M:
            rapport = self._roule_m / self._attendu_m
            lu = f"{_nb(self._roule_m)} m parcourus pour {_nb(self._attendu_m)} m attendus d'après la vitesse"
            self._vus["position"].append(("ok" if 0.8 <= rapport <= 1.25 else "souci", lu))

    def _etat(self, cle):
        vus = self._vus[cle]
        soucis = [v for v in vus if v[0] == "souci"]
        jugees, mauvaises = self._total[cle]
        if vus and cle == "position":
            return vus[-1]
        if len(vus) < MIN_LECTURES:
            return "attente", ATTENTE.get(cle, "Il faut être dans la voiture.")
        if len(soucis) >= PART_SOUCI * len(vus):
            return soucis[-1]
        if mauvaises >= MIN_SOUCIS_TOTAL and mauvaises >= PART_SOUCI_TOTAL * jugees:
            return "souci", f"Par moments : {self._dernier_souci[cle][1]}"
        return next(v for v in reversed(vus) if v[0] != "souci")

    def complet(self):
        """Tout ce qui demande de rouler a été vu : inutile de continuer."""
        return self._connecte and all(self._etat(c)[0] != "attente" for c in ("position", "chronos", "pneus"))

    def bilan(self, en_cours=True):
        lignes = [{"cle": cle, "nom": nom, "etat": e, "lu": lu}
                  for cle, nom in NOMS for e, lu in [self._etat(cle)]
                  if not (self.simulation and cle == "garage")]
        soucis = [l["nom"] for l in lignes if l["etat"] == "souci"]
        vu = any(l["etat"] != "attente" for l in lignes)
        pause = "Le temps du jeu est arrêté (pause ou menu). Prends la piste, je vérifie tout seul."
        if self._panne:
            verdict = "souci", self._message
        elif not vu:
            verdict = "attente", pause if self._figee else self._message
        elif len(soucis) > 4:
            verdict = "souci", ("Presque tout est lu de travers. Le jeu a sans doute changé son format "
                                "après une mise à jour : envoie cet écran à Claude.")
        elif soucis:
            verdict = "souci", f"Mal lu : {', '.join(soucis)}. Rien d'anormal ailleurs."
        elif self.complet():
            verdict = "ok", "La télémétrie est bien lue."
        elif not en_cours:
            verdict = "attente", "Vérification arrêtée avant la fin. Rien d'anormal dans ce que j'ai pu lire."
        elif not self._connecte:
            verdict = "attente", self._message
        elif self._figee:
            verdict = "attente", pause
        elif not self._en_piste:
            verdict = "attente", "Bon pour l'instant. Monte dans la voiture et fais un tour, je continue de vérifier."
        else:
            verdict = "attente", "Bon pour l'instant. Boucle un tour complet, je continue de vérifier."
        return {"etat": verdict[0], "phrase": verdict[1], "lignes": lignes if vu else []}      # rien reçu : une seule phrase, pas une liste vide


class Autodiagnostic(threading.Thread):
    """Lit le jeu en arrière-plan jusqu'à ce que tout soit vérifié. bilan() se lit à tout moment.
    ouvrir() -> source ; sans_donnees() -> phrase à afficher quand le jeu n'envoie rien."""

    def __init__(self, ouvrir, sans_donnees, periode_s=PERIODE_S, duree_max_s=DUREE_MAX_S):
        super().__init__(daemon=True, name="autodiagnostic")
        self._ouvrir, self._sans_donnees = ouvrir, sans_donnees
        self._periode_s, self._duree_max_s = periode_s, duree_max_s
        self._controle = Controle()
        self._verrou = threading.Lock()
        self._arret = threading.Event()
        self._fini = False

    def arreter(self):
        self._arret.set()

    def bilan(self):
        with self._verrou:
            en_cours = not self._fini and not self._arret.is_set()
            return {**self._controle.bilan(en_cours), "en_cours": en_cours}

    def run(self):
        source, fin = None, time.monotonic() + self._duree_max_s
        try:
            while time.monotonic() < fin:
                attente = self._periode_s
                try:
                    if source is None:
                        source = self._ouvrir()
                        with self._verrou:
                            self._controle.simulation = bool(source.simulation)
                    etat = source.lire()
                    recu = etat.get("connecte") and "session" in etat
                    message = None if recu else self._sans_donnees()
                    with self._verrou:
                        if recu:
                            self._controle.noter(etat)
                            if self._controle.complet():
                                return
                        else:
                            self._controle.sans_donnees(message)
                            attente = 1.0
                except Exception as err:
                    with self._verrou:
                        self._controle.echec(f"Lecture impossible : {err}")
                    attente = 1.0
                if self._arret.wait(attente):
                    return
        finally:
            self._fini = True
            if source is not None:
                source.fermer()
