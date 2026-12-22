"""Banc des DÉGÂTS : après un accident, vaut-il mieux suivre l'analyse de force majeure ou une règle toute faite ?

Mêmes courses et mêmes hasards que banc/courses.py, avec en plus un accident du pilote : une perte par tour et une
durée de réparation tirées au sort, que l'appli ne connaît pas d'avance (elle mesure la perte, le jeu donne la
réparation). Quatre conduites sont comparées ; la seule différence entre elles est quand on répare :
  analyse  : telemetrie/force_majeure.py, suivie à la lettre ;
  tout_de_suite : rentrer réparer au premier passage ;
  arret_prevu   : réparer à l'arrêt suivant du plan de course ;
  jamais        : finir la course abîmé.
Aucun appel à une IA. La perte est supposée constante par tour ; dans LMU elle dépend du circuit et des virages.

    python -m banc.degats --graines 1-20
"""

import argparse
import json
import random
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from banc import courses  # noqa: E402
from telemetrie import plan_course  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402

CONDUITES = ("analyse", "tout_de_suite", "arret_prevu", "jamais")


class CourseAccidentee(courses.CourseJugee):
    def __init__(self, graine):
        super().__init__(graine)
        self.m["duree_s"] = min(self.m["duree_s"], 3 * 3600)
        r = random.Random(f"accident-{graine}")
        self.accident_a = self.m["duree_s"] * r.uniform(0.2, 0.85)
        self.perte_vraie, self.duree_reparation = r.choice([0.0, r.uniform(0.2, 1.5), r.uniform(1.5, 6), r.uniform(6, 12)]), r.uniform(15, 120)
        self.reparer, self.perte_mesuree, self.repare_au_tour = False, None, None

    def _pas(self, dt):
        if self.accident_a is not None and self.et >= self.accident_a and not self.moi.aux_stands:
            self.accident_a = None
            self.accident(20, self.perte_vraie, self.duree_reparation)
        super()._pas(dt)

    def _fin_tour(self, v, t_tour):
        garde = dict(self.carrosserie), self.aero
        super()._fin_tour(v, t_tour)
        if v.joueur and garde[1] >= 20:       # CourseJugee efface les petits contacts, pas notre accident
            self.carrosserie, self.aero = garde

    def _duree_arret(self, v):
        return super()._duree_arret(v) + (self._reparation() if v.joueur and self.reparer and self.aero else 0.0)

    def _ravitailler(self, v):
        super()._ravitailler(v)
        if v.joueur and self.reparer and self.aero:
            self.carrosserie, self.aero, self.perte_degats_s, self.reparation_s = {}, 0, 0.0, None
            self.repare_au_tour, self.reparer = v.tours, False


def politique(course, conduite):
    def f(suivi, etat):
        c = courses.plan(suivi, etat)
        if not course.aero:
            return c
        u = suivi.urgence
        course.perte_mesuree = u.perte_par_tour if u.perte_par_tour is not None else course.perte_mesuree
        d = u.calculer()
        if conduite == "analyse":
            course.reparer = bool(d.get("reparer"))
            if c is None and u.perte_par_tour is not None and d.get("choix") == "maintenant" and d["reparer"]:
                a = d["plan"]["arret"]
                return {"tours": 99 if a["plein"] else a["remettre_tours"], "pneus": a["pneus"]}
        elif conduite == "arret_prevu":
            course.reparer = True
        elif conduite == "tout_de_suite":
            course.reparer = True
            if c is None:
                a = (plan_course.analyse(suivi) or {}).get("arret") or {"plein": True, "pneus": True}
                return {"tours": 99 if a["plein"] else a["remettre_tours"], "pneus": a["pneus"]}
        return c
    return f


def courir(x):
    graine, conduite = x
    c = CourseAccidentee(graine)
    c.suivi = suivi = SuiviCourse(c)
    c.politique = politique(c, conduite)
    i = 0
    while c.moi.id not in c.arrivees and c.et < c.m["duree_s"] + 1500:
        c._pas(courses.PAS_S)
        i += 1
        if i % courses.LECTURE_TOUS_LES == 0:
            suivi.ingerer(c.lire())
    return {"graine": graine, "strategie": conduite, "passages": c.passages, "place": 0, "pannes": c.pannes,
            "perte_vraie": c.perte_vraie, "perte_mesuree": c.perte_mesuree, "reparation": c.duree_reparation,
            "repare_au_tour": c.repare_au_tour, "erreur": suivi.urgence.erreur}


def main():
    p = argparse.ArgumentParser(description="Compare les façons de gérer un dégât (aucun appel IA).")
    p.add_argument("--graines", default="1-20")
    p.add_argument("--sortie")
    p.add_argument("--processus", type=int, default=4)
    a = p.parse_args()
    d, f = (a.graines.split("-") + [a.graines])[:2]
    with ProcessPoolExecutor(a.processus) as ex:
        res = list(ex.map(courir, [(g, n) for g in range(int(d), int(f) + 1) for n in CONDUITES]))
    if a.sortie:
        Path(a.sortie).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    erreurs = {r["erreur"] for r in res if r["erreur"]}
    print("erreurs :", erreurs or "aucune", "| pannes :", {n: sum(r["pannes"] for r in res if r["strategie"] == n) for n in CONDUITES})
    m = [r["perte_mesuree"] - r["perte_vraie"] for r in res if r["strategie"] == "jamais" and r["perte_mesuree"] is not None]
    if m:
        print(f"perte mesurée moins perte vraie : biais {statistics.fmean(m):+.2f} s, erreur médiane "
              f"{statistics.median(map(abs, m)):.2f} s par tour ({len(m)} courses)")
    for n in CONDUITES[1:]:
        c = courses.comparer(res, n, "analyse")
        print(f"analyse contre {n:14s} ({c['courses']} courses) : {c['gain_s'][0]:+.1f} s [{c['gain_s'][1]:+.1f} ; {c['gain_s'][2]:+.1f}], "
              f"médiane {c['gain_median_s']:+.1f} s, mieux/égal/moins bien {c['mieux']}/{c['egal']}/{c['moins_bien']}, pire {c['pire_s']:+.0f} s")


if __name__ == "__main__":
    main()
