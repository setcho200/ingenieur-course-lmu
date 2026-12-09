"""Mesure la consommation de l'analyse continue (veille) sur la fausse course, pour chaque niveau.

Lancement : python outils/mesure_veille.py [minutes]
Aucun appel à Claude : un faux ingénieur répond « RAS » et on compte les jetons envoyés
(estimation : 3,2 caractères par jeton). Sert à remplir MESURES dans ingenieur/veille.py.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur.simulateur import SimulateurCourse  # noqa: E402
from ingenieur.veille import CONSIGNES_VEILLE, NIVEAUX, Veille, estimer_jetons  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402


class FauxIngenieur:
    consignes = CONSIGNES_VEILLE

    def __init__(self):
        self.echanges = []

    def repondre(self, question, texte, au_fil=None):
        rappel = "".join(f"{q}{r}" for q, r in self.echanges[-3:])
        self.dernier_usage = {"input_tokens": estimer_jetons(self.consignes + texte + rappel + question),
                              "output_tokens": 15}
        self.echanges.append((question, "2|La Toyota 7 revient de 4 dixièmes par tour."))
        return "RAS"


def mesurer(niveau, minutes=30, graine=4):
    sim = SimulateurCourse(graine=graine)
    suivi = SuiviCourse(sim)
    sim.avance_rapide(suivi.ingerer)
    v = Veille(suivi, FauxIngenieur(), niveau)
    p = NIVEAUX[niveau]
    pas = 0.1
    depuis = p["intervalle_s"]
    for _ in range(int(minutes * 60 / pas)):
        sim._pas(pas)
        suivi.ingerer(sim.lire(avancer=False))
        depuis += pas
        if depuis >= p["intervalle_s"]:
            depuis = 0
            v.tour_de_veille(p)
    jetons = v.jetons_entree + v.jetons_sortie
    return {"appels_par_heure": round(v.appels * 60 / minutes),
            "jetons_par_appel": round(jetons / v.appels) if v.appels else 0,
            "sans_changement": v.sans_changement}


if __name__ == "__main__":
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 30
    for n in ("eco", "normal", "intense"):
        print(n, mesurer(n, minutes))
