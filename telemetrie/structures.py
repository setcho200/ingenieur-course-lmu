"""
Description de la mémoire partagée native de Le Mans Ultimate ("LMU_Data").

Le jeu publie lui-même ses données dans une zone de mémoire partagée Windows
nommée "LMU_Data" (aucun plugin à installer, il faut juste activer
"Enable Plugins" dans les options du jeu).

Ce fichier décrit, octet par octet, comment ces données sont rangées.
La disposition vient du fichier d'en-tête officiel du studio (S397),
livré avec le jeu dans le dossier `Support\\SharedMemoryInterface`
(SharedMemoryInterface.hpp + InternalsPlugin.hpp), et a été recopiée
d'après la bibliothèque libre pyLMUSharedMemory (TinyPedal, licence MIT) :
https://github.com/TinyPedal/pyLMUSharedMemory

Tu n'as normalement jamais besoin de modifier ce fichier, sauf si une mise
à jour du jeu change la disposition (dans ce cas, comparer avec l'en-tête
du dossier Support du jeu).
"""

import ctypes

NOM_MEMOIRE = "LMU_Data"
MAX_VEHICULES = 104
MAX_CHEMIN = 260

c_double = ctypes.c_double
c_float = ctypes.c_float
c_int = ctypes.c_int
c_uint = ctypes.c_uint
c_short = ctypes.c_short
c_ushort = ctypes.c_ushort
c_byte = ctypes.c_byte
c_ubyte = ctypes.c_ubyte
c_bool = ctypes.c_bool
c_char = ctypes.c_char
c_ulonglong = ctypes.c_ulonglong


class Struct(ctypes.Structure):
    _pack_ = 4


class Vect3(Struct):
    _fields_ = [("x", c_double), ("y", c_double), ("z", c_double)]


class Roue(Struct):
    """TelemWheelV01 : une roue (0=AVG, 1=AVD, 2=ARG, 3=ARD)."""
    _fields_ = [
        ("mSuspensionDeflection", c_double),
        ("mRideHeight", c_double),
        ("mSuspForce", c_double),
        ("mBrakeTemp", c_double),            # kelvins
        ("mBrakePressure", c_double),
        ("mRotation", c_double),
        ("mLateralPatchVel", c_double),
        ("mLongitudinalPatchVel", c_double),
        ("mLateralGroundVel", c_double),
        ("mLongitudinalGroundVel", c_double),
        ("mCamber", c_double),
        ("mLateralForce", c_double),
        ("mLongitudinalForce", c_double),
        ("mTireLoad", c_double),
        ("mGripFract", c_double),
        ("mPressure", c_double),             # kPa
        ("mTemperature", c_double * 3),      # Kelvin, gauche/centre/droite
        ("mWear", c_double),                 # 0.0-1.0
        ("mTerrainName", c_char * 16),
        ("mSurfaceType", c_ubyte),
        ("mFlat", c_bool),
        ("mDetached", c_bool),
        ("mStaticUndeflectedRadius", c_ubyte),
        ("mVerticalTireDeflection", c_double),
        ("mWheelYLocation", c_double),
        ("mToe", c_double),
        ("mTireCarcassTemperature", c_double),        # Kelvin
        ("mTireInnerLayerTemperature", c_double * 3),  # Kelvin
        ("mOptimalTemp", c_float),           # °C
        ("mCompoundIndex", c_ubyte),
        ("mCompoundType", c_ubyte),          # 0=tendre 1=medium 2=dur 3=pluie
        ("mExpansion", c_ubyte * 18),
    ]


