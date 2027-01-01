"""
Suivi de course : la MÉMOIRE de l'ingénieur.

Le lecteur (lecteur_lmu.py) ou le simulateur ne donnent qu'un instantané. Ce module
les lit 10 fois par seconde en tâche de fond et construit tout ce qu'un vrai
ingénieur suit sur ses écrans :
  - chaque tour du pilote : temps, secteurs, carburant et énergie consommés, usure
    des pneus, tour propre ou non (stands, jaune, tour invalidé) ;
  - les relais (stints) : début, carburant, pneus, nombre de tours ;
  - les tours de TOUTES les voitures (temps + secteurs), pour comparer les rythmes ;
  - des "points de passage" tous les 50 m pour chaque voiture : on sait ainsi où,
    sur le tour, le pilote gagne ou perd du temps face à la voiture devant ;
  - les virages, détectés tout seuls grâce à la courbe de vitesse du pilote ;
  - les événements (dépassements, arrêts des rivaux, drapeaux, chocs, pénalités...) ;
  - les ALERTES à dire spontanément à la radio (carburant, crevaison, drapeaux...).

analyse() renvoie un dictionnaire avec toutes ces analyses, déjà calculées en Python
(l'IA n'a plus qu'à expliquer : réponses plus justes et plus rapides).
Chaque tour du pilote est aussi enregistré sur le disque (un fichier par session),
pour les analyses d'après-course.
"""

import json
import math
import statistics
import threading
import time
from bisect import bisect_left, bisect_right
from collections import deque
from pathlib import Path

from . import acquis, archive, courbes, muret, plan_course, strategie
from . import stock_pneus
from . import tours as tours_tri
from .circuits import CarteCircuit, identifiant, rang
from .coach import Coach
from .ecarts import classe_a_energie, ecart
from .force_majeure import FORCE_CHOC, Urgence
from .incidents import SurveillanceIncidents
from .memoire_longue import HORS_GARAGE

ROUES = ("AVG", "AVD", "ARG", "ARD")
PAS_CP_M = 50.0             # un point de passage tous les 50 m
TOURS_CP_GARDES = 4         # points de passage gardés par voiture (derniers tours)
TOURS_VOITURE_GARDES = 40   # tours gardés par voiture adverse
FENETRES_MOYENNE = (3, 5, 10)   # moyennes sur N tours propres données à l'IA
PAS_METEO_S = 30            # un point d'historique météo toutes les 30 s
TROU_METEO_S = 120             # plus long sans relevé : les anciens ne servent plus à mesurer une tendance
RISQUE_NUL_PCT = 10            # il pleut dans un bloc annoncé à ce risque ou moins : la prévision du jeu est fausse


def _tourner(tour, *phrases):
    """Une tournure différente d'un tour à l'autre : la même phrase dix fois, c'est un robot."""
    return phrases[tour % len(phrases)]


def _moyenne(valeurs):
    valeurs = [v for v in valeurs if v is not None]
    return sum(valeurs) / len(valeurs) if valeurs else None


def _pente(valeurs):
    """Pente (unité par tour) d'une série, par moindres carrés. None si moins de 3 points."""
    if len(valeurs) < 3:
        return None
    n = len(valeurs)
    xm, ym = (n - 1) / 2, sum(valeurs) / n
    den = sum((i - xm) ** 2 for i in range(n))
    return sum((i - xm) * (v - ym) for i, v in enumerate(valeurs)) / den if den else None


def _arrondi(x, n=1):
    return round(x, n) if isinstance(x, (int, float)) else None


class Voiture:
    """Ce qu'on garde pour chaque voiture (adversaires ET pilote)."""

    def __init__(self, ligne):
        self.id = ligne["_id"]
        self.tours = deque(maxlen=TOURS_VOITURE_GARDES)  # dicts : num, temps, secteurs, stands
        self.cp = {}            # n° de tour -> liste des temps de passage (s) aux points
        self.cp_vitesse = {}    # n° de tour -> vitesses (km/h) aux points
        self.vmin = {}          # n° de tour -> vitesse mini (km/h) mesurée dans chaque virage
        self.vmax_tour = {}     # n° de tour -> vitesse de pointe (km/h)
        self.courbe = []        # vitesse le long du tour en cours : (m, km/h)
        self.meilleures_courbes = {}   # piste mouillée ? -> {tour, temps, v} de son meilleur tour sans passage aux stands
        self.freinage = {}      # n° de tour -> début du freinage (m avant le point le plus lent) dans chaque virage
        self.dernier_c = None   # distance continue (tours * longueur + distance dans le tour)
        self.dernier_t = None
        self.dernier_v = None
        self.tours_vus = ligne["tours"]
        self.attente = None     # tour terminé dont le temps n'est pas encore publié par le jeu
        self.stands_pendant_tour = bool(ligne["aux_stands"])
        self.aux_stands = bool(ligne["aux_stands"])
        self.tour_dernier_arret = None
        self.longueurs_relais = []
        # V0.7 Muret : essence / énergie / pneus de CHAQUE voiture, relevés à chaque passage sur la ligne
        self.passages = deque(maxlen=TOURS_VOITURE_GARDES)  # dicts : num, carbu_pct, litres, ve, usure, stands
        self.conso = deque(maxlen=TOURS_VOITURE_GARDES)     # dicts : num, conso_pct, conso_l, conso_ve
        # Âge des pneus et du relais : connus seulement si la voiture ne s'est pas arrêtée avant qu'on la voie
        # (application lancée en pleine course). None = on ne sait pas.
        self.tour_pneus_neufs = 0 if not ligne.get("arrets") else None
        self.usure_vue = False      # l'usure de ses pneus a déjà bougé : le jeu la transmet vraiment
        self.composes = []          # (n° de tour, composé) à chaque changement
        self.arrets_mesures = []    # dicts : tour, duree_arret_s (voiture à l'arrêt), duree_voie_s, pneus, essence
        self._arret_en_cours = None
        self.degats = 0
        self.maj(ligne)

    def maj(self, ligne):
        self.nom = ligne["pilote"]
        self.voiture = ligne["voiture"]
        self.classe = ligne["classe"]


