"""Fausse course RÉALISTE, pour tester l'ingénieur sans lancer le jeu.

Elle renvoie exactement le même format que le vrai lecteur LMU (telemetrie/lecteur_lmu.py) :
le suivi de course, les analyses et l'IA ne voient pas la différence.

Ce qui est simulé (en TEMPS RÉEL : 1 seconde = 1 seconde de course) :
  - un circuit type Le Mans (13,6 km) avec ses virages et lignes droites : chaque voiture a
    une vitesse qui dépend de l'endroit du tour, et ses points forts / faibles par virage ;
  - 22 voitures en 3 classes (Hypercar, LMP2, LMGT3), chacune avec son rythme, sa régularité,
    sa conso, ses arrêts aux stands ;
  - ta voiture (Hypercar) : essence + énergie virtuelle, usure et températures des pneus,
    freins, arrêts automatiques quand l'énergie est presque vide (pneus changés un arrêt sur deux),
    petits contacts rares ;
  - drapeaux jaunes de temps en temps, full course yellow rare, météo qui évolue lentement.

Au lancement, le début de course (25 min) est rejoué en accéléré : l'ingénieur a déjà
un historique de tours, de conso et d'écarts, comme en vraie course.
"""

import math
import random
import time

ROUES = ("AVG", "AVD", "ARG", "ARD")
LONGUEUR = 13626.0
FIN_S1, FIN_S2 = 4560.0, 9420.0
# (position en m, vitesse de passage en km/h) : virages d'un circuit type Le Mans
VIRAGES = [
    (650, 175), (1050, 95), (1500, 135), (2050, 125), (3900, 115), (5850, 112),
    (7350, 78), (9800, 120), (10350, 72), (11750, 165), (12350, 150), (13230, 88),
]
V_MAX = 335.0
ACCEL, FREIN = 7.0, 24.0   # m/s²
PILOTES = [
    ("Hypercar", "Ferrari 499P #50", "Toi", 0.0),
    ("Hypercar", "Toyota GR010 #8", "S. Buemi", -0.45),
    ("Hypercar", "Porsche 963 #6", "K. Estre", -0.3),
    ("Hypercar", "Cadillac V-Series.R #2", "E. Bamber", -0.15),
    ("Hypercar", "Ferrari 499P #51", "A. Pier Guidi", -0.2),
    ("Hypercar", "BMW M Hybrid V8 #15", "D. Vanthoor", 0.25),
    ("Hypercar", "Alpine A424 #36", "M. Schumacher", 0.35),
    ("Hypercar", "Peugeot 9X8 #93", "M. Jensen", 0.55),
    ("Hypercar", "Toyota GR010 #7", "K. Kobayashi", -0.05),
    ("Hypercar", "Porsche 963 #5", "M. Campbell", 0.15),
    ("LMP2", "Oreca 07 #22", "B. Hanley", 0.0),
    ("LMP2", "Oreca 07 #28", "P. Delétraz", 0.3),
    ("LMP2", "Oreca 07 #43", "T. Vaxivière", -0.2),
    ("LMP2", "Oreca 07 #183", "L. Deletraz", 0.6),
    ("LMGT3", "Porsche 911 GT3 R #92", "R. Lietz", 0.0),
    ("LMGT3", "BMW M4 GT3 #31", "A. Farfus", 0.3),
    ("LMGT3", "Ferrari 296 GT3 #55", "D. Rigon", -0.2),
    ("LMGT3", "Aston Martin Vantage #27", "M. Sørensen", 0.5),
    ("LMGT3", "Lexus RC F GT3 #87", "J. Heylen", 0.2),
    ("LMGT3", "McLaren 720S GT3 #95", "D. Pittard", 0.7),
    ("LMGT3", "Corvette Z06 GT3.R #81", "N. Catsburg", -0.1),
    ("LMGT3", "Ford Mustang GT3 #88", "D. Olsen", 0.4),
]
TOUR_REF = {"Hypercar": 210.5, "LMP2": 219.0, "LMGT3": 236.0}
CONSO = {"Hypercar": (6.3, 7.15), "LMP2": (5.6, None), "LMGT3": (5.0, 6.8)}  # L/tour, % énergie/tour
RESERVOIR = {"Hypercar": 90.0, "LMP2": 75.0, "LMGT3": 100.0}
DUREE_COURSE_S = 6 * 3600
DEBUT_SIMULATION_S = 25 * 60
VITESSE_STANDS = 60.0
ENTREE_STANDS, SORTIE_STANDS, ARRET_A = LONGUEUR - 450, 550.0, 200.0


