"""
Carte des circuits : des VIRAGES et des SECTEURS NOMMÉS au lieu des kilomètres.

Un pilote ne pense pas « kilomètre 7,4 » mais « Mulsanne » ou « virage 7 ». Comme CrewChief
(repères de virages par distance dans le tour) et Simulator Controller (carte du circuit
apprise en roulant), on combine deux choses :

1. Une table de référence par circuit LMU : la liste ORDONNÉE des virages, avec leur nom et une
   position APPROXIMATIVE (en mètres depuis la ligne). Les noms sont sûrs, les positions sont
   des estimations à ± 300 m.
2. Les virages DÉTECTÉS sur la courbe de vitesse du pilote (telemetrie/suivi.detecter_virages).
   On les recale sur la table par un alignement qui respecte l'ordre du tour (programmation
   dynamique) : chaque virage détecté reçoit le nom du virage de référence le plus proche,
   sans jamais inverser l'ordre. Un virage détecté sans correspondant garde un nom générique
   (« virage après Arnage »).

Le recalage est enregistré sur le disque (dossier des réglages > circuits) : au prochain
roulage sur ce circuit, les positions sont exactes dès le premier tour. On peut aussi corriger
un nom à la main dans ce fichier.

Les secteurs (S1, S2, S3) sont décrits par leurs virages : « S2 : Hunaudières → Indianapolis ».
Les limites de secteur sont apprises en direct, quand le jeu signale le changement de secteur.
"""