class TelemetrieVehicule(Struct):
    """TelemInfoV01 : télémétrie détaillée d'une voiture."""
    _fields_ = [
        ("mID", c_int),
        ("mDeltaTime", c_double),
        ("mElapsedTime", c_double),
        ("mLapNumber", c_int),
        ("mLapStartET", c_double),
        ("mVehicleName", c_char * 64),
        ("mTrackName", c_char * 64),
        ("mPos", Vect3),
        ("mLocalVel", Vect3),
        ("mLocalAccel", Vect3),
        ("mOri", Vect3 * 3),
        ("mLocalRot", Vect3),
        ("mLocalRotAccel", Vect3),
        ("mGear", c_int),
        ("mEngineRPM", c_double),
        ("mEngineWaterTemp", c_double),
        ("mEngineOilTemp", c_double),
        ("mClutchRPM", c_double),
        ("mUnfilteredThrottle", c_double),
        ("mUnfilteredBrake", c_double),
        ("mUnfilteredSteering", c_double),
        ("mUnfilteredClutch", c_double),
        ("mFilteredThrottle", c_double),
        ("mFilteredBrake", c_double),
        ("mFilteredSteering", c_double),
        ("mFilteredClutch", c_double),
        ("mSteeringShaftTorque", c_double),
        ("mFront3rdDeflection", c_double),
        ("mRear3rdDeflection", c_double),
        ("mFrontWingHeight", c_double),
        ("mFrontRideHeight", c_double),
        ("mRearRideHeight", c_double),
        ("mDrag", c_double),
        ("mFrontDownforce", c_double),
        ("mRearDownforce", c_double),
        ("mFuel", c_double),                 # litres
        ("mEngineMaxRPM", c_double),
        ("mScheduledStops", c_ubyte),
        ("mOverheating", c_bool),
        ("mDetached", c_bool),
        ("mHeadlights", c_bool),
        ("mDentSeverity", c_ubyte * 8),
        ("mLastImpactET", c_double),
        ("mLastImpactMagnitude", c_double),
        ("mLastImpactPos", Vect3),
        ("mEngineTorque", c_double),
        ("mCurrentSector", c_int),
        ("mSpeedLimiter", c_ubyte),
        ("mMaxGears", c_ubyte),
        ("mFrontTireCompoundIndex", c_ubyte),
        ("mRearTireCompoundIndex", c_ubyte),
        ("mFuelCapacity", c_double),
        ("mFrontFlapActivated", c_ubyte),
        ("mRearFlapActivated", c_ubyte),
        ("mRearFlapLegalStatus", c_ubyte),
        ("mIgnitionStarter", c_ubyte),
        ("mFrontTireCompoundName", c_char * 18),
        ("mRearTireCompoundName", c_char * 18),
        ("mSpeedLimiterAvailable", c_ubyte),
        ("mAntiStallActivated", c_ubyte),
        ("mUnused", c_ubyte * 2),
        ("mVisualSteeringWheelRange", c_float),
        ("mRearBrakeBias", c_double),
        ("mTurboBoostPressure", c_double),
        ("mPhysicsToGraphicsOffset", c_float * 3),
        ("mPhysicalSteeringWheelRange", c_float),
        ("mDeltaBest", c_double),
        ("mBatteryChargeFraction", c_double),
        ("mElectricBoostMotorTorque", c_double),
        ("mElectricBoostMotorRPM", c_double),
        ("mElectricBoostMotorTemperature", c_double),
        ("mElectricBoostWaterTemperature", c_double),
        ("mElectricBoostMotorState", c_ubyte),
        ("mLapInvalidated", c_bool),
        ("mABSActive", c_bool),
        ("mTCActive", c_bool),
        ("mSpeedLimiterActive", c_bool),
        ("mWiperState", c_ubyte),
        ("mTC", c_ubyte),
        ("mTCMax", c_ubyte),
        ("mTCSlip", c_ubyte),
        ("mTCSlipMax", c_ubyte),
        ("mTCCut", c_ubyte),
        ("mTCCutMax", c_ubyte),
        ("mABS", c_ubyte),
        ("mABSMax", c_ubyte),
        ("mMotorMap", c_ubyte),
        ("mMotorMapMax", c_ubyte),
        ("mMigration", c_ubyte),
        ("mMigrationMax", c_ubyte),
        ("mFrontAntiSway", c_ubyte),
        ("mFrontAntiSwayMax", c_ubyte),
        ("mRearAntiSway", c_ubyte),
        ("mRearAntiSwayMax", c_ubyte),
        ("mLiftAndCoastProgress", c_ubyte),
        ("mTrackLimitsSteps", c_ubyte),
        ("mRegen", c_float),
        ("mStateOfCharge", c_float),
        ("mVirtualEnergy", c_float),         # fraction 0.0-1.0
        ("mTimeGapCarAhead", c_float),
        ("mTimeGapCarBehind", c_float),
        ("mTimeGapPlaceAhead", c_float),
        ("mTimeGapPlaceBehind", c_float),
        ("mVehicleModel", c_char * 30),
        ("mVehicleClass", c_ubyte),
        ("mVehicleChampionship", c_ubyte),
        ("mExpansion", c_ubyte * 20),
        ("mWheels", Roue * 4),
    ]


