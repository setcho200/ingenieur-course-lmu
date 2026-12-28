"""Banc de COURSES : juger le stratège sur le résultat de la course, pas sur ses phrases.

Une course complète est simulée deux fois (ou plus) avec EXACTEMENT les mêmes hasards : mêmes rivaux, mêmes
full course yellow à la même seconde, mêmes conditions. Seule change la stratégie suivie par le pilote, qui
obéit au stratège à la lettre. On compare le temps et la place à l'arrivée. Aucun appel à une IA.

Règles pour que la mesure soit honnête :
  - le stratège ne voit que ce que l'appli verrait (le suivi de course) : jamais les paramètres du monde ;
  - chaque graine tire un « monde » différent (durée, conso, durée des arrêts, usure, fréquence des FCY) ;
  - les graines de RÉGLAGE servent à mettre au point, les graines de CONTRÔLE ne servent qu'à la mesure finale ;
  - les rivaux savent compter : ils remettent juste ce qu'il faut au dernier arrêt et profitent parfois d'un FCY.

Limites : pas de bagarre en piste ni de trafic, pas de pluie. La valeur en secondes dépend de ce simulateur ;
elle ne remplace pas une vraie course dans LMU.

    python -m banc.courses --graines 1-40 --strategies plan --avec anciens.json
"""

import argparse
import json
import math
import random
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ingenieur import simulateur as sim_mod  # noqa: E402
from ingenieur.simulateur import ENTREE_STANDS, LONGUEUR, ROUES, SORTIE_STANDS, SimulateurCourse  # noqa: E402
from telemetrie import plan_course, strategie  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402

PAS_S = 0.5
LECTURE_TOUS_LES = 2              # une lecture de télémétrie par seconde
POINT_DECISION_M = ENTREE_STANDS - 800   # le pilote reçoit la consigne ici, une fois par tour
VITESSE_PANNE = 60.0              # panne sèche : la voiture se traîne
ESSENCE_RIVAUX_VISIBLE = True     # False : comme dans le jeu en GT3, seule l'énergie des rivaux est connue
PENALITE_ENERGIE_S = 100.0        # énergie virtuelle à zéro : stop-and-go de 100 s (règle LMU)
GRAINES_REGLAGE = range(1, 1000)
GRAINES_CONTROLE = range(5000, 6000)


def monde(graine):
    """Les paramètres cachés d'une course. Le stratège doit les mesurer, on ne les lui donne pas."""
    r = random.Random(f"monde-{graine}")
    return {
        "duree_s": r.choice([2, 3, 4, 6]) * 3600,
        "conso": r.uniform(0.85, 1.35),            # essence et énergie : relais de 10 à 16 tours
        "arret_fixe_s": r.uniform(4, 20),
        "plein_s": r.uniform(15, 45),              # durée d'un plein complet
        "pneus_s": r.uniform(5, 14),
        "usure": r.uniform(0.6, 1.6),
        "fcy_par_heure": r.choice([0.1, 0.25, 0.5, 0.8]),
        "place_depart": r.randint(1, 9),
        "rythme": r.uniform(-0.2, 1.0),            # secondes par tour : rarement le plus rapide du plateau
    }