import json
import re
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------------------------
# Tables de référence. Clés de recherche = mots du nom de circuit donné par le jeu (sans accents,
# minuscules). Virages : (position approximative en m depuis la ligne, nom, numéro du virage).
# Longueur en m (celle de la configuration principale dans LMU). « celebres » : les seuls virages
# dont l'ingénieur dit le nom (« virage 10, Mulsanne ») ; les autres, juste le numéro (« virage 7 »).
# Positions APPROXIMATIVES : le recalage automatique les corrige après un tour propre. Tracés d'après OpenStreetMap
# (ODbL), sauf Le Mans, Portimão et Fuji, estimés. Dans une chicane, un seul repère : le freinage qui y mène.
# ---------------------------------------------------------------------------------------------
CIRCUITS = {
    "le_mans": {
        "nom": "Circuit des 24 Heures du Mans",
        "cles": ("sarthe", "le mans", "lemans", "24 heures", "24h", "24 hours"),
        "longueur": 13626,
        "celebres": ("courbe Dunlop", "chicane Dunlop", "Tertre Rouge", "Mulsanne", "Indianapolis", "Arnage", "virages Porsche", "chicane Ford"),
        "virages": [
            (650, "courbe Dunlop", 1), (1050, "chicane Dunlop", 2), (1550, "S de la Forêt", 4),
            (2100, "Tertre Rouge", 6), (4000, "première chicane des Hunaudières", 7),
            (6000, "deuxième chicane des Hunaudières", 8), (7500, "Mulsanne", 10),
            (9900, "Indianapolis", 13), (10450, "Arnage", 15), (11750, "virages Porsche", 17),
            (12400, "virage Corvette", 19), (13250, "chicane Ford", 21),
        ],
        "lignes_droites": [(2200, 7400, "ligne droite des Hunaudières"), (7600, 9800, "ligne droite de Mulsanne")],
    },
    "spa": {
        "nom": "Circuit de Spa-Francorchamps",
        "cles": ("spa", "francorchamps"),
        "longueur": 7004,
        "celebres": ("La Source", "Raidillon", "Les Combes", "Pouhon", "Blanchimont", "chicane de l'arrêt de bus"),
        "virages": [
            (360, "La Source", 1), (1200, "Raidillon", 4), (2400, "Les Combes", 5), (2630, "Malmedy", 7),
            (3010, "Bruxelles", 8), (3820, "Pouhon", 10), (4500, "Fagnes", 12), (4930, "Stavelot", 14),
            (5140, "Paul Frère", 15), (6050, "Blanchimont", 17), (6710, "chicane de l'arrêt de bus", 18),
        ],
        "lignes_droites": [(1300, 2250, "ligne droite de Kemmel")],
    },
    "monza": {
        "nom": "Autodromo Nazionale Monza",
        "cles": ("monza",),
        "longueur": 5793,
        "celebres": ("première chicane", "Lesmo 1", "Lesmo 2", "Ascari", "Parabolica"),
        "virages": [
            (900, "première chicane", 1), (1410, "Biassono", 3), (2120, "Roggia", 4), (2545, "Lesmo 1", 6),
            (2870, "Lesmo 2", 7), (3940, "Ascari", 8), (5155, "Parabolica", 11),
        ],
        "lignes_droites": [(3000, 3750, "ligne droite du Serraglio"), (4250, 4950, "ligne droite opposée")],
    },
    "sebring": {
        "nom": "Sebring International Raceway",
        "cles": ("sebring",),
        "longueur": 6019,
        "celebres": ("épingle", "Sunset Bend"),
        "virages": [
            (505, "virage 1", 1), (980, "virage 3", 3), (1175, "virage 5", 5), (2050, "épingle", 7),
            (2865, "virage 10", 10), (3370, "virage 13", 13), (3825, "Bishop's Bend", 14),
            (4175, "virage 15", 15), (4420, "virage 16", 16), (5560, "Sunset Bend", 17),
        ],
        "lignes_droites": [(4600, 5300, "ligne droite opposée")],
    },
    "portimao": {
        "nom": "Autódromo Internacional do Algarve",
        "cles": ("portimao", "algarve"),
        "longueur": 4653,
        "celebres": (),
        "virages": [
            (750, "virage 1", 1), (1150, "virage 3", 3), (1500, "virage 4", 4), (1900, "virage 5", 5),
            (2300, "virage 7", 7), (2650, "virage 8", 8), (2950, "virage 9", 9), (3350, "virage 10", 10),
            (3700, "virage 11", 11), (3950, "virage 13", 13), (4400, "virage 15", 15),
        ],
        "lignes_droites": [],
    },
    "fuji": {
        "nom": "Fuji Speedway",
        "cles": ("fuji",),
        "longueur": 4563,
        "celebres": ("Coca-Cola", "100R", "épingle Advan", "Panasonic"),
        "virages": [
            (950, "TGR corner", 1), (1450, "Coca-Cola", 3), (1850, "100R", 4), (2250, "épingle Advan", 6),
            (2850, "300R", 8), (3350, "chicane Dunlop", 10), (3800, "virage 13", 13),
            (4250, "Panasonic", 16),
        ],
        "lignes_droites": [(0, 850, "ligne droite des stands")],
    },
    "bahrain": {
        "nom": "Bahrain International Circuit",
        "cles": ("bahrain", "bahrein", "sakhir"),
        "longueur": 5412,
        "celebres": (),
        "virages": [
            (750, "virage 1", 1), (1555, "virage 4", 4), (1900, "virages 5 à 7", 6), (2285, "virage 8", 8),
            (2720, "virage 10", 10), (3470, "virage 11", 11), (4125, "virage 13", 13),
            (4940, "virage 14", 14),
        ],
        "lignes_droites": [(4200, 4750, "ligne droite opposée")],
    },
    "imola": {
        "nom": "Autodromo Enzo e Dino Ferrari",
        "cles": ("imola", "enzo e dino"),
        "longueur": 4909,
        "celebres": ("Tamburello", "Villeneuve", "Tosa", "Piratella", "Acque Minerali", "Variante Alta", "Rivazza"),
        "virages": [
            (700, "Tamburello", 2), (1350, "Villeneuve", 5), (1725, "Tosa", 7), (2350, "Piratella", 9),
            (2800, "Acque Minerali", 11), (3340, "Variante Alta", 14), (4150, "Rivazza", 17),
        ],
        "lignes_droites": [],
    },
    "interlagos": {
        "nom": "Autódromo José Carlos Pace (Interlagos)",
        "cles": ("interlagos", "carlos pace"),
        "longueur": 4309,
        "celebres": ("S de Senna", "Descida do Lago", "Ferradura", "Junção"),
        "virages": [
            (380, "S de Senna", 1), (570, "Curva do Sol", 3), (1450, "Descida do Lago", 4),
            (2060, "Ferradura", 6), (2375, "Laranjinha", 8), (2515, "Pinheirinho", 9),
            (2795, "Bico de Pato", 10), (3045, "Mergulho", 11), (3295, "Junção", 12),
        ],
        "lignes_droites": [(700, 1300, "Reta Oposta")],
    },
    "lusail": {
        "nom": "Lusail International Circuit",
        "cles": ("lusail", "losail", "qatar"),
        "longueur": 5419,
        "celebres": (),
        "virages": [
            (780, "virage 1", 1), (1100, "virage 2", 2), (1750, "virage 4", 4), (2210, "virage 6", 6),
            (2650, "virage 7", 7), (3180, "virage 10", 10), (3820, "virage 12", 12),
            (4210, "virage 14", 14), (4540, "virage 15", 15), (5000, "virage 16", 16),
        ],
        "lignes_droites": [(0, 650, "ligne droite des stands")],
    },
    "cota": {
        "nom": "Circuit of the Americas",
        "cles": ("americas", "cota", "austin"),
        "longueur": 5513,
        "celebres": ("Esses",),
        "virages": [
            (510, "virage 1", 1), (1030, "virage 3", 3), (1330, "Esses", 6), (1750, "virage 8", 8),
            (2440, "virage 11", 11), (3650, "virage 12", 12), (4140, "virage 15", 15),
            (4480, "virages 16 à 18", 17), (4920, "virage 19", 19), (5215, "virage 20", 20),
        ],
        "lignes_droites": [(2600, 3450, "ligne droite opposée")],
    },
    "paul_ricard": {
        "nom": "Circuit Paul Ricard",
        "cles": ("ricard", "castellet"),
        "longueur": 5842,
        "celebres": ("Signes", "Beausset"),
        "virages": [
            (640, "S de la Verrerie", 1), (1310, "virage de l'Hôtel", 3), (1540, "virage du Camp", 5),
            (1890, "virage de l'École", 7), (2900, "chicane Nord", 8), (3970, "Signes", 10),
            (4515, "Beausset", 11), (4850, "Bendor", 12), (5160, "virage du Village", 13),
            (5385, "virage de la Tour", 14), (5515, "virage du Pont", 15),
        ],
        "lignes_droites": [(2050, 3850, "ligne droite du Mistral")],
    },
    "silverstone": {
        "nom": "Silverstone",
        "cles": ("silverstone",),
        "longueur": 5891,
        "celebres": ("Abbey", "Luffield", "Copse", "Maggotts-Becketts", "Stowe", "Vale-Club"),
        "virages": [
            (300, "Abbey", 1), (780, "Village", 3), (930, "The Loop", 4), (1125, "Aintree", 5),
            (1880, "Brooklands", 6), (2040, "Luffield", 7), (2975, "Copse", 9),
            (3700, "Maggotts-Becketts", 11), (4075, "Chapel", 14), (4925, "Stowe", 15),
            (5400, "Vale-Club", 16),
        ],
        "lignes_droites": [(1200, 1700, "ligne droite de Wellington"), (4150, 4750, "Hangar Straight")],
    },
    "barcelone": {
        "nom": "Circuit de Barcelona-Catalunya",
        "cles": ("barcelona", "barcelone", "catalunya", "montmelo"),
        "longueur": 4657,
        "celebres": ("Elf", "Renault", "Repsol", "Seat", "Campsa", "La Caixa"),
        "virages": [
            (870, "Elf", 1), (1170, "Renault", 3), (1745, "Repsol", 4), (2155, "Seat", 5),
            (2580, "virage 7", 7), (2920, "Campsa", 9), (3525, "La Caixa", 10), (3785, "virage 12", 12),
            (4100, "virage 13", 13), (4360, "virage 14", 14),
        ],
        "lignes_droites": [(0, 650, "ligne droite des stands")],
    },
    "daytona": {
        "nom": "Daytona, circuit routier",
        "cles": ("daytona",),
        "longueur": 5729,
        "celebres": ("Bus Stop",),
        "virages": [
            (465, "virage 1", 1), (950, "virage 3", 3), (1750, "virage 5", 5), (2150, "virage 6", 6),
            (3810, "Bus Stop", 8),
        ],
        "lignes_droites": [],
    },
    "laguna_seca": {
        "nom": "Laguna Seca",
        "cles": ("laguna seca", "laguna"),
        "longueur": 3602,
        "celebres": ("Andretti", "Corkscrew", "Rainey"),
        "virages": [
            (490, "Andretti", 2), (780, "virage 3", 3), (1050, "virage 4", 4), (1535, "virage 5", 5),
            (1955, "virage 6", 6), (2445, "Corkscrew", 8), (2730, "Rainey", 9), (2990, "virage 10", 10),
            (3280, "virage 11", 11),
        ],
        "lignes_droites": [],
    },
    "road_atlanta": {
        "nom": "Road Atlanta",
        "cles": ("road atlanta", "atlanta"),
        "longueur": 4088,
        "celebres": (),
        "virages": [
            (460, "virage 1", 1), (835, "virage 3", 3), (1420, "virage 5", 5), (1990, "virage 6", 6),
            (2155, "virage 7", 7), (3510, "virage 10", 10), (3970, "virage 12", 12),
        ],
        "lignes_droites": [(2300, 3300, "ligne droite opposée")],
    },
    "long_beach": {
        "nom": "Long Beach",
        "cles": ("long beach",),
        "longueur": 3167,
        "celebres": ("épingle",),
        "virages": [
            (715, "virage 1", 1), (890, "virage 2", 2), (1045, "virage 4", 4), (1195, "virage 5", 5),
            (1610, "virage 6", 6), (1915, "virage 8", 8), (2515, "virage 9", 9), (2655, "virage 10", 10),
            (2795, "épingle", 11),
        ],
        "lignes_droites": [],
    },
    "watkins_glen": {
        "nom": "Watkins Glen",
        "cles": ("watkins",),
        "longueur": 5435,
        "celebres": ("Bus Stop",),
        "virages": [
            (355, "virage 1", 1), (710, "virage 3", 3), (1960, "Bus Stop", None), (2300, "virage 5", 5),
            (2850, "virage 6", 6), (3300, "virage 7", 7), (3750, "virage 8", 8), (4345, "virage 9", 9),
            (4740, "virage 10", 10), (5040, "virage 11", 11),
        ],
        "lignes_droites": [],
    },
    # relevé sur 40 tours de course réels (GR Cup, octobre 2025, GPS et vitesse) : positions à ± 50 m
    "indianapolis": {
        "nom": "Indianapolis, circuit routier",
        "cles": ("indianapolis", "indy", "brickyard"),
        "longueur": 3925,
        "celebres": (),
        "virages": [
            (650, "virage 1", 1), (775, "virage 2", 2), (1050, "virage 4", 4), (1300, "virages 5 et 6", 5),
            (2070, "virage 7", 7), (2295, "virage 9", 9), (2410, "virage 10", 10), (2790, "virage 11", 11),
            (3090, "virage 12", 12), (3245, "virage 13", 13), (3480, "virage 14", 14),
        ],
        # Mesuré dans LMU (trajectoire de 7 tours, 30 déc. 2026) : 14 courbes, dans le sens et l'ordre de la numérotation
        # officielle (droite, gauche, droite, droite...). Les virages se suivent de trop près pour la détection automatique,
        # qui appelait « virage 12 » le point lent du 13. Le 3, le 5, le 6, le 8, le 11 et le 14 passent sans vrai ralentissement :
        # leur temps compte avec le virage qui les commande. (début, fin, point lent, numéro), en m, sur un tour de 3905 m.
        "zones": [(400, 700, 650, 1), (700, 900, 775, 2), (900, 1900, 1050, 4), (1900, 2150, 2070, 7), (2150, 2350, 2295, 9),
                  (2350, 2950, 2410, 10), (2950, 3150, 3090, 12), (3150, 3550, 3245, 13)],
        "longueur_zones": 3905,
        # Ce que coûte la voie des stands sans l'arrêt, en GT3 : 742 m à 60 km/h au lieu de 11,8 s en course, le ralentissement
        # avant, la relance après (chronométrés sur 9 entrées, 29 sorties et 284 tours), plus 2,5 s estimées pour s'arrêter au
        # stand et en repartir.
        "voie_s": 39.0,
        # Le milieu de chacune des 14 courbes sur la trajectoire de 18 tours (30 déc. 2026), pour les numéros du plan. L'ordre et
        # le sens (D G D D G D G D G D D D G D) sont ceux de la description officielle du tracé, virage par virage.
        "reperes": [(664, 1), (742, 2), (870, 3), (1064, 4), (1250, 5), (1357, 6), (2089, 7), (2216, 8), (2314, 9), (2431, 10),
                    (2714, 11), (3085, 12), (3241, 13), (3480, 14)],
        "lignes_droites": [(0, 500, "ligne droite des stands"), (1420, 1950, "ligne droite opposée")],
    },
}