class ClassementVehicule(Struct):
    """VehicleScoringInfoV01 : classement / chronos d'une voiture."""
    _fields_ = [
        ("mID", c_int),
        ("mDriverName", c_char * 32),
        ("mVehicleName", c_char * 64),
        ("mTotalLaps", c_short),
        ("mSector", c_byte),                 # 0=S3, 1=S1, 2=S2
        ("mFinishStatus", c_byte),
        ("mLapDist", c_double),
        ("mPathLateral", c_double),
        ("mTrackEdge", c_double),
        ("mBestSector1", c_double),
        ("mBestSector2", c_double),          # S1+S2 cumulés
        ("mBestLapTime", c_double),
        ("mLastSector1", c_double),
        ("mLastSector2", c_double),          # S1+S2 cumulés
        ("mLastLapTime", c_double),
        ("mCurSector1", c_double),
        ("mCurSector2", c_double),
        ("mNumPitstops", c_short),
        ("mNumPenalties", c_short),
        ("mIsPlayer", c_bool),
        ("mControl", c_byte),
        ("mInPits", c_bool),
        ("mPlace", c_ubyte),
        ("mVehicleClass", c_char * 32),
        ("mTimeBehindNext", c_double),
        ("mLapsBehindNext", c_int),
        ("mTimeBehindLeader", c_double),
        ("mLapsBehindLeader", c_int),
        ("mLapStartET", c_double),
        ("mPos", Vect3),
        ("mLocalVel", Vect3),
        ("mLocalAccel", Vect3),
        ("mOri", Vect3 * 3),
        ("mLocalRot", Vect3),
        ("mLocalRotAccel", Vect3),
        ("mHeadlights", c_ubyte),
        ("mPitState", c_ubyte),
        ("mServerScored", c_ubyte),
        ("mIndividualPhase", c_ubyte),
        ("mQualification", c_int),
        ("mTimeIntoLap", c_double),
        ("mEstimatedLapTime", c_double),
        ("mPitGroup", c_char * 24),
        ("mFlag", c_ubyte),                  # 0=vert, 6=bleu
        ("mUnderYellow", c_bool),
        ("mCountLapFlag", c_ubyte),
        ("mInGarageStall", c_bool),
        ("mUpgradePack", c_ubyte * 16),
        ("mPitLapDist", c_float),
        ("mBestLapSector1", c_float),
        ("mBestLapSector2", c_float),
        ("mSteamID", c_ulonglong),
        ("mVehFilename", c_char * 32),
        ("mAttackMode", c_short),
        ("mFuelFraction", c_ubyte),
        ("mDRSState", c_bool),
        ("mExpansion", c_ubyte * 4),
    ]