class CourseJugee(SimulateurCourse):
    """Le simulateur de l'appli, avec des hasards fixés d'avance et un pilote qui obéit aux consignes."""

    def __init__(self, graine):
        self.m = m = monde(graine)
        super().__init__(graine=graine, debut_s=0)
        r = random.Random(f"evenements-{graine}")
        # Pas d'interaction entre classes dans ce simulateur : on ne garde que les Hypercar (2 fois plus vite)
        self.voitures = [v for v in self.voitures if v.classe == "Hypercar"]
        self.fcy = []                               # (début, fin), connus du simulateur seulement
        t = r.expovariate(m["fcy_par_heure"] / 3600)
        while t < m["duree_s"]:
            fin = t + r.uniform(150, 420)
            self.fcy.append((t, fin))
            t = fin + 300 + r.expovariate(m["fcy_par_heure"] / 3600)
        self._hasard = {v.id: random.Random(f"voiture-{graine}-{v.id}") for v in self.voitures}
        for v in self.voitures:
            v.conso_l *= m["conso"]
            if v.conso_ve:
                v.conso_ve *= m["conso"]
        self.moi.vitesses = [x * (1 - m["rythme"] / 210) for x in self._base_coach]
        # place au départ dans la classe
        hyper = sorted((v for v in self.voitures if v.classe == "Hypercar"), key=lambda v: -v.c)
        hyper.remove(self.moi)
        hyper.insert(m["place_depart"], self.moi)
        for i, v in enumerate(hyper):
            v.c = -i * 15.0
        self.politique = None
        self.suivi = None
        self.consigne = None                        # ce que le pilote a demandé pour l'arrêt en cours
        self.arrivees = {}
        self.fin_leader = None
        self.passages = []                          # temps de course à chaque passage du pilote sur la ligne
        self.pannes = 0
        self.penalite_s = 0.0
        self.journal = []

    def _mods_coach(self):
        return {}

    # ---------------------------------------------------------------- déroulement
    def _pas(self, dt):
        self.et += dt
        fcy = any(a <= self.et < b for a, b in self.fcy)
        self.fcy_jusqua = self.et + 1 if fcy else 0.0
        for v in self.voitures:
            if v.id not in self.arrivees:
                self._pas_voiture(v, dt, fcy)

    def _pas_voiture(self, v, dt, fcy):
        if v.joueur and self.penalite_s > 0:
            self.penalite_s -= dt
            return
        avant, usure = v.c, dict(v.usure)
        vide = v.carbu <= 0
        vitesses = v.vitesses
        if vide and not v.aux_stands:
            v.vitesses = [VITESSE_PANNE] * len(vitesses)
        super()._pas_voiture(v, dt, fcy)
        v.vitesses = vitesses
        for r in ROUES:                              # usure propre à ce monde
            if v.usure[r] < usure[r]:
                v.usure[r] = max(0.0, usure[r] - (usure[r] - v.usure[r]) * self.m["usure"])
        if v.joueur:
            if vide is False and v.carbu <= 0:
                self.pannes += 1
            if v.ve is not None and v.ve <= 0 and not v.aux_stands:
                self.pannes += 1
                self.penalite_s += PENALITE_ENERGIE_S
                v.ve = 5.0
            d0, d1 = avant % LONGUEUR, v.c % LONGUEUR
            if d0 < POINT_DECISION_M <= d1 and not v.aux_stands and self.politique:
                self.consigne = self.politique(self.suivi, self.lire(avancer=False))
                v.va_aux_stands = bool(self.consigne)

    def _fin_tour(self, v, t_tour):
        commun, self.rng = self.rng, self._hasard[v.id]
        voulu = v.va_aux_stands
        super()._fin_tour(v, t_tour)
        self.rng = commun
        if v.joueur:
            v.va_aux_stands = voulu
            self.carrosserie, self.aero = {}, 0      # pas de dégâts : on ne juge que la stratégie
            self.passages.append(self.et)
        else:
            v.va_aux_stands = v.va_aux_stands and self._tours_a_faire(v) > self._autonomie(v)
            h = self._hasard[v.id]
            chance = h.random()                      # toujours tiré : même hasard dans toutes les versions
            if any(a <= self.et < b for a, b in self.fcy) and self._autonomie(v) < 0.6 * self._relais(v) \
                    and self._tours_a_faire(v) > self._autonomie(v) and chance < 0.6:
                v.va_aux_stands = True
        if self.et >= self.m["duree_s"]:
            tete = max(self.voitures, key=lambda x: x.c)
            if self.fin_leader is None and v is tete:
                self.fin_leader = self.et
            if self.fin_leader is not None:
                self.arrivees[v.id] = (v.tours, self.et)

    # ---------------------------------------------------------------- arrêts
    @staticmethod
    def _autonomie(v):
        a = v.carbu / v.conso_l
        return min(a, v.ve / v.conso_ve) if v.ve is not None else a

    @staticmethod
    def _relais(v):
        a = v.reservoir / v.conso_l
        return min(a, 100 / v.conso_ve) if v.ve is not None else a

    def _tours_a_faire(self, v):
        t = sim_mod.TOUR_REF[v.classe]
        return max(0.0, self.m["duree_s"] - self.et) / t + 1.3

    def _preparer(self, v):
        """(tours d'autonomie visés, pneus) pour cet arrêt."""
        if v.joueur:
            c = self.consigne or {}
            return min(self._relais(v), self._autonomie(v) + max(0.0, c.get("tours", 99))), c.get("pneus", True)
        vise = min(self._relais(v), self._tours_a_faire(v) + 0.5)
        return max(vise, self._autonomie(v)), (v.relais_pneus >= 1 or min(v.usure.values()) < 82)

    def _duree_arret(self, v):
        if v.joueur and self.consigne is None:
            return self.m["arret_fixe_s"] + self.m["plein_s"] * (1 - self._autonomie(v) / self._relais(v))
        vise, pneus = self._preparer(v)
        part = max(0.0, vise - self._autonomie(v)) / self._relais(v)
        return self.m["arret_fixe_s"] + self.m["plein_s"] * part + (self.m["pneus_s"] if pneus else 0.0)

    def _ravitailler(self, v):
        vise, pneus = self._preparer(v)
        if v.joueur:
            self.journal.append({"tour": v.tours, "fcy": self.et < self.fcy_jusqua, "pneus": pneus,
                                 "avant": round(self._autonomie(v), 1), "apres": round(vise, 1)})
        v.carbu = max(v.carbu, min(v.reservoir, vise * v.conso_l))
        if v.ve is not None:
            v.ve = max(v.ve, min(100.0, vise * v.conso_ve))
        if pneus:
            v.usure = {r: 100.0 for r in ROUES}
            v.relais_pneus, v.tours_pneus = 0, 0
        else:
            v.relais_pneus += 1
        v.arrets += 1
        v.arret_restant = 0.0
        if v.joueur:
            self.consigne = None

    def lire(self, avancer=True):
        e = super().lire(avancer=False)
        e["session"]["temps_restant_s"] = max(0.0, self.m["duree_s"] - self.et)
        e["session"]["phase"] = "drapeau vert"
        if not ESSENCE_RIVAUX_VISIBLE:
            for l in e["classement"]:
                if not l["est_joueur"]:
                    l["carburant_pct"] = 0.0
                    l.pop("litres", None)
                    l.pop("capacite_l", None)
        return e