def _variante(famille, suffixe, nom, mots, longueur, sans=None, virages=None):
    """Un autre tracé du même circuit. « mots » : ce qui le désigne dans le nom donné par le jeu.
    « sans » : les virages supprimés quand le reste du tour ne change pas ; sinon les virages sont à découvrir.
    « virages » : la table de ce tracé, quand ses numéros ne sont pas ceux du tracé principal."""
    ref = CIRCUITS[famille]
    memes = sans is not None or virages is not None
    CIRCUITS[f"{famille}_{suffixe}"] = {
        "nom": f"{ref['nom']}, {nom}", "famille": famille, "mots": mots, "longueur": longueur,
        "celebres": ref["celebres"] if memes else (),
        "virages": virages or ([v for v in ref["virages"] if v[1] not in sans] if memes else []),
        "lignes_droites": ref["lignes_droites"] if memes else []}


# Les autres tracés de LMU (version 1.5). Longueur None : proche du tracé principal et pas trouvée, seul le nom
# du jeu les distingue. Un tracé absent d'ici reste utilisable : voir identifiant().
_variante("le_mans", "sans_chicanes", "sans les chicanes", ("mulsanne", "no chicanes"), None,
          sans=("première chicane des Hunaudières", "deuxième chicane des Hunaudières"))
