"""Les fausses courses du banc d'essai : chacune met l'IA dans une situation précise.

Chaque scénario part de la fausse course réaliste (ingenieur/simulateur.py), toujours avec la même
graine (donc les mêmes chiffres d'une fois sur l'autre, pour comparer deux versions honnêtement),
puis « retouche » la télémétrie pour créer la situation voulue : énergie presque vide, pluie qui
arrive, full course yellow, crevaison, bagarre, début de course sans historique...

Rien ici n'appelle d'IA : construire les scénarios est gratuit.
"""

import copy

from ingenieur.simulateur import SimulateurCourse
from telemetrie.suivi import SuiviCourse

PAS_S = 0.1  # comme la lecture réelle (10 fois par seconde)


def _rouler(sim, suivi, secondes, retouche=None):
    """Fait avancer la course de quelques secondes en donnant chaque lecture au suivi (retouchée si besoin)."""
    total = int(secondes / PAS_S)
    for i in range(total):
        sim._pas(PAS_S)
        etat = sim.lire(avancer=False)
        if retouche:
            etat = copy.deepcopy(etat)
            retouche(etat, sim, (i + 1) / total)
        suivi.ingerer(etat)


# ---------------------------------------------------------------------- les retouches
def _pluie(etat, sim, avance):
    """La pluie se met à tomber : l'humidité de la piste monte jusqu'à 4 % (juste sous le seuil des pneus pluie)."""
    m = etat["meteo"]
    m["pluie_pct"] = round(10 + 30 * avance)
    m["nuages"] = "couvert"
    m["humidite_piste_moy_pct"] = round(4 * avance)
    m["humidite_piste_min_pct"] = round(2 * avance)
    m["humidite_piste_max_pct"] = round(7 * avance)
    m["temp_piste_c"] = round(m["temp_piste_c"] - 4 * avance, 1)
    if m.get("previsions"):
        m["previsions"][1].update({"ciel": "pluie", "risque_pluie_pct": 80})


def _crevaison(etat, sim, avance):
    """Choc à l'avant : crevaison avant gauche, aéro abîmée."""
    d = etat["degats"]
    d["crevaisons"] = ["AVG"]
    d["carrosserie"] = {"avant": 2, "gauche": 1}
    d["aero_degats_pct"] = 15
    d["reparation_estimee_s"] = 25.0
    d["dernier_choc_temps_s"] = round(sim.et - 20, 1)
    d["dernier_choc_force"] = 3


# ---------------------------------------------------------------------- les préparations
def _energie_basse(sim):
    sim.moi.ve = 9.0  # environ 1 tour d'énergie
    sim.moi.carbu = min(sim.moi.carbu, 14.0)


def _fcy(sim):
    sim.fcy_jusqua = sim.et + 240


def _bagarre(sim):
    """La Porsche 963 #5 colle le pilote : 30 mètres derrière, environ 4 dixièmes."""
    rival = next(v for v in sim.voitures if v.nom.startswith("Porsche 963 #5"))
    rival.c = sim.moi.c - 30
    rival.tours = sim.moi.tours


SCENARIOS = {
    "course": {
        "titre": "Course normale, 35 minutes, P7 en Hypercar, tout va bien",
        "graine": 4, "minutes": 10,
    },
    "fin_de_relais": {
        "titre": "Énergie presque vide : il faut rentrer très vite",
        "graine": 4, "minutes": 10, "preparer": _energie_basse, "apres_s": 15,
    },
    "pluie": {
        "titre": "La pluie arrive : humidité à 4 %, juste sous le seuil des pneus pluie",
        "graine": 5, "minutes": 6, "retouche": _pluie, "apres_s": 240,
    },
    "fcy": {
        "titre": "Full course yellow en cours, fenêtre d'arrêt ouverte",
        "graine": 4, "minutes": 10, "preparer": _fcy, "apres_s": 30,
    },
    "crevaison": {
        "titre": "Choc et crevaison avant gauche, aéro abîmée",
        "graine": 6, "minutes": 8, "retouche": _crevaison, "apres_s": 20,
    },
    "bagarre": {
        "titre": "Bagarre : la Porsche 963 #5 est collée derrière",
        "graine": 4, "minutes": 10, "preparer": _bagarre, "apres_s": 8,
    },
    "debut": {
        "titre": "Début de course : 4 minutes seulement, presque pas d'historique",
        "graine": 9, "minutes": 0, "debut_s": 4 * 60,
    },
}

_cache = {}


def construire(nom):
    """Le suivi de course (comme en vrai) pour ce scénario, et les annonces radio qu'il a produites."""
    if nom in _cache:
        return _cache[nom]
    s = SCENARIOS[nom]
    sim = SimulateurCourse(graine=s["graine"], debut_s=s.get("debut_s", 25 * 60))
    suivi = SuiviCourse(sim)
    sim.avance_rapide(suivi.ingerer)
    annonces = []

    def ramasser():
        while True:
            a = suivi.prendre_alerte(3, details=True)
            if not a:
                break
            annonces.append(a if not isinstance(a, str) else (2, "", a))

    ramasser()
    annonces.clear()  # celles du départ rejoué en accéléré ne seraient pas dites
    _rouler(sim, suivi, s["minutes"] * 60)
    ramasser()
    if s.get("preparer"):
        s["preparer"](sim)
    if s.get("apres_s"):
        _rouler(sim, suivi, s["apres_s"], s.get("retouche"))
        ramasser()
    for _, _, texte in annonces[-3:]:  # comme la radio : ce qui a été dit passe dans « DÉJÀ ANNONCÉ »
        suivi.noter_annonce(texte)
    _cache[nom] = (suivi, annonces)
    return suivi, annonces
