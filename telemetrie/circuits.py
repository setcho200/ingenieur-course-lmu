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
# Positions APPROXIMATIVES : le recalage automatique les corrige après un tour propre.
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
            (330, "La Source", 1), (1100, "Raidillon", 4), (2250, "Les Combes", 5), (2600, "Malmedy", 7),
            (2950, "Bruxelles", 8), (3650, "Pouhon", 10), (4150, "Fagnes", 12), (4650, "Stavelot", 15),
            (5100, "Paul Frère", 16), (5850, "Blanchimont", 18), (6700, "chicane de l'arrêt de bus", 19),
        ],
        "lignes_droites": [(1200, 2150, "ligne droite de Kemmel")],
    },
    "monza": {
        "nom": "Autodromo Nazionale Monza",
        "cles": ("monza",),
        "longueur": 5793,
        "celebres": ("première chicane", "Lesmo 1", "Lesmo 2", "Ascari", "Parabolica"),
        "virages": [
            (900, "première chicane", 1), (1700, "Biassono", 3), (2200, "Roggia", 4),
            (2750, "Lesmo 1", 6), (3050, "Lesmo 2", 7), (4100, "Ascari", 8), (5150, "Parabolica", 11),
        ],
        "lignes_droites": [(3100, 3900, "ligne droite du Serraglio"), (4300, 5000, "ligne droite opposée")],
    },
    "sebring": {
        "nom": "Sebring International Raceway",
        "cles": ("sebring",),
        "longueur": 6019,
        "celebres": ("épingle", "Sunset Bend"),
        "virages": [
            (450, "virage 1", 1), (900, "virage 3", 3), (1250, "virage 5", 5), (1700, "épingle", 7),
            (2350, "virage 10", 10), (2750, "virage 11", 11), (3300, "virage 13", 13),
            (3900, "Bishop's Bend", 14), (4300, "virage 15", 15), (4700, "virage 16", 16),
            (5600, "Sunset Bend", 17),
        ],
        "lignes_droites": [(4800, 5450, "ligne droite opposée")],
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
            (950, "TGR corner", 1), (1450, "Coca-Cola", 2), (1850, "100R", 3), (2250, "épingle Advan", 4),
            (2850, "300R", 5), (3350, "chicane Dunlop", 10), (3800, "virage 13", 13),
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
            (650, "virage 1", 1), (1350, "virage 4", 4), (1750, "virages 5 à 7", 6), (2150, "virage 8", 8),
            (2650, "virage 10", 10), (3100, "virage 11", 11), (3550, "virage 13", 13), (4600, "virage 14", 14),
        ],
        "lignes_droites": [(3600, 4500, "ligne droite opposée")],
    },
    "imola": {
        "nom": "Autodromo Enzo e Dino Ferrari",
        "cles": ("imola", "enzo e dino"),
        "longueur": 4909,
        "celebres": ("Tamburello", "Villeneuve", "Tosa", "Piratella", "Acque Minerali", "Variante Alta", "Rivazza"),
        "virages": [
            (850, "Tamburello", 2), (1400, "Villeneuve", 4), (1900, "Tosa", 7), (2450, "Piratella", 9),
            (2900, "Acque Minerali", 11), (3550, "Variante Alta", 14), (4300, "Rivazza", 17),
        ],
        "lignes_droites": [],
    },
    "interlagos": {
        "nom": "Autódromo José Carlos Pace (Interlagos)",
        "cles": ("interlagos", "carlos pace"),
        "longueur": 4309,
        "celebres": ("S de Senna", "Descida do Lago", "Ferradura", "Junção"),
        "virages": [
            (300, "S de Senna", 1), (750, "Curva do Sol", 3), (1500, "Descida do Lago", 4),
            (2000, "Ferradura", 6), (2400, "Laranjinha", 8), (2700, "Pinheirinho", 9),
            (2950, "Bico de Pato", 10), (3250, "Mergulho", 11), (3550, "Junção", 12),
        ],
        "lignes_droites": [(800, 1400, "Reta Oposta")],
    },
    "lusail": {
        "nom": "Lusail International Circuit",
        "cles": ("lusail", "losail", "qatar"),
        "longueur": 5419,
        "celebres": (),
        "virages": [
            (1150, "virage 1", 1), (1550, "virage 2", 2), (1900, "virage 4", 4), (2250, "virage 6", 6),
            (2650, "virage 7", 7), (3000, "virage 10", 10), (3500, "virage 12", 12), (4100, "virage 14", 14),
            (4500, "virage 15", 15), (4900, "virage 16", 16),
        ],
        "lignes_droites": [(0, 1050, "ligne droite des stands")],
    },
    "cota": {
        "nom": "Circuit of the Americas",
        "cles": ("americas", "cota", "austin"),
        "longueur": 5513,
        "celebres": ("Esses",),
        "virages": [
            (550, "virage 1", 1), (1050, "Esses", 4), (1600, "virage 9", 9), (1900, "virage 11", 11),
            (2900, "virage 12", 12), (3400, "virage 15", 15), (3800, "virage 16 à 18", 17),
            (4600, "virage 19", 19), (5150, "virage 20", 20),
        ],
        "lignes_droites": [(1950, 2850, "ligne droite opposée")],
    },
    "paul_ricard": {
        "nom": "Circuit Paul Ricard",
        "cles": ("ricard", "castellet"),
        "longueur": 5771,
        "celebres": ("Signes", "Beausset"),
        "virages": [
            (500, "S de la Verrerie", 1), (1050, "virage de l'Hôtel", 3), (1450, "virage du Camp", 4),
            (2000, "virage de la Sainte-Baume", 6), (3050, "chicane Nord", 8), (4200, "Signes", 10),
            (4600, "Beausset", 11), (5050, "Bendor", 12), (5300, "virage du Village", 13),
            (5500, "virage de la Tour", 14), (5700, "virage du Pont", 15),
        ],
        "lignes_droites": [(2100, 4100, "ligne droite du Mistral")],
    },
    "silverstone": {
        "nom": "Silverstone",
        "cles": ("silverstone",),
        "longueur": 5891,
        "celebres": ("Abbey", "Luffield", "Copse", "Maggotts-Becketts", "Stowe", "Vale-Club"),
        "virages": [
            (450, "Abbey", 1), (850, "Village", 3), (1050, "The Loop", 4), (1300, "Aintree", 5),
            (2150, "Brooklands", 6), (2400, "Luffield", 7), (3100, "Copse", 9), (3550, "Maggotts-Becketts", 11),
            (4000, "Chapel", 14), (4900, "Stowe", 15), (5550, "Vale-Club", 16),
        ],
        "lignes_droites": [(1350, 2050, "ligne droite de Wellington"), (4050, 4800, "Hangar Straight")],
    },
}