class InfosSession(Struct):
    """ScoringInfoV01 : infos générales de la session (météo, drapeaux...)."""
    _fields_ = [
        ("mTrackName", c_char * 64),
        ("mSession", c_int),
        ("mCurrentET", c_double),
        ("mEndET", c_double),
        ("mMaxLaps", c_int),
        ("mLapDist", c_double),
        ("mResultsStreamPointer", c_ubyte * 8),
        ("mNumVehicles", c_int),
        ("mGamePhase", c_ubyte),
        ("mYellowFlagState", c_byte),
        ("mSectorFlag", c_ubyte * 3),
        ("mStartLight", c_ubyte),
        ("mNumRedLights", c_ubyte),
        ("mInRealtime", c_bool),
        ("mPlayerName", c_char * 32),
        ("mPlrFileName", c_char * 64),
        ("mDarkCloud", c_double),
        ("mRaining", c_double),
        ("mAmbientTemp", c_double),
        ("mTrackTemp", c_double),
        ("mWind", Vect3),
        ("mMinPathWetness", c_double),
        ("mMaxPathWetness", c_double),
        ("mGameMode", c_ubyte),
        ("mIsPasswordProtected", c_bool),
        ("mServerPort", c_ushort),
        ("mServerPublicIP", c_uint),
        ("mMaxPlayers", c_int),
        ("mServerName", c_char * 32),
        ("mStartET", c_float),
        ("mAvgPathWetness", c_double),
        ("mSessionTimeRemaining", c_float),
        ("mTimeOfDay", c_float),
        ("mIsFixedSetup", c_bool),
        ("mTrackGripLevel", c_ubyte),
        ("mCloudCoverage", c_ubyte),
        ("mTrackLimitsStepsPerPenalty", c_ubyte),
        ("mTrackLimitsStepsPerPoint", c_ubyte),
        ("mExpansion", c_ubyte * 187),
        ("mVehiclePointer", c_ubyte * 8),
    ]


class EtatApplication(Struct):
    _fields_ = [
        ("mAppWindow", c_ulonglong),
        ("mWidth", c_uint),
        ("mHeight", c_uint),
        ("mRefreshRate", c_uint),
        ("mWindowed", c_uint),
        ("mOptionsLocation", c_ubyte),
        ("mOptionsPage", c_char * 31),
        ("mExpansion", c_ubyte * 204),
    ]


class Evenements(Struct):
    _fields_ = [(nom, c_uint) for nom in (
        "SME_ENTER", "SME_EXIT", "SME_STARTUP", "SME_SHUTDOWN", "SME_LOAD",
        "SME_UNLOAD", "SME_START_SESSION", "SME_END_SESSION",
        "SME_ENTER_REALTIME", "SME_EXIT_REALTIME", "SME_UPDATE_SCORING",
        "SME_UPDATE_TELEMETRY", "SME_INIT_APPLICATION",
        "SME_UNINIT_APPLICATION", "SME_SET_ENVIRONMENT", "SME_FFB",
    )]


class Generique(Struct):
    _fields_ = [
        ("events", Evenements),
        ("gameVersion", c_int),
        ("FFBTorque", c_float),
        ("appInfo", EtatApplication),
    ]


class Chemins(Struct):
    _fields_ = [(nom, c_char * MAX_CHEMIN) for nom in (
        "userData", "customVariables", "stewardResults", "playerProfile",
        "pluginsFolder",
    )]


class DonneesClassement(Struct):
    _fields_ = [
        ("scoringInfo", InfosSession),
        ("scoringStreamSize", c_ubyte * 12),
        ("vehScoringInfo", ClassementVehicule * MAX_VEHICULES),
        ("scoringStream", c_char * 65536),
    ]


class DonneesTelemetrie(Struct):
    _fields_ = [
        ("activeVehicles", c_ubyte),
        ("playerVehicleIdx", c_ubyte),
        ("playerHasVehicle", c_bool),
        ("telemInfo", TelemetrieVehicule * MAX_VEHICULES),
    ]


class MemoireLMU(Struct):
    """La zone "LMU_Data" complète."""
    _fields_ = [
        ("generic", Generique),
        ("paths", Chemins),
        ("scoring", DonneesClassement),
        ("telemetry", DonneesTelemetrie),
    ]