_variante("monza", "curva_grande", "Curva Grande", ("curva grande", "grande"), None, sans=("première chicane",))
_variante("fuji", "classic", "sans la chicane", ("classic", "no chicane"), None, sans=("chicane Dunlop",))
_variante("bahrain", "endurance", "tracé Endurance", ("endurance",), 6299)
_variante("bahrain", "outer", "tracé Outer", ("outer",), 3543)
_variante("bahrain", "paddock", "tracé Paddock", ("paddock",), 3705)
_variante("cota", "national", "tracé National", ("national",), 3702)
_variante("lusail", "short", "tracé court", ("short",), 3701)
_variante("sebring", "school", "tracé School", ("school",), 3219)
_variante("silverstone", "national", "tracé National", ("national",), 2639)
_variante("silverstone", "international", "tracé International", ("international",), 2979)
_variante("watkins_glen", "short", "tracé court", ("short",), 3943)
_variante("paul_ricard", "1a_v2_short", "tracé 1A-V2 court", ("1a v2 short",), None)
# sans la chicane Nord, les numéros d'après baissent de deux
_SANS_CHICANE_NORD = [(p, n, num) if num < 8 else (p - 72, n, num - 2)
                      for p, n, num in CIRCUITS["paul_ricard"]["virages"] if n != "chicane Nord"]
