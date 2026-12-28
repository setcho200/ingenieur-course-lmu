"""Banc des ESSAIS : est-ce que rouler en essais avec l'appli rend le stratège meilleur en course ?

Pour chaque graine, le pilote roule 90 minutes d'essais (relais complets, un arrêt) dans le même monde que la course,
puis la course est courue deux fois avec les mêmes hasards : sans mémoire, puis avec la mémoire de ces essais.
En essais il ne consomme et n'use pas tout à fait comme en course : quelques pour cent tirés au sort.
On compare ce que l'appli croit au tout début de la course avec ce qui s'est vraiment passé, puis le temps à l'arrivée.
Aucun appel à une IA. Pas de trafic ni de pluie : cela ne remplace pas une vraie course dans LMU.

    python -m banc.essais --graines 1-8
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
from telemetrie.memoire_longue import MemoireLongue  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402

DUREE_ESSAIS_S = 90 * 60


class SessionEssais(courses.CourseJugee):
    """Mêmes paramètres cachés que la course, autres hasards, pas de full course yellow."""

    def __init__(self, graine):
        super().__init__(graine)
        r = random.Random(f"essais-{graine}")
        self.m = {**self.m, "duree_s": DUREE_ESSAIS_S, "usure": self.m["usure"] * r.uniform(0.92, 1.08)}
        self.fcy = []
        ecart = r.uniform(0.97, 1.03)
        self.moi.conso_l *= ecart
        self.moi.conso_ve *= ecart
        self._hasard = {v.id: random.Random(f"essais-{graine}-{v.id}") for v in self.voitures}

    def lire(self, avancer=True):
        e = super().lire(avancer)
        e["session"].update(type="essais 1", est_course=False)
        return e


def rouler_essais(graine):
    """La mémoire de l'appli après les essais."""
    c = SessionEssais(graine)
    memoire = MemoireLongue(":memory:")
    c.suivi = suivi = SuiviCourse(c, memoire=memoire)
    c.politique = lambda s, e: ({"tours": 99, "pneus": True}
                                if (s.analyse_carburant().get("tours_restants") or 9) <= 1.6 else None)
    i = 0
    while c.et < DUREE_ESSAIS_S:
        c._pas(courses.PAS_S)
        i += 1
        if i % courses.LECTURE_TOUS_LES == 0:
            suivi.ingerer(c.lire())
    return memoire


def _travail(x):
    graine, avec = x
    vu = {}

    def observer(suivi):
        """Ce que l'appli croit à la fin du premier tour et au départ."""
        j = suivi.dernier["joueur"]
        for nom, quand in (("depart", j["tours_completes"] == 0 and j["distance_tour_m"] > 200),
                           ("tour_2", j["tours_completes"] == 1 and j["distance_tour_m"] > 1000)):
            if quand and nom not in vu:
                st, pn = suivi.analyse_strategie(), suivi.analyse_pneus()
                cout, plan = plan_course.cout_arret(suivi), plan_course.analyse(suivi)
                vu[nom] = {"relais": st.get("tours_par_relais_plein"), "arrets": len(plan["arrets"]) if plan else None,
                           "usure": max((r["usure_par_tour"] or 0 for r in pn["roues"].values()), default=0) or None,
                           "arret_s": cout["fixe_s"] + cout["plein_s"] + cout["pneus_s"]}
        if j["tours_completes"] >= 12 and "vrai" not in vu:
            st = suivi.analyse_strategie()
            usures = [max(t["usure_pct"].values()) for t in suivi.tours_joueur if t.get("usure_pct") and not t["sortie_stands"]]
            vu["vrai"] = {"relais": st.get("tours_par_relais_plein"), "usure": statistics.median(usures)}

    res = courses.courir(graine, "plan", memoire=rouler_essais(graine) if avec else None, observer=observer)
    m = res["monde"]
    vu["vrai"].update(arrets=len(res["arrets"]), arret_s=m["arret_fixe_s"] + m["plein_s"] + m["pneus_s"])
    return {**res, "strategie": "avec essais" if avec else "sans essais", "vu": vu}


def resume(res):
    noms = ("sans essais", "avec essais")
    for quand in ("depart", "tour_2"):
        for nom in noms:
            morceaux = []
            for cle, titre in (("relais", "tours par relais"), ("usure", "usure par tour"), ("arret_s", "durée d'un arrêt"),
                               ("arrets", "nombre d'arrêts")):
                x = [(r["vu"].get(quand, {}).get(cle), r["vu"]["vrai"][cle]) for r in res if r["strategie"] == nom]
                ok = [(a, b) for a, b in x if a is not None]
                if not ok:
                    morceaux.append(f"{titre} inconnu")
                elif cle == "arrets":
                    morceaux.append(f"{titre} juste {sum(a == b for a, b in ok)}/{len(x)}")
                else:
                    morceaux.append(f"{titre} faux de {statistics.fmean(abs(a / b - 1) for a, b in ok):.0%} ({len(ok)}/{len(x)} connus)")
            print(f"{quand:7s} {nom} : " + ", ".join(morceaux))
    courses.resume(res, noms)


def main():
    p = argparse.ArgumentParser(description="Mesure ce que les essais apportent à la course (aucun appel IA).")
    p.add_argument("--graines", default="1-8")
    p.add_argument("--sortie")
    p.add_argument("--processus", type=int, default=4)
    a = p.parse_args()
    d, f = (a.graines.split("-") * 2)[:2]
    with ProcessPoolExecutor(a.processus) as ex:
        res = list(ex.map(_travail, [(g, avec) for g in range(int(d), int(f) + 1) for avec in (False, True)]))
    if a.sortie:
        Path(a.sortie).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    resume(res)


if __name__ == "__main__":
    main()
