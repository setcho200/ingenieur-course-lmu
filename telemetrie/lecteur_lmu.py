"""
Lecteur de télémétrie Le Mans Ultimate.

Il lit la mémoire partagée "LMU_Data" et la transforme en un dictionnaire
Python simple, en français et dans des unités lisibles (°C, km/h, secondes...).
C'est ce dictionnaire que le serveur, l'affichage et plus tard le module Claude
utiliseront.

Pour ajouter un autre jeu plus tard : écrire une autre classe avec les mêmes
méthodes (ouvrir / lire / fermer) qui renvoie un dictionnaire de même forme.
"""

import ctypes
import time
from collections import deque

from . import structures as S
from .memoire import ouvrir_memoire

ROUES = ("AVG", "AVD", "ARG", "ARD")  # avant gauche, avant droit, arrière gauche, arrière droit

TYPES_SESSION = {0: "journée de test", 9: "warm-up"}
TYPES_SESSION.update({i: f"essais {i}" for i in range(1, 5)})
TYPES_SESSION.update({i: f"qualification {i - 4}" for i in range(5, 9)})
TYPES_SESSION.update({i: f"course {i - 9}" for i in range(10, 14)})

PHASES = {
    0: "avant le départ / garage",
    1: "tours de reconnaissance",
    2: "grille",
    3: "tour de formation",
    4: "feux de départ",
    5: "drapeau vert",
    6: "full course yellow / safety car",
    7: "session arrêtée (drapeau rouge)",
    8: "session terminée",
    9: "pause",
}

ETATS_JAUNE = {
    -1: "invalide", 0: "aucun", 1: "en attente", 2: "stands fermés",
    3: "stands ouverts pour le leader", 4: "stands ouverts", 5: "dernier tour", 6: "reprise",
    7: "course arrêtée",
}

GRIP_PISTE = {0: "verte", 1: "faible", 2: "moyen", 3: "élevé", 4: "saturé"}

NUAGES = {
    0: "dégagé", 1: "quelques nuages", 2: "partiellement nuageux", 3: "très nuageux",
    4: "couvert", 5: "nuageux et bruine", 6: "nuageux et pluie légère",
    7: "couvert et pluie légère", 8: "couvert et pluie", 9: "couvert et forte pluie",
    10: "orage",
}

COMPOSES = {0: "tendre", 1: "medium", 2: "dur", 3: "pluie"}
ETATS_STANDS = {0: "aucun", 1: "demandé", 2: "entrée", 3: "arrêté", 4: "sortie"}