_variante("paul_ricard", "1a_v2", "tracé 1A-V2", ("1a v2",), 5770, virages=_SANS_CHICANE_NORD)
_variante("paul_ricard", "1a", "tracé 1A", ("1a",), None, virages=_SANS_CHICANE_NORD)
_variante("paul_ricard", "3a", "tracé 3A", ("3a",), None)

MEME_TRACE = 0.06   # deux longueurs à moins de 6 % : le même tracé (le plus proche gagne)
GENERIQUE = re.compile(r"virage \d+|\d+er? freinage")
TOLERANCE = 0.06    # écart max (fraction du tour) pour donner le nom d'un virage de référence


def _normaliser(texte):
    texte = unicodedata.normalize("NFD", (texte or "").lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


def _le(court):
    """« virage 7 » -> « le virage 7 » (pour « dans le virage 7 », « entre le virage 7 et... »)."""
    if re.match(r"virages \d", court):
        return f"les {court}"
    return f"le {court}" if court.startswith(("virage", "petit virage")) or court.endswith(" freinage") else court


def rang(n):
    """« 3e freinage » : sur un circuit sans table, on ne connaît pas le numéro officiel (deux virages proches n'en
    font qu'un dans la courbe de vitesse), on compte donc les freinages depuis la ligne."""
    return f"{n}{'er' if n == 1 else 'e'} freinage"


def _mots(texte):
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", _normaliser(texte)).split()) + " "


def _famille(mots):
    """Le tracé principal du circuit cité (mots entiers : « spa » n'est pas dans « Spain »), ou None."""
    return next((cle for cle, c in CIRCUITS.items() if any(f" {k} " in mots for k in c.get("cles", ()))), None)


def trouver_circuit(nom_jeu, longueur=None):
    """La clé de la table pour ce circuit, ou None. Le nom donne le circuit ; le tracé vient du nom s'il le dit,
    sinon de la longueur mesurée par le jeu. None aussi quand le tracé ne ressemble à aucun de ceux connus."""
    mots = _mots(nom_jeu)
    cle = _famille(mots)
    if cle is None:
        return None

    def ecart(c):
        return abs(longueur / c["longueur"] - 1) if longueur and c["longueur"] else None
    autres = [(k, c) for k, c in CIRCUITS.items() if c.get("famille") == cle]
    for k, c in autres:
        if any(f" {m} " in mots for m in c["mots"]) and (ecart(c) is None or ecart(c) <= MEME_TRACE):
            return k
    if not longueur:
        return cle
    proches = [(ecart(c), k) for k, c in [(cle, CIRCUITS[cle])] + autres if ecart(c) is not None]
    return min(proches)[1] if min(proches)[0] <= MEME_TRACE else None


def identifiant(nom_jeu, longueur=None):
    """Une clé stable pour TOUT circuit, même absent de la table : ses sessions ne se mélangent à aucune autre.
    Accepte aussi une clé déjà calculée."""
    if nom_jeu in CIRCUITS or re.fullmatch(r"[a-z_]+_\d+m", nom_jeu or ""):
        return nom_jeu
    famille = _famille(_mots(nom_jeu))
    return (trouver_circuit(nom_jeu, longueur) or (f"{famille}_{round(longueur)}m" if famille else None)
            or _mots(nom_jeu).strip().replace(" ", "_") or "inconnu")


def nom_circuit(cle, nom_jeu=None):
    """Le nom à afficher. Un tracé inconnu garde celui que le jeu lui donne."""
    if cle in CIRCUITS:
        return CIRCUITS[cle]["nom"]
    return nom_jeu if nom_jeu and nom_jeu != cle else "Circuit inconnu"


def longueur_circuit(cle):
    """La longueur connue (celle du tracé principal quand le tracé n'en change presque pas), ou None."""
    c = CIRCUITS.get(cle, {})
    return c.get("longueur") or (CIRCUITS[c["famille"]]["longueur"] if c.get("virages") else None)


def aligner(detectes, references, longueur, tolerance=TOLERANCE):
    """Associe les virages détectés aux virages de référence, dans l'ordre : une liste d'indices (ou None).

    La ligne du jeu n'est pas toujours celle de la table (à Austin, départ et arrivée sont à 300 m l'une de
    l'autre) : on essaie de décaler toute la table, et on garde le décalage qui explique le mieux TOUS les virages."""
    essais = [_aligner(detectes, [r + d * longueur for r in references], longueur, tolerance) + (abs(d),)
              for d in (0, *(s * k / 200 for k in range(1, 15) for s in (1, -1)))]
    return min(essais, key=lambda x: x[0] + x[2])[1]


def _aligner(detectes, references, longueur, tolerance):
    """Associe les virages détectés (positions en m, triées) aux virages de référence (triés).

    Alignement qui respecte l'ordre (programmation dynamique, comme un alignement de séquences) :
    associer i à j coûte l'écart relatif, laisser un virage sans correspondant coûte `tolerance`.
    Renvoie (coût, liste) : pour chaque virage détecté, l'indice de la référence ou None.
    """
    n, m = len(detectes), len(references)
    inf = float("inf")
    cout = [[inf] * (m + 1) for _ in range(n + 1)]
    choix = [[None] * (m + 1) for _ in range(n + 1)]
    cout[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            c = cout[i][j]
            if c == inf:
                continue
            if i < n and c + tolerance < cout[i + 1][j]:          # détecté sans nom
                cout[i + 1][j], choix[i + 1][j] = c + tolerance, (i, j, False)
            if j < m and c + tolerance * 0.5 < cout[i][j + 1]:    # référence non vue (virage léger)
                cout[i][j + 1], choix[i][j + 1] = c + tolerance * 0.5, (i, j, False)
            if i < n and j < m:
                e = abs(detectes[i] - references[j]) / longueur
                if e <= tolerance and c + e < cout[i + 1][j + 1]:
                    cout[i + 1][j + 1], choix[i + 1][j + 1] = c + e, (i, j, True)
    res = [None] * n
    i, j = n, m
    while (i, j) != (0, 0):
        pi, pj, apparie = choix[i][j]
        if apparie:
            res[pi] = pj
        i, j = pi, pj
    return cout[n][m], res


class CarteCircuit:
    """Les virages et secteurs d'un circuit, avec leurs noms.

    carte.virages : liste de dicts {"n", "nom", "court", "debut", "fin", "apex", "recale"}
    (positions en m depuis la ligne). Avant le recalage, positions de la table de référence.
    """

    def __init__(self, nom_jeu, longueur, dossier=None):
        self.nom_jeu = nom_jeu or "?"
        self.longueur = float(longueur or 0) or 1.0
        self.cle = trouver_circuit(nom_jeu, longueur)
        self.ref = CIRCUITS.get(self.cle)
        self.dossier = Path(dossier) if dossier else None
        self.bornes_secteurs = [None, None]   # fin S1, fin S2 (m), apprises en direct
        self.recale = False
        self.virages = self._depuis_reference()
        self._charger()
        if self.zones_fixes():      # mesurées dans le jeu : elles passent avant une ancienne carte détectée
            self.recaler([(d, f, a, 0) for d, f, a, _ in self.zones_fixes()])

    # ------------------------------------------------------------------ construction
    def _echelle(self):
        if not self.ref:
            return 1.0
        # Même circuit mais longueur légèrement différente (version du jeu) : on met à l'échelle.
        r = self.longueur / (self.ref["longueur"] or CIRCUITS[self.ref["famille"]]["longueur"])
        return r if 0.9 < r < 1.1 else 1.0

    def zones_fixes(self):
        """[(début, fin, point lent, numéro)] mesurés dans le jeu pour CE tracé, ou []."""
        ok = self.ref and abs(self.longueur - self.ref.get("longueur_zones", 0)) <= 10
        return self.ref["zones"] if ok else []

    def voie_s(self):
        """Secondes perdues dans la voie des stands, hors arrêt, si on les a mesurées sur CE tracé, ou None."""
        return self.ref.get("voie_s") if self.zones_fixes() else None

    def numeros(self):
        """[(numéro, position en m)] à écrire sur le plan : tous les virages connus, même ceux qui se prennent à fond.
        « 5-6 » quand deux virages n'ont qu'un repère."""
        if self.zones_fixes():
            return [(str(n), d) for d, n in self.ref.get("reperes", ())]
        res = []
        for v in self.virages:
            m = re.match(r"virages (\d+) (?:et|à) (\d+)", v["nom"])
            if m or v["numero"]:
                res.append((f"{m[1]}-{m[2]}" if m else str(v["numero"]), v["apex"]))
        return res

    def _depuis_reference(self):
        if not self.ref:
            return []
        k = self._echelle()
        res = []
        for i, (pos, nom, num) in enumerate(self.ref["virages"]):
            res.append(self._fiche(i, pos * k, pos * k - 150, pos * k + 150, nom, num, False))
        return res

    def _fiche(self, i, apex, debut, fin, nom, num, recale, vitesse_mini=None):
        celebres = self.ref.get("celebres", ()) if self.ref else ()
        if num and nom in celebres:
            court = f"virage {num}, {nom}"       # « virage 10, Mulsanne »
        elif num:
            court = nom if re.match(r"virages \d", nom) else f"virage {num}"      # « virages 12 et 13 » ; sinon juste : juste son numéro
        else:
            court = nom
        return {"n": i + 1, "nom": nom, "court": court, "numero": num, "apex": round(apex), "debut": round(debut),
                "fin": round(fin), "recale": recale, "vitesse_mini": round(vitesse_mini) if vitesse_mini else None}

    def recaler(self, zones):
        """Recale les noms sur les virages détectés : zones = [(début, fin, apex, vitesse_mini)]."""
        if not zones:
            return
        fixes = self.zones_fixes()
        if [z[0] for z in zones] == [z[0] for z in fixes]:
            self.virages = [self._fiche(i, z[2], z[0], z[1], f"virage {f[3]}", f[3], True, z[3])
                            for i, (z, f) in enumerate(zip(zones, fixes))]
            self.recale = True
            self._enregistrer()
            return
        apex = [z[2] for z in zones]
        refs = [v for v in self._depuis_reference()]
        idx = aligner(apex, [r["apex"] for r in refs], self.longueur) if refs else [None] * len(zones)
        res = []
        dernier_nom = None
        for i, (z, j) in enumerate(zip(zones, idx)):
            if j is not None:
                r = refs[j]
                fiche = self._fiche(i, z[2], z[0], z[1], r["nom"], r["numero"], True, z[3])
                dernier_nom = f"virage {r['numero']}" if r["numero"] else r["nom"]
            else:
                nom = f"petit virage après le {dernier_nom}" if dernier_nom else f"virage {i + 1}" if refs else rang(i + 1)
                fiche = self._fiche(i, z[2], z[0], z[1], nom, None, True, z[3])
            res.append(fiche)
        self.virages = res
        self.recale = True
        self._enregistrer()

    def noter_secteur(self, ancien, nouveau, distance):
        """Le jeu dit que le pilote change de secteur : on retient la distance de la limite."""
        if ancien == 1 and nouveau == 2:
            i = 0
        elif ancien == 2 and nouveau == 3:
            i = 1
        else:
            return
        b = self.bornes_secteurs[i]
        if b is None or abs(b - distance) > 30:
            self.bornes_secteurs[i] = round(distance)
            self._enregistrer()

    # ------------------------------------------------------------------ questions
    def virage(self, n):
        return self.virages[n - 1] if 0 < n <= len(self.virages) else None

    def nom_virage(self, n):
        v = self.virage(n)
        return v["court"] if v else f"virage {n}"

    def secteur_de(self, distance):
        b1, b2 = self.bornes_secteurs
        if b1 is None or b2 is None:
            return None
        return 1 if distance < b1 else 2 if distance < b2 else 3

    def situer(self, distance):
        """Où est-on sur le tour, en mots : « dans Arnage », « entre Mulsanne et Indianapolis »..."""
        if distance is None or not self.virages:
            return None
        d = distance % self.longueur
        for v in self.virages:
            # le virage lui-même : du freinage (≈ 250 m avant le point le plus lent) à la sortie (≈ 150 m après)
            if max(v["debut"], v["apex"] - 250) <= d <= min(v["fin"], v["apex"] + 150):
                return f"dans {_le(v['court'])}"
        if self.ref:
            for debut, fin, nom in self.ref.get("lignes_droites", []):
                k = self._echelle()
                if debut * k <= d <= fin * k:
                    return f"dans la {nom}" if nom.startswith("ligne") else f"dans {nom}"
        avant = [v for v in self.virages if v["apex"] < d]
        apres = [v for v in self.virages if v["apex"] > d]
        if avant and apres:
            return f"entre {_le(avant[-1]['court'])} et {_le(apres[0]['court'])}"
        if apres:
            return f"avant {_le(apres[0]['court'])}"
        return f"après {_le(avant[-1]['court'])}" if avant else None

    def zone_virage(self, v):
        """(début, fin) de la zone d'un virage, comme dans situer() : du freinage (≈ 250 m avant le
        point le plus lent) à la sortie (≈ 150 m après)."""
        return max(v["debut"], v["apex"] - 250), min(v["fin"], v["apex"] + 150)

    def en_ligne_droite(self, distance):
        """(True, mètres avant le prochain virage) si la distance est hors de toute zone de virage.

        Seulement sur une carte RECALÉE (positions exactes) ; sinon (False, None) : les positions
        de la table de référence sont trop approximatives (± 300 m) pour décider.
        """
        if distance is None or not self.recale or not self.virages:
            return False, None
        d = distance % self.longueur
        zones = sorted(self.zone_virage(v) for v in self.virages)
        for debut, fin in zones:
            if debut <= d <= fin:
                return False, 0.0
        suivants = [debut for debut, _ in zones if debut > d]
        reste = (suivants[0] - d) if suivants else (zones[0][0] + self.longueur - d)
        return True, round(reste, 1)

    def nom_ligne_droite(self, distance):
        """Nom de la ligne droite de la table de référence qui contient cette distance, ou None."""
        if distance is None or not self.ref:
            return None
        d = distance % self.longueur
        k = self._echelle()
        for debut, fin, nom in self.ref.get("lignes_droites", []):
            if debut * k <= d <= fin * k:
                return nom
        return None

    def description_secteurs(self):
        """« S1 : courbe Dunlop → Tertre Rouge » pour les 3 secteurs (si les limites sont connues)."""
        b1, b2 = self.bornes_secteurs
        if b1 is None or b2 is None or not self.virages:
            return None
        res = []
        for num, (debut, fin) in enumerate(((0, b1), (b1, b2), (b2, self.longueur)), start=1):
            dedans = [v["court"] for v in self.virages if debut <= v["apex"] < fin]
            if not dedans:
                res.append(f"S{num} : ligne droite")
            elif len(dedans) == 1:
                res.append(f"S{num} : {dedans[0]}")
            else:
                res.append(f"S{num} : {dedans[0]} → {dedans[-1]} ({len(dedans)} virages)")
        return res

    def resume(self):
        """Pour le tableau de bord : la liste des virages (n, nom) une fois pour toutes."""
        return ", ".join(f"{v['n']}={v['court']}" for v in self.virages)

    # ------------------------------------------------------------------ disque
    def _fichier(self):
        if not self.dossier:
            return None
        nom = "".join(ch for ch in _normaliser(self.nom_jeu) if ch.isalnum() or ch in " _-").strip().replace(" ", "_")
        return self.dossier / f"{nom or 'circuit'}_{round(self.longueur)}.json"

    def _enregistrer(self):
        f = self._fichier()
        if not f:
            return
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"circuit": self.nom_jeu, "longueur": round(self.longueur),
                                     "bornes_secteurs": self.bornes_secteurs, "recale": self.recale,
                                     "virages": self.virages}, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def _charger(self):
        f = self._fichier()
        if not f or not f.exists():
            return
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(d.get("bornes_secteurs"), list) and len(d["bornes_secteurs"]) == 2:
            self.bornes_secteurs = d["bornes_secteurs"]
        if d.get("recale") and isinstance(d.get("virages"), list) and d["virages"]:
            try:
                self.virages = [self._fiche(i, v["apex"], v["debut"], v["fin"], v["nom"], v.get("numero"), True,
                                            v.get("vitesse_mini")) for i, v in enumerate(d["virages"])]
                self.recale = True
            except (KeyError, TypeError):
                return
            # carte apprise quand l'appli ne connaissait pas encore les virages de ce circuit : elle prend leurs noms
            if self.ref and self.ref["virages"] and all(GENERIQUE.fullmatch(v["nom"]) and not v["numero"] for v in self.virages):
                self.recaler([(v["debut"], v["fin"], v["apex"], v["vitesse_mini"] or 0) for v in self.virages])
