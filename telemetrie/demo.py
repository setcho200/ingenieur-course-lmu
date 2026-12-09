"""
Mode démo : imite le jeu en écrivant de fausses données dans la mémoire "LMU_Data".

Sert à tester le lecteur, le serveur et l'affichage SANS lancer LMU.
Ne lance pas la démo en même temps que le vrai jeu (elle écraserait ses données).
"""

import ctypes
import math
import random
import time

from . import structures as S
from .memoire import ouvrir_memoire

PILOTES = [
    ("Toi", "Hypercar", "Ferrari 499P #50"),
    ("A. Martin", "Hypercar", "Toyota GR010 #7"),
    ("L. Rossi", "Hypercar", "Porsche 963 #6"),
    ("J. Smith", "LMP2", "Oreca 07 #22"),
    ("K. Weber", "GT3", "BMW M4 GT3 #31"),
]
TOUR_REF = {"Hypercar": 210.0, "LMP2": 218.0, "GT3": 236.0}
LONGUEUR = 13626.0


def lancer_demo(acceleration: float = 5.0):
    mm = ouvrir_memoire(S.NOM_MEMOIRE, ctypes.sizeof(S.MemoireLMU))
    d = S.MemoireLMU.from_buffer(mm)
    ctypes.memset(ctypes.addressof(d), 0, ctypes.sizeof(d))
    rng = random.Random(1)

    d.generic.gameVersion = 9999
    info = d.scoring.scoringInfo
    info.mTrackName = b"Circuit de la Sarthe"
    info.mSession = 10
    info.mEndET = 6 * 3600
    info.mMaxLaps = 2147483647
    info.mLapDist = LONGUEUR
    info.mNumVehicles = len(PILOTES)
    info.mGamePhase = 5
    info.mInRealtime = True
    info.mAmbientTemp, info.mTrackTemp = 22.0, 31.0
    info.mTrackGripLevel = 2
    info.mCloudCoverage = 2
    info.mTimeOfDay = 15 * 3600
    d.telemetry.activeVehicles = len(PILOTES)
    d.telemetry.playerHasVehicle = True
    d.telemetry.playerVehicleIdx = 0

    distance = [-i * 150.0 for i in range(len(PILOTES))]  # mètres parcourus au total
    debut_tour = [0.0] * len(PILOTES)
    carburant, energie = 88.0, 1.0
    usure = [1.0] * 4
    t_course = 0.0
    dernier = time.monotonic()
    print("Démo en cours (Ctrl+C pour arrêter). Lance l'affichage ou le serveur dans une autre fenêtre.")
    try:
        while True:
            maintenant = time.monotonic()
            dt = (maintenant - dernier) * acceleration
            dernier = maintenant
            t_course += dt
            info.mCurrentET = t_course
            info.mRaining = max(0.0, math.sin(t_course / 1800) * 0.3)
            info.mAvgPathWetness = info.mRaining * 0.8
            info.mMaxPathWetness = info.mRaining
            info.mSectorFlag[1] = 1 if int(t_course / 300) % 7 == 3 else 0

            for i, (nom, classe, voiture) in enumerate(PILOTES):
                v = d.scoring.vehScoringInfo[i]
                vitesse = LONGUEUR / (TOUR_REF[classe] + rng.uniform(-0.5, 0.5) + info.mRaining * 20)
                tours_avant = int(distance[i] // LONGUEUR) if distance[i] > 0 else 0
                distance[i] += vitesse * dt
                tours = int(distance[i] // LONGUEUR) if distance[i] > 0 else 0
                if tours > tours_avant:
                    temps = t_course - debut_tour[i]
                    v.mLastLapTime = temps
                    v.mLastSector1, v.mLastSector2 = temps * 0.31, temps * 0.66
                    if v.mBestLapTime <= 0 or temps < v.mBestLapTime:
                        v.mBestLapTime = temps
                        v.mBestSector1, v.mBestSector2 = v.mLastSector1, v.mLastSector2
                    debut_tour[i] = t_course
                    if i == 0:
                        carburant -= 6.2 + rng.uniform(-0.2, 0.2)
                        energie -= 0.068
                        usure = [u - 0.011 * (1.2 if k % 2 == 0 else 1.0) for k, u in enumerate(usure)]
                        if carburant < 8:  # arrêt au stand
                            carburant, energie, usure = 88.0, 1.0, [1.0] * 4
                            v.mNumPitstops += 1
                v.mID = i + 10
                v.mDriverName = nom.encode()
                v.mVehicleName = voiture.encode()
                v.mVehicleClass = classe.encode()
                v.mIsPlayer = i == 0
                v.mTotalLaps = tours
                v.mLapDist = distance[i] % LONGUEUR
                frac = v.mLapDist / LONGUEUR
                v.mSector = 1 if frac < 0.31 else (2 if frac < 0.66 else 0)
                v.mLapStartET = debut_tour[i]
                v.mTimeIntoLap = t_course - debut_tour[i]
                v.mEstimatedLapTime = TOUR_REF[classe]
                v.mFlag = 6 if (i == 3 and int(t_course / 120) % 5 == 0) else 0

            # positions et écarts
            ordre = sorted(range(len(PILOTES)), key=lambda k: -distance[k])
            tete = distance[ordre[0]]
            for place, k in enumerate(ordre, start=1):
                v = d.scoring.vehScoringInfo[k]
                v.mPlace = place
                ecart_m = tete - distance[k]
                v.mLapsBehindLeader = int(ecart_m // LONGUEUR)
                v.mTimeBehindLeader = ecart_m / (LONGUEUR / 210)
                if place > 1:
                    devant = d.scoring.vehScoringInfo[ordre[place - 2]]
                    v.mTimeBehindNext = v.mTimeBehindLeader - devant.mTimeBehindLeader
                    v.mLapsBehindNext = int((distance[ordre[place - 2]] - distance[k]) // LONGUEUR)
                else:
                    v.mTimeBehindNext, v.mLapsBehindNext = 0.0, 0

            # télémétrie du joueur
            t = d.telemetry.telemInfo[0]
            t.mID = 10
            t.mLapNumber = d.scoring.vehScoringInfo[0].mTotalLaps
            t.mVehicleModel = b"Ferrari 499P"
            t.mFuel, t.mFuelCapacity = carburant, 90.0
            t.mVirtualEnergy = energie
            t.mLocalVel.z = -(55 + 20 * math.sin(t_course / 7))
            t.mGear = 5
            t.mEngineRPM = 7200 + 600 * math.sin(t_course / 3)
            t.mEngineWaterTemp, t.mEngineOilTemp = 88.0, 102.0
            t.mRearBrakeBias = 0.46
            t.mTC, t.mTCMax, t.mABS, t.mABSMax = 4, 11, 0, 0
            t.mDeltaBest = math.sin(t_course / 50) * 0.4
            for k in range(4):
                r = t.mWheels[k]
                base = 92 if k < 2 else 86
                r.mTemperature[0] = 273.15 + base + rng.uniform(-2, 2) - info.mRaining * 15
                r.mTemperature[1] = 273.15 + base + 3 + rng.uniform(-2, 2) - info.mRaining * 15
                r.mTemperature[2] = 273.15 + base - 2 + rng.uniform(-2, 2) - info.mRaining * 15
                r.mTireCarcassTemperature = 273.15 + base - 5
                r.mOptimalTemp = 90.0
                r.mPressure = 172 + rng.uniform(-1, 1)
                r.mWear = usure[k]
                r.mCompoundType = 1
                r.mBrakeTemp = 450 + rng.uniform(-30, 30)

            d.generic.events.SME_UPDATE_SCORING += 1
            d.generic.events.SME_UPDATE_TELEMETRY += 1
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("Démo arrêtée.")
    finally:
        d = t = v = info = None
        try:
            mm.close()
        except BufferError:
            pass