class SuiviCourse:
    def __init__(self, source, frequence_hz=10, dossier_historique=None, memoire=None, frequence_rapide_hz=50):
        self.source = source
        self.memoire = memoire               # telemetrie/memoire_longue.MemoireLongue (ou None)
        self.periode_rapide = 1 / frequence_rapide_hz
        self._verrou_rapide = threading.RLock()
        self._fil_rapide = None
        self.periode = 1 / frequence_hz
        self.dossier_historique = Path(dossier_historique) if dossier_historique else None
        self._verrou = threading.RLock()
        self._arret = threading.Event()
        self._fil = None
        self.erreur = None
        self.pneus_avant = 0                # pneus montés en qualification, avant cette session (stock_pneus.reporter)
        self.pneus_regles = {}              # {circuit: {total, avant}} réglés par le pilote (telemetrie/stock_pneus.py)
        self.alertes = deque(maxlen=20)     # (priorité, catégorie, texte) à dire à la radio
        self.annonces_faites = deque(maxlen=8)
        self.seuil_pluie_pct = SEUIL_PNEUS_PLUIE_PCT
        self._reinitialiser()

    # ================================================================== cycle de vie
    def _reinitialiser(self):
        self.dernier = {}
        self.cle_session = None
        self.longueur = 0.0
        self.voitures = {}
        self.tours_joueur = []      # tours complets du pilote (dicts)
        self.relais = []            # relais du pilote
        self.evenements = deque(maxlen=40)
        self.tour_en_cours = None   # accumulateurs du tour en cours du pilote
        self.trace_ref = None       # courbe de vitesse de référence [(distance, vitesse)]
        self.zones = []             # virages détectés [(début_m, fin_m, apex_m, v_min)]
        self.carte = None           # virages et secteurs nommés (telemetrie/circuits.py)
        self.meteo_historique = deque(maxlen=480)  # (et, pluie %, humidité moy %, temp piste) toutes les 30 s
        self.notes_veille = deque(maxlen=6)        # remarques de l'analyse continue par Claude (et, texte)
        self.temps_ref_zones = None
        self.dernier_et = None
        self.debut_et = None        # temps de course à la première lecture
        self.periodes_fcy = []      # [début, fin (None = en cours)] des full course yellow
        self.drapeau_a_damier = False
        self._plan_vu = None            # dernier moment où le plan de course a été calculé pour la radio
        self.arret_prevu = None         # (tours complets, arrêt chiffré) : telemetrie/plan_course.py
        self._plan_fiable = False
        self._tours_chrono_zero = None  # tours du leader quand le chrono est tombé à zéro
        self._deja_alerte = set()
        self.incidents = SurveillanceIncidents()
        self.urgence = Urgence(self)     # dégâts, crevaison, arrêt anticipé
        self._memo = {}
        self._fichier = None
        self.usure_debut_pneus = None
        self.pneus_montes, self.pneus_comptes, self._gomme_vue = 0, False, None     # telemetrie/stock_pneus.py
        self.age_pneus_connu = True
        self.tour_debut_pneus = 0
        self.freins_mm_neufs = None
        self.freins_neufs_connus = True
        self.dernier_usure = {}
        self._position_ligne = None
        self.flux = deque(maxlen=200)    # flux de résultats : incidents, limites, pénalités de tous
        self.flux_par_pilote = {}
        self.coach = Coach()             # V0.8 : coaching par virage, nourri par la lecture rapide
        self.dernier_rapide = None
        self._memoire_pret = False
        self._heure_depart = None   # (heure du jeu en minutes, temps écoulé) à la première lecture
        self.debut_reel = time.strftime("%Y-%m-%d %H:%M:%S")
        self.position_depart = None      # place dans ma classe à la première lecture, si je n'ai pas encore roulé
        self.plan_circuit = None         # tracé vu du dessus : 400 points (x, z) régulièrement espacés
        self.vitesses_relais = {}        # n° de relais -> {tour, temps, v : 400 vitesses} de son meilleur tour propre
        self.courbes_tours = {}          # n° de tour -> {v : 400 vitesses, t : 400 temps} de chaque tour complet
        self.courbe_derniere = None      # {tour, temps, v} de mon dernier tour complet, sans passage aux stands
        self.mes_meilleures = []         # mes deux meilleurs tours propres au sec, et sous la pluie : le dernier se compare au meilleur des AUTRES
        self._debut_session = None       # habitudes / références de la mémoire longue chargées ?
        self._refs_memoire = None
        self._chauffe = {}               # pneus froids, par piste : revu à chaque tour bouclé
        self.acquis = {}                 # ce que les essais ont appris (telemetrie/acquis.py), {} sans mémoire
        self._compose_acquis = None

    def demarrer(self):
        if hasattr(self.source, "avance_rapide"):
            # Simulateur : on rejoue le début de course en accéléré pour avoir un historique.
            self.source.avance_rapide(self._ingerer_simulation)
            self.alertes.clear()  # rien à annoncer sur le passé
        self._fil = threading.Thread(target=self._boucle, daemon=True, name="suivi-course")
        self._fil.start()
        if hasattr(self.source, "lire_rapide") and not getattr(self.source, "simulation", False):
            # Vrai jeu : lecture rapide de MA voiture à 50 Hz pour le coach (pédales, volant, roues)
            self._fil_rapide = threading.Thread(target=self._boucle_rapide, daemon=True, name="suivi-rapide")
            self._fil_rapide.start()
        return self

    def _ingerer_simulation(self, etat):
        """Simulateur : la lecture rapide suit la même horloge (10 Hz suffisent au coach)."""
        self.ingerer(etat)
        if hasattr(self.source, "lire_rapide"):
            self.ingerer_rapide(self.source.lire_rapide(avancer=False))

    def _boucle_rapide(self):
        while not self._arret.is_set():
            debut = time.monotonic()
            try:
                self.ingerer_rapide(self.source.lire_rapide())
            except Exception:  # le coaching est un bonus : jamais bloquant
                pass
            self._arret.wait(max(0.0, self.periode_rapide - (time.monotonic() - debut)))

    def ingerer_rapide(self, ech):
        """Un échantillon de lire_rapide() (ma voiture) : nourrit le coach et la détection des lignes droites."""
        if not ech:
            return
        with self._verrou_rapide:
            self.dernier_rapide = ech
            self.coach.ingerer(ech)

    def ligne_droite(self):
        """Suis-je dans une ligne droite (gaz ≥ 90 %, volant ≤ 10 % depuis 1,5 s) ? Le bon moment pour parler.
        {en_ligne_droite, depuis_s, reste_m (avant le prochain freinage), nom (si la carte le connaît)}.
        Sans lecture rapide, repli sur la carte apprise (hors de toute zone de virage)."""
        with self._verrou_rapide:
            if self.dernier_rapide:
                return self.coach.ligne_droite()
        j = self.dernier.get("joueur") or {}
        d = j.get("distance_tour_m")
        if self.carte and self.carte.recale and d is not None:
            dans, reste = self.carte.en_ligne_droite(d)
            gaz = (j.get("accelerateur_pct") or 0) >= 90
            return {"en_ligne_droite": bool(dans and gaz), "depuis_s": None, "reste_m": reste,
                    "nom": self.carte.nom_ligne_droite(d) if dans else None}
        return {"en_ligne_droite": False, "depuis_s": 0.0, "reste_m": None, "nom": None}

    def arreter(self):
        self._arret.set()
        if hasattr(self.source, "fermer"):
            try:
                self.source.fermer()
            except Exception:
                pass

    def _boucle(self):
        while not self._arret.is_set():
            debut = time.monotonic()
            try:
                if getattr(self.source, "simulation", False):
                    self._ingerer_simulation(self.source.lire())
                else:
                    self.ingerer(self.source.lire())
                self.erreur = None
            except Exception as err:  # ne jamais arrêter le suivi
                self.erreur = str(err)
            self._arret.wait(max(0.0, self.periode - (time.monotonic() - debut)))

    def instantane(self):
        with self._verrou:
            return self.dernier

    def pret(self):
        e = self.instantane()
        return bool(e.get("en_piste") and e.get("joueur"))

    # ================================================================== ingestion
    def ingerer(self, etat):
        with self._verrou:
            if not etat.get("connecte") or "session" not in etat:
                self.dernier = etat
                return
            s = etat["session"]
            cle = (s["circuit"], s["type"])
            et = s["temps_ecoule_s"]
            if cle != self.cle_session or (self.dernier_et is not None and et < self.dernier_et - 5):
                avant = stock_pneus.reporter(self, *cle)
                self._reinitialiser()
                self.cle_session, self.pneus_avant = cle, avant
                self._evenement(et, None, f"Nouvelle session : {s['type']} à {s['circuit']}.")
            self.longueur = s.get("longueur_circuit_m") or self.longueur or 1.0
            if self.carte is None or abs(self.carte.longueur - self.longueur) > 5:
                dossier = self.dossier_historique.parent / "circuits" if self.dossier_historique else None
                self.carte = CarteCircuit(s["circuit"], self.longueur, dossier)
                if self.carte.recale and not self.zones:
                    # Circuit déjà recalé lors d'un roulage précédent : virages connus dès le 1er tour.
                    self.zones = [(v["debut"], v["fin"], v["apex"], v.get("vitesse_mini") or 0)
                                  for v in self.carte.virages]
            if self.carte and self.carte.recale and self.coach.carte is not self.carte:
                with self._verrou_rapide:
                    self.coach.changer_carte(self.carte)
            if not self._memoire_pret and etat.get("joueur"):
                self._memoire_pret = True
                self._charger_memoire(etat)
            m = etat.get("meteo", {})
            self.coach.mouille = archive.mouille(etat.get("pneus", {}).get("AVG", {}).get("compose"), m.get("humidite_piste_moy_pct"))
            # À 0 s, le jeu charge encore : sa météo est une valeur par défaut (20 °C), qui ferait croire à une piste qui chauffe.
            if self.meteo_historique and not 0 <= et - self.meteo_historique[-1][0] <= TROU_METEO_S:
                self.meteo_historique.clear()   # session rejointe ou lecture coupée : comparer à avant inventerait une tendance
            if m and et > 0 and (not self.meteo_historique or et - self.meteo_historique[-1][0] >= PAS_METEO_S):
                self.meteo_historique.append((et, m.get("pluie_pct"), m.get("humidite_piste_moy_pct"),
                                              m.get("temp_piste_c")))
            ancien = self.dernier
            self.dernier = etat
            self.dernier_et = et
            if self.debut_et is None:
                self.debut_et = et
            if self.position_depart is None and (etat.get("joueur") or {}).get("tours_completes") == 0:
                self.position_depart = etat["joueur"].get("position_classe")
            self._noter_fcy(bool(etat.get("drapeaux", {}).get("full_course_yellow")), et)
            self._suivre_damier(etat)
            self._memo = {}
            self._suivre_voitures(etat, et)
            if etat.get("joueur"):
                self._suivre_joueur(etat, ancien, et)
                self._suivre_evenements(etat, ancien, et)
                if self._heure_depart is None:
                    self.heure_fiable()
                muret.suivre_flux(self, etat, et)

    def heure_fiable(self):
        """L'heure du jeu, sauf si elle passe en accéléré (réglage de LMU) : elle ne dit alors plus quand on roule."""
        s = self.dernier["session"]
        heure, et = s.get("heure_du_jour"), s.get("temps_ecoule_s")
        if not heure or et is None:
            return None
        h, m = heure.split(":")
        minutes = int(h) * 60 + int(m)
        if self._heure_depart is None or et < self._heure_depart[1]:
            self._heure_depart = (minutes, et)
        m0, et0 = self._heure_depart
        reel = (et - et0) / 60
        if reel >= 2 and abs((minutes - m0) % 1440 - reel) > 1.5 + reel * 0.1:
            return None
        return heure

    def _suivre_damier(self, etat):
        """Course au temps : le drapeau tombe quand le leader passe la ligne, chrono écoulé."""
        if self.drapeau_a_damier or etat["session"].get("temps_restant_s") != 0:
            return
        tete = next((l for l in etat.get("classement", []) if l.get("position") == 1), None)
        if tete is None:
            return
        if self._tours_chrono_zero is None:
            self._tours_chrono_zero = {l["_id"]: l["tours"] for l in etat["classement"]}
        self.drapeau_a_damier = tete["tours"] > self._tours_chrono_zero.get(tete["_id"], tete["tours"])

    def _noter_fcy(self, actif, et):
        en_cours = bool(self.periodes_fcy) and self.periodes_fcy[-1][1] is None
        if actif and not en_cours:
            self.periodes_fcy.append([et, None])
        elif en_cours and not actif:
            self.periodes_fcy[-1][1] = et

    # ------------------------------------------------------------------ toutes les voitures
    def _suivre_voitures(self, etat, et):
        L = self.longueur
        nb_cp = max(1, int(L // PAS_CP_M))
        for ligne in etat.get("classement", []):
            v = self.voitures.get(ligne["_id"])
            if v is None:
                v = self.voitures[ligne["_id"]] = Voiture(ligne)
            v.maj(ligne)
            # Tour terminé ?
            if ligne["tours"] > v.tours_vus:
                muret.noter_passage(v, ligne)
                if ligne["tours"] == v.tours_vus + 1:
                    v.attente = {"num": ligne["tours"], "et": et, "ancien_temps": ligne["dernier_tour_s"],
                                 "stands": v.stands_pendant_tour, "vmax": v.vmax_tour.get(ligne["tours"] - 1), "courbe": v.courbe}
                v.courbe = []
                v.tours_vus = ligne["tours"]
                v.stands_pendant_tour = bool(ligne["aux_stands"])
            if v.attente and (ligne["dernier_tour_s"] != v.attente["ancien_temps"] or et - v.attente["et"] > 2.5):
                if ligne["dernier_tour_s"]:
                    eau = archive.mouille(ligne.get("compose_avant"), etat.get("meteo", {}).get("humidite_piste_moy_pct"))
                    v.tours.append({"num": v.attente["num"], "temps": ligne["dernier_tour_s"],
                                    "secteurs": ligne["secteurs_dernier_tour"], "stands": v.attente["stands"],
                                    "fin_et": v.attente["et"], "vmax": _arrondi(v.attente.get("vmax"), 0), "mouille": eau})
                    ref = v.meilleures_courbes.get(eau)
                    if not v.attente["stands"] and (ref is None or ligne["dernier_tour_s"] < ref["temps"]):
                        c = archive.courbe(v.attente["num"], ligne["dernier_tour_s"], v.attente["courbe"], L, eau)
                        if c:
                            v.meilleures_courbes[eau] = c
                v.attente = None
            # Arrêts aux stands
            if ligne["aux_stands"]:
                v.stands_pendant_tour = True
            muret.suivre_arret(v, ligne, et, L)
            if ligne["aux_stands"] and not v.aux_stands:
                if v.tour_dernier_arret is not None and ligne["tours"] - v.tour_dernier_arret > 2:
                    v.longueurs_relais.append(ligne["tours"] - v.tour_dernier_arret)
                v.tour_dernier_arret = ligne["tours"]
            v.aux_stands = bool(ligne["aux_stands"])
            # Points de passage (temps à chaque tranche de 50 m)
            c = ligne["tours"] * L + ligne["distance_tour_m"]
            vit = ligne.get("vitesse_kmh") or 0.0
            v.courbe.append((ligne["distance_tour_m"], vit))
            # Vitesse de pointe du tour (hors stands, et on ignore une valeur aberrante isolée)
            if not ligne["aux_stands"] and 0 < vit < 420 and (v.dernier_v is None or abs(vit - v.dernier_v) < 40):
                if vit > v.vmax_tour.get(ligne["tours"], 0):
                    v.vmax_tour[ligne["tours"]] = vit
                for vieux in [n for n in v.vmax_tour if n < ligne["tours"] - 2]:
                    del v.vmax_tour[vieux]
            if v.dernier_c is not None and 0 < c - v.dernier_c < L / 2 and et > v.dernier_t:
                k0 = math.floor(v.dernier_c / PAS_CP_M) + 1
                k1 = math.floor(c / PAS_CP_M)
                for k in range(k0, k1 + 1):
                    pos = k * PAS_CP_M
                    n_tour = int(pos // L)
                    idx = int(round((pos - n_tour * L) / PAS_CP_M))
                    if idx >= nb_cp:
                        continue
                    f = (pos - v.dernier_c) / (c - v.dernier_c)
                    liste = v.cp.setdefault(n_tour, [None] * nb_cp)
                    vitesses = v.cp_vitesse.setdefault(n_tour, [None] * nb_cp)
                    liste[idx] = v.dernier_t + f * (et - v.dernier_t)
                    vitesses[idx] = v.dernier_v + f * (vit - v.dernier_v)
                for vieux in [n for n in v.cp if n < ligne["tours"] - TOURS_CP_GARDES]:
                    del v.cp[vieux]
                    v.cp_vitesse.pop(vieux, None)
            avant_t, avant_v = v.dernier_t, v.dernier_v
            v.dernier_c, v.dernier_t, v.dernier_v = c, et, vit
            if self.zones and vit > 0:
                d = ligne["distance_tour_m"]
                # Début du freinage : première forte décélération (> 25 km/h par seconde) dans les 700 m
                # avant le point le plus lent du virage. Même méthode pour toutes les voitures (le jeu ne
                # donne les pédales que pour le pilote) : les comparaisons restent justes.
                if (avant_v is not None and avant_t is not None and 0 < et - avant_t < 0.5 and not ligne["aux_stands"]
                        and (avant_v - vit) / (et - avant_t) > 25):
                    # le prochain virage devant la voiture
                    iz, z = min(enumerate(self.zones), key=lambda x: (x[1][2] - d) % L)
                    avant_apex = (z[2] - d) % L
                    if avant_apex <= 700 and avant_v > z[3] + 15:
                        tour_apex = ligne["tours"] + (1 if d > z[2] else 0)
                        fr = v.freinage.setdefault(tour_apex, [None] * len(self.zones))
                        if len(fr) == len(self.zones) and fr[iz] is None:
                            fr[iz] = round(avant_apex + vit / 3.6 * (et - avant_t) / 2)
                for vieux in [n for n in v.freinage if n < ligne["tours"] - TOURS_CP_GARDES]:
                    del v.freinage[vieux]
                for iz, (debut, fin, _, _) in enumerate(self.zones):
                    if debut <= d < fin:
                        mins = v.vmin.setdefault(ligne["tours"], [None] * len(self.zones))
                        if len(mins) == len(self.zones) and (mins[iz] is None or vit < mins[iz]):
                            mins[iz] = vit
                        break
                for vieux in [n for n in v.vmin if n < ligne["tours"] - TOURS_CP_GARDES]:
                    del v.vmin[vieux]

    # ------------------------------------------------------------------ le pilote
    def _suivre_joueur(self, etat, ancien, et):
        j = etat["joueur"]
        c = etat.get("carburant", {})
        p = etat.get("pneus", {})
        dr = etat.get("drapeaux", {})
        usure = {r: p[r]["usure_restante_pct"] for r in ROUES if r in p}
        if None in usure.values():   # valeur illisible un instant : on ne touche à rien
            usure = {}
        stock_pneus.compter(self, j["tours_completes"], (p.get("AVG") or {}).get("compose"), list(usure.values()))

        # Pneus neufs ? (l'usure restante remonte)
        if usure and (self.usure_debut_pneus is None or
                      sum(usure.values()) > sum(self.dernier_usure.values()) + 4):
            # Première lecture en pleine course avec des pneus entamés : leur âge exact est inconnu
            self.age_pneus_connu = (self.usure_debut_pneus is not None or j["tours_completes"] < 1
                                    or min(usure.values()) >= 98)
            if self.usure_debut_pneus is not None:
                self._evenement(et, j["tours_completes"], "Pneus neufs montés.")
            self.usure_debut_pneus = dict(usure)
            self.tour_debut_pneus = j["tours_completes"]
        if usure:
            self.dernier_usure = usure
        # Freins neufs (API web) : on retient l'épaisseur la plus grande vue
        epaisseurs = [p[r].get("frein_epaisseur_mm") for r in ROUES if r in p]
        if all(epaisseurs) and epaisseurs:
            if self.freins_mm_neufs is None and j["tours_completes"] > 1:
                self.freins_neufs_connus = False    # premier relevé en pleine course : déjà usés, on ne sait pas de combien
            elif self.freins_mm_neufs is not None and sum(epaisseurs) > sum(self.freins_mm_neufs) + 1:
                self.freins_neufs_connus = True
            if self.freins_mm_neufs is None or sum(epaisseurs) > sum(self.freins_mm_neufs) + 1:
                self.freins_mm_neufs = epaisseurs

        # Relais : un nouveau commence à la sortie des stands (ou au tout début)
        litres = c.get("litres")
        ve = c.get("energie_virtuelle_pct")
        if not self.relais or (ancien.get("joueur", {}).get("aux_stands") and not j["aux_stands"]):
            if self.relais:
                self.relais[-1]["fin_tour"] = j["tours_completes"]
            self.relais.append({"num": len(self.relais) + 1, "debut_tour": j["tours_completes"], "debut_et": et,
                                "carbu_debut": litres, "ve_debut": ve, "fin_tour": None})
        # Ravitaillement détecté
        ancien_c = ancien.get("carburant", {}) if ancien else {}
        # À 10 lectures par seconde le plein monte par petites touches (0,2 L) : toute hausse nette compte
        if any(a is not None and b is not None and a > b + 0.05
               for a, b in ((litres, ancien_c.get("litres")), (ve, ancien_c.get("energie_virtuelle_pct")))):
            if self.tour_en_cours:
                self.tour_en_cours["ravitaillement"] = True

        # Tour en cours : on accumule
        tc = self.tour_en_cours
        if tc is None or j["tours_completes"] != tc["base"]:
            if tc is not None and j["tours_completes"] == tc["base"] + 1:
                self._finir_tour(tc, etat, et)
            self.tour_en_cours = tc = {
                "base": j["tours_completes"], "debut_et": et,
                "carbu": litres, "ve": ve, "usure": dict(usure),
                "complet": tc is not None and j["tours_completes"] == tc["base"] + 1,
                "stands_debut": j["aux_stands"], "stands": j["aux_stands"], "jaune": False, "invalide": False,
                "ravitaillement": False, "trace": [], "chrono": [], "points": [], "temps_pneus": {r: [] for r in ROUES},
                "secteur_jaune": False, "choc": False,
            }
        if j["aux_stands"]:
            tc["stands"] = True
        # Trafic : temps passé à moins d'une seconde derrière une voiture d'une AUTRE classe (plus lente)
        dt = et - tc.get("dernier_et", et)
        tc["dernier_et"] = et
        if 0 < dt < 1 and not j["aux_stands"] and (j.get("vitesse_kmh") or 0) > 30:
            gene = strategie.gene_trafic(etat, self.longueur)
            if gene:
                tc["trafic_s"] = tc.get("trafic_s", 0.0) + dt
                tc.setdefault("trafic_voitures", set()).add(gene)
        if dr.get("full_course_yellow") or dr.get("drapeau_rouge"):
            tc["jaune"] = True
        if dr.get("jaunes_par_secteur", {}).get(f"S{j.get('secteur_actuel')}"):
            tc["secteur_jaune"] = True
        if j.get("tour_invalide"):
            tc["invalide"] = True
        dg, avant_choc = etat.get("degats") or {}, ((ancien or {}).get("degats") or {}).get("dernier_choc_temps_s")
        if dg.get("dernier_choc_temps_s") not in (None, avant_choc) and (dg.get("dernier_choc_force") or 0) >= FORCE_CHOC:
            tc["choc"] = True               # le temps perdu dans le choc n'est ni mon rythme, ni l'effet des dégâts
        if j.get("vitesse_kmh") is not None:
            tc["trace"].append((j["distance_tour_m"], j["vitesse_kmh"]))
            tc["chrono"].append(et)
            if self.plan_circuit is None and j.get("x_m") is not None:
                tc["points"].append((j["distance_tour_m"], j["x_m"], j["z_m"]))
            if not j["aux_stands"] and j["vitesse_kmh"] > tc.get("vmax", 0):
                tc["vmax"] = j["vitesse_kmh"]
        aj = ancien.get("joueur") if ancien else None
        if self.carte and aj and aj.get("secteur_actuel") != j.get("secteur_actuel") and not j["aux_stands"]:
            self.carte.noter_secteur(aj.get("secteur_actuel"), j.get("secteur_actuel"), j.get("distance_tour_m") or 0)
        for r in ROUES:
            if r in p:
                tc["temps_pneus"][r].append(p[r]["temp_moy_c"])
        # Freins : température maxi du tour (avant / arrière) et le virage où l'avant est le plus chaud
        if p and not j["aux_stands"]:
            av = max((p[r].get("temp_frein_c") or 0) for r in ("AVG", "AVD") if r in p) if "AVG" in p else 0
            ar = max((p[r].get("temp_frein_c") or 0) for r in ("ARG", "ARD") if r in p) if "ARG" in p else 0
            if av > tc.get("frein_av_max", 0):
                tc["frein_av_max"] = av
                tc["frein_av_ou"] = self.carte.situer(j.get("distance_tour_m")) if self.carte else None
            tc["frein_ar_max"] = max(tc.get("frein_ar_max", 0), ar)

    def _finir_tour(self, tc, etat, et):
        j = etat["joueur"]
        c = etat.get("carburant", {})
        p = etat.get("pneus", {})
        m = etat.get("meteo", {})
        num = tc["base"] + 1
        conso = None
        if tc["complet"] and tc["carbu"] is not None and c.get("litres") is not None and not tc["ravitaillement"]:
            conso = tc["carbu"] - c["litres"]
            conso = conso if 0 < conso < 60 else None
        conso_ve = None
        if tc["complet"] and tc["ve"] is not None and c.get("energie_virtuelle_pct") is not None and not tc["ravitaillement"]:
            conso_ve = tc["ve"] - c["energie_virtuelle_pct"]
            conso_ve = conso_ve if 0 < conso_ve < 60 else None
        usure_tour = {}
        for r in ROUES:
            if r in p and r in tc["usure"]:
                d = tc["usure"][r] - p[r]["usure_restante_pct"]
                if 0 <= d < 30:
                    usure_tour[r] = round(d, 2)
        tour = {
            "num": num,
            "temps": None,  # complété quand le jeu publie le temps (voir _completer_temps)
            "secteurs": None,
            "fin_et": et,
            "conso_l": _arrondi(conso, 3),
            "conso_ve_pct": _arrondi(conso_ve, 3),
            "carbu_fin_l": c.get("litres"),
            "ve_fin_pct": c.get("energie_virtuelle_pct"),
            "usure_pct": usure_tour,
            "usure_restante": {r: p[r]["usure_restante_pct"] for r in ROUES if r in p},
            "temp_pneus_moy": {r: _arrondi(_moyenne(v)) for r, v in tc["temps_pneus"].items() if v},
            "sortie_stands": tc["stands_debut"],
            "entree_stands": tc["stands"] and not tc["stands_debut"],
            "jaune": tc["jaune"],
            "secteur_jaune": tc["secteur_jaune"],
            "choc": tc["choc"],
            "invalide": tc["invalide"],
            "complet": tc["complet"],
            "position": j["position"],
            "position_classe": j["position_classe"],
            "temp_piste_c": m.get("temp_piste_c"),
            "pluie_pct": m.get("pluie_pct"),
            "relais": self.relais[-1]["num"] if self.relais else 1,
            "vmax": _arrondi(tc.get("vmax"), 0),
            "frein_av_max_c": _arrondi(tc.get("frein_av_max"), 0),
            "frein_ar_max_c": _arrondi(tc.get("frein_ar_max"), 0),
            "frein_av_ou": tc.get("frein_av_ou"),
            "humidite_piste_pct": m.get("humidite_piste_moy_pct"),
            "compose": p.get("AVG", {}).get("compose"),
            "trafic_s": _arrondi(tc.get("trafic_s"), 1),
            "age_pneus": tc["base"] - self.tour_debut_pneus + 1,
            "aero_degats_pct": etat.get("degats", {}).get("aero_degats_pct"),
            "pilote": j.get("pilote"),
            "ecarts": archive.ecarts_classe(etat),
            "_trace": tc["trace"],
            "_chrono": tc["chrono"],
        }
        if self.plan_circuit is None and tc["complet"] and not tc["stands"]:
            self.plan_circuit = archive.reechantillonner(tc["points"], self.longueur)
        self.tours_joueur.append(tour)

    def _completer_temps(self):
        """Le temps du tour est publié par le jeu un peu après le passage de la ligne."""
        moi = self.voitures.get(self.dernier.get("joueur", {}).get("_id"))
        if not moi:
            return
        par_num = {t["num"]: t for t in moi.tours}
        for tour in self.tours_joueur[-5:]:
            if tour["temps"] is None and tour["num"] in par_num:
                tour["temps"] = par_num[tour["num"]]["temps"]
                tour["secteurs"] = par_num[tour["num"]]["secteurs"]
                tour["propre"] = (tour["complet"] and not tour["sortie_stands"] and not tour["entree_stands"]
                                  and not tour["jaune"] and not tour["invalide"] and not tour["choc"])
                self._trier_tours()
                self._apres_tour(tour)

    def _trier_tours(self):
        """Le genre de chaque tour (telemetrie/tours.py), revu à chaque passage : un tour lent se comprend avec ceux d'après."""
        chronos = [t for t in self.tours_joueur if t.get("temps")]
        for t, r in zip(chronos, tours_tri.classer(chronos, pente=self.acquis.get("degradation"))):
            t.update(genre=r["genre"], perte_s=r["perte_s"])
        self._chauffe = {}

    def chauffe_pneus(self, eau=None):
        """Ce que coûte un train neuf sur la piste du moment (tours.chauffe) : cette session d'abord, puis les sessions gardées."""
        eau = self.piste_mouillee() if eau is None else eau
        if eau not in self._chauffe:
            ici = tours_tri.chauffe([self.tours_joueur], eau, pente=self.acquis.get("degradation"))
            avant = (self.acquis.get("chauffe") or {}).get("pluie" if eau else "sec") or {}
            self._chauffe[eau] = ici if ici.get("sortie_vue") or not avant else {**avant, "des_essais": True}
        return self._chauffe[eau]

    def _apres_tour(self, tour):
        """Un tour du pilote est complet (temps connu) : référence virages, record, disque."""
        propres = [t for t in self.tours_joueur if t.get("propre") and t["temps"]]
        if tour.get("propre") and tour["temps"]:
            meilleur = min(t["temps"] for t in propres)
            if tour["temps"] == meilleur:
                if len(propres) > 1:
                    self._evenement(tour["fin_et"], tour["num"], "Meilleur tour personnel.")
                if len(tour["_trace"]) > 50:
                    self.trace_ref = tour["_trace"]
                    nouvelles = (zones_mesurees(self.trace_ref, self.carte.zones_fixes() if self.carte else [])
                                 or detecter_virages(self.trace_ref, self.longueur))
                    if len(nouvelles) != len(self.zones):
                        for v in self.voitures.values():
                            v.vmin = {}
                            v.freinage = {}
                    self.zones = nouvelles
                    if self.carte and nouvelles:
                        self.carte.recaler(nouvelles)
                        with self._verrou_rapide:
                            self.coach.changer_carte(self.carte)
        self._garder_courbes(tour)
        # Garder la mémoire raisonnable : on ne garde les courbes que des derniers tours
        for t in self.tours_joueur[:-3]:
            t["_trace"] = t["_chrono"] = []
        self._enregistrer(tour)
        self._memoriser(tour)

    def _garder_courbes(self, tour):
        """Pour revoir la session : temps passé dans chaque virage, et vitesse du meilleur tour de chaque relais."""
        moi = self.voitures.get(self.dernier["joueur"]["_id"])
        n = tour["num"] - 1
        if moi and tour.get("propre"):
            tour["passages"] = archive.passages(moi.cp.get(n))
        c = None
        if tour["complet"] and not tour["sortie_stands"] and not tour["entree_stands"]:
            c = archive.courbe(tour["num"], tour["temps"], tour["_trace"], self.longueur, archive.tour_mouille(tour))
        if c is None:
            return
        pleine = courbes.courbe([(d, v, h) for (d, v), h in zip(tour["_trace"], tour["_chrono"])], self.longueur)
        if pleine:
            c["t"] = pleine["t"]
            self.courbes_tours[str(tour["num"])] = pleine   # tous les tours complets : il choisit lesquels comparer
        self.courbe_derniere = c
        if tour.get("propre"):
            siennes = sorted([c, *(x for x in self.mes_meilleures if x["mouille"] == c["mouille"])], key=lambda x: x["temps"])[:2]
            self.mes_meilleures = siennes + [x for x in self.mes_meilleures if x["mouille"] != c["mouille"]]
            garde = self.vitesses_relais.get(str(tour["relais"]))
            if garde is None or tour["temps"] < garde["temps"]:
                self.vitesses_relais[str(tour["relais"])] = c

    # ------------------------------------------------------------------ mémoire longue (V1.0)
    def contexte_memoire(self, etat=None):
        """Clé « voiture × circuit × conditions » pour la mémoire longue."""
        e = etat or self.dernier
        s, j, m = e.get("session", {}), e.get("joueur", {}), e.get("meteo", {})
        return {"circuit": s.get("circuit"), "cle_circuit": identifiant(s.get("circuit"), s.get("longueur_circuit_m")),
                "voiture": e.get("voiture", {}).get("modele") or j.get("voiture"),
                "classe": j.get("classe"), "type_session": s.get("type"), "longueur_m": s.get("longueur_circuit_m"),
                "capacite_l": e.get("carburant", {}).get("capacite_l"), "temp_piste_c": m.get("temp_piste_c"),
                "humidite_piste_pct": m.get("humidite_piste_moy_pct"),
                "session": f"{s.get('circuit')}|{s.get('type')}|{self._debut_session}"}

    def _charger_memoire(self, etat):
        self._debut_session = time.strftime("%Y-%m-%d %H:%M")
        if not self.memoire:
            return
        try:
            ctx = self.contexte_memoire(etat)
            h = self.memoire.habitudes(ctx["cle_circuit"], ctx["voiture"])
            if h and h.get("virages"):
                with self._verrou_rapide:
                    self.coach.charger_habitudes(h)
            self._refs_memoire = self.memoire.references(ctx["cle_circuit"], ctx["voiture"], etat.get("meteo"),
                                                         longueur_m=ctx["longueur_m"])
            self._charger_acquis(etat)
        except Exception as err:  # la mémoire est un bonus : jamais bloquante
            self.erreur = f"mémoire longue : {err}"

    def _charger_acquis(self, etat):
        """Ce que les essais disent pour la gomme montée et la piste du moment (relu si l'une ou l'autre change)."""
        self._compose_acquis = etat.get("pneus", {}).get("AVG", {}).get("compose")
        self.acquis = acquis.charger(self.memoire, self.contexte_memoire(etat), etat.get("meteo"), self._compose_acquis)
        if self.dossier_historique:
            self._chauffe = {}
            self.acquis["chauffe"] = archive.chauffes(self.dossier_historique.parent / archive.DOSSIER, etat)

    def _memoriser(self, tour):
        """Chaque tour terminé part dans la base locale (et l'arrêt mesuré, les habitudes, la conso des rivaux)."""
        if not self.memoire:
            return
        try:
            ctx = self.contexte_memoire()
            self.memoire.enregistrer_tour(ctx, {k: v for k, v in tour.items() if not k.startswith("_")})
            tours = [t for t in self.tours_joueur if t.get("temps")]
            if tour.get("sortie_stands") and len(tours) >= 2 and tours[-2].get("entree_stands"):
                perte, mesuree = self.perte_arret()
                if mesuree and not self._passage_au_garage(tour["num"] - 1):
                    self.memoire.enregistrer_arret(ctx, {"tour": tour["num"] - 1, "perte_s": round(perte, 1),
                                                         "pneus": tour.get("age_pneus") == 1, "details": HORS_GARAGE})
            if tour["num"] % 3 == 0:
                with self._verrou_rapide:
                    h = self.coach.habitudes()
                if h.get("virages"):
                    self.memoire.enregistrer_habitudes(ctx["cle_circuit"], ctx["voiture"], h, session=ctx["session"])
                for v in self.voitures.values():
                    c = muret.conso_voiture(v)
                    if v.id != self.dernier["joueur"]["_id"] and (c.get("conso_l") or c.get("conso_ve")):
                        self.memoire.enregistrer_conso_rival(ctx["cle_circuit"], muret.modele_voiture(v.voiture), v.classe,
                                                             c.get("conso_l"), c.get("conso_ve"),
                                                             session_cle=ctx["session"])
                self._refs_memoire = self.memoire.references(ctx["cle_circuit"], ctx["voiture"], self.dernier.get("meteo"),
                                                             longueur_m=ctx["longueur_m"])
                self.memoire.enregistrer_cout_arret(ctx, plan_course.cout_arret(self))
            if tour["num"] % 3 == 0 or self.dernier.get("pneus", {}).get("AVG", {}).get("compose") != self._compose_acquis:
                self._charger_acquis(self.dernier)
        except Exception as err:
            self.erreur = f"mémoire longue : {err}"

    def _passage_au_garage(self, tour):
        """En essais, rentrer au garage n'est pas un arrêt de course : sa durée ne doit rien apprendre."""
        moi = self.voitures.get(self.dernier["joueur"]["_id"])
        return any(a.get("garage") and abs(a["tour"] - tour) <= 1 for a in (moi.arrets_mesures if moi else []))

    def briefing_avant_course(self):
        """Texte court, calculé en local, à lire avant le départ (référence, conso, arrêts, habitudes)."""
        if not self.memoire or not self.dernier.get("joueur"):
            return None
        ctx = self.contexte_memoire()
        try:
            return self.memoire.briefing_avant_course(ctx["cle_circuit"], ctx["voiture"], self.dernier.get("meteo"),
                                                      self.dernier.get("session", {}).get("temps_restant_s"))
        except Exception:
            return None

    def analyse_coach(self):
        with self._verrou_rapide:
            a = self.coach.analyse()
            a["priorite"] = self.coach.priorite()
            a["rappels"] = self.coach.rappels_habitudes()[:2]
            a["symptomes"] = self.coach.symptomes()
            return a

    def _enregistrer(self, tour):
        if not self.dossier_historique:
            return
        try:
            if self._fichier is None:
                self.dossier_historique.mkdir(parents=True, exist_ok=True)
                circuit, type_session = self.cle_session or ("?", "?")
                nom = f"{time.strftime('%Y-%m-%d_%Hh%M')}_{circuit}_{type_session}".replace(" ", "_")
                nom = "".join(ch for ch in nom if ch.isalnum() or ch in "_-.")
                self._fichier = self.dossier_historique / f"{nom}.jsonl"
            ligne = {k: v for k, v in tour.items() if not k.startswith("_")}
            with open(self._fichier, "a", encoding="utf-8") as f:
                f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            archive.enregistrer(self, self.dossier_historique.parent / archive.DOSSIER)
        except OSError:
            pass

    # ------------------------------------------------------------------ événements et alertes
    def _evenement(self, et, tour, texte):
        self.evenements.append({"et": et, "tour": tour, "texte": texte})

    def _alerte(self, cle, priorite, categorie, texte):
        """priorité : 1 = critique, 2 = importante, 3 = information. Une seule fois par clé."""
        if cle in self._deja_alerte:
            return
        self._deja_alerte.add(cle)
        self.alertes.append((priorite, categorie, texte))

    def prendre_alerte(self, niveau_max, details=False):
        """La plus urgente des alertes en attente dont la priorité <= niveau_max, ou None.
        details=True : renvoie (priorité, catégorie, texte) au lieu du texte seul (radio à deux agents)."""
        with self._verrou:
            for a in [a for a in self.alertes if a[0] > niveau_max]:
                self.alertes.remove(a)  # celles qu'on ne dira pas ne s'accumulent pas
            if not self.alertes:
                return None
            meilleure = min(self.alertes, key=lambda a: a[0])
            self.alertes.remove(meilleure)
            return meilleure if details else meilleure[2]

    def noter_annonce(self, texte):
        with self._verrou:
            self.annonces_faites.append((self.dernier_et, texte))

    def _annoncer_plan(self, etat, j, et, autonomie):
        """Le plan de course à la radio : l'arrêt avec quoi remettre, et l'occasion d'un full course yellow.

        Calculé une fois par tour (à mi-tour, ou dès que l'autonomie tombe à un tour) et toutes les 10 s sous FCY : 20 ms à chaque fois."""
        fcy = bool(etat.get("drapeaux", {}).get("full_course_yellow"))
        mi_tour = (j.get("distance_tour_m") or 0) > 0.5 * self.longueur or (autonomie is not None and autonomie <= 1.2)
        cle = ("fcy", int(et / 10)) if fcy else ("tour", j["tours_completes"]) if mi_tour else None
        if cle is None or cle == self._plan_vu:
            return
        self._plan_vu = cle
        p = plan_course.analyse(self)
        self._plan_fiable = bool(p) and not p["infaisable"]
        relais = self.relais[-1]["num"] if self.relais else 0
        if self._plan_fiable and not p["box"] and p["economie_pct"] >= 0.5:
            self._alerte(("economie", relais), 2, "strategie",
                         f"Lève un peu, {math.ceil(p['economie_pct'])} pour cent à économiser.")
        if not self._plan_fiable or not p["box"] or self.urgence.arret_demande \
                or self.urgence.box_conseille == j["tours_completes"]:
            return      # il rentre déjà : ce que l'arrêt comprend lui a été dit
        if ("plan", relais) in self._deja_alerte:
            return
        quoi = self.urgence.quoi_faire(p["arrets"][0], pneus=False)
        self.urgence.quoi_dit = (j["tours_completes"], quoi)
        if fcy:
            self._alerte(("plan_fcy", relais, len(self.periodes_fcy)), 1, "strategie",
                         f"Box si c'est encore jaune : {quoi}.")
        else:
            self._alerte(("plan", relais), 1, "strategie", f"Box ce tour : {quoi}.")

    def _suivre_evenements(self, etat, ancien, et):
        j = etat["joueur"]
        aj = ancien.get("joueur") if ancien else None
        tour = j["tours_completes"] + 1
        course = etat["session"].get("est_course")
        self._completer_temps()

        if aj:
            # Position : jugée sur la ligne (pas à chaque échange de place dans le trafic)
            if course and j["tours_completes"] != aj["tours_completes"]:
                avant = self._position_ligne
                self._position_ligne = j["position_classe"]
                if avant is not None and avant != j["position_classe"]:
                    self._evenement(et, tour, f"{'Gagne' if j['position_classe'] < avant else 'Perd'} {abs(avant - j['position_classe'])} "
                                              f"place(s) sur le dernier tour : P{j['position_classe']} en classe.")
                    self._alerte(("pos", et), 3, "position", f"P{j['position_classe']}.")
            if j.get("penalites", 0) > aj.get("penalites", 0):
                self._evenement(et, tour, "Pénalité reçue.")
                self._alerte(("penalite", et), 1, "penalite", "Pénalité.")
            if j["aux_stands"] and not aj["aux_stands"]:
                self._evenement(et, tour, "Entrée aux stands.")
            if aj["aux_stands"] and not j["aux_stands"]:
                self._evenement(et, tour, "Sortie des stands.")
        # Drapeaux et incidents (voitures arrêtées, accrochages, abandons) : telemetrie/incidents.py
        for a in self.incidents.observer(etat, ancien, et, self.carte, self.longueur):
            if a.evenement:
                self._evenement(et, tour, a.evenement)
            if a.texte:
                self._alerte(a.cle, a.priorite, "drapeau", a.texte)
        # Dégâts, crevaison, pluie au seuil, demande d'arrêt : telemetrie/force_majeure.py
        dg, adg = etat.get("degats", {}), (ancien.get("degats", {}) if ancien else {})
        self.urgence.observer(etat, ancien, et)
        if dg.get("surchauffe_moteur") and not adg.get("surchauffe_moteur"):
            self._alerte(("surchauffe", tour), 1, "voiture", "Moteur trop chaud, sors de l'aspiration.")
        # Limites de piste
        v, av = etat.get("voiture", {}), (ancien.get("voiture", {}) if ancien else {})
        if (v.get("limites_piste_points") or 0) > (av.get("limites_piste_points") or 0):
            n = v["limites_piste_points"]
            self._evenement(et, tour, f"Limites de piste : {n:g} point(s).")
            par_penalite = etat["session"].get("limites_piste_points_par_penalite")
            reste = f", encore {par_penalite - n:g} avant la pénalité" if par_penalite and par_penalite > n else ""
            self._alerte(("limites", n), 2, "limites", f"Limites de piste{reste}.")
        # Météo
        m, am = etat.get("meteo", {}), (ancien.get("meteo", {}) if ancien else {})
        if m.get("pluie_pct", 0) >= 5 > am.get("pluie_pct", 0):
            self._evenement(et, tour, "La pluie commence.")
            mouillee = (m.get("humidite_piste_moy_pct") or 0) >= self.seuil_pluie_pct
            self._alerte(("pluie", round(et / 300)), 2, "meteo",
                         "Il pleut, la piste est déjà mouillée." if mouillee else "Il pleut, la piste tient encore.")
        if am.get("pluie_pct", 0) >= 5 > m.get("pluie_pct", 0):
            self._evenement(et, tour, "La pluie s'arrête.")
        # Rivaux proches (même classe) : arrêts aux stands
        cl = etat.get("classement", [])
        moi = next((l for l in cl if l["est_joueur"]), None)
        if moi and ancien:
            anciens_stands = {l["_id"]: l["aux_stands"] for l in ancien.get("classement", [])}
            for l in cl:
                if l["est_joueur"] or l["classe"] != moi["classe"]:
                    continue
                if abs(l["position_classe"] - moi["position_classe"]) <= 2 and l["aux_stands"] and not anciens_stands.get(l["_id"], True):
                    devant = l["position_classe"] < moi["position_classe"]
                    self._evenement(et, tour, f"{l['voiture']} (P{l['position_classe']} classe, "
                                              f"{'devant' if devant else 'derrière'}) rentre aux stands.")
                    self._alerte(("rival_stands", l["_id"], l.get("arrets")), 3, "rivaux",
                                 f"{'Devant' if devant else 'Derrière'}, ça rentre aux stands.")
        # Carburant / énergie : alertes calculées depuis l'analyse
        if course and not j["aux_stands"]:
            st = self.analyse_carburant()
            reste = st.get("tours_restants")
            self._annoncer_plan(etat, j, et, reste)
            if reste is not None and st.get("conso_moy") and not self.urgence.arret_demande \
                    and not self.voitures_en_fin(etat):
                limite = "d'énergie" if st.get("limitant") == "énergie virtuelle" else "d'essence"
                relais = self.relais[-1]["num"] if self.relais else 0
                if reste <= 1.2 and self._plan_fiable:
                    pass        # c'est le plan de course qui dit « box », au bon tour et avec quoi remettre
                elif reste <= 1.2:
                    self._alerte(("carbu", relais, 1), 1, "carburant", f"Box, box. Dernier tour {limite}.")
                elif reste <= 2.2:
                    self._alerte(("carbu", relais, 2), 2, "carburant", f"Encore deux tours {limite}.")
                elif reste <= 3.5:
                    self._alerte(("carbu", relais, 3), 3, "carburant", f"Encore trois tours {limite}.")
            # La voiture derrière revient
            ecart = self._menace_derriere(etat)
            if ecart is not None and ecart < 1.0:
                self._alerte(("derriere", tour // 3), 3, "rivaux", "Ça colle derrière." if ecart < 0.35 else "Ça revient derrière.")
        # Fin de course
        restant = etat["session"].get("temps_restant_s")
        if course and restant:
            for minutes in (30, 10, 5):
                if restant <= minutes * 60 < restant + 3:
                    self._alerte(("fin", minutes), 2, "course", f"Encore {minutes} minutes.")

    @staticmethod
    def _menace_derriere(etat):
        """Écart (s) avec la voiture de ma classe juste derrière, si elle se bat vraiment avec moi : même tour,
        en piste, course lancée (ni 1er tour, ni full course yellow). None sinon. Le jeu donne 0 quand l'écart
        n'est pas mesuré (grille, voiture à un tour) : ce n'est pas une menace."""
        j = etat["joueur"]
        if j["tours_completes"] < 1 or etat["session"].get("phase") != "drapeau vert" \
                or etat.get("drapeaux", {}).get("full_course_yellow"):
            return None
        _, derriere = _voisins_classe(etat.get("classement", []), j)
        if not derriere or derriere.get("aux_stands") or derriere.get("statut") != "en course" \
                or (derriere.get("progres_tours") is None
                    and derriere.get("tours_derriere_leader") != j.get("tours_derriere_leader")):
            return None
        s = j.get("ecart_derriere_meme_classe_s")   # None s'il est à un tour
        return s if s and s > 0 else None

    def _dernier_tour_au_temps(self, etat):
        """Course au temps, chrono écoulé : ce tour est-il mon dernier ? Oui, sauf si le leader est derrière
        moi sur la piste : il passera la ligne après moi, et il me restera un tour."""
        leader = next((l for l in etat.get("classement", []) if l.get("position") == 1), None)
        if not leader or leader["est_joueur"]:
            return True
        return leader["distance_tour_m"] >= etat["joueur"]["distance_tour_m"]

    def voitures_en_fin(self, etat):
        """Vrai si la course est sur le point de finir (pas d'alerte de stand inutile)."""
        if etat["session"].get("phase") == "session terminée":
            return True
        if etat["session"].get("temps_restant_s") == 0:  # 0 = temps écoulé (None = course sans limite de temps)
            if self._dernier_tour_au_temps(etat):
                return True
            cb = self.analyse_carburant()
            return (cb.get("tours_restants") or 0) >= 2 - cb["fraction_tour"]
        st = self.analyse_strategie()
        return st.get("arrets_necessaires") == 0

    # ================================================================== ANALYSES
    def analyse(self):
        """Toutes les analyses, prêtes à être résumées pour l'IA."""
        with self._verrou:
            if "analyse" in self._memo:
                return self._memo["analyse"]
            e = self.dernier
            if not e.get("joueur"):
                return {}
            res = {
                "session": self.analyse_session(),
                "meteo": self.analyse_meteo(),
                "rythme": self.analyse_rythme(),
                "moyennes": {n: self.moyenne_tours(n) for n in FENETRES_MOYENNE},
                "vitesses": self.analyse_vitesses(),
                "freins": self.analyse_freins(),
                "position_piste": self.position_piste(),
                "secteurs": self.analyse_secteurs(),
                "carburant": self.analyse_carburant(),
                "strategie": self.analyse_strategie(),
                "pneus": self.analyse_pneus(),
                "rivaux": self.analyse_rivaux(),
                "virages": self.analyse_virages(),
                "muret": muret.analyse_muret(self),
                "strategie_avancee": strategie.analyse(self),
                "prochain_arret": plan_course.fiche_arret(self),
                "stock_pneus": stock_pneus.stock(self),
                "coach": self.analyse_coach(),
                "memoire": self._refs_memoire,
                "acquis": self.acquis,
                "ligne_droite": self.ligne_droite(),
                "flux": muret.resume_flux(self),
                "relais": dict(self.relais[-1]) if self.relais else None,
                "tours": [{k: v for k, v in t.items() if not k.startswith("_")} for t in self.tours_joueur[-6:]],
                "evenements": list(self.evenements)[-8:],
                "annonces": list(self.annonces_faites)[-4:],
                "notes_veille": list(self.notes_veille)[-3:],
            }
            self._memo["analyse"] = res
            return res

    # ------------------------------------------------------------------ API « rangée »
    def moyenne_tours(self, n=5, id_voiture=None):
        """Moyennes sur les n derniers tours PROPRES (hors stands, jaune, tour invalidé, > 107 %).

        id_voiture=None : le pilote (temps, secteurs, conso essence et énergie, vitesse de pointe).
        Sinon une autre voiture (temps, secteurs, vitesse de pointe ; le jeu ne donne pas sa conso).
        "nb" = nombre de tours réellement utilisés (peut être < n en début de relais).
        """
        if id_voiture is None:
            tours = self._propres(n)
            conso = [t["conso_l"] for t in tours if t.get("conso_l")]
            conso_ve = [t["conso_ve_pct"] for t in tours if t.get("conso_ve_pct")]
        else:
            v = self.voitures.get(id_voiture)
            tours = _meme_piste([t for t in (list(v.tours) if v else []) if not t["stands"] and t.get("temps")])
            if tours:
                ref = min(t["temps"] for t in tours)
                tours = [t for t in tours if t["temps"] <= ref * 1.07]
            tours = tours[-n:]
            conso = conso_ve = []
        if not tours:
            return {"n": n, "nb": 0}
        vmax = [t["vmax"] for t in tours if t.get("vmax")]
        return {
            "n": n, "nb": len(tours),
            "temps": _arrondi(_moyenne([t["temps"] for t in tours]), 3),
            "secteurs": _moyenne_secteurs([t.get("secteurs") for t in tours]),
            "conso_l": _arrondi(_moyenne(conso), 2) if conso else None,
            "conso_ve_pct": _arrondi(_moyenne(conso_ve), 2) if conso_ve else None,
            "vmax": _arrondi(_moyenne(vmax), 0) if vmax else None,
            "tours": [t["num"] for t in tours],
        }

    def position_piste(self):
        """Où est le pilote : secteur et repère en mots (« entre Mulsanne et Indianapolis »)."""
        j = self.dernier.get("joueur", {})
        d = j.get("distance_tour_m")
        res = {"secteur": j.get("secteur_actuel")}
        if self.carte:
            res["repere"] = self.carte.situer(d)
        return res

    def analyse_session(self):
        """Type de session (essais, qualification, course...) et ce qui compte dans cette session."""
        s = self.dernier.get("session", {})
        type_ = s.get("type", "")
        categorie = ("course" if type_.startswith("course") else "qualification" if type_.startswith("qualif")
                     else "warm-up" if type_.startswith("warm") else "essais")
        restant, ecoule = s.get("temps_restant_s"), s.get("temps_ecoule_s") or 0
        duree = (restant + ecoule) if restant else None
        res = {"categorie": categorie, "type": type_, "phase": s.get("phase"), "duree_totale_s": duree,
               "temps_restant_s": restant, "avancement_pct": round(ecoule / duree * 100) if duree else None,
               "circuit": s.get("circuit"), "enjeux": ENJEUX[categorie]}
        if self.carte:
            res["circuit_connu"] = self.carte.ref is not None
            res["virages_recales"] = self.carte.recale
            res["secteurs"] = self.carte.description_secteurs()
        if categorie == "qualification" and restant is not None:
            r = self.analyse_rythme()
            tour = r.get("meilleur") or r.get("dernier") or self.dernier.get("joueur", {}).get("tour_estime_s")
            if tour:
                # combien de tours lancés encore possibles (un tour de sortie + tours lancés)
                res["tours_encore_possibles"] = max(0, int(restant // tour))
        return res

    def analyse_meteo(self, seuil_pluie_pct=None):
        """Piste et météo : humidité, tendance sur 10 min, prévisions converties en heures."""
        m = self.dernier.get("meteo", {})
        if not m:
            return {}
        seuil = self.seuil_pluie_pct if seuil_pluie_pct is None else seuil_pluie_pct
        res = {k: m.get(k) for k in ("temp_air_c", "temp_piste_c", "pluie_pct", "nuages", "humidite_piste_moy_pct",
                                     "humidite_piste_min_pct", "humidite_piste_max_pct", "grip_piste", "vent_m_s")}
        p = self.dernier.get("pneus", {})
        res["compose_monte"] = p.get("AVG", {}).get("compose")
        # Tendance : écart avec il y a ~10 minutes
        et = self.dernier_et or 0
        anciens = [x for x in self.meteo_historique if et - x[0] >= 540]
        if anciens:
            a = anciens[-1]
            for i, cle in ((1, "pluie"), (2, "humidite"), (3, "temp_piste")):
                actuel = {"pluie": m.get("pluie_pct"), "humidite": m.get("humidite_piste_moy_pct"),
                          "temp_piste": m.get("temp_piste_c")}[cle]
                if actuel is not None and a[i] is not None:
                    res[f"tendance_{cle}_10min"] = round(actuel - a[i], 1)
        # Pneus pluie : seuil réglable (humidité moyenne de la trajectoire)
        h = m.get("humidite_piste_moy_pct") or 0
        res["seuil_pneus_pluie_pct"] = seuil
        res["pneus_pluie_conseilles"] = h >= seuil
        monte = res["compose_monte"]
        if monte:
            if h >= seuil and monte != "pluie":
                res["avis_pneus"] = f"piste mouillée à {h} % (seuil {seuil} %) : les pneus pluie sont plus rapides"
            elif h < seuil and monte == "pluie" and (m.get("pluie_pct") or 0) < 3:
                res["avis_pneus"] = f"piste à {h} % d'humidité, sous le seuil de {seuil} % : les slicks redeviennent plus rapides"
        # Prévisions : "25 %" de la session -> dans combien de temps
        s = self.analyse_session()
        prev = []
        for x in m.get("previsions") or []:
            frac = x.get("debut")
            y = dict(x)
            if frac is not None and s.get("duree_totale_s"):
                ecoule = s["duree_totale_s"] - (s["temps_restant_s"] or 0)
                y["dans_s"] = round(frac * s["duree_totale_s"] - ecoule)    # < 0 : bloc déjà commencé
                y["fini"] = (frac + 0.2) * s["duree_totale_s"] <= ecoule
                y["en_cours"] = y["dans_s"] <= 0 and not y["fini"]
                debut = et - (ecoule - frac * s["duree_totale_s"])          # ce bloc, à l'horloge de la session
                if (y.get("risque_pluie_pct") or 0) <= RISQUE_NUL_PCT:
                    sous_pluie = [x for x in self.meteo_historique if debut <= x[0] < debut + 0.2 * s["duree_totale_s"]
                                  and (x[1] or 0) >= 3]
                    if len(sous_pluie) >= 3:
                        res["prevision_dementie"] = {"risque_annonce_pct": y.get("risque_pluie_pct") or 0}
            prev.append(y)
        # Depuis quand la pluie et l'eau sur la piste n'ont pas bougé : ce qu'on peut dire quand la prévision ne vaut rien
        if (m.get("pluie_pct") or 0) >= 3 and self.meteo_historique:
            stable = et
            for x in reversed(self.meteo_historique):
                if x[1] != m.get("pluie_pct") or x[2] != m.get("humidite_piste_moy_pct"):
                    break
                stable = x[0]
            res["pluie_stable_min"] = int((et - stable) / 60)
        if prev:
            res["previsions"] = prev
            futur = [x for x in prev if not x.get("fini")]
            if futur:
                pire = max(futur, key=lambda x: x.get("risque_pluie_pct") or 0)
                res["risque_pluie_max_pct"] = pire.get("risque_pluie_pct")
                res["risque_pluie_max_dans_s"] = pire.get("dans_s")
        return res

    def analyse_vitesses(self):
        """Vitesses de pointe : moi (dernier tour, meilleure, moyenne 5) et les voitures proches."""
        j = self.dernier.get("joueur", {})
        tours = [t for t in self.tours_joueur if t.get("vmax")]
        res = {"moi": {"dernier_tour": tours[-1]["vmax"] if tours else None,
                       "meilleure": max(t["vmax"] for t in tours) if tours else None,
                       "moyenne_5": self.moyenne_tours(5).get("vmax")}}
        moi = self.voitures.get(j.get("_id"))
        en_cours = moi.vmax_tour.get(j.get("tours_completes")) if moi else None
        res["moi"]["tour_en_cours"] = _arrondi(en_cours, 0)
        cl = self.dernier.get("classement", [])
        devant, derriere = _voisins_classe(cl, j) if j else (None, None)
        autres = []
        for role, l in (("devant", devant), ("derrière", derriere)):
            if l:
                autres.append((role, l))
        classe = []
        for v in self.voitures.values():
            if v.classe == j.get("classe") and v.id != j.get("_id"):
                vm = [t["vmax"] for t in list(v.tours)[-5:] if t.get("vmax") and not t["stands"]]
                if vm:
                    classe.append((v, sum(vm) / len(vm)))
        res["voisins"] = []
        for role, l in autres:
            m = self.moyenne_tours(5, l["_id"])
            res["voisins"].append({"role": role, "voiture": l["voiture"], "vmax_moy_5": m.get("vmax")})
        if classe:
            vmoy = [x for _, x in classe]
            res["classe"] = {"moyenne": round(sum(vmoy) / len(vmoy)), "max": round(max(vmoy)),
                             "plus_rapide": max(classe, key=lambda x: x[1])[0].voiture}
            if res["moi"]["moyenne_5"]:
                plus_vite = sum(1 for x in vmoy if x > res["moi"]["moyenne_5"])
                res["classe"]["rang_moi"] = plus_vite + 1
                res["classe"]["nb"] = len(vmoy) + 1
        return res

    def analyse_freins(self):
        """Températures maxi des freins par tour (dernier tour, moyenne 5 tours) et où l'avant chauffe le plus."""
        tours = [t for t in self.tours_joueur if t.get("frein_av_max_c") and not t["sortie_stands"]
                 and not t["entree_stands"] and not t["jaune"]]
        if not tours:
            return {}
        d, cinq = tours[-1], tours[-5:]
        return {"dernier_av": d["frein_av_max_c"], "dernier_ar": d.get("frein_ar_max_c"), "ou_av": d.get("frein_av_ou"),
                "moy5_av": _arrondi(_moyenne([t["frein_av_max_c"] for t in cinq]), 0),
                "moy5_ar": _arrondi(_moyenne([t.get("frein_ar_max_c") for t in cinq]), 0)}

    def noter_analyse(self, texte, priorite=2, categorie="analyse"):
        """Une remarque de l'analyse continue par Claude : à dire à la radio + gardée pour le tableau de bord.
        categorie : « analyse » (dite par l'ingénieur) ou « analyse_strategie » (dite par le stratège)."""
        with self._verrou:
            self.notes_veille.append((self.dernier_et, texte))
            self._memo = {}
            self._alerte(("veille", self.dernier_et, texte), priorite, categorie, texte)

    def regler_pneus(self, regles):
        with self._verrou:
            self.pneus_regles = regles
            self._memo.clear()

    def piste_mouillee(self):
        """Mon dernier tour chronométré était-il sous la pluie ?"""
        return next((archive.tour_mouille(t) for t in reversed(self.tours_joueur) if t.get("temps")), False)

    def _meilleur_ailleurs(self, meilleur):
        """Mon meilleur tour de la session a été fait sur l'autre piste (sec quand il pleut) : {mouille, comparable : le meilleur ici}."""
        t = next((t for t in self.tours_joueur if t.get("temps") and meilleur and abs(t["temps"] - meilleur) < 0.002), None)
        if t is None or archive.tour_mouille(t) == self.piste_mouillee():
            return None
        return {"mouille": archive.tour_mouille(t), "comparable": min((x["temps"] for x in self._propres()), default=None)}

    def _propres(self, n=None, relais=None):
        tours = [t for t in self.tours_joueur if t.get("propre") and t.get("temps")]
        if relais is not None:
            tours = [t for t in tours if t["relais"] == relais]
        eau = self.piste_mouillee()   # la pluie arrive ou s'en va : les tours d'avant ne servent plus de référence
        tours = [t for t in tours if archive.tour_mouille(t) == eau]
        if tours:  # on écarte les tours très lents (trafic, faute) : > 107 % du meilleur
            ref = min(t["temps"] for t in tours)
            tours = [t for t in tours if t["temps"] <= ref * 1.07]
            tours = [t for t in tours if t.get("genre") not in ("chauffe", "erreur")] or tours   # pneus froids, sortie de piste
        return tours[-n:] if n else tours

    def analyse_rythme(self):
        j = self.dernier["joueur"]
        tous = [t for t in self.tours_joueur if t.get("temps")]
        propres = self._propres()
        recents = [t["temps"] for t in propres[-3:]]
        relais = self.relais[-1]["num"] if self.relais else None
        du_relais = [t["temps"] for t in self._propres(relais=relais)]
        ailleurs = self._meilleur_ailleurs(j.get("meilleur_tour_s"))
        return {
            "dernier": j.get("dernier_tour_s"),
            "dernier_propre": tous[-1].get("propre") if tous else None,
            "meilleur": j.get("meilleur_tour_s"),
            "meilleur_ailleurs": ailleurs,
            "moyenne_3": _arrondi(_moyenne(recents), 3) if recents else None,
            "moyenne_5": _arrondi(_moyenne([t["temps"] for t in propres[-5:]]), 3) if len(propres) >= 5 else None,
            "moyenne_10": _arrondi(_moyenne([t["temps"] for t in propres[-10:]]), 3) if len(propres) >= 10 else None,
            "regularite": _arrondi(statistics.pstdev(recents), 2) if len(recents) >= 3 else None,
            "tendance_relais_s_par_tour": _arrondi(_pente(du_relais), 2),
            "delta_live": None if ailleurs else j.get("delta_meilleur_tour_s"),   # le jeu compare au meilleur, sec ou pas
            "tours_propres": len(propres),
            "derniers": [(t["num"], t["temps"], t.get("propre")) for t in tous[-5:]],
        }

    def analyse_secteurs(self):
        e = self.dernier
        j = e["joueur"]
        cl = e.get("classement", [])
        moi = self.voitures.get(j["_id"])
        res = {"dernier": j.get("secteurs_dernier_tour")}
        perso = [t["secteurs"] for t in self._propres() if t.get("secteurs")]
        if moi:  # les tours vus par le classement (au cas où un tour a raté le suivi détaillé)
            perso += [t["secteurs"] for t in moi.tours if not t["stands"] and t.get("secteurs")]
        res["meilleurs_perso"] = _meilleurs_secteurs(perso + [j.get("secteurs_meilleur_tour")])
        if all(res["meilleurs_perso"]):
            res["tour_ideal"] = round(sum(res["meilleurs_perso"]), 3)
        meme_classe = [l for l in cl if l["classe"] == j["classe"]]
        tous_classe = []
        for l in meme_classe:
            v = self.voitures.get(l["_id"])
            tous_classe += [l.get("secteurs_meilleur_tour")]
            if v:
                tous_classe += [t["secteurs"] for t in v.tours if not t["stands"]]
        res["meilleurs_classe"] = _meilleurs_secteurs(tous_classe)
        devant, derriere = _voisins_classe(cl, j)
        for nom, l in (("devant", devant), ("derriere", derriere)):
            if l:
                res[nom] = {"voiture": l["voiture"], "secteurs": l.get("secteurs_dernier_tour"),
                            "moyenne_3": self._moyenne_secteurs(l["_id"])}
        res["moi_moyenne_3"] = _moyenne_secteurs([t["secteurs"] for t in self._propres(3) if t.get("secteurs")])
        # Écarts par secteur précalculés (moi - lui : négatif = je suis plus rapide), sur 1, 3 et 5 tours
        res["ecarts"] = []
        for nom, l in (("devant", devant), ("derriere", derriere)):
            if not l:
                continue
            fiche = {"role": nom, "voiture": l["voiture"]}
            for n in (3, 5):
                a, b = self.moyenne_tours(n).get("secteurs"), self.moyenne_tours(n, l["_id"]).get("secteurs")
                if a and b:
                    fiche[f"moy_{n}"] = [round(x - y, 2) for x, y in zip(a, b)]
            a, b = j.get("secteurs_dernier_tour"), l.get("secteurs_dernier_tour")
            if a and b and all(a) and all(b):
                fiche["dernier"] = [round(x - y, 2) for x, y in zip(a, b)]
            # Tour par tour sur les 5 derniers tours communs (hors stands) + tendance par secteur
            par_tour = self._ecarts_secteurs_par_tour(l["_id"], 5)
            if par_tour:
                fiche["par_tour"] = par_tour
                if len(par_tour) >= 3:
                    fiche["tendance"] = [_arrondi(_pente([x[1][i] for x in par_tour]), 2) for i in range(3)]
            if len(fiche) > 2:
                res["ecarts"].append(fiche)
        return res

    def _ecarts_secteurs_par_tour(self, id_voiture, n=5):
        """[(n° de tour, [écart S1, S2, S3])] sur les n derniers tours bouclés par les deux voitures (moi - lui)."""
        moi = self.voitures.get(self.dernier["joueur"]["_id"])
        lui = self.voitures.get(id_voiture)
        if not moi or not lui:
            return []
        mes = {t["num"]: t["secteurs"] for t in moi.tours if not t["stands"] and t.get("secteurs") and all(t["secteurs"])}
        ses = {t["num"]: t["secteurs"] for t in lui.tours if not t["stands"] and t.get("secteurs") and all(t["secteurs"])}
        communs = sorted(set(mes) & set(ses))[-n:]
        return [(k, [round(a - b, 2) for a, b in zip(mes[k], ses[k])]) for k in communs]

    def _moyenne_secteurs(self, id_voiture):
        v = self.voitures.get(id_voiture)
        if not v:
            return None
        return _moyenne_secteurs([t["secteurs"] for t in list(v.tours)[-3:] if not t["stands"] and t.get("secteurs")])

    def rythme_prevu(self):
        """Temps d'un tour à venir : mes trois derniers tours propres, complétés par les essais en début de course."""
        propres = [t["temps"] for t in self._propres(3)]
        return _arrondi(acquis.completer(propres, self.acquis.get("tour_s"), 0.04)[0], 3)

    def usures_mesurees(self, roue, n=3):
        return [t["usure_pct"][roue] for t in self.tours_joueur[-6:]
                if t.get("usure_pct", {}).get(roue) is not None and not t["sortie_stands"]][-n:]

    def analyse_carburant(self):
        if "carbu" in self._memo:
            return self._memo["carbu"]
        e = self.dernier
        c = e.get("carburant", {})
        j = e["joueur"]
        valides = [t for t in self.tours_joueur if t.get("conso_l") and t["complet"] and not t["sortie_stands"]
                   and not t["entree_stands"] and not t["jaune"]]
        valides_ve = [t for t in self.tours_joueur if t.get("conso_ve_pct") and t["complet"] and not t["sortie_stands"]
                      and not t["entree_stands"] and not t["jaune"]]
        # Sous la pluie on brûle moins, et pas dans les mêmes proportions : dès qu'un tour existe sur la piste du moment, eux seuls comptent
        eau = self.piste_mouillee()
        valides, valides_ve = ([t for t in v if archive.tour_mouille(t) == eau] or v for v in (valides, valides_ve))
        conso = [t["conso_l"] for t in valides[-5:]]
        conso_ve = [t["conso_ve_pct"] for t in valides_ve[-5:]]
        moy, essais_l = acquis.completer(conso, self.acquis.get("conso_l"), acquis.ECART_CONSO)
        moy_ve, essais_ve = acquis.completer(conso_ve, self.acquis.get("conso_ve") if c.get("energie_virtuelle_pct") is not None
                                             else None, acquis.ECART_CONSO)
        # Pas encore de tour complet : estimation sur le tour en cours
        tc = self.tour_en_cours
        fraction = (j.get("distance_tour_m") or 0) / self.longueur if self.longueur else 0
        estime = False
        if moy is None and tc and tc["complet"] and tc["carbu"] is not None and fraction > 0.3 and c.get("litres") is not None:
            moy, estime = (tc["carbu"] - c["litres"]) / fraction, True
            moy = moy if moy > 0 else None
        if moy_ve is None and tc and tc["complet"] and tc["ve"] is not None and fraction > 0.3 and c.get("energie_virtuelle_pct") is not None:
            moy_ve = (tc["ve"] - c["energie_virtuelle_pct"]) / fraction
            moy_ve = moy_ve if moy_ve > 0 else None
        litres, ve = c.get("litres"), c.get("energie_virtuelle_pct")
        t_carbu = litres / moy if moy and litres is not None else None
        t_ve = ve / moy_ve if moy_ve and ve is not None else None
        options = [(t_carbu, "essence"), (t_ve, "énergie virtuelle")]
        options = [o for o in options if o[0] is not None]
        reste, limitant = min(options) if options else (None, None)
        # Ce tour-ci, consommé jusqu'ici
        tour_actuel_l = (tc["carbu"] - litres) if tc and tc["carbu"] is not None and litres is not None and tc["complet"] else None
        res = {
            "litres": litres,
            "capacite_l": c.get("capacite_l"),
            "ve_pct": ve,
            "conso_moy": _arrondi(moy, 2),
            "conso_moy_5": _arrondi(_moyenne(conso), 2) if conso else None,
            "conso_min": min(conso) if conso else None,
            "conso_max": max(conso) if conso else None,
            "conso_derniers": [_arrondi(x, 2) for x in conso],
            "conso_ve_moy": _arrondi(moy_ve, 2),
            "conso_ve_derniers": [_arrondi(x, 2) for x in conso_ve],
            "estimation_provisoire": estime,
            "ratio_consomme": tours_tri.ratio_consomme(valides_ve[-20:])      # litres brûlés pour 1 % d'énergie
            or (round(self.acquis["conso_l"] / self.acquis["conso_ve"], 4) if self.acquis.get("conso_l") and self.acquis.get("conso_ve") else None),
            "conso_des_essais": essais_l or essais_ve,      # moins de trois tours mesurés : les essais complètent
            "tours_restants_essence": _arrondi(t_carbu),
            "tours_restants_ve": _arrondi(t_ve),
            "tours_restants": _arrondi(reste),
            "limitant": limitant,
            # Voiture à énergie dont le jeu ne donne pas l'énergie : l'essence seule ferait croire qu'on a le temps
            "energie_inconnue": ve is None and classe_a_energie(j.get("classe")),
            "fraction_tour": round(fraction, 2),
            "tour_actuel_conso_l": _arrondi(tour_actuel_l, 2),
            "batterie_pct": c.get("batterie_pct"),
            "arret_estime_s": c.get("arret_estime_s"),
            "menu_stands": c.get("menu_stands"),
        }
        self._memo["carbu"] = res
        return res

    def autonomie_precise(self):
        """Autonomie en tours sans arrondi (essence ou énergie, la plus courte), conso moyenne sur 5 tours."""
        cb = self.analyse_carburant()
        if cb.get("conso_des_essais"):
            return min(cb[reste] / cb[conso] for reste, conso in (("litres", "conso_moy"), ("ve_pct", "conso_ve_moy"))
                       if cb.get(reste) is not None and cb.get(conso))
        options = []
        if cb.get("litres") is not None and (cb.get("conso_moy_5") or cb.get("conso_moy")):
            options.append(cb["litres"] / (cb.get("conso_moy_5") or cb["conso_moy"]))
        if cb.get("ve_pct") is not None and cb.get("conso_ve_moy"):
            options.append(cb["ve_pct"] / (_moyenne(cb.get("conso_ve_derniers") or []) or cb["conso_ve_moy"]))
        return min(options) if options else None

    def analyse_strategie(self):
        """Fin de course, arrêts nécessaires, économie pour gagner un tour ou un arrêt."""
        if "strat" in self._memo:
            return self._memo["strat"]
        e = self.dernier
        s, j = e["session"], e["joueur"]
        cb = self.analyse_carburant()
        rythme = self.analyse_rythme()
        res = {}
        tour_moyen = self.rythme_prevu() or rythme["meilleur"] or j.get("tour_estime_s")
        f = cb["fraction_tour"]
        position_tours = j["tours_completes"] + f
        # Tours restants jusqu'au drapeau à damier (à mon rythme)
        restant = None
        relais_max = []             # durée maxi d'un relais complet (réservoir plein / 100 % d'énergie)
        if cb["conso_moy"] and cb.get("capacite_l"):
            relais_max.append(cb["capacite_l"] / cb["conso_moy"])
        if cb["conso_ve_moy"]:
            relais_max.append(100 / cb["conso_ve_moy"])
        fin = plan_course.fin_de_course(self, tour_moyen, cb["tours_restants"], min(relais_max) if relais_max else None,
                                        self.perte_arret()[0])
        if fin:
            restant = fin["tours_avant_arrivee"]
            res["risque_tour_de_plus"] = fin["risque_tour_de_plus"]
            res["avance_sur_drapeau"] = fin["avance_sur_drapeau"]
            res["base_fin"] = "temps"
        elif s.get("tours_max"):
            fin = s["tours_max"] - (j.get("tours_derriere_leader") or 0)
            restant = max(0.0, fin - position_tours)
            res["base_fin"] = "tours"
        if restant is not None:
            res["tours_avant_arrivee"] = round(restant, 1)
            res["tour_arrivee"] = int(round(position_tours + restant))
        # Autonomie du relais en cours
        if cb["tours_restants"] is not None:
            reste = cb["tours_restants"]
            # tours ENTIERS encore possibles après celui en cours
            res["tours_complets_restants"] = max(0, int(math.floor(reste - (1 - f))))
            res["dernier_tour_possible"] = j["tours_completes"] + 1 + res["tours_complets_restants"]
        if relais_max:
            res["tours_par_relais_plein"] = round(min(relais_max), 1)
        # Économie pour UN TOUR DE PLUS sur ce relais
        if cb["tours_restants"] is not None:
            n = math.floor(cb["tours_restants"]) + 1
            econ = {}
            if cb["conso_moy"] and cb["litres"]:
                cible = cb["litres"] / n
                econ["essence"] = {"cible_par_tour": round(cible, 2), "economie_pct": round((1 - cible / cb["conso_moy"]) * 100, 1)}
            if cb["conso_ve_moy"] and cb["ve_pct"]:
                cible = cb["ve_pct"] / n
                econ["énergie virtuelle"] = {"cible_par_tour": round(cible, 2), "economie_pct": round((1 - cible / cb["conso_ve_moy"]) * 100, 1)}
            if econ:
                res["un_tour_de_plus"] = {"tours_vises": n, **econ}
        # Arrêts nécessaires et économie pour un arrêt de moins
        if restant is not None and cb["tours_restants"] is not None and res.get("tours_par_relais_plein"):
            manque = restant - cb["tours_restants"]
            if manque <= 0:
                res["arrets_necessaires"] = 0
                marge_tours = cb["tours_restants"] - restant
                res["marge_a_l_arrivee_tours"] = round(marge_tours, 1)
                if cb["conso_moy"]:
                    res["marge_a_l_arrivee_l"] = round(marge_tours * cb["conso_moy"], 1)
            else:
                arrets = math.ceil(manque / res["tours_par_relais_plein"])
                res["arrets_necessaires"] = arrets
                # un arrêt de moins : quelle conso moyenne faudrait-il sur toute la fin de course ?
                econ = []
                if cb["conso_moy"] and cb.get("capacite_l") and cb["litres"] is not None:
                    dispo = cb["litres"] + (arrets - 1) * cb["capacite_l"]
                    econ.append(1 - (dispo / restant) / cb["conso_moy"])
                if cb["conso_ve_moy"] and cb["ve_pct"] is not None:
                    dispo = cb["ve_pct"] + (arrets - 1) * 100
                    econ.append(1 - (dispo / restant) / cb["conso_ve_moy"])
                if econ:
                    pct = max(econ) * 100
                    res["un_arret_de_moins_economie_pct"] = round(pct, 1)
                    res["un_arret_de_moins_avis"] = (
                        "facile" if pct <= 2 else "jouable en lift and coast" if pct <= 5
                        else "difficile" if pct <= 9 else "irréaliste")
                # Dernier arrêt : à partir de quand peut-on aller au bout ?
                if arrets == 1:
                    res["fenetre_dernier_arret_a_partir_du_tour"] = int(math.ceil(
                        position_tours + restant - res["tours_par_relais_plein"]))
                    besoin = restant - cb["tours_restants"] + 0.5  # + une demi-tour de marge
                    if cb["conso_moy"]:
                        res["essence_a_mettre_pour_finir_l"] = round(min(besoin * cb["conso_moy"], cb.get("capacite_l") or 999), 1)
                    if cb["conso_ve_moy"]:
                        res["energie_a_mettre_pour_finir_pct"] = round(min(besoin * cb["conso_ve_moy"], 100), 1)
        # Fenêtre du prochain arrêt : au plus tôt pour finir avec le même nombre d'arrêts, au plus tard = panne
        if res.get("arrets_necessaires") and res.get("tour_arrivee") and res.get("tours_par_relais_plein"):
            tot = math.ceil(res["tour_arrivee"] - res["arrets_necessaires"] * res["tours_par_relais_plein"])
            tard = res.get("dernier_tour_possible")
            tot = max(tot, j["tours_completes"] + 1)
            if tard:
                res["fenetre_prochain_arret"] = {"au_plus_tot": min(tot, tard), "au_plus_tard": tard}
        # Ce que coûte un arrêt (temps perdu, places perdues si je m'arrête maintenant)
        perte, mesuree = self.perte_arret()
        if perte:
            res["perte_arret_s"] = round(perte)
            res["perte_arret_mesuree"] = mesuree
            res["cout_arret"] = self._cout_arret(perte)
        self._memo["strat"] = res
        return res

    def perte_arret(self):
        """(secondes perdues par un arrêt, mesurée ?). Mesurée sur mes arrêts : tour d'entrée + tour de
        sortie moins deux tours normaux. Sinon : estimation du jeu (durée d'arrêt) + 25 s de voie des stands."""
        tours = [t for t in self.tours_joueur if t.get("temps")]
        pertes = []
        for i, t in enumerate(tours[:-1]):
            if t["entree_stands"] and tours[i + 1]["sortie_stands"] and not t["jaune"] and not tours[i + 1]["jaune"] \
                    and not (t.get("aero_degats_pct") or 0) >= 10 \
                    and not self._passage_au_garage(t["num"]):      # ni réparation ni garage : pas un arrêt normal
                ref = [x["temps"] for x in tours if x.get("propre") and x["relais"] == t["relais"]][-3:]
                if ref:
                    p = t["temps"] + tours[i + 1]["temps"] - 2 * (sum(ref) / len(ref))
                    if 5 < p < 300:
                        pertes.append(p)
        if pertes:
            return sum(pertes[-3:]) / len(pertes[-3:]), True
        estime = self.dernier.get("carburant", {}).get("arret_estime_s")
        if self.acquis.get("perte_arret"):      # mes arrêts des essais, ici et avec cette voiture
            return self.acquis["perte_arret"], False
        a = self.acquis.get("arret") or {}
        if not estime and a.get("voie_s"):
            estime = a["fixe_s"] + a["plein_s"] + a["pneus_s"]
        # Le jeu estime l'arrêt fait MAINTENANT : 2 s en début de relais, quand rien ne manque. Un vrai arrêt est plus long.
        if estime:
            estime = max(estime, sum(plan_course.ARRET_DEFAUT) if not a.get("voie_s") else 0)
        return (estime + (a.get("voie_s") or (self.carte and self.carte.voie_s()) or plan_course.VOIE_STANDS_DEFAUT_S), False) if estime else (None, False)

    def _cout_arret(self, perte):
        """Si je m'arrête maintenant et perds `perte` secondes : places perdues en classe, et où je ressors."""
        cl = self.dernier.get("classement", [])
        moi = next((l for l in cl if l["est_joueur"]), None)
        if not moi:
            return None
        # [(secondes derrière moi, voiture)] : négatif = devant. Celles à un tour ou plus sont à part.
        meme, un_tour_devant = [], 0
        for l in cl:
            if l["classe"] != moi["classe"] or l["est_joueur"] or l["statut"] != "en course":
                continue
            s, tours = ecart(moi, l)
            if s is not None:
                meme.append((s, l))
            elif tours < 0:
                un_tour_devant += 1
        meme.sort(key=lambda x: x[0])
        doubles = [l for s, l in meme if 0 < s < perte]
        devant = [x for x in meme if x[0] <= perte]
        derriere = [x for x in meme if x[0] > perte]
        res = {"places_perdues": len(doubles), "position_classe_apres": un_tour_devant + len(devant) + 1,
               "voitures_qui_passent": [l["voiture"] for l in doubles][:4]}
        if devant:
            s, x = devant[-1]
            res["devant_apres"] = {"voiture": x["voiture"], "ecart_s": round(perte - s, 1)}
        if derriere:
            s, x = derriere[0]
            res["derriere_apres"] = {"voiture": x["voiture"], "ecart_s": round(s - perte, 1)}
        # Parmi celles qui me passent, combien doivent encore s'arrêter avant moi (relais déjà long) ?
        res["doivent_encore_s_arreter"] = sum(
            1 for l in doubles if self.voitures.get(l["_id"]) and self.voitures[l["_id"]].tour_dernier_arret is not None
            and self.voitures[l["_id"]].longueurs_relais
            and l["tours"] - self.voitures[l["_id"]].tour_dernier_arret
            >= _moyenne(self.voitures[l["_id"]].longueurs_relais[-3:]) - 3)
        return res

    def analyse_pneus(self):
        e = self.dernier
        p = e.get("pneus", {})
        j = e["joueur"]
        if not p:
            return {}
        tours_pneus = j["tours_completes"] - self.tour_debut_pneus
        res = {"tours_sur_ces_pneus": tours_pneus, "age_connu": self.age_pneus_connu, "compose": p.get("AVG", {}).get("compose"), "roues": {}}
        strat = self.analyse_strategie()
        relais_restant = strat.get("tours_complets_restants")
        relais_plein = strat.get("tours_par_relais_plein")
        for r in ROUES:
            x = p[r]
            par_tour, essais = acquis.completer(self.usures_mesurees(r), self.acquis.get("usure", {}).get(r),
                                                acquis.ECART_USURE)
            res["usure_des_essais"] = res.get("usure_des_essais", False) or essais
            if par_tour is None and self.usure_debut_pneus and tours_pneus > 0:
                par_tour = (self.usure_debut_pneus[r] - x["usure_restante_pct"]) / tours_pneus
            g, c_, d = x["temp_surface_c"]
            # côté intérieur/extérieur : pour une roue gauche, le bord gauche est à l'extérieur
            ext, inter = (g, d) if r.endswith("G") else (d, g)
            eteint = not x["pression_kpa"] and not x["temp_moy_c"] and not x.get("creve")     # au garage : capteurs à 0
            roue = {
                "usure_restante": x["usure_restante_pct"],
                "usure_par_tour": _arrondi(par_tour, 2),
                "temp_int_centre_ext": None if eteint else [inter, c_, ext],
                "temp_moy": None if eteint else x["temp_moy_c"],
                "temp_interne": None if eteint else x.get("temp_interne_c"),
                "temp_optimale": x.get("temp_optimale_c"),
                "pression_kpa": None if eteint else x["pression_kpa"],
                "temp_frein": x.get("temp_frein_c"),
                "creve": x.get("creve"),
            }
            if par_tour and relais_restant is not None:
                roue["usure_fin_relais"] = round(x["usure_restante_pct"] - par_tour * relais_restant, 1)
                if relais_plein:
                    roue["usure_fin_double_relais"] = round(x["usure_restante_pct"] - par_tour * (relais_restant + relais_plein), 1)
            if x.get("frein_epaisseur_mm") and self.freins_mm_neufs and self.freins_neufs_connus:
                reste = strategie.frein_restant_pct(x["frein_epaisseur_mm"], self.freins_mm_neufs[ROUES.index(r)],
                                                    j.get("classe"))
                roue["frein_restant_pct"] = round(reste) if reste is not None else None
            # Indices de réglage (prudents)
            bords = (inter + ext) / 2
            if c_ - bords > 5:
                roue["indice"] = "centre plus chaud que les bords : pression peut-être haute"
            elif bords - c_ > 5:
                roue["indice"] = "bords plus chauds que le centre : pression peut-être basse"
            elif inter - ext > 12:
                roue["indice"] = "intérieur bien plus chaud : beaucoup de carrossage"
            # La surface refroidit de 20 °C dans chaque ligne droite (mesuré à Indianapolis) : on juge le cœur de la gomme
            coeur = x.get("temp_interne_c") or x["temp_moy_c"]
            if x.get("temp_optimale_c") and coeur:
                ecart = coeur - x["temp_optimale_c"]
                if abs(ecart) >= 8:
                    roue["ecart_optimum"] = round(ecart)
            res["roues"][r] = roue
        # Perte de temps liée aux pneus (tendance du relais)
        res["tendance_rythme_s_par_tour"] = self.analyse_rythme()["tendance_relais_s_par_tour"]
        return res

    def analyse_rivaux(self):
        e = self.dernier
        cl = e.get("classement", [])
        j = e["joueur"]
        moi = next((l for l in cl if l["est_joueur"]), None)
        if not moi:
            return {}
        mon_rythme = self.analyse_rythme()["moyenne_3"]
        course = e["session"].get("est_course", True)

        def fiche(l, role):
            v = self.voitures.get(l["_id"])
            propres = [t["temps"] for t in _meme_piste([t for t in (list(v.tours) if v else []) if not t["stands"] and t["temps"]])]
            if propres:
                ref = min(propres)
                propres = [t for t in propres if t <= ref * 1.07]
            moy = _moyenne(propres[-3:])
            # Aux essais et en qualification, le classement se fait au meilleur tour : le « voisin » peut être
            # n'importe où sur la piste, son écart est une différence de chrono, pas une distance.
            ecart, tours = _ecart(moi, l) if course else (None, None)
            fiche = {
                "role": role, "voiture": l["voiture"], "pilote": l["pilote"], "classe": l["classe"],
                "position": l["position"], "position_classe": l["position_classe"],
                "ecart_s": ecart, "ecart_tours": tours,
                "dernier": l.get("dernier_tour_s"), "meilleur": l.get("meilleur_tour_s"),
                "moyenne_3": _arrondi(moy, 3), "arrets": l.get("arrets"), "aux_stands": l.get("aux_stands"),
                "penalites": l.get("penalites"),
            }
            if v and v.tour_dernier_arret is not None:
                fiche["tours_depuis_arret"] = l["tours"] - v.tour_dernier_arret
            elif v and not l.get("arrets"):
                fiche["tours_depuis_arret"] = l["tours"]
            if not course and l.get("meilleur_tour_s") and moi.get("meilleur_tour_s"):
                fiche["ecart_meilleur_tour_s"] = round(l["meilleur_tour_s"] - moi["meilleur_tour_s"], 3)
            if v and v.longueurs_relais:
                fiche["relais_typique_tours"] = round(_moyenne(v.longueurs_relais[-3:]))
            if tours == 0 and ecart is not None:
                # Comparaison sur les MÊMES tours (passages sur la ligne) ; sinon sur les moyennes
                diff = self._difference_rythme(l["_id"])
                if diff is None and moy and mon_rythme:
                    diff = moy - mon_rythme
                if diff is None:
                    return fiche
                diff = round(diff, 2)  # > 0 : je suis plus rapide
                diff5 = self._difference_rythme(l["_id"], n=5)
                if diff5 is not None:
                    fiche["je_suis_plus_rapide_de_s_par_tour_5"] = round(diff5, 2)
                    if ecart < 0 and diff5 > 0.05:
                        fiche["rattrape_dans_tours_5"] = round(-ecart / diff5, 1)
                    if ecart > 0 and diff5 < -0.05:
                        fiche["sur_moi_dans_tours_5"] = round(ecart / -diff5, 1)
                fiche["je_suis_plus_rapide_de_s_par_tour"] = diff
                if ecart < 0 and diff > 0.05:  # il est devant et je vais plus vite
                    fiche["rattrape_dans_tours"] = round(-ecart / diff, 1)
                if ecart > 0 and diff < -0.05:  # il est derrière et va plus vite
                    fiche["sur_moi_dans_tours"] = round(ecart / -diff, 1)
            return fiche

        devant, derriere = _voisins_classe(cl, j)
        res = {"classe": []}
        if devant:
            res["classe"].append(fiche(devant, "devant (classe)"))
        if derriere:
            res["classe"].append(fiche(derriere, "derrière (classe)"))
        leader = next((l for l in cl if l["classe"] == moi["classe"] and l["position_classe"] == 1), None)
        if leader and leader is not moi and leader is not devant:
            res["classe"].append(fiche(leader, "leader de la classe"))
        # Trafic : voitures d'autres classes juste devant / derrière sur la piste (au classement général)
        idx = cl.index(moi)
        res["general"] = []
        for k, role in ((idx - 1, "devant (général)"), (idx + 1, "derrière (général)")):
            if 0 <= k < len(cl) and cl[k]["classe"] != moi["classe"]:
                res["general"].append(fiche(cl[k], role))
        res["voitures_classe"] = sum(1 for l in cl if l["classe"] == moi["classe"])
        return res

    def _difference_rythme(self, id_voiture, n=3):
        """Écart de rythme moyen (s/tour) sur les n derniers tours communs, hors tours aux stands.
        > 0 : je suis plus rapide."""
        moi = self.voitures.get(self.dernier["joueur"]["_id"])
        lui = self.voitures.get(id_voiture)
        if not moi or not lui:
            return None
        mes = {t["num"]: t["temps"] for t in moi.tours if not t["stands"] and t["temps"]}
        ses = {t["num"]: t["temps"] for t in lui.tours if not t["stands"] and t["temps"]}
        communs = sorted(set(mes) & set(ses))[-n:]
        if len(communs) < 2:
            return None
        return sum(ses[k] - mes[k] for k in communs) / len(communs)

    def analyse_virages(self):
        """Où je gagne / perds du temps, virage par virage, face à la voiture devant et à mon meilleur tour."""
        if not self.zones:
            return {"disponible": False, "raison": "il faut au moins un tour propre complet pour repérer les virages"}
        e = self.dernier
        j = e["joueur"]
        moi = self.voitures.get(j["_id"])
        if not moi:
            return {"disponible": False}
        res = {"disponible": True, "nb_virages": len(self.zones), "comparaisons": []}
        mon_tour = _tour_habituel(moi, self.zones)
        if mon_tour is None:
            return {"disponible": False, "raison": "pas encore de tour complet mesuré"}
        res["tours_compares"] = mon_tour["tours"]
        devant, _ = _voisins_classe(e.get("classement", []), j)
        cibles = []
        if devant:
            cibles.append(("voiture devant", self.voitures.get(devant["_id"]), devant["voiture"]))
        meilleur_classe = self._voiture_la_plus_rapide(j)
        if meilleur_classe and (not devant or meilleur_classe.id != devant["_id"]):
            cibles.append(("plus rapide de la classe", meilleur_classe, meilleur_classe.voiture))
        for nom, v, voiture in cibles:
            if not v:
                continue
            son_tour = _tour_habituel(v, self.zones)
            if son_tour is None:
                continue
            res["comparaisons"].append(_comparer(nom, voiture, mon_tour, son_tour, self.zones,
                                                 mon_tour["freinages"], son_tour["freinages"]))
        # Moi contre mon propre meilleur tour (si mesuré)
        meilleurs = [t for t in self._propres() if t["num"] - 1 in moi.cp]
        if meilleurs:
            ref = min(meilleurs, key=lambda t: t["temps"])
            temps_ref = _temps_zones(moi.cp.get(ref["num"] - 1), moi.cp_vitesse.get(ref["num"] - 1), self.zones,
                                     moi.vmin.get(ref["num"] - 1))
            if temps_ref and (mon_tour["tours"] > 1 or mon_tour["num"] != ref["num"] - 1):
                res["comparaisons"].append(_comparer("mon meilleur tour", "moi", mon_tour,
                                                     {"num": ref["num"] - 1, "zones": temps_ref}, self.zones,
                                                     mon_tour["freinages"], moi.freinage.get(ref["num"] - 1)))
        res["virages"] = [{"n": i + 1, "nom": self.nom_virage(i + 1), "vitesse_mini": round(z[3])}
                          for i, z in enumerate(self.zones)]
        for c in res["comparaisons"]:
            for x in c["plus_grosses_pertes"] + c["plus_gros_gains"]:
                x["nom"] = self.nom_virage(x["virage"])
        return res

    def nom_virage(self, n):
        """« V10 Mulsanne », « Arnage » ou « virage 7 » (circuit inconnu)."""
        if self.carte and self.carte.recale and len(self.carte.virages) == len(self.zones):
            return self.carte.nom_virage(n)
        return f"virage {n}" if self.carte and self.carte.ref and self.carte.ref["virages"] else rang(n)

    def _voiture_la_plus_rapide(self, j):
        meilleur, ref = None, None
        for v in self.voitures.values():
            if v.classe != j["classe"] or v.id == j["_id"]:
                continue
            temps = [t["temps"] for t in _meme_piste(list(v.tours)[-5:]) if not t["stands"] and t["temps"]]
            if temps and (ref is None or min(temps) < ref):
                meilleur, ref = v, min(temps)
        return meilleur


# ====================================================================== outils
# Pneus pluie : humidité moyenne de la trajectoire à partir de laquelle ils sont plus rapides.
# Réglage de l'utilisateur (LMU : dès environ 5 %) ; modifiable dans config.ini, [telemetrie] seuil_pluie_pct.
SEUIL_PNEUS_PLUIE_PCT = 5

ENJEUX = {
    "essais": "Essais : trouver le rythme et les réglages, mesurer conso et usure sur des relais longs, "
              "pas de prise de risque ; la position au classement ne compte pas.",
    "qualification": "Qualification : un tour parfait. Pneus et freins à température, trouver un trou dans "
                     "le trafic, gérer le temps restant pour un dernier tour lancé ; la conso ne compte pas.",
    "warm-up": "Warm-up : vérifier la voiture et les réglages de course, chauffer les pneus, aucun risque.",
    "course": "Course : la position à l'arrivée. Stratégie d'arrêts, carburant et énergie, usure des pneus, "
              "rythme régulier, éviter les contacts et les pénalités, gérer le trafic multiclasse.",
}



def _meme_piste(tours):
    """Ses tours faits sur la même piste que son dernier : quand la pluie arrive, ceux d'avant ne disent plus son rythme."""
    return [t for t in tours if t.get("mouille") == tours[-1].get("mouille")]


def _meilleurs_secteurs(listes):
    res = [None, None, None]
    for sect in listes:
        if not sect:
            continue
        for i, x in enumerate(sect[:3]):
            if x and (res[i] is None or x < res[i]):
                res[i] = x
    return res


def _moyenne_secteurs(listes):
    listes = [s for s in listes if s and all(s)]
    if not listes:
        return None
    return [round(sum(s[i] for s in listes) / len(listes), 3) for i in range(3)]


def _voisins_classe(classement, j):
    meme = [l for l in classement if l["classe"] == j["classe"]]
    moi = next((i for i, l in enumerate(meme) if l["est_joueur"]), None)
    if moi is None:
        return None, None
    return (meme[moi - 1] if moi > 0 else None), (meme[moi + 1] if moi + 1 < len(meme) else None)


def _ecart(moi, lui):
    """(écart en secondes, écart en tours). Négatif = il est devant moi."""
    s, tours = ecart(moi, lui)
    return (round(s, 1) if s is not None else None), tours


def zones_mesurees(trace, fixes):
    """Les virages déjà mesurés de ce circuit, avec ma vitesse mini dans chacun."""
    return [(debut, fin, apex, min((v for d, v in trace if debut <= d <= fin), default=0)) for debut, fin, apex, _ in fixes]


def detecter_virages(trace, longueur):
    """Repère les virages sur une courbe de vitesse : chaque creux de vitesse marqué est un virage.

    Renvoie [(début_m, fin_m, apex_m, vitesse_mini)], début/fin = points les plus rapides
    entre deux virages (les lignes droites).
    """
    pts = sorted((d, v) for d, v in trace if 0 <= d <= longueur)
    if len(pts) < 50:
        return []
    dist = [d for d, _ in pts]  # triées : on cherche les voisins par dichotomie, pas en relisant tout le tour
    # lissage
    lisse = []
    for i in range(len(pts)):
        fen = pts[max(0, i - 3): i + 4]
        lisse.append((pts[i][0], sum(v for _, v in fen) / len(fen)))
    # creux : minimum local sur ±150 m, et au moins 20 km/h sous le maximum des 400 m précédents
    creux = []
    for i, (d, v) in enumerate(lisse):
        voisins = [w for _, w in lisse[bisect_left(dist, d - 150):bisect_right(dist, d + 150)]]
        if v > min(voisins) + 1e-9:
            continue
        avant = [w for _, w in lisse[bisect_left(dist, d - 400):bisect_left(dist, d)]]
        if not avant or max(avant) - v < 20:
            continue
        if creux and d - creux[-1][0] < 250:  # chicane : on garde le point le plus lent
            if v < creux[-1][1]:
                creux[-1] = (d, v)
            continue
        creux.append((d, v))
    if len(creux) < 2:
        return []
    # limites : point le plus rapide entre deux creux
    limites = []
    for (d1, _), (d2, _) in zip(creux, creux[1:]):
        entre = [(w, x) for (x, w) in lisse if d1 < x < d2]
        limites.append(max(entre)[1] if entre else (d1 + d2) / 2)
    zones = []
    debut = max(PAS_CP_M * 2, creux[0][0] - 300)  # pas trop près de la ligne (points de passage manquants)
    for i, (apex, vmin) in enumerate(creux):
        fin = limites[i] if i < len(limites) else min(longueur - PAS_CP_M * 2, apex + 300)
        if fin > debut:
            zones.append((round(debut), round(fin), round(apex), vmin))
        debut = fin
    return zones


def _temps_zones(cp, cp_vit, zones, vmin=None):
    """Temps passé dans chaque zone (s) et vitesse mini (km/h), d'après les points de passage."""
    if not cp:
        return None
    res = []
    n = len(cp)
    if vmin is not None and len(vmin) != len(zones):
        vmin = None
    for iz, (debut, fin, _, _) in enumerate(zones):
        i0, i1 = int(round(debut / PAS_CP_M)), int(round(fin / PAS_CP_M))
        if i1 >= n or cp[i0] is None or cp[i1] is None:
            res.append(None)
            continue
        vit = [x for x in (cp_vit or [])[i0:i1 + 1] if x is not None]
        mini = vmin[iz] if vmin and vmin[iz] else (min(vit) if vit else None)
        res.append((cp[i1] - cp[i0], mini))
    if sum(1 for r in res if r) < len(zones) * 0.7:
        return None
    return res


def _tour_habituel(v, zones, n=4):
    """Ce que la voiture fait d'habitude à chaque virage : la médiane de ses derniers tours mesurés (hors stands). Un seul tour
    trompe : en course à Indianapolis (30 déc. 2026), une faute au virage 2 devenait « tu y perds 1 s 4 »."""
    stands = {t["num"] - 1 for t in v.tours if t["stands"]}
    nums, zs = [], []
    for num in sorted(v.cp, reverse=True):
        temps = None if num in stands or num + 1 > v.tours_vus else _temps_zones(v.cp[num], v.cp_vitesse.get(num), zones, v.vmin.get(num))
        if temps:
            nums.append(num)
            zs.append(temps)
            if len(nums) == n:
                break
    if not nums:
        return None

    def mediane(xs):
        xs = [x for x in xs if x is not None]
        return statistics.median(xs) if xs else None
    res = []
    for i in range(len(zones)):
        passages = [z[i] for z in zs if z[i]]
        res.append((mediane([p[0] for p in passages]), mediane([p[1] for p in passages])) if passages else None)
    fr = [f for f in (v.freinage.get(num) for num in nums) if f and len(f) == len(zones)]
    freinages = [None if (m := mediane([f[i] for f in fr])) is None else round(m) for i in range(len(zones))] if fr else None
    return {"num": nums[0], "tours": len(nums), "zones": res, "freinages": freinages}


def _diagnostic(perte, mon_fr, son_fr, ma_v, sa_v):
    """Pourquoi je perds du temps dans ce virage (prudent : seulement si les chiffres sont nets)."""
    if perte < 0.05:
        return None
    if mon_fr is not None and son_fr is not None:
        if mon_fr - son_fr >= 10 and (ma_v is None or sa_v is None or ma_v <= sa_v + 2):
            return f"freine {mon_fr - son_fr} m plus tôt"
        if son_fr - mon_fr >= 10 and ma_v is not None and sa_v is not None and ma_v < sa_v - 2:
            return f"freine {son_fr - mon_fr} m plus tard mais vitesse mini plus basse : entrée trop rapide, apex manqué"
    if ma_v is not None and sa_v is not None and ma_v < sa_v - 2:
        return "vitesse mini plus basse : trop de freinage ou mauvaise trajectoire"
    if ma_v is not None and sa_v is not None and abs(ma_v - sa_v) <= 2:
        return "même vitesse mini : le temps se perd à la remise des gaz ou en sortie"
    return None


def _comparer(nom, voiture, mon_tour, son_tour, zones, mes_freinages=None, ses_freinages=None):
    ecarts = []
    if mes_freinages is not None and len(mes_freinages) != len(zones):
        mes_freinages = None
    if ses_freinages is not None and len(ses_freinages) != len(zones):
        ses_freinages = None
    for i, (a, b) in enumerate(zip(mon_tour["zones"], son_tour["zones"])):
        if a and b:
            ma_v, sa_v = (round(a[1]) if a[1] else None), (round(b[1]) if b[1] else None)
            mon_fr = mes_freinages[i] if mes_freinages else None
            son_fr = ses_freinages[i] if ses_freinages else None
            perte = round(a[0] - b[0], 2)
            ecarts.append({"virage": i + 1, "perte_s": perte, "ma_vitesse_mini": ma_v, "sa_vitesse_mini": sa_v,
                           "mon_freinage_m": mon_fr, "son_freinage_m": son_fr,
                           "diagnostic": _diagnostic(perte, mon_fr, son_fr, ma_v, sa_v)})
    pertes = sorted([e for e in ecarts if e["perte_s"] >= 0.05], key=lambda e: -e["perte_s"])[:3]
    gains = sorted([e for e in ecarts if e["perte_s"] <= -0.05], key=lambda e: e["perte_s"])[:2]
    return {"contre": nom, "voiture": voiture, "total_mesure_s": round(sum(e["perte_s"] for e in ecarts), 2),
            "plus_grosses_pertes": pertes, "plus_gros_gains": gains}