# ====================================================================== stratégies
def _bilan(suivi, etat):
    suivi.ingerer(etat)
    return suivi.analyse_strategie(), suivi.analyse_carburant()


def actuel(suivi, etat):
    """L'appli v0.9.4, suivie à la lettre : « Box ce tour » (alerte à 1,2 tour), conseil FCY, conseil pneus,
    quantité « pour finir » au dernier arrêt."""
    st, cb = _bilan(suivi, etat)
    if cb.get("tours_restants") is None or not st.get("arrets_necessaires"):
        return None
    sa = strategie.analyse(suivi)
    box = cb["tours_restants"] <= 1.2 or (sa["fcy"].get("conseil") or "").startswith("box")
    return _consigne_actuelle(st, cb, sa) if box else None


def actuel_options(suivi, etat):
    """L'appli v0.9.4, en suivant la meilleure ligne « et si arrêt au tour N » de ses calculs."""
    st, cb = _bilan(suivi, etat)
    if cb.get("tours_restants") is None or not st.get("arrets_necessaires"):
        return None
    sa = strategie.analyse(suivi)
    box = cb["tours_restants"] <= 1.2 or (sa["fcy"].get("conseil") or "").startswith("box")
    options = [o for o in sa.get("options_arret") or [] if not o["panne_seche"]]
    if options:
        mieux = min(options, key=lambda o: (o["position_classe_projetee"], o["temps_restant_projete_s"]))
        box = box or mieux["tour"] <= etat["joueur"]["tours_completes"] + 1
    return _consigne_actuelle(st, cb, sa) if box else None


