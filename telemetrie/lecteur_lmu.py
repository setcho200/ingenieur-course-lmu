"""
Lecteur de télémétrie Le Mans Ultimate.

Il lit la mémoire partagée "LMU_Data" et la transforme en un dictionnaire
Python simple, en français et dans des unités lisibles (°C, km/h, secondes...).
C'est un INSTANTANÉ : l'historique (tours, conso par tour, relais, virages...)
est construit par telemetrie/suivi.py, qui appelle lire() 10 fois par seconde.

Le simulateur de test (ingenieur/simulateur.py) renvoie exactement le même format :
tout le reste du programme ne voit pas la différence.

En plus de la mémoire partagée, on lit (facultatif) l'API web locale du jeu
(telemetrie/api_rest.py) : dégâts détaillés, usure des freins, prévisions météo.
"""

import ctypes
import time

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
STATUTS_FIN = {0: "en course", 1: "arrivé", 2: "abandon", 3: "disqualifié"}
# mDentSeverity : 8 zones autour de la voiture (ordre rFactor 2)
ZONES_CARROSSERIE = ("avant", "avant droit", "droite", "arrière droit", "arrière", "arrière gauche", "gauche",
                     "avant gauche")


# mSurfaceType (codes de rFactor 2, repris par LMU) -> nom lisible.
# HYPOTHÈSE (en-tête rF2 InternalsPlugin.hpp, non vérifiée dans LMU) :
# 0=sec, 1=mouillé, 2=herbe, 3=terre, 4=gravier, 5=vibreur, 6=spécial.
SURFACES = {0: "asphalte", 1: "asphalte mouillé", 2: "herbe", 3: "terre", 4: "gravier", 5: "vibreur",
            6: "spéciale"}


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


def secteurs(s1, s2_cumule, tour):
    """Temps des 3 secteurs à partir des temps cumulés du jeu (S2 du jeu = S1 + S2)."""
    s1 = chrono(s1)
    s2 = round(s2_cumule - s1, 3) if s1 and s2_cumule > s1 else None
    s3 = round(tour - s2_cumule, 3) if s2 and tour and tour > s2_cumule else None
    return [s1, s2, s3]


def vitesse(v) -> float:
    return round(((v.x ** 2 + v.y ** 2 + v.z ** 2) ** 0.5) * 3.6, 1)


def glisse_longitudinale(r, v_avant):
    """Glissement longitudinal d'une roue : < 0 = la roue tourne moins vite que la voiture
    avance (blocage au freinage), > 0 = elle tourne plus vite (patinage à l'accélération).

    Comme TinyPedal (calculation.slip_ratio) : |rotation| x rayon / vitesse - 1.
    HYPOTHÈSE : mStaticUndeflectedRadius est en CENTIMÈTRES (octet). S'il vaut 0, on se rabat
    sur le rapport vitesse de glissement du contact / vitesse de la roue au sol (signe non vérifié).
    """
    if v_avant <= 2.0:
        return 0.0
    rayon = r.mStaticUndeflectedRadius / 100.0
    if rayon > 0.1:
        return abs(r.mRotation) * rayon / v_avant - 1.0
    sol = abs(r.mLongitudinalGroundVel)
    return r.mLongitudinalPatchVel / sol if sol > 2.0 else 0.0


def glisse_laterale(r):
    """Glissement latéral approximatif (≈ angle de dérive en radians) : vitesse latérale du
    contact divisée par la vitesse de la roue au sol. Seule sa valeur absolue est utilisée."""
    sol = abs(r.mLongitudinalGroundVel)
    return abs(r.mLateralPatchVel) / sol if sol > 2.0 else 0.0