def _profil_base():
    """Vitesse (km/h) à chaque mètre, limitée par l'accélération et le freinage avant/après chaque virage."""
    v = []
    for d in range(int(LONGUEUR) + 1):
        vmax = V_MAX / 3.6
        for pos, vc in VIRAGES:
            vc /= 3.6
            for decal in (-LONGUEUR, 0, LONGUEUR):
                dist = d - (pos + decal)
                a = ACCEL if dist > 0 else FREIN
                vmax = min(vmax, math.sqrt(vc * vc + 2 * a * abs(dist)))
        v.append(vmax * 3.6)
    return v


_PROFIL = None


def profil():
    global _PROFIL
    if _PROFIL is None:
        _PROFIL = _profil_base()
    return _PROFIL


def _temps_tour(vitesses):
    return sum(3.6 / max(x, 1.0) for x in vitesses[:-1])


class _Voiture:
    def __init__(self, idx, classe, nom, pilote, rythme, rng, joueur=False):
        self.id = idx + 1
        self.classe, self.nom, self.pilote, self.joueur = classe, nom, pilote, joueur
        self.rng = rng
        base = profil()
        # Points forts / faibles par virage : ±2,5 % de vitesse autour de chaque virage
        bonus = [rng.uniform(-0.025, 0.025) for _ in VIRAGES]
        if joueur:  # toi : un peu moins à l'aise dans les gros freinages lents (de quoi analyser)
            bonus = [b - (0.02 if vc < 100 else -0.005) for b, (_, vc) in zip(bonus, VIRAGES)]
        vit = list(base)
        for (pos, _), b in zip(VIRAGES, bonus):
            for d in range(max(0, pos - 250), min(len(vit), pos + 250)):
                vit[d] *= 1 + b * (1 - abs(d - pos) / 250)
        cible = TOUR_REF[classe] + rythme
        echelle = _temps_tour(vit) / cible
        self.vitesses = [x * echelle for x in vit]
        self.regularite = rng.uniform(0.15, 0.45) if not joueur else 0.3
        self.c = -idx * 12.0  # grille de départ
        self.debut_tour_et = 0.0
        self.tours = 0
        self.tour_facteur = 1.0
        self.secteurs_cours = [None, None]
        self.dernier, self.meilleur = None, None
        self.dernier_secteurs, self.meilleurs_secteurs_tour = [None] * 3, [None] * 3
        self.conso_l, self.conso_ve = CONSO[classe]
        self.reservoir = RESERVOIR[classe]
        self.carbu = self.reservoir
        self.ve = 100.0 if self.conso_ve else None
        self.usure = {r: 100.0 for r in ROUES}
        self.relais_pneus = 0
        self.arrets = 0
        self.aux_stands = False
        self.arret_restant = 0.0
        self.va_aux_stands = False
        self.etat_stands = 0
        self.vitesse = 0.0
        self.temps_dans_tour = 0.0
        self.temp_pneus = {r: 75.0 for r in ROUES}
        self.temp_freins = {r: 400.0 for r in ROUES}
        self.freins_mm = [32.0] * 4
        self.economie = 0.0  # lift and coast (fraction)
        self.arretee_jusqua = 0.0  # incident : voiture immobilisée jusqu'à ce moment
        self.conso_facteur = 1.0

    @property
    def d(self):
        return self.c % LONGUEUR

    def facteur_vitesse(self, jaune_fcy):
        usure_min = min(self.usure.values())
        f = self.tour_facteur
        f *= 1 - (100 - usure_min) * 0.00025         # pneus usés : plus lent
        f *= 1 + (1 - self.carbu / self.reservoir) * 0.004  # voiture plus légère : plus rapide
        return f