def _consigne_actuelle(st, cb, sa):
    tours = 99
    if st["arrets_necessaires"] == 1:
        besoins = []
        if st.get("essence_a_mettre_pour_finir_l") and cb.get("conso_moy"):
            besoins.append(st["essence_a_mettre_pour_finir_l"] / cb["conso_moy"])
        if st.get("energie_a_mettre_pour_finir_pct") and cb.get("conso_ve_moy"):
            besoins.append(st["energie_a_mettre_pour_finir_pct"] / cb["conso_ve_moy"])
        tours = max(besoins) if besoins else 99
    garder = (sa.get("doubler_pneus") or {}).get("conseil", "").startswith("doubler")
    return {"tours": tours, "pneus": not garder}


def plan(suivi, etat):
    """Le plan de course (telemetrie/plan_course.py), suivi à la lettre."""
    st, cb = _bilan(suivi, etat)
    p = plan_course.analyse(suivi)
    suivi.source.moi.economie = p.get("economie_pct", 0.0) / 200    # le pilote lève le pied comme demandé
    if not p:                       # pas encore de mesure : la règle de sécurité de l'appli
        return {"tours": 99, "pneus": True} if (cb.get("tours_restants") or 9) <= 1.2 else None
    return {"tours": 99 if p["plein"] else p["remettre_tours"], "pneus": p["pneus"]} if p["box"] else None


def actuel_eco(suivi, etat):
    """« actuel », et le pilote lève le pied quand l'appli juge « un arrêt de moins » facile ou jouable."""
    c = actuel(suivi, etat)
    st = suivi.analyse_strategie()
    pct = st.get("un_arret_de_moins_economie_pct")
    ok = st.get("un_arret_de_moins_avis") in ("facile", "jouable en lift and coast")
    suivi.source.moi.economie = max(0.0, pct) / 200 if ok else 0.0
    return c


STRATEGIES = {"actuel_eco": actuel_eco, "plan": plan, "actuel": actuel, "actuel_options": actuel_options}


# ====================================================================== une course, une série
def courir(graine, nom, energie_seule=False, memoire=None, observer=None):
    """memoire : ce que les essais ont appris (banc/essais.py) ; observer(suivi) : appelé à chaque lecture."""
    global ESSENCE_RIVAUX_VISIBLE
    ESSENCE_RIVAUX_VISIBLE = not energie_seule
    c = CourseJugee(graine)
    c.suivi = suivi = SuiviCourse(c, memoire=memoire)
    c.politique = STRATEGIES[nom]
    previsions = []
    i = 0
    while c.moi.id not in c.arrivees and c.et < c.m["duree_s"] + 1500:
        c._pas(PAS_S)
        i += 1
        if i % LECTURE_TOUS_LES == 0:
            tours = c.moi.tours
            suivi.ingerer(c.lire())
            if observer:
                observer(suivi)
            if tours >= 5 and tours % 5 == 0 and (not previsions or previsions[-1][0] != tours):
                previsions.append((tours, suivi.analyse_strategie().get("tour_arrivee")))
    while len(c.arrivees) < len(c.voitures) and c.et < c.m["duree_s"] + 1500:
        c._pas(PAS_S)
    classe = [v for v in c.voitures if v.classe == "Hypercar"]
    ordre = sorted(classe, key=lambda v: (-c.arrivees.get(v.id, (0, 9e9))[0], c.arrivees.get(v.id, (0, 9e9))[1]))
    return {"graine": graine, "strategie": nom, "place": ordre.index(c.moi) + 1, "tours": c.moi.tours,
            "passages": c.passages, "pannes": c.pannes, "arrets": c.journal, "monde": c.m, "nb_fcy": len(c.fcy),
            "erreurs_tour_arrivee": [p - c.moi.tours for _, p in previsions if p]}


def _travail(x):
    return courir(*x)