class SourceLMU:
    """Lit LMU en direct. Utilisation : s = SourceLMU(); s.ouvrir(); s.lire()"""

    nom_jeu = "Le Mans Ultimate"
    simulation = False

    def __init__(self, api_rest=True):
        self._mm = None
        self._rest = None
        self._avec_rest = api_rest
        self._flux_resultats = None

    def ouvrir(self):
        self._mm = ouvrir_memoire(S.NOM_MEMOIRE, ctypes.sizeof(S.MemoireLMU))
        if self._avec_rest and self._rest is None:
            from .api_rest import ApiRestLMU
            self._rest = ApiRestLMU()
            self._rest.start()

    def fermer(self):
        if self._mm is not None:
            self._mm.close()
            self._mm = None
        if self._rest is not None:
            self._rest.arreter()
            self._rest = None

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
            "simulation": False,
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
        telem_par_id = {v.mID: v for v in d.telemetry.telemInfo[:min(d.telemetry.activeVehicles, S.MAX_VEHICULES)]}
        etat["classement"] = self._classement(voitures, telem_par_id)
        etat["flux_evenements"] = self._flux(d.scoring)
        etat["dossier_resultats"] = texte(d.paths.stewardResults) or None
        if joueur is not None:
            etat["joueur"] = self._joueur(joueur, telem, etat["classement"])
        if telem is not None:
            etat["carburant"] = self._carburant(telem, joueur)
            etat["pneus"] = self._pneus(telem)
            etat["voiture"] = self._voiture(telem)
            etat["degats"] = self._degats(telem)
        if self._rest is not None:
            self._rest.type_session = etat["session"]["type"]
            self._ajouter_rest(etat, self._rest.donnees())
        return etat

    @staticmethod
    def _ajouter_rest(etat, r):
        """Ajoute les données de l'API web du jeu (si elle a répondu)."""
        etat["api_rest_ok"] = bool(r)
        if not r:
            return
        if "previsions" in r:
            etat["meteo"]["previsions"] = r["previsions"]
        dg = etat.setdefault("degats", {})
        for cle in ("aero_degats_pct", "suspension_degats_pct", "reparation_estimee_s"):
            if cle in r:
                dg[cle] = r[cle]
        if "freins_epaisseur_mm" in r:
            for nom, mm in zip(ROUES, r["freins_epaisseur_mm"]):
                if nom in etat.get("pneus", {}):
                    etat["pneus"][nom]["frein_epaisseur_mm"] = mm
        c = etat.setdefault("carburant", {})
        if "energie_virtuelle_max" in r:
            c["energie_virtuelle_max"] = r["energie_virtuelle_max"]
        if "arret_estime_s" in r:
            c["arret_estime_s"] = r["arret_estime_s"]
        if "menu_stands" in r:
            c["menu_stands"] = r["menu_stands"]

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

    # ------------------------------------------------------------------ lecture rapide (coach, 50 Hz)
    def lire_rapide(self):
        """Instantané LÉGER de ta voiture seulement, pour la boucle du coach à 50 Hz.

        Au lieu de copier toute la mémoire (plus de 300 Ko avec les 104 voitures), on ne copie que
        3 petits morceaux : les infos de session, la ligne de classement du joueur et sa télémétrie.
        Renvoie None si le jeu n'est pas en piste. Format décrit dans telemetrie/coach.py.
        """
        if self._mm is None:
            self.ouvrir()
        mm = self._mm
        base_cl = S.MemoireLMU.scoring.offset
        info = S.InfosSession.from_buffer_copy(mm, base_cl + S.DonneesClassement.scoringInfo.offset)
        nb = max(0, min(info.mNumVehicles, S.MAX_VEHICULES))
        base_tel = S.MemoireLMU.telemetry.offset
        actives, idx_tel, a_voiture = mm[base_tel], mm[base_tel + 1], mm[base_tel + 2]
        if nb == 0 or not a_voiture:
            return None
        # --- ligne de classement du joueur (indice gardé en mémoire d'un appel à l'autre)
        taille_cl = ctypes.sizeof(S.ClassementVehicule)
        debut_cl = base_cl + S.DonneesClassement.vehScoringInfo.offset
        decal_joueur = S.ClassementVehicule.mIsPlayer.offset
        i = getattr(self, "_idx_joueur", 0)
        if not (i < nb and mm[debut_cl + i * taille_cl + decal_joueur]):
            i = next((k for k in range(nb) if mm[debut_cl + k * taille_cl + decal_joueur]), None)
            if i is None:
                return None
            self._idx_joueur = i
        j = S.ClassementVehicule.from_buffer_copy(mm, debut_cl + i * taille_cl)
        # --- télémétrie du joueur
        taille_tel = ctypes.sizeof(S.TelemetrieVehicule)
        debut_tel = base_tel + S.DonneesTelemetrie.telemInfo.offset
        nb_tel = min(actives, S.MAX_VEHICULES)

        def id_tel(k):
            return ctypes.c_int.from_buffer_copy(mm, debut_tel + k * taille_tel).value

        if not (idx_tel < nb_tel and id_tel(idx_tel) == j.mID):
            idx_tel = next((k for k in range(nb_tel) if id_tel(k) == j.mID), None)
            if idx_tel is None:
                return None
        t = S.TelemetrieVehicule.from_buffer_copy(mm, debut_tel + idx_tel * taille_tel)

        # Repère de la voiture dans rFactor 2 / LMU : +x vers la GAUCHE, +y vers le haut,
        # +z vers l'ARRIÈRE (donc la marche avant = vitesse z négative).
        v_avant = abs(t.mLocalVel.z)
        # Le classement (donc mLapDist) n'est mis à jour que quelques fois par seconde, la télémétrie
        # bien plus souvent : on avance la distance de ce que la voiture a roulé depuis la dernière
        # mise à jour du classement. HYPOTHÈSE : mElapsedTime (télémétrie) et mCurrentET (classement)
        # sont la même horloge de session, comme dans rFactor 2.
        d = j.mLapDist
        ecart_t = t.mElapsedTime - info.mCurrentET
        if 0.0 < ecart_t < 0.5 and info.mLapDist > 0:
            d = min(d + v_avant * ecart_t, info.mLapDist - 0.1)
        roues = {}
        for nom, r in zip(ROUES, t.mWheels):
            roues[nom] = {
                "glisse_long": round(glisse_longitudinale(r, v_avant), 3),
                "glisse_lat": round(glisse_laterale(r), 3),
                "surface": SURFACES.get(r.mSurfaceType, f"inconnue ({r.mSurfaceType})"),
                "terrain": texte(r.mTerrainName),
                "charge_n": round(r.mTireLoad),
            }
        return {
            "t": round(t.mElapsedTime, 3),
            "tour": j.mTotalLaps + 1,                 # numéro du tour EN COURS
            "d": round(d, 2),                         # distance dans le tour (m), d'après le classement
            "longueur": round(info.mLapDist, 1),
            "vitesse_kmh": vitesse(t.mLocalVel),
            "gaz": round(t.mUnfilteredThrottle, 3),
            "frein": round(t.mUnfilteredBrake, 3),
            "embrayage": round(t.mUnfilteredClutch, 3),
            "volant": round(t.mUnfilteredSteering, 3),
            "volant_pct": round(abs(t.mUnfilteredSteering) * 100),
            "rapport": t.mGear,
            "regime": round(t.mEngineRPM),
            "abs_actif": bool(t.mABSActive),
            "tc_actif": bool(t.mTCActive),
            "accel_lat_g": round(t.mLocalAccel.x / 9.81, 3),     # + = vers la gauche (HYPOTHÈSE de signe)
            "accel_long_g": round(-t.mLocalAccel.z / 9.81, 3),   # + = accélère, - = freine
            "lacet": round(t.mLocalRot.y, 4),                    # vitesse de rotation (rad/s)
            "limites_points": t.mTrackLimitsSteps,
            "roues": roues,
            "aux_stands": bool(j.mInPits),
            "tour_invalide": bool(t.mLapInvalidated),
        }

    # ------------------------------------------------------------------ blocs
    def _session(self, info, nb):
        restant = info.mEndET - info.mCurrentET if info.mEndET > 0 else None
        type_session = TYPES_SESSION.get(info.mSession, f"inconnue ({info.mSession})")
        return {
            "type": type_session,
            "est_course": type_session.startswith("course"),
            "circuit": texte(info.mTrackName),
            "phase": PHASES.get(info.mGamePhase, str(info.mGamePhase)),
            "temps_ecoule_s": round(info.mCurrentET, 2),
            "temps_restant_s": round(max(0.0, restant), 1) if restant is not None else None,  # 0 = temps écoulé
            "tours_max": info.mMaxLaps if 0 < info.mMaxLaps < 10000 else None,
            "longueur_circuit_m": round(info.mLapDist, 1),
            "nb_voitures": nb,
            "heure_du_jour": time.strftime("%H:%M", time.gmtime(info.mTimeOfDay)) if info.mTimeOfDay else None,
            "limites_piste_points_par_penalite": info.mTrackLimitsStepsPerPenalty or None,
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

    def _flux(self, scoring):
        """Nouveaux événements du flux de résultats en ligne (incidents, limites de piste,
        pénalités de TOUTES les voitures). Le jeu y écrit un morceau du XML de résultats."""
        try:
            brut = bytes(scoring.scoringStream).split(b"\0", 1)[0]
            if not brut:
                return []
            if self._flux_resultats is None:
                from .resultats_xml import FluxResultats
                self._flux_resultats = FluxResultats()
            return self._flux_resultats.ajouter(brut)
        except Exception:  # le flux est un bonus : jamais bloquant
            return []

    @staticmethod
    def _rival(t):
        """Ce que la télémétrie dit de la voiture d'un autre pilote (même structure que la nôtre).
        HYPOTHÈSE : LMU remplit ces champs pour toutes les voitures (TinyPedal les lit ainsi)."""
        if t is None:
            return {}
        res = {}
        if t.mFuel > 0:
            res["litres"] = round(t.mFuel, 2)
        if t.mFuelCapacity > 0:
            res["capacite_l"] = round(t.mFuelCapacity, 1)
        if t.mVirtualEnergy > 0:
            res["energie_virtuelle_pct"] = round(t.mVirtualEnergy * 100, 2)
        av, ar = texte(t.mFrontTireCompoundName), texte(t.mRearTireCompoundName)
        if av:
            res["compose_avant"], res["compose_arriere"] = av, ar or av
        usures = [r.mWear for r in t.mWheels]
        if any(0 < u <= 1 for u in usures):
            res["usure_pneus_pct"] = [round(u * 100, 1) for u in usures]
        degats = sum(t.mDentSeverity)
        res["degats_carrosserie"] = int(degats)
        if t.mLastImpactET > 0:
            res["dernier_choc_temps_s"] = round(t.mLastImpactET, 1)
        res["pneus_creves"] = sum(1 for r in t.mWheels if r.mFlat)
        return res

    def _classement(self, voitures, telem_par_id=None):
        tri = sorted(voitures, key=lambda v: v.mPlace or 999)
        par_classe = {}
        lignes = []
        for v in tri:
            classe = texte(v.mVehicleClass)
            par_classe[classe] = par_classe.get(classe, 0) + 1
            lignes.append({
                "_id": v.mID,
                "position": v.mPlace,
                "position_classe": par_classe[classe],
                "pilote": texte(v.mDriverName),
                "voiture": texte(v.mVehicleName),
                "classe": classe,
                "tours": v.mTotalLaps,
                "distance_tour_m": round(v.mLapDist, 1),
                "secteur": {1: 1, 2: 2, 0: 3}.get(v.mSector),
                "dernier_tour_s": chrono(v.mLastLapTime),
                "meilleur_tour_s": chrono(v.mBestLapTime),
                "secteurs_dernier_tour": secteurs(v.mLastSector1, v.mLastSector2, v.mLastLapTime),
                "secteurs_meilleur_tour": secteurs(v.mBestLapSector1, v.mBestLapSector2, v.mBestLapTime),
                "secteurs_tour_en_cours": [chrono(v.mCurSector1),
                                           round(v.mCurSector2 - v.mCurSector1, 3)
                                           if v.mCurSector1 > 0 and v.mCurSector2 > v.mCurSector1 else None],
                "ecart_leader_s": round(v.mTimeBehindLeader, 3),
                "tours_derriere_leader": v.mLapsBehindLeader,
                "ecart_devant_s": round(v.mTimeBehindNext, 3),
                "tours_derriere_devant": v.mLapsBehindNext,
                "vitesse_kmh": vitesse(v.mLocalVel),
                "temps_dans_tour_s": round(v.mTimeIntoLap, 2),
                "aux_stands": bool(v.mInPits),
                "au_garage": bool(v.mInGarageStall),
                "etat_stands": ETATS_STANDS.get(v.mPitState, str(v.mPitState)),
                "arrets": v.mNumPitstops,
                "penalites": v.mNumPenalties,
                "statut": STATUTS_FIN.get(v.mFinishStatus, str(v.mFinishStatus)),
                "est_joueur": bool(v.mIsPlayer),
                # mFuelFraction : essence restante de CHAQUE voiture, 0-255 (= 0-100 %)
                "carburant_pct": round(v.mFuelFraction / 255 * 100, 1),
                "limite_stands_m": round(v.mPitLapDist, 1) if v.mPitLapDist > 0 else None,
                **self._rival((telem_par_id or {}).get(v.mID)),
            })
        return lignes

    def _joueur(self, j, t, classement):
        ligne = next(l for l in classement if l["_id"] == j.mID)
        idx = classement.index(ligne)
        derriere = classement[idx + 1] if idx + 1 < len(classement) else None
        meme_classe = [l for l in classement if l["classe"] == ligne["classe"]]
        ic = meme_classe.index(ligne)

        res = {
            "_id": j.mID,
            "pilote": ligne["pilote"],
            "voiture": ligne["voiture"],
            "classe": ligne["classe"],
            "position": ligne["position"],
            "position_classe": ligne["position_classe"],
            "tours_completes": j.mTotalLaps,
            "secteur_actuel": ligne["secteur"],
            "distance_tour_m": ligne["distance_tour_m"],
            "dernier_tour_s": chrono(j.mLastLapTime),
            "meilleur_tour_s": chrono(j.mBestLapTime),
            "secteurs_dernier_tour": ligne["secteurs_dernier_tour"],
            "secteurs_meilleur_tour": ligne["secteurs_meilleur_tour"],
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
            "penalites": j.mNumPenalties,
        }
        if t is not None:
            res.update({
                "vitesse_kmh": vitesse(t.mLocalVel),
                "rapport": t.mGear,
                "regime_tr_min": round(t.mEngineRPM),
                "accelerateur_pct": round(t.mUnfilteredThrottle * 100),
                "frein_pct": round(t.mUnfilteredBrake * 100),
                "delta_meilleur_tour_s": round(t.mDeltaBest, 3),
                "tour_invalide": bool(t.mLapInvalidated),
                "limiteur_stands": bool(t.mSpeedLimiterActive),
                "lift_and_coast_pct": round(t.mLiftAndCoastProgress / 255 * 100),
                "volant_pct": round(abs(t.mUnfilteredSteering) * 100),
            })
        return res

    def _carburant(self, t, j):
        energie = t.mVirtualEnergy * 100
        return {
            "litres": round(t.mFuel, 2),
            "capacite_l": round(t.mFuelCapacity, 1) if t.mFuelCapacity > 0 else None,
            # Énergie virtuelle (Hypercar, LMGT3) : 0 si la voiture n'en a pas (LMP2...)
            "energie_virtuelle_pct": round(energie, 2) if energie > 0 else None,
            "batterie_pct": round(t.mBatteryChargeFraction * 100, 1),
        }

    def _pneus(self, t):
        pneus = {}
        for nom, r in zip(ROUES, t.mWheels):
            surface = [kelvin_vers_c(x) for x in r.mTemperature]
            pneus[nom] = {
                # gauche / centre / droite de la bande de roulement (pas intérieur/extérieur !)
                "temp_surface_c": surface,
                "temp_moy_c": round(sum(surface) / 3, 1),
                "temp_interne_c": round(sum(kelvin_vers_c(x) for x in r.mTireInnerLayerTemperature) / 3, 1),
                "temp_carcasse_c": kelvin_vers_c(r.mTireCarcassTemperature),
                "temp_optimale_c": round(r.mOptimalTemp, 1) if r.mOptimalTemp > 0 else None,
                "pression_kpa": round(r.mPressure, 1),
                # HYPOTHÈSE : mWear = 1.0 pneu neuf, descend vers 0 (comme rFactor 2 et TinyPedal)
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
            "tc": t.mTC, "tc_max": t.mTCMax,
            "tc_slip": t.mTCSlip, "tc_cut": t.mTCCut,
            "abs": t.mABS, "abs_max": t.mABSMax,
            "carto_moteur": t.mMotorMap, "carto_moteur_max": t.mMotorMapMax,
            "anti_roulis_av": t.mFrontAntiSway, "anti_roulis_ar": t.mRearAntiSway,
            "repartition_frein_avant_pct": round((1 - t.mRearBrakeBias) * 100, 1),
            "regen": round(t.mRegen, 1),
            "etat_charge_pct": round(t.mStateOfCharge * 100, 1),
            "limites_piste_points": t.mTrackLimitsSteps,
            "phares": bool(t.mHeadlights),
            "compose_avant": texte(t.mFrontTireCompoundName),
            "compose_arriere": texte(t.mRearTireCompoundName),
        }

    def _degats(self, t):
        zones = list(t.mDentSeverity)
        return {
            "carrosserie": {nom: n for nom, n in zip(ZONES_CARROSSERIE, zones) if n},  # 1 = léger, 2 = important
            "pieces_detachees": bool(t.mDetached),
            "roues_detachees": [nom for nom, r in zip(ROUES, t.mWheels) if r.mDetached],
            "crevaisons": [nom for nom, r in zip(ROUES, t.mWheels) if r.mFlat],
            "dernier_choc_temps_s": round(t.mLastImpactET, 1) if t.mLastImpactET > 0 else None,
            "dernier_choc_force": round(t.mLastImpactMagnitude),
            "surchauffe_moteur": bool(t.mOverheating),
        }