def texte(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("cp1252", errors="replace").strip()


def kelvin_vers_c(k: float) -> float:
    return round(k - 273.15, 1) if k > 0 else 0.0


def chrono(t: float):
    """Temps en secondes, ou None si le jeu n'a pas encore de temps (valeur <= 0)."""
    return round(t, 3) if t and t > 0 else None


def format_tour(secondes):
    if not secondes:
        return None
    m, s = divmod(secondes, 60)
    return f"{int(m)}:{s:06.3f}"


def format_duree(secondes):
    h, reste = divmod(int(secondes or 0), 3600)
    m, s = divmod(reste, 60)
    return f"{h}h{m:02d}m{s:02d}s"


class SourceLMU:
    """Lit LMU en direct. Utilisation : s = SourceLMU(); s.ouvrir(); s.lire()"""

    nom_jeu = "Le Mans Ultimate"

    def __init__(self):
        self._mm = None
        # Pour calculer la consommation moyenne par tour
        self._dernier_tour = None
        self._carbu_debut_tour = None
        self._energie_debut_tour = None
        self._conso_tours = deque(maxlen=5)
        self._energie_tours = deque(maxlen=5)
        # Historique des tours et relais de pneus
        self._historique_tours = deque(maxlen=10)
        self._tour_historique = None
        self._arrets_connus = None
        self._tour_debut_relais = 0

    def ouvrir(self):
        self._mm = ouvrir_memoire(S.NOM_MEMOIRE, ctypes.sizeof(S.MemoireLMU))

    def fermer(self):
        if self._mm is not None:
            self._mm.close()
            self._mm = None

    def _copie(self) -> S.MemoireLMU:
        """Copie la mémoire d'un coup, pour ne pas lire pendant que le jeu écrit."""
        donnees = S.MemoireLMU.from_buffer_copy(self._mm)
        for _ in range(3):  # si le classement et la télémétrie ne concordent pas, on relit
            if donnees.scoring.scoringInfo.mNumVehicles == donnees.telemetry.activeVehicles:
                break
            time.sleep(0.002)
            donnees = S.MemoireLMU.from_buffer_copy(self._mm)
        return donnees

    # ------------------------------------------------------------------ lecture
    def lire(self) -> dict:
        if self._mm is None:
            self.ouvrir()
        d = self._copie()
        info = d.scoring.scoringInfo
        nb = max(0, min(info.mNumVehicles, S.MAX_VEHICULES))

        etat = {
            "jeu": self.nom_jeu,
            "horodatage": time.time(),
            "connecte": d.generic.gameVersion != 0 or nb > 0,
            "version_jeu": d.generic.gameVersion,
            "en_piste": bool(info.mInRealtime and d.telemetry.playerHasVehicle),
        }
        if not etat["connecte"] or nb == 0:
            etat["message"] = "En attente du jeu (lance LMU et va en piste)."
            return etat

        voitures = list(d.scoring.vehScoringInfo[:nb])
        joueur = next((v for v in voitures if v.mIsPlayer), None)
        telem = self._telemetrie_joueur(d, joueur)

        etat["session"] = self._session(info, nb)
        etat["meteo"] = self._meteo(info)
        etat["drapeaux"] = self._drapeaux(info, joueur)
        etat["classement"] = self._classement(voitures)
        if joueur is not None:
            etat["joueur"] = self._joueur(joueur, telem, etat["classement"])
        if telem is not None:
            etat["carburant"] = self._carburant(telem, joueur)
            etat["pneus"] = self._pneus(telem)
            etat["voiture"] = self._voiture(telem)
        return etat

    def lire_etat(self) -> dict:
        """Même format "à plat" que le simulateur du module de discussion
        (ingenieur-course/simulateur.py), plus l'état complet sous "detail"."""
        e = self.lire()
        if not e.get("en_piste") or "joueur" not in e:
            return {"source": "LMU", "connecte": e.get("connecte", False),
                    "message": e.get("message", "Pas encore en piste."), "detail": e}
        s, j, c, m, dr = e["session"], e["joueur"], e.get("carburant", {}), e["meteo"], e["drapeaux"]
        if dr["drapeau_rouge"]:
            drapeau = "rouge"
        elif dr["full_course_yellow"]:
            drapeau = "full course yellow"
        elif any(dr["jaunes_par_secteur"].values()):
            drapeau = "jaune (" + ", ".join(k for k, v in dr["jaunes_par_secteur"].items() if v) + ")"
        elif dr.get("drapeau_bleu"):
            drapeau = "bleu"
        else:
            drapeau = "vert"
        pneus = {nom: {"usure_pct_restant": p["usure_restante_pct"], "temp_c": p["temp_moy_c"],
                       "pression_kpa": p["pression_kpa"]} for nom, p in e.get("pneus", {}).items()}
        return {
            "source": "LMU",
            "circuit": s["circuit"],
            "voiture": j["voiture"],
            "classe": j["classe"],
            "session": s["type"],
            "drapeau": drapeau,
            "temps_course_ecoule": format_duree(s["temps_ecoule_s"]),
            "temps_course_restant": format_duree(s["temps_restant_s"]) if s["temps_restant_s"] else None,
            "tour_actuel": j["tours_completes"] + 1,
            "position": j["position"],
            "position_classe": j["position_classe"],
            "ecart_voiture_devant_s": j["ecart_voiture_devant_s"],
            "ecart_voiture_derriere_s": j["ecart_voiture_derriere_s"],
            "dernier_tour": format_tour(j["dernier_tour_s"]),
            "meilleur_tour": format_tour(j["meilleur_tour_s"]),
            "cinq_derniers_tours": [format_tour(t) for t in j["derniers_tours_s"][-5:]],
            "carburant_l": c.get("litres"),
            "energie_virtuelle_pct": c.get("energie_virtuelle_pct"),
            "conso_moyenne_l_par_tour": c.get("conso_moy_par_tour_l"),
            "tours_restants_carburant": c.get("tours_restants_estimes"),
            "pneus": pneus,
            "tours_sur_ces_pneus": j["tours_depuis_dernier_arret"],  # HYPOTHÈSE : pneus changés à chaque arrêt
            "meteo": {"temp_air_c": m["temp_air_c"], "temp_piste_c": m["temp_piste_c"],
                      "pluie_0_a_1": round(m["pluie_pct"] / 100, 2), "nuages": m["nuages"],
                      "humidite_piste_pct": m["humidite_piste_moy_pct"], "grip_piste": m["grip_piste"]},
            "detail": e,
        }

    def _telemetrie_joueur(self, d, joueur):
        t = d.telemetry
        if not t.playerHasVehicle or joueur is None:
            return None
        nb = min(t.activeVehicles, S.MAX_VEHICULES)
        if t.playerVehicleIdx < nb and t.telemInfo[t.playerVehicleIdx].mID == joueur.mID:
            return t.telemInfo[t.playerVehicleIdx]
        for v in t.telemInfo[:nb]:
            if v.mID == joueur.mID:
                return v
        return None

    # ------------------------------------------------------------------ blocs
    def _session(self, info, nb):
        restant = info.mEndET - info.mCurrentET if info.mEndET > 0 else None
        return {
            "type": TYPES_SESSION.get(info.mSession, f"inconnue ({info.mSession})"),
            "circuit": texte(info.mTrackName),
            "phase": PHASES.get(info.mGamePhase, str(info.mGamePhase)),
            "temps_ecoule_s": round(info.mCurrentET, 1),
            "temps_restant_s": round(restant, 1) if restant and restant > 0 else None,
            "tours_max": info.mMaxLaps if 0 < info.mMaxLaps < 10000 else None,
            "longueur_circuit_m": round(info.mLapDist, 1),
            "nb_voitures": nb,
            "heure_du_jour": time.strftime("%H:%M", time.gmtime(info.mTimeOfDay)) if info.mTimeOfDay else None,
        }

    def _meteo(self, info):
        return {
            "temp_air_c": round(info.mAmbientTemp, 1),
            "temp_piste_c": round(info.mTrackTemp, 1),
            "pluie_pct": round(info.mRaining * 100),
            "nuages": NUAGES.get(info.mCloudCoverage, str(info.mCloudCoverage)),
            "humidite_piste_moy_pct": round(info.mAvgPathWetness * 100),
            "humidite_piste_min_pct": round(info.mMinPathWetness * 100),
            "humidite_piste_max_pct": round(info.mMaxPathWetness * 100),
            "grip_piste": GRIP_PISTE.get(info.mTrackGripLevel, str(info.mTrackGripLevel)),
            "vent_m_s": round((info.mWind.x ** 2 + info.mWind.z ** 2) ** 0.5, 1),
        }

    def _drapeaux(self, info, joueur):
        # HYPOTHÈSE : mSectorFlag[0] = secteur 1 (l'en-tête du jeu dit lui-même "à tester").
        drapeaux = {
            "phase": PHASES.get(info.mGamePhase, str(info.mGamePhase)),
            "full_course_yellow": info.mGamePhase == 6,
            "etat_jaune_global": ETATS_JAUNE.get(info.mYellowFlagState, str(info.mYellowFlagState)),
            "jaunes_par_secteur": {f"S{i + 1}": bool(info.mSectorFlag[i]) for i in range(3)},
            "drapeau_rouge": info.mGamePhase == 7,
            "feux_depart": f"{info.mStartLight}/{info.mNumRedLights}" if info.mGamePhase == 4 else None,
        }
        if joueur is not None:
            drapeaux["drapeau_bleu"] = joueur.mFlag == 6
            drapeaux["penalites_en_attente"] = joueur.mNumPenalties
        return drapeaux

    def _classement(self, voitures):
        tri = sorted(voitures, key=lambda v: v.mPlace or 999)
        par_classe = {}
        lignes = []
        for v in tri:
            classe = texte(v.mVehicleClass)
            par_classe[classe] = par_classe.get(classe, 0) + 1
            lignes.append({
                "position": v.mPlace,
                "position_classe": par_classe[classe],
                "pilote": texte(v.mDriverName),
                "voiture": texte(v.mVehicleName),
                "classe": classe,
                "tours": v.mTotalLaps,
                "dernier_tour_s": chrono(v.mLastLapTime),
                "meilleur_tour_s": chrono(v.mBestLapTime),
                "ecart_leader_s": round(v.mTimeBehindLeader, 3),
                "tours_derriere_leader": v.mLapsBehindLeader,
                "ecart_devant_s": round(v.mTimeBehindNext, 3),
                "tours_derriere_devant": v.mLapsBehindNext,
                "aux_stands": bool(v.mInPits),
                "arrets": v.mNumPitstops,
                "est_joueur": bool(v.mIsPlayer),
                "_id": v.mID,
            })
        return lignes

    def _joueur(self, j, t, classement):
        ligne = next(l for l in classement if l["_id"] == j.mID)
        idx = classement.index(ligne)
        derriere = classement[idx + 1] if idx + 1 < len(classement) else None
        # même classe
        meme_classe = [l for l in classement if l["classe"] == ligne["classe"]]
        ic = meme_classe.index(ligne)

        def secteurs(s1, s2, tour):
            if s1 <= 0:
                return None
            return {
                "S1": round(s1, 3),
                "S2": round(s2 - s1, 3) if s2 > 0 else None,
                "S3": round(tour - s2, 3) if tour > 0 and s2 > 0 else None,
            }

        res = {
            "pilote": ligne["pilote"],
            "voiture": ligne["voiture"],
            "classe": ligne["classe"],
            "position": ligne["position"],
            "position_classe": ligne["position_classe"],
            "tours_completes": j.mTotalLaps,
            "secteur_actuel": {1: 1, 2: 2, 0: 3}.get(j.mSector, None),
            "dernier_tour_s": chrono(j.mLastLapTime),
            "meilleur_tour_s": chrono(j.mBestLapTime),
            "secteurs_dernier_tour": secteurs(j.mLastSector1, j.mLastSector2, j.mLastLapTime),
            "meilleurs_secteurs": {
                "S1": chrono(j.mBestSector1),
                "S2": chrono(j.mBestSector2 - j.mBestSector1) if j.mBestSector2 > 0 else None,
            },
            "temps_dans_le_tour_s": round(j.mTimeIntoLap, 1),
            "tour_estime_s": chrono(j.mEstimatedLapTime),
            "ecart_leader_s": ligne["ecart_leader_s"],
            "tours_derriere_leader": ligne["tours_derriere_leader"],
            "ecart_voiture_devant_s": ligne["ecart_devant_s"] if idx > 0 else None,
            "ecart_voiture_derriere_s": derriere["ecart_devant_s"] if derriere else None,
            "ecart_devant_meme_classe_s": round(ligne["ecart_leader_s"] - meme_classe[ic - 1]["ecart_leader_s"], 3) if ic > 0 else None,
            "ecart_derriere_meme_classe_s": round(meme_classe[ic + 1]["ecart_leader_s"] - ligne["ecart_leader_s"], 3) if ic + 1 < len(meme_classe) else None,
            "aux_stands": bool(j.mInPits),
            "etat_stands": ETATS_STANDS.get(j.mPitState, str(j.mPitState)),
            "arrets": j.mNumPitstops,
        }
        # Historique des derniers tours et nombre de tours depuis le dernier arrêt
        if self._tour_historique is not None and j.mTotalLaps == self._tour_historique + 1 and j.mLastLapTime > 0:
            self._historique_tours.append(round(j.mLastLapTime, 3))
        self._tour_historique = j.mTotalLaps
        if self._arrets_connus is None or j.mNumPitstops != self._arrets_connus:
            self._arrets_connus = j.mNumPitstops
            self._tour_debut_relais = j.mTotalLaps
        res["derniers_tours_s"] = list(self._historique_tours)
        res["tours_depuis_dernier_arret"] = j.mTotalLaps - self._tour_debut_relais
        if t is not None:
            v = t.mLocalVel
            res.update({
                "vitesse_kmh": round(((v.x ** 2 + v.y ** 2 + v.z ** 2) ** 0.5) * 3.6),
                "rapport": t.mGear,
                "regime_tr_min": round(t.mEngineRPM),
                "delta_meilleur_tour_s": round(t.mDeltaBest, 3),
                "tour_invalide": bool(t.mLapInvalidated),
            })
        return res

    def _carburant(self, t, j):
        litres = t.mFuel
        energie = t.mVirtualEnergy * 100
        tour = j.mTotalLaps if j is not None else t.mLapNumber
        if self._dernier_tour is None:
            self._dernier_tour, self._carbu_debut_tour, self._energie_debut_tour = tour, litres, energie
        elif tour != self._dernier_tour:
            conso = self._carbu_debut_tour - litres
            conso_e = self._energie_debut_tour - energie
            if tour == self._dernier_tour + 1 and 0 < conso < 50:  # ignore ravitaillements et resets
                self._conso_tours.append(conso)
            if tour == self._dernier_tour + 1 and 0 < conso_e < 50:
                self._energie_tours.append(conso_e)
            self._dernier_tour, self._carbu_debut_tour, self._energie_debut_tour = tour, litres, energie

        moy = sum(self._conso_tours) / len(self._conso_tours) if self._conso_tours else None
        moy_e = sum(self._energie_tours) / len(self._energie_tours) if self._energie_tours else None
        tours_carbu = litres / moy if moy else None
        tours_energie = energie / moy_e if moy_e else None
        restants = [x for x in (tours_carbu, tours_energie if energie > 0 else None) if x is not None]
        return {
            "litres": round(litres, 2),
            "capacite_l": round(t.mFuelCapacity, 1),
            "energie_virtuelle_pct": round(energie, 1) if energie > 0 else None,
            "conso_moy_par_tour_l": round(moy, 2) if moy else None,
            "energie_moy_par_tour_pct": round(moy_e, 2) if moy_e else None,
            "tours_restants_estimes": round(min(restants), 1) if restants else None,
            "tours_mesures": len(self._conso_tours),
        }

    def _pneus(self, t):
        pneus = {}
        for nom, r in zip(ROUES, t.mWheels):
            pneus[nom] = {
                # gauche / centre / droite de la bande de roulement (pas intérieur/extérieur !)
                "temp_surface_c": [kelvin_vers_c(x) for x in r.mTemperature],
                "temp_moy_c": round(sum(kelvin_vers_c(x) for x in r.mTemperature) / 3, 1),
                "temp_carcasse_c": kelvin_vers_c(r.mTireCarcassTemperature),
                "temp_optimale_c": round(r.mOptimalTemp, 1) if r.mOptimalTemp > 0 else None,
                "pression_kpa": round(r.mPressure, 1),
                "pression_bar": round(r.mPressure / 100, 2),
                # HYPOTHÈSE : mWear = 1.0 pneu neuf, descend vers 0 (comme dans rFactor 2)
                "usure_restante_pct": round(r.mWear * 100, 1),
                "compose": COMPOSES.get(r.mCompoundType, str(r.mCompoundType)),
                "creve": bool(r.mFlat),
                "roue_detachee": bool(r.mDetached),
                "temp_frein_c": round(r.mBrakeTemp, 0),
            }
        return pneus

    def _voiture(self, t):
        return {
            "modele": texte(t.mVehicleModel),
            "temp_eau_c": round(t.mEngineWaterTemp, 1),
            "temp_huile_c": round(t.mEngineOilTemp, 1),
            "surchauffe": bool(t.mOverheating),
            "degats_carrosserie": list(t.mDentSeverity),  # 8 zones, 0=rien 1=un peu 2=beaucoup
            "pieces_detachees": bool(t.mDetached),
            "tc": t.mTC, "tc_max": t.mTCMax,
            "abs": t.mABS, "abs_max": t.mABSMax,
            "carto_moteur": t.mMotorMap,
            "repartition_frein_avant_pct": round((1 - t.mRearBrakeBias) * 100, 1),
            "batterie_pct": round(t.mBatteryChargeFraction * 100, 1),
            "limites_piste_points": t.mTrackLimitsSteps,
        }