def gain_s(a, b):
    """Secondes gagnées par b sur a, mesurées au même passage sur la ligne (le dernier commun aux deux)."""
    n = min(len(a["passages"]), len(b["passages"]))
    return a["passages"][n - 1] - b["passages"][n - 1]


def ic95(x):
    """Moyenne et intervalle à 95 % par rééchantillonnage (sans hypothèse de forme)."""
    r = random.Random(0)
    m = sorted(statistics.fmean(r.choices(x, k=len(x))) for _ in range(4000))
    return statistics.fmean(x), m[100], m[3899]


def comparer(res, ref, nouveau):
    A = {r["graine"]: r for r in res if r["strategie"] == ref}
    B = {r["graine"]: r for r in res if r["strategie"] == nouveau}
    g = sorted(set(A) & set(B))
    gains = [gain_s(A[k], B[k]) for k in g]
    places = [A[k]["place"] - B[k]["place"] for k in g]
    return {"courses": len(g), "gain_s": ic95(gains), "gain_median_s": statistics.median(gains),
            "places": ic95(places), "mieux": sum(x > 1 for x in gains), "egal": sum(abs(x) <= 1 for x in gains),
            "moins_bien": sum(x < -1 for x in gains), "pire_s": min(gains), "gains": dict(zip(g, gains)),
            "places_par_course": dict(zip(g, places)),
            "pannes": (sum(A[k]["pannes"] for k in g), sum(B[k]["pannes"] for k in g))}


def resume(res, noms):
    for n in noms:
        x = [r for r in res if r["strategie"] == n]
        err = [abs(e) for r in x for e in r["erreurs_tour_arrivee"]]
        print(f"{n:16s} place moyenne {statistics.fmean(r['place'] for r in x):.2f} | arrêts "
              f"{statistics.fmean(len(r['arrets']) for r in x):.2f} | pannes {sum(r['pannes'] for r in x)} | "
              f"tour d'arrivée prévu faux de {statistics.fmean(err):.2f} tour en moyenne, juste {sum(e == 0 for e in err) / len(err):.0%}")
    for n in noms[1:]:
        c = comparer(res, noms[0], n)
        print(f"{n} contre {noms[0]} ({c['courses']} courses) : {c['gain_s'][0]:+.1f} s [{c['gain_s'][1]:+.1f} ; "
              f"{c['gain_s'][2]:+.1f}], médiane {c['gain_median_s']:+.1f} s, places {c['places'][0]:+.2f} "
              f"[{c['places'][1]:+.2f} ; {c['places'][2]:+.2f}], mieux/égal/moins bien "
              f"{c['mieux']}/{c['egal']}/{c['moins_bien']}, pire course {c['pire_s']:+.0f} s")


def main():
    p = argparse.ArgumentParser(description="Juge le stratège sur des courses complètes (aucun appel IA).")
    p.add_argument("--graines", default="1-20")
    p.add_argument("--strategies", default="actuel,actuel_options")
    p.add_argument("--avec", help="résultats déjà enregistrés (ex. ceux d'une ancienne version), pour comparer")
    p.add_argument("--sortie")
    p.add_argument("--energie-seule", action="store_true", help="cache l'essence des rivaux (seule l'énergie est vue)")
    p.add_argument("--processus", type=int, default=4)
    a = p.parse_args()
    d, f = (a.graines.split("-") + [a.graines])[:2]
    noms = a.strategies.split(",")
    taches = [(g, n, a.energie_seule) for g in range(int(d), int(f) + 1) for n in noms]
    with ProcessPoolExecutor(a.processus) as ex:
        res = list(ex.map(_travail, taches))
    if a.sortie:
        Path(a.sortie).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    if a.avec:
        anciens = json.loads(Path(a.avec).read_text(encoding="utf-8"))
        noms = sorted({r["strategie"] for r in anciens}) + noms
        res = [r for r in anciens if int(d) <= r["graine"] <= int(f)] + res
    resume(res, noms)


if __name__ == "__main__":
    main()