# Circuits dont les virages n'ont pas encore été relevés : le nom et la longueur suffisent pour préparer une
# course ; les virages se découvrent en roulant et portent leur ordre de passage, sans nom inventé.
CIRCUITS.update({cle: {"nom": nom, "cles": cles, "longueur": longueur, "celebres": (), "virages": [], "lignes_droites": []}
                 for cle, nom, cles, longueur in (
    ("barcelone", "Circuit de Barcelona-Catalunya", ("barcelona", "barcelone", "catalunya", "montmelo"), 4657),
    ("daytona", "Daytona, circuit routier", ("daytona",), 5729),
    ("laguna_seca", "Laguna Seca", ("laguna seca", "laguna"), 3602),
    ("road_atlanta", "Road Atlanta", ("road atlanta", "atlanta"), 4088),
    ("long_beach", "Long Beach", ("long beach",), 3167),
    ("watkins_glen", "Watkins Glen", ("watkins",), 5435),
    ("indianapolis", "Indianapolis, circuit routier", ("indianapolis",), 3925),
)})


def _variante(famille, suffixe, nom, mots, longueur, sans=None):
    """Un autre tracé du même circuit. « mots » : ce qui le désigne dans le nom donné par le jeu.
    « sans » : les virages supprimés quand le reste du tour ne change pas ; sinon les virages sont à découvrir."""
    ref = CIRCUITS[famille]
    memes = sans is not None
    CIRCUITS[f"{famille}_{suffixe}"] = {
        "nom": f"{ref['nom']}, {nom}", "famille": famille, "mots": mots, "longueur": longueur,
        "celebres": ref["celebres"] if memes else (),
        "virages": [v for v in ref["virages"] if v[1] not in sans] if memes else [],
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
_variante("paul_ricard", "1a_v2", "tracé 1A-V2", ("1a v2",), None, sans=())
_variante("paul_ricard", "1a", "tracé 1A", ("1a",), None, sans=("chicane Nord",))
_variante("paul_ricard", "3a", "tracé 3A", ("3a",), None)

MEME_TRACE = 0.03   # deux longueurs à moins de 3 % : le même tracé
TOLERANCE = 0.06    # écart max (fraction du tour) pour donner le nom d'un virage de référence


def _normaliser(texte):
    texte = unicodedata.normalize("NFD", (texte or "").lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


def _le(court):
    """« virage 7 » -> « le virage 7 » (pour « dans le virage 7 », « entre le virage 7 et... »)."""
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
        if any(f" {m} " in mots for m in c["mots"]) and (ecart(c) is None or ecart(c) <= 2 * MEME_TRACE):
            return k
    if not longueur or ecart(CIRCUITS[cle]) <= MEME_TRACE:
        return cle
    proches = [(ecart(c), k) for k, c in autres if ecart(c) is not None]
    return min(proches)[1] if proches and min(proches)[0] <= MEME_TRACE else None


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
    """Associe les virages détectés (positions en m, triées) aux virages de référence (triés).

    Alignement qui respecte l'ordre (programmation dynamique, comme un alignement de séquences) :
    associer i à j coûte l'écart relatif, laisser un virage sans correspondant coûte `tolerance`.
    Renvoie une liste : pour chaque virage détecté, l'indice de la référence ou None.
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
    return res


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

    # ------------------------------------------------------------------ construction
    def _echelle(self):
        if not self.ref:
            return 1.0
        # Même circuit mais longueur légèrement différente (version du jeu) : on met à l'échelle.
        r = self.longueur / (self.ref["longueur"] or CIRCUITS[self.ref["famille"]]["longueur"])
        return r if 0.9 < r < 1.1 else 1.0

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
            court = f"virage {num}"              # virage peu connu : juste son numéro
        else:
            court = nom
        return {"n": i + 1, "nom": nom, "court": court, "numero": num, "apex": round(apex), "debut": round(debut),
                "fin": round(fin), "recale": recale, "vitesse_mini": round(vitesse_mini) if vitesse_mini else None}

    def recaler(self, zones):
        """Recale les noms sur les virages détectés : zones = [(début, fin, apex, vitesse_mini)]."""
        if not zones:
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
                pass
