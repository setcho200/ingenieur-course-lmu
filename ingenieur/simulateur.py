"""Simulateur de télémétrie pour Le Mans Ultimate.

En attendant le vrai lecteur de télémétrie (mémoire partagée de LMU), ce module
fabrique des données de course plausibles qui évoluent avec le temps.
Plus tard, on remplacera ce fichier par un lecteur qui renvoie le même format
de dictionnaire : le reste du programme n'aura pas besoin de changer.

HYPOTHÈSES (à valider) : voiture Hypercar, course de 6 h au Mans,
réservoir de 90 L, ~3 min 30 s au tour.
"""

import random
import time

ROUES = ("AVG", "AVD", "ARG", "ARD")  # avant gauche, avant droit, arrière gauche, arrière droit


class SimulateurCourse:
    def __init__(self, acceleration=10.0, graine=None):
        """acceleration : 10.0 veut dire qu'une seconde réelle = 10 secondes de course."""
        self.rng = random.Random(graine)
        self.acceleration = acceleration
        self.debut_reel = time.monotonic()
        self.dernier_calcul = 0.0  # secondes de course déjà simulées

        self.circuit = "Circuit des 24 Heures du Mans"
        self.voiture = "Hypercar #50"
        self.duree_course_s = 6 * 3600
        self.tour_ref_s = 210.0  # 3:30.000
        self.conso_par_tour_l = 6.2
        self.reservoir_l = 90.0

        self.tour = 1
        self.temps_dans_tour = 0.0
        self.tours = []  # temps des tours terminés (s)
        self.carburant_l = 88.0
        self.usure = {r: 100.0 for r in ROUES}  # % de gomme restante
        self.pneus_tours = 0
        self.position = 7
        self.ecart_devant_s = 2.4
        self.ecart_derriere_s = 1.8
        self.temp_piste = 31.0
        self.temp_air = 22.0
        self.pluie = 0.0  # 0 = sec, 1 = déluge
        self.drapeau = "vert"
        self.drapeau_jusqua = 0.0

    # ---------------------------------------------------------------- évolution
    def _avancer(self):
        maintenant = (time.monotonic() - self.debut_reel) * self.acceleration
        while self.dernier_calcul < maintenant:
            pas = min(1.0, maintenant - self.dernier_calcul)
            self._pas(pas)
            self.dernier_calcul += pas

    def _pas(self, dt):
        self.temps_dans_tour += dt
        self.carburant_l = max(0.0, self.carburant_l - self.conso_par_tour_l * dt / self.tour_ref_s)
        for r in ROUES:
            facteur = 1.25 if r in ("AVG", "ARG") else 1.0  # Le Mans tourne surtout à droite : gauche plus sollicité
            self.usure[r] = max(0.0, self.usure[r] - 0.9 * facteur * dt / self.tour_ref_s)
        # météo et piste qui dérivent doucement
        self.temp_piste += self.rng.uniform(-0.01, 0.008) * dt
        self.pluie = min(1.0, max(0.0, self.pluie + self.rng.uniform(-0.0004, 0.0005) * dt))
        if self.drapeau != "vert" and self.dernier_calcul > self.drapeau_jusqua:
            self.drapeau = "vert"
        if self.temps_dans_tour >= self._temps_tour_actuel():
            self._fin_de_tour()

    def _temps_tour_actuel(self):
        perte_pneus = (100 - min(self.usure.values())) * 0.04
        perte_pluie = self.pluie * 25
        gain_carburant = (self.reservoir_l - self.carburant_l) * 0.03
        return self.tour_ref_s + perte_pneus + perte_pluie - gain_carburant

    def _fin_de_tour(self):
        temps = self._temps_tour_actuel() + self.rng.uniform(-0.6, 0.9)
        self.tours.append(round(temps, 3))
        self.tour += 1
        self.pneus_tours += 1
        self.temps_dans_tour = 0.0
        self.ecart_devant_s = max(0.1, self.ecart_devant_s + self.rng.uniform(-0.5, 0.5))
        self.ecart_derriere_s = max(0.1, self.ecart_derriere_s + self.rng.uniform(-0.5, 0.5))
        if self.ecart_devant_s < 0.3 and self.rng.random() < 0.5:
            self.position = max(1, self.position - 1)
            self.ecart_devant_s, self.ecart_derriere_s = 1.5, 0.3
        if self.rng.random() < 0.04:
            self.drapeau = "jaune (secteur 2)"
            self.drapeau_jusqua = self.dernier_calcul + 60

    # ------------------------------------------------------------------ lecture
    def lire_etat(self):
        """Renvoie un instantané de la course sous forme de dictionnaire."""
        self._avancer()
        temps_course = self.dernier_calcul
        pneus = {}
        for r in ROUES:
            charge = 1.1 if r.startswith("AV") else 1.0
            pneus[r] = {
                "usure_pct_restant": round(self.usure[r], 1),
                "temp_c": round(85 + charge * 8 + self.rng.uniform(-3, 3) - self.pluie * 20, 1),
                "pression_kpa": round(172 + self.rng.uniform(-2, 2), 1),
            }
        conso = self.conso_par_tour_l
        return {
            "source": "SIMULATION",
            "circuit": self.circuit,
            "voiture": self.voiture,
            "drapeau": self.drapeau,
            "temps_course_ecoule": _format_duree(temps_course),
            "temps_course_restant": _format_duree(max(0, self.duree_course_s - temps_course)),
            "tour_actuel": self.tour,
            "position": self.position,
            "ecart_voiture_devant_s": round(self.ecart_devant_s, 1),
            "ecart_voiture_derriere_s": round(self.ecart_derriere_s, 1),
            "dernier_tour": _format_tour(self.tours[-1]) if self.tours else None,
            "meilleur_tour": _format_tour(min(self.tours)) if self.tours else None,
            "cinq_derniers_tours": [_format_tour(t) for t in self.tours[-5:]],
            "carburant_l": round(self.carburant_l, 1),
            "conso_moyenne_l_par_tour": conso,
            "tours_restants_carburant": round(self.carburant_l / conso, 1),
            "pneus": pneus,
            "tours_sur_ces_pneus": self.pneus_tours,
            "meteo": {
                "temp_air_c": round(self.temp_air, 1),
                "temp_piste_c": round(self.temp_piste, 1),
                "pluie_0_a_1": round(self.pluie, 2),
            },
        }


def _format_tour(secondes):
    m, s = divmod(secondes, 60)
    return f"{int(m)}:{s:06.3f}"


def _format_duree(secondes):
    h, reste = divmod(int(secondes), 3600)
    m, s = divmod(reste, 60)
    return f"{h}h{m:02d}m{s:02d}s"


if __name__ == "__main__":
    import json
    sim = SimulateurCourse(acceleration=200)
    time.sleep(3)
    print(json.dumps(sim.lire_etat(), indent=2, ensure_ascii=False))