class SimulateurCourse:
    simulation = True

    def __init__(self, acceleration=1.0, graine=None, debut_s=DEBUT_SIMULATION_S):
        self.rng = random.Random(graine)
        self.acceleration = acceleration
        self.debut_s = debut_s
        self.et = 0.0
        self.voitures = [_Voiture(i, c, n, p, r, random.Random(self.rng.random()), joueur=(i == 0))
                         for i, (c, n, p, r) in enumerate(PILOTES)]
        self.moi = self.voitures[0]
        self.moi.pilote = "Toi"
        # Ordre de départ réaliste : Hypercars, LMP2, GT3 (toi en 6e position)
        ordre = sorted(self.voitures, key=lambda v: (["Hypercar", "LMP2", "LMGT3"].index(v.classe), TOUR_REF[v.classe] + PILOTES[v.id - 1][3]))
        ordre.remove(self.moi)
        ordre.insert(5, self.moi)
        for i, v in enumerate(ordre):
            v.c = -i * 15.0
        self.temp_piste, self.temp_air, self.pluie = 31.0, 22.0, 0.0
        self.jaunes = {1: 0.0, 2: 0.0, 3: 0.0}  # fin du drapeau jaune par secteur (temps de course)
        self.fcy_jusqua = 0.0
        self.choc_et, self.choc_force = 0.0, 0
        self.carrosserie = {}
        self.aero = 0
        self.limites = 0
        self.tour_invalide = False
        self.dernier_reel = None
        self.delta = 0.0

    # ------------------------------------------------------------------ évolution
    def avance_rapide(self, rappel=None, pas=0.2):
        """Rejoue le début de course en accéléré (rappel(etat) à chaque pas, comme une lecture 5 fois/s)."""
        while self.et < self.debut_s:
            self._pas(pas)
            if rappel:
                rappel(self.lire(avancer=False))
        self.dernier_reel = time.monotonic()

    def _avancer(self):
        maintenant = time.monotonic()
        if self.dernier_reel is None:
            if self.et < self.debut_s:
                self.avance_rapide()
            self.dernier_reel = maintenant
            return
        reste = (maintenant - self.dernier_reel) * self.acceleration
        self.dernier_reel = maintenant
        while reste > 1e-6:
            pas = min(0.1, reste)
            self._pas(pas)
            reste -= pas

    def _pas(self, dt):
        self.et += dt
        fcy = self.et < self.fcy_jusqua
        for v in self.voitures:
            self._pas_voiture(v, dt, fcy)
        # météo : dérive lente
        self.temp_piste += self.rng.uniform(-0.0006, 0.0005) * dt * 10
        self.temp_piste = min(45, max(18, self.temp_piste))
        # incidents
        if self.rng.random() < dt / 2400:  # environ un jaune toutes les 40 min, pour une voiture arrêtée
            secteur = self.rng.randint(1, 3)
            fin = self.et + self.rng.uniform(40, 110)
            self.jaunes[secteur] = fin
            self._immobiliser(lambda v: self._secteur(v.d) == secteur, fin)
        if self.rng.random() < dt / 14400 and not fcy:  # full course yellow : environ toutes les 4 h
            self.fcy_jusqua = self.et + self.rng.uniform(150, 300)
            self._immobiliser(lambda v: True, self.fcy_jusqua - 20)

    def _immobiliser(self, ou, jusqua):
        """Une voiture (pas le pilote) s'arrête sur la piste : sortie, panne ou accrochage."""
        candidates = [v for v in self.voitures if not v.joueur and not v.aux_stands and ou(v)]
        if candidates:
            self.rng.choice(candidates).arretee_jusqua = jusqua

    def _pas_voiture(self, v, dt, fcy):
        d = v.d
        if v.aux_stands:
            if v.arret_restant > 0 and (d >= ARRET_A and d < SORTIE_STANDS):
                v.arret_restant -= dt
                v.vitesse = 0.0
                v.etat_stands = 3
                if v.arret_restant <= 0:
                    self._ravitailler(v)
                return
            vitesse = VITESSE_STANDS
            v.etat_stands = 4 if d < SORTIE_STANDS and v.arret_restant <= 0 else 2
        elif v.arretee_jusqua > self.et:
            vitesse = 3.0  # arrêtée sur le bord de la piste
        else:
            vitesse = v.vitesses[int(d)] * v.facteur_vitesse(fcy)
            if fcy:
                vitesse = min(vitesse, 80.0)
            elif self.jaunes.get(self._secteur(d), 0) > self.et:
                vitesse *= 0.97
            if v.economie and vitesse > 250:
                vitesse *= 1 - v.economie
        v.vitesse = vitesse
        avant = v.c
        v.c += vitesse / 3.6 * dt
        d2 = v.d
        # stands : entrée / sortie
        if v.va_aux_stands and not v.aux_stands and avant % LONGUEUR < ENTREE_STANDS <= d2:
            v.aux_stands, v.va_aux_stands = True, False
            v.arret_restant = 1.0  # sera fixé au ravitaillement
            v.etat_stands = 2
        if v.aux_stands and v.arret_restant <= 0 and avant % LONGUEUR < SORTIE_STANDS <= d2:
            v.aux_stands = False
            v.etat_stands = 0
        if v.aux_stands and avant % LONGUEUR < ARRET_A <= d2 and v.arret_restant > 0:
            v.arret_restant = self._duree_arret(v)
        # conso (proportionnelle à la distance, plus faible au ralenti)
        part = (v.c - avant) / LONGUEUR
        regime = 0.35 if (fcy or v.aux_stands) else 1.0
        facteur = part * regime * (1 - v.economie * 2) * v.conso_facteur
        v.carbu = max(0.0, v.carbu - v.conso_l * facteur)
        if v.ve is not None:
            v.ve = max(0.0, v.ve - v.conso_ve * facteur)
        for r in ROUES:
            facteur = 1.2 if r in ("AVG", "ARG") else 1.0
            facteur *= 1.15 if r.startswith("AV") else 1.0
            v.usure[r] = max(0.0, v.usure[r] - 1.25 * facteur * part * regime)
        if v.joueur:
            self._thermique(v, dt)
        # secteurs et fin de tour (instant exact du passage, interpolé dans le pas de temps)
        def passage(borne):
            return self.et - dt * (1 - (borne - avant) / (v.c - avant)) - v.debut_tour_et
        base = math.floor(avant / LONGUEUR) * LONGUEUR
        if avant < base + FIN_S1 <= v.c:
            v.secteurs_cours[0] = passage(base + FIN_S1)
        if avant < base + FIN_S2 <= v.c:
            v.secteurs_cours[1] = passage(base + FIN_S2)
        v.temps_dans_tour = self.et - v.debut_tour_et
        if math.floor(v.c / LONGUEUR) > v.tours and v.c > 0:
            ligne = math.floor(v.c / LONGUEUR) * LONGUEUR
            t_tour = passage(ligne)
            self._fin_tour(v, t_tour)
            v.debut_tour_et = self.et - dt * (1 - (ligne - avant) / (v.c - avant))
            v.temps_dans_tour = self.et - v.debut_tour_et

    def _secteur(self, d):
        return 1 if d < FIN_S1 else 2 if d < FIN_S2 else 3

    def _fin_tour(self, v, t_tour):
        v.tours += 1
        s1, s12 = v.secteurs_cours
        if v.tours > 1 and s1 and s12:
            v.dernier = round(t_tour, 3)
            v.dernier_secteurs = [round(s1, 3), round(s12 - s1, 3), round(t_tour - s12, 3)]
            if v.meilleur is None or v.dernier < v.meilleur:
                v.meilleur = v.dernier
                v.meilleurs_secteurs_tour = list(v.dernier_secteurs)
            if v.joueur:
                self.delta = 0.0
        v.debut_tour_et = self.et
        v.secteurs_cours = [None, None]
        v.tour_facteur = 1 + v.rng.gauss(0, v.regularite / 210)
        v.conso_facteur = 1 + v.rng.gauss(0, 0.012)  # conso qui varie un peu d'un tour à l'autre
        if self.rng.random() < 0.05:  # petite faute / trafic
            v.tour_facteur *= 0.99
        # décision d'arrêt : moins de 1,3 tour d'autonomie
        autonomie = v.carbu / v.conso_l
        if v.ve is not None:
            autonomie = min(autonomie, v.ve / v.conso_ve)
        if autonomie < 1.3 and not v.aux_stands:
            v.va_aux_stands = True
        if v.joueur:
            self.tour_invalide = self.rng.random() < 0.04
            if self.rng.random() < 0.025:  # rare contact
                self.choc_et = self.et
                self.choc_force = int(self.rng.uniform(3500, 9000))
                zone = self.rng.choice(["avant", "avant gauche", "arrière droit"])
                self.carrosserie[zone] = 1
                self.aero = min(100, self.aero + self.rng.randint(3, 9))
            if self.rng.random() < 0.06:
                self.limites += 1

    def _duree_arret(self, v):
        pneus = v.relais_pneus >= 1 or min(v.usure.values()) < 70
        duree = 32.0 + (v.reservoir - v.carbu) * 0.12 + (6.0 if pneus else 0.0) + v.rng.uniform(0, 3)
        if v.joueur and self.aero:
            duree += self.aero * 0.4
        return duree

    def _ravitailler(self, v):
        v.carbu = v.reservoir
        if v.ve is not None:
            v.ve = 100.0
        if v.relais_pneus >= 1 or min(v.usure.values()) < 70:
            v.usure = {r: 100.0 for r in ROUES}
            v.relais_pneus = 0
            if v.joueur:
                self.temp_pneus_neufs()
        else:
            v.relais_pneus += 1
        v.arrets += 1
        v.arret_restant = 0.0
        if v.joueur:
            self.carrosserie, self.aero = {}, 0

    def temp_pneus_neufs(self):
        for r in ROUES:
            self.moi.temp_pneus[r] = 65.0

    @staticmethod
    def _freine(v):
        """Le pilote freine si la vitesse prévue 30 m plus loin est nettement plus basse."""
        if v.aux_stands:
            return False
        d = int(v.d)
        return v.vitesse > v.vitesses[min(len(v.vitesses) - 1, d + 30)] * v.facteur_vitesse(False) + 8

    def _thermique(self, v, dt):
        """Températures des pneus et freins du pilote : chauffent avec la vitesse et les virages."""
        d = int(v.d)
        prochain = v.vitesses[min(len(v.vitesses) - 1, d + 60)]
        freinage = v.vitesse > prochain + 20
        for r in ROUES:
            cible = 72 + v.vitesse * 0.045 + (6 if r.startswith("AV") else 0) + (3 if r.endswith("G") else 0)
            cible += (100 - v.usure[r]) * 0.05 + (self.temp_piste - 30) * 0.4
            if v.aux_stands:
                cible = 70
            v.temp_pneus[r] += (cible - v.temp_pneus[r]) * min(1.0, dt / 25)
            cible_f = 350 + (550 if freinage else 0) + (60 if r.startswith("AV") else 0)
            v.temp_freins[r] += (cible_f - v.temp_freins[r]) * min(1.0, dt / (3 if freinage else 12))
            if freinage:
                v.freins_mm[ROUES.index(r)] -= dt * (0.00045 if r.startswith("AV") else 0.0003)

    # ------------------------------------------------------------------ lecture (même format que LMU)
    def lire(self, avancer=True):
        if avancer:
            self._avancer()
        tri = sorted(self.voitures, key=lambda v: -v.c)
        tete = tri[0]
        v_moy = LONGUEUR / TOUR_REF["Hypercar"]
        par_classe = {}
        lignes = []
        for i, v in enumerate(tri):
            par_classe[v.classe] = par_classe.get(v.classe, 0) + 1
            ecart_m = tete.c - v.c
            devant = tri[i - 1] if i > 0 else None
            ecart_dev_m = devant.c - v.c if devant else 0.0
            lignes.append({
                "_id": v.id,
                "position": i + 1,
                "position_classe": par_classe[v.classe],
                "pilote": v.pilote,
                "voiture": v.nom,
                "classe": v.classe,
                "tours": v.tours,
                "distance_tour_m": round(v.d, 1),
                "secteur": self._secteur(v.d),
                "dernier_tour_s": v.dernier,
                "meilleur_tour_s": v.meilleur,
                "secteurs_dernier_tour": list(v.dernier_secteurs),
                "secteurs_meilleur_tour": list(v.meilleurs_secteurs_tour),
                "secteurs_tour_en_cours": [round(v.secteurs_cours[0], 3) if v.secteurs_cours[0] else None,
                                           round(v.secteurs_cours[1] - v.secteurs_cours[0], 3)
                                           if v.secteurs_cours[1] and v.secteurs_cours[0] else None],
                "ecart_leader_s": round((ecart_m % LONGUEUR if ecart_m >= LONGUEUR else ecart_m) / v_moy, 3),
                "tours_derriere_leader": int(ecart_m // LONGUEUR),
                "ecart_devant_s": round((ecart_dev_m % LONGUEUR if ecart_dev_m >= LONGUEUR else ecart_dev_m) / v_moy, 3),
                "tours_derriere_devant": int(ecart_dev_m // LONGUEUR),
                "vitesse_kmh": round(v.vitesse, 1),
                "temps_dans_tour_s": round(v.temps_dans_tour, 2),
                "aux_stands": v.aux_stands,
                "au_garage": False,
                "etat_stands": {0: "aucun", 2: "entrée", 3: "arrêté", 4: "sortie"}.get(v.etat_stands, "aucun"),
                "arrets": v.arrets,
                "penalites": 0,
                "statut": "en course",
                "est_joueur": v.joueur,
            })
        moi = next(l for l in lignes if l["est_joueur"])
        idx = lignes.index(moi)
        meme = [l for l in lignes if l["classe"] == moi["classe"]]
        ic = meme.index(moi)
        m = self.moi
        jaunes = {f"S{k}": fin > self.et for k, fin in self.jaunes.items()}
        fcy = self.et < self.fcy_jusqua
        rapport = 1 if m.vitesse < 5 else min(7, 1 + int(m.vitesse / 48))
        joueur = {
            **{k: moi[k] for k in ("_id", "pilote", "voiture", "classe", "position", "position_classe")},
            "tours_completes": m.tours,
            "secteur_actuel": moi["secteur"],
            "distance_tour_m": moi["distance_tour_m"],
            "dernier_tour_s": m.dernier,
            "meilleur_tour_s": m.meilleur,
            "secteurs_dernier_tour": list(m.dernier_secteurs),
            "secteurs_meilleur_tour": list(m.meilleurs_secteurs_tour),
            "temps_dans_le_tour_s": round(m.temps_dans_tour, 1),
            "tour_estime_s": m.meilleur or TOUR_REF["Hypercar"],
            "ecart_leader_s": moi["ecart_leader_s"],
            "tours_derriere_leader": moi["tours_derriere_leader"],
            "ecart_voiture_devant_s": moi["ecart_devant_s"] if idx > 0 else None,
            "ecart_voiture_derriere_s": lignes[idx + 1]["ecart_devant_s"] if idx + 1 < len(lignes) else None,
            "ecart_devant_meme_classe_s": round(moi["ecart_leader_s"] - meme[ic - 1]["ecart_leader_s"], 3) if ic > 0 else None,
            "ecart_derriere_meme_classe_s": round(meme[ic + 1]["ecart_leader_s"] - moi["ecart_leader_s"], 3) if ic + 1 < len(meme) else None,
            "aux_stands": m.aux_stands,
            "etat_stands": moi["etat_stands"],
            "arrets": m.arrets,
            "penalites": 0,
            "vitesse_kmh": round(m.vitesse, 1),
            "rapport": rapport,
            "regime_tr_min": round(4000 + (m.vitesse % 48) * 120) if m.vitesse > 5 else 1500,
            "accelerateur_pct": 0 if self._freine(m) else (100 if m.vitesse > 200 else 60),
            "frein_pct": 90 if self._freine(m) else 0,
            "delta_meilleur_tour_s": round((m.tour_facteur - 1) * -m.temps_dans_tour, 3),
            "tour_invalide": self.tour_invalide and m.temps_dans_tour > 60,
            "limiteur_stands": m.aux_stands,
            "lift_and_coast_pct": 0,
        }
        pneus = {}
        for r in ROUES:
            t = m.temp_pneus[r]
            ecart = 6 if r.endswith("G") else -6  # carrossage : intérieur plus chaud
            g, c, d = t + ecart / 2, t + 1.0, t - ecart / 2
            pneus[r] = {
                "temp_surface_c": [round(g, 1), round(c, 1), round(d, 1)],
                "temp_moy_c": round((g + c + d) / 3, 1),
                "temp_interne_c": round(t + 4, 1),
                "temp_carcasse_c": round(t - 2, 1),
                "temp_optimale_c": 90.0,
                "pression_kpa": round(158 + (t - 70) * 0.55, 1),
                "usure_restante_pct": round(m.usure[r], 1),
                "compose": "medium",
                "creve": False,
                "roue_detachee": False,
                "temp_frein_c": round(m.temp_freins[r]),
                "frein_epaisseur_mm": round(m.freins_mm[ROUES.index(r)], 2),
            }
        restant = max(0.0, DUREE_COURSE_S - self.et)
        return {
            "jeu": "Le Mans Ultimate (SIMULATION)",
            "simulation": True,
            "horodatage": time.time(),
            "connecte": True,
            "en_piste": True,
            "api_rest_ok": True,
            "session": {
                "type": "course 1", "est_course": True, "circuit": "Circuit de la Sarthe (simulation)",
                "phase": "full course yellow / safety car" if fcy else "drapeau vert",
                "temps_ecoule_s": round(self.et, 2), "temps_restant_s": round(restant, 1) if restant else None,
                "tours_max": None, "longueur_circuit_m": LONGUEUR, "nb_voitures": len(self.voitures),
                "heure_du_jour": time.strftime("%H:%M", time.gmtime(14 * 3600 + self.et)),
                "limites_piste_points_par_penalite": 5,
            },
            "meteo": {
                "temp_air_c": round(self.temp_air, 1), "temp_piste_c": round(self.temp_piste, 1),
                "pluie_pct": round(self.pluie * 100), "nuages": "quelques nuages",
                "humidite_piste_moy_pct": 0, "humidite_piste_min_pct": 0, "humidite_piste_max_pct": 0,
                "grip_piste": "élevé", "vent_m_s": 2.1,
                "previsions": [
                    {"moment": "début", "ciel": "quelques nuages", "temp_c": 22, "risque_pluie_pct": 0},
                    {"moment": "25 %", "ciel": "partiellement nuageux", "temp_c": 23, "risque_pluie_pct": 5},
                    {"moment": "50 %", "ciel": "très nuageux", "temp_c": 21, "risque_pluie_pct": 20},
                    {"moment": "75 %", "ciel": "partiellement nuageux", "temp_c": 19, "risque_pluie_pct": 10},
                    {"moment": "fin", "ciel": "dégagé", "temp_c": 17, "risque_pluie_pct": 0},
                ],
            },
            "drapeaux": {
                "phase": "full course yellow / safety car" if fcy else "drapeau vert",
                "full_course_yellow": fcy, "etat_jaune_global": "aucun",
                "jaunes_par_secteur": jaunes, "drapeau_rouge": False, "feux_depart": None,
                "drapeau_bleu": False, "penalites_en_attente": 0,
            },
            "classement": lignes,
            "joueur": joueur,
            "carburant": {
                "litres": round(m.carbu, 2), "capacite_l": m.reservoir,
                "energie_virtuelle_pct": round(m.ve, 2) if m.ve is not None else None,
                "batterie_pct": 55.0, "arret_estime_s": round(self._duree_arret(m), 1),
            },
            "pneus": pneus,
            "voiture": {
                "modele": "Ferrari 499P", "temp_eau_c": 88.0, "temp_huile_c": 104.0, "surchauffe": False,
                "tc": 4, "tc_max": 11, "tc_slip": 3, "tc_cut": 4, "abs": 5, "abs_max": 9,
                "carto_moteur": 1, "carto_moteur_max": 3, "anti_roulis_av": 4, "anti_roulis_ar": 3,
                "repartition_frein_avant_pct": 54.2, "regen": 200.0, "etat_charge_pct": 55.0,
                "limites_piste_points": self.limites, "phares": False,
                "compose_avant": "Medium", "compose_arriere": "Medium",
            },
            "degats": {
                "carrosserie": dict(self.carrosserie), "pieces_detachees": False, "roues_detachees": [],
                "crevaisons": [], "dernier_choc_temps_s": round(self.choc_et, 1) if self.choc_et else None,
                "dernier_choc_force": self.choc_force, "surchauffe_moteur": False,
                "aero_degats_pct": self.aero, "suspension_degats_pct": [0, 0, 0, 0],
                "reparation_estimee_s": round(self.aero * 0.4, 1),
            },
        }

    def fermer(self):
        pass


if __name__ == "__main__":
    import json
    debut = time.monotonic()
    sim = SimulateurCourse(graine=1)
    sim.avance_rapide()
    print(f"avance rapide : {time.monotonic() - debut:.1f} s")
    e = sim.lire()
    print(json.dumps({k: e[k] for k in ("session", "joueur", "carburant")}, indent=2, ensure_ascii=False))
