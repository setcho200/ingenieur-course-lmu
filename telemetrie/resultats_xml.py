"""
Lecture des fichiers de RÉSULTATS de rFactor 2 / Le Mans Ultimate.

À la fin de chaque session, le jeu écrit un fichier XML dans
    ...\\Le Mans Ultimate\\UserData\\Log\\Results\\AAAA_MM_JJ_HH_MM_SS-XXR1.xml
Il contient, pour CHAQUE voiture, tous ses tours : temps, secteurs, essence restante,
énergie virtuelle, usure de chaque pneu, passage aux stands. C'est une mine pour la
mémoire de l'ingénieur (telemetrie/memoire_longue.py) : on y apprend la conso des
rivaux, que la mémoire partagée ne donne pas.

Pendant la session, le jeu publie aussi, dans la mémoire partagée (champ
scoringStream), un MORCEAU de la partie <Stream> de ce même XML : contacts, limites de
piste, pénalités, dégâts, messages. Ce morceau peut être coupé n'importe où ; on le lit
donc balise par balise avec des expressions régulières, en ignorant les balises
incomplètes (lire_flux). La classe FluxResultats ne rend que les NOUVEAUX événements
quand on lui repasse le flux entier à chaque lecture.

Format décrit d'après la documentation publique « LMU / rF2 Results XML Format »
(projet LMULapTime, docs/XML_FORMAT.md) et les lecteurs du flux de TinyPedal :
    <rFactorXML><RaceResults>
      <TrackVenue>, <TrackCourse>, <TrackLength>, <DateTime> (epoch), <GameVersion>
      <Race> | <Qualify> | <Practice1> | <Warmup>   (le conteneur de la session)
        <Minutes>, <Driver> ... </Driver>, <Stream> ... </Stream>
    <Driver> : <Name>, <isPlayer>, <CarType>, <CarClass>, <CarNumber>, <TeamName>, <Position>,
               <ClassPosition>, <FinishStatus>, <BestLapTime>, <Pitstops>, <Lap ...>
    <Lap num="14" p="1" et="1428.5" s1="28.452" s2="40.120" s3="35.912" topspeed="324.5"
         fcompound="0,Medium" twfl="0.942" twfr=".." twrl=".." twrr=".."   (gomme restante 0..1)
         fuel="0.684" fuelUsed="2.85" ve="0.820" veUsed="3.15" pit="0">104.484</Lap>
       (texte « --.---- » = tour sans temps ; et = temps de session au DÉBUT du tour)
    <Stream> : <Incident et=..>Nom(0) reported contact (1250.4) with another vehicle Autre(1)</Incident>
               <TrackLimits et=.. Driver=".." Lap=".." WarningPoints=".." CurrentPoints=".."
                            Resolution="..">Warning</TrackLimits>
               <Penalty et=.. Driver=".." Penalty="Stop/Go" Time="10" Reason="..">texte</Penalty>
               <Penalty et=..>Nom served Stop/Go penalty</Penalty>  (pénalité purgée)
               <Sector et=..>Nom(0) reports new front wing damage</Sector>  (dégâts)
               <Score et=..>Nom(6) lap=0 point=1 t=-1.000 et=72.060</Score>
               <ChatMessage et=..>Nom: texte</ChatMessage>

Python standard uniquement (xml.etree, re, html).
"""

import html
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROUES_XML = ("twfl", "twfr", "twrl", "twrr")   # avant gauche, avant droit, arrière gauche, arrière droit
CONTENEURS_SESSION = ("Race", "Qualify", "Warmup", "Practice1", "Practice2", "Practice3", "Practice4")
TYPES_SESSION = {"Race": "course", "Qualify": "qualification", "Warmup": "warm-up"}  # Practice* -> essais
BALISES_FLUX = ("Incident", "TrackLimits", "Penalty", "Sector", "Score", "ChatMessage")
TYPE_BALISE = {"Incident": "incident", "TrackLimits": "limites", "Penalty": "penalite", "Sector": "secteur"}


# ============================================================================ petits outils
def _nombre(texte):
    """« 104.484 » -> 104.484 ; « --.---- », vide ou absent -> None."""
    if texte is None:
        return None
    try:
        x = float(str(texte).strip().replace(",", "."))
    except ValueError:
        return None
    return x if x == x else None  # écarte NaN


def _entier(texte):
    x = _nombre(texte)
    return int(x) if x is not None else None


def _texte(element, balise, defaut=None):
    """Texte d'un sous-élément (sans espaces autour), ou defaut s'il n'existe pas."""
    if element is None:
        return defaut
    e = element.find(balise)
    if e is None or e.text is None:
        return defaut
    return e.text.strip()


def _pct(fraction):
    """Fraction 0..1 du jeu -> pourcentage arrondi (None si absente)."""
    return round(fraction * 100, 2) if fraction is not None else None


def _nom_avant_parenthese(texte):
    """« Samuel Lague(0) reported... » -> « Samuel Lague » (nom avant le numéro de place)."""
    m = re.match(r"\s*(.+?)\s*\(\d+\)", texte or "")
    return m.group(1).strip() if m else None


# ============================================================================ événements du flux
def _evenement(balise, attributs, texte):
    """Transforme une balise du <Stream> en dict lisible. Commun au fichier et au flux en direct."""
    texte = html.unescape((texte or "").strip())
    ev = {"type": TYPE_BALISE.get(balise, "autre"), "balise": balise, "temps_s": _nombre(attributs.get("et")),
          "pilote": None, "autre_pilote": None, "texte": texte}
    if balise == "Incident":
        # « Nom(0) reported contact (1250.40) with another vehicle Autre #51(1) » ou « ... with Immovable »
        ev["pilote"] = _nom_avant_parenthese(texte)
        m = re.search(r"contact \(([\d.]+)\)", texte)
        ev["force"] = _nombre(m.group(1)) if m else None
        m = re.search(r"with another vehicle\s+(.+?)\s*(?:\(\d+\))?\s*$", texte)
        if m:
            ev["autre_pilote"] = m.group(1).strip()
            ev["contre"] = "voiture"
        else:
            m = re.search(r"\bwith\s+(.+?)\s*$", texte)
            ev["contre"] = m.group(1).strip() if m else None   # Immovable, mur, barrière...
    elif balise == "TrackLimits":
        ev["pilote"] = attributs.get("Driver") or _nom_avant_parenthese(texte)
        ev["tour"] = _entier(attributs.get("Lap"))
        ev["points"] = _nombre(attributs.get("CurrentPoints"))           # total de la session
        ev["points_ajoutes"] = _nombre(attributs.get("WarningPoints"))   # ce que coûte cette sortie
        decision = attributs.get("Action") or texte or attributs.get("Resolution") or ""
        ev["decision"] = decision
        ev["avertissement"] = "warning" in decision.lower()
        ev["sans_suite"] = "no further action" in decision.lower()
    elif balise == "Penalty":
        if attributs.get("Penalty"):
            ev["pilote"] = attributs.get("Driver")
            ev["penalite"] = attributs.get("Penalty")          # Stop/Go, Drive Thru, Disqualified...
            ev["duree_s"] = _nombre(attributs.get("Time"))
            ev["tours_pour_purger"] = _entier(attributs.get("Laps"))
            ev["raison"] = attributs.get("Reason")
            ev["purgee"] = False
        else:
            # « Nom served Stop/Go penalty » : pénalité purgée
            m = re.match(r"\s*(.+?)\s+served\b\s*(.*)", texte)
            ev["pilote"] = attributs.get("Driver") or (m.group(1) if m else None)
            ev["penalite"] = (m.group(2).replace("penalty", "").strip() if m else None) or None
            ev["purgee"] = bool(m)
    elif balise == "Sector":
        # Dans les fichiers LMU, <Sector> sert surtout aux DÉGÂTS : « Nom(0) reports new front wing damage »
        ev["pilote"] = _nom_avant_parenthese(texte)
        m = re.search(r"reports? new (.+?) damage", texte)
        ev["degats"] = m.group(1) if m else None
    elif balise == "Score":
        ev["pilote"] = _nom_avant_parenthese(texte)
        m = re.search(r"lap=(-?\d+) point=(\d+)", texte)
        if m:
            ev["tour"], ev["point"] = int(m.group(1)), int(m.group(2))
    elif balise == "ChatMessage":
        m = re.match(r"\s*([^:]{1,60}):\s*(.*)", texte)
        if m:
            ev["pilote"], ev["message"] = m.group(1).strip(), m.group(2)
    return ev


# Balise ouvrante d'un événement : <Incident et="12.3"> ou <TrackLimits et=".." Driver="..">
_OUVRANTE = re.compile(r"<(" + "|".join(BALISES_FLUX) + r")\b([^<>]*)>")
_ATTRIBUT = re.compile(r"""([A-Za-z_][\w.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


def _attributs(texte):
    return {m.group(1): html.unescape(m.group(2) if m.group(2) is not None else m.group(3))
            for m in _ATTRIBUT.finditer(texte)}


def _balises_flux(texte):
    """Découpe un fragment de flux en (balise, attributs bruts, texte, position).

    Une balise n'est gardée que si elle est COMPLÈTE :
      - fermée normalement : <Incident et="1">...</Incident> ;
      - ou auto-fermante : <TrackLimits ... /> ;
      - ou, tolérance (certains flux n'ont pas la fermeture), suivie d'un saut de ligne puis d'une
        autre balise : le texte va alors jusqu'au saut de ligne. La toute dernière ligne du
        fragment, elle, peut être coupée : on l'ignore tant qu'elle n'est pas fermée.
    """
    res = []
    for m in _OUVRANTE.finditer(texte):
        balise, attrs = m.group(1), m.group(2)
        debut = m.end()
        if attrs.rstrip().endswith("/"):
            res.append((balise, attrs.rstrip()[:-1], "", m.start()))
            continue
        fin = texte.find("<", debut)
        corps = texte[debut:] if fin < 0 else texte[debut:fin]
        if fin >= 0 and texte.startswith(f"</{balise}>", fin):
            res.append((balise, attrs, corps, m.start()))
            continue
        # Pas de fermeture : accepté seulement si la ligne est finie et qu'une autre balise suit.
        saut = corps.find("\n")
        if saut >= 0 and fin >= 0 and not corps[saut:].strip():
            res.append((balise, attrs, corps[:saut], m.start()))
    return res


def lire_flux(texte):
    """Événements d'un FRAGMENT du flux de résultats (champ scoringStream de la mémoire partagée).

    texte : str ou bytes (les octets sont décodés en UTF-8, les caractères nuls retirés).
    Renvoie une liste de dicts, dans l'ordre du flux :
        {type: "incident"|"limites"|"penalite"|"secteur"|"autre", balise, temps_s, pilote,
         autre_pilote, texte, + champs propres au type :
           incident : force (N), contre ("voiture" ou l'obstacle)
           limites  : tour, points (total), points_ajoutes, decision, avertissement, sans_suite
           penalite : penalite, duree_s, tours_pour_purger, raison, purgee
           secteur  : degats (« front wing »...)
           autre    : Score (tour, point) ou ChatMessage (message)}
    Les balises incomplètes (coupées au début ou à la fin du fragment) sont ignorées.
    """
    if isinstance(texte, (bytes, bytearray)):
        texte = bytes(texte).split(b"\x00", 1)[0].decode("utf-8", errors="replace")
    texte = (texte or "").replace("\x00", "")
    return [_evenement(b, _attributs(a), corps) for b, a, corps, _ in _balises_flux(texte)]


class FluxResultats:
    """Suit le flux de résultats en direct : ne rend que les NOUVEAUX événements.

    On lui repasse le flux ENTIER (ou la fenêtre que le jeu publie) à chaque lecture.
    Dédoublonnage par contenu + temps : un événement identique (même balise, même temps,
    mêmes attributs, même texte) n'est rendu qu'une fois. Si le même événement apparaît
    vraiment deux fois dans le flux, il est rendu deux fois (on compte les occurrences).
    Si le jeu raccourcit sa fenêtre (les vieux événements disparaissent), rien n'est perdu
    ni rendu à nouveau.
    """

    MAX_CLES = 50000   # garde-fou mémoire pour les très longues courses

    def __init__(self):
        self.vus = Counter()        # clé -> nombre d'occurrences déjà rendues
        self.dernier_texte = None
        self.dernier_temps = None

    def reinitialiser(self):
        """À appeler au changement de session (sinon fait tout seul si le temps recule fortement)."""
        self.vus.clear()
        self.dernier_texte = None
        self.dernier_temps = None

    @staticmethod
    def _cle(balise, attrs, corps):
        a = _attributs(attrs)
        return (balise, a.get("et"), tuple(sorted(a.items())), " ".join(html.unescape(corps).split()))

    def ajouter(self, texte):
        """Lit le flux et renvoie la liste des événements jamais vus (même format que lire_flux)."""
        if isinstance(texte, (bytes, bytearray)):
            texte = bytes(texte).split(b"\x00", 1)[0].decode("utf-8", errors="replace")
        texte = (texte or "").replace("\x00", "")
        if texte == self.dernier_texte:
            return []
        self.dernier_texte = texte
        balises = _balises_flux(texte)
        temps = [_nombre(_attributs(a).get("et")) for _, a, _, _ in balises]
        temps = [t for t in temps if t is not None]
        if temps and self.dernier_temps is not None and max(temps) < self.dernier_temps - 60:
            self.reinitialiser()   # le temps de session est reparti de zéro : nouvelle session
            self.dernier_texte = texte
        if temps:
            self.dernier_temps = max(temps + [self.dernier_temps or 0])
        presents = Counter()
        nouveaux = []
        for balise, attrs, corps, _ in balises:
            cle = self._cle(balise, attrs, corps)
            presents[cle] += 1
            if presents[cle] > self.vus[cle]:
                self.vus[cle] = presents[cle]
                nouveaux.append(_evenement(balise, _attributs(attrs), corps))
        if len(self.vus) > self.MAX_CLES:
            # On oublie la moitié la plus ancienne (temps les plus petits).
            garde = sorted(self.vus, key=lambda c: _nombre(c[1]) or 0)[len(self.vus) // 2:]
            self.vus = Counter({c: self.vus[c] for c in garde})
        return nouveaux


# ============================================================================ fichier complet
def _analyser_xml(octets):
    """Analyse le XML ; si un caractère « & » non échappé le casse, on le répare et on réessaie."""
    try:
        return ET.fromstring(octets)
    except ET.ParseError:
        texte = octets.decode("utf-8", errors="replace")
        texte = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", texte)
        texte = re.sub(r"<\?xml[^>]*\?>", "", texte, count=1)
        return ET.fromstring(texte)


def _secteurs(lap, temps):
    s1, s2, s3 = (_nombre(lap.get(k)) for k in ("s1", "s2", "s3"))
    # Par sécurité : si s2 semble cumulé (S1 + S2, comme dans la mémoire partagée), on le corrige.
    if temps and s1 and s2 and s3 and abs(s1 + s2 + s3 - temps) > 1.0 and abs(s2 + s3 - temps) < 0.5:
        s2 = round(s2 - s1, 3)
    return s1, s2, s3


def _lire_voiture(d):
    tours = []
    for lap in d.findall("Lap"):
        temps = _nombre(lap.text)
        s1, s2, s3 = _secteurs(lap, temps)
        usure = [_pct(_nombre(lap.get(k))) for k in ROUES_XML]
        compose = lap.get("fcompound") or lap.get("FL") or ""
        tours.append({
            "num": _entier(lap.get("num")),
            "temps_s": temps if temps and temps > 0 else None,
            "s1": s1, "s2": s2, "s3": s3,
            "position": _entier(lap.get("p")),
            "debut_s": _nombre(lap.get("et")),               # temps de session au début du tour
            "carburant_pct": _pct(_nombre(lap.get("fuel"))),  # essence restante (% du réservoir)
            "carburant_utilise": _nombre(lap.get("fuelUsed")),
            "energie_pct": _pct(_nombre(lap.get("ve"))),     # énergie virtuelle restante (%)
            "energie_utilisee": _nombre(lap.get("veUsed")),
            "usure_pneus": usure if any(u is not None for u in usure) else None,  # gomme RESTANTE (%), AVG AVD ARG ARD
            "compose": compose.split(",")[-1].strip() or None,
            "vitesse_max": _nombre(lap.get("topspeed")),
            "aux_stands": lap.get("pit") == "1",
        })
    tours.sort(key=lambda t: t["num"] or 0)
    temps_valides = [t["temps_s"] for t in tours if t["temps_s"]]
    meilleur = _nombre(_texte(d, "BestLapTime"))
    pit_flags = sum(1 for t in tours if t["aux_stands"])
    return {
        "pilote": _texte(d, "Name", ""),
        "voiture": _texte(d, "CarType") or _texte(d, "VehName") or "",
        "nom_engage": _texte(d, "VehName"),
        "classe": _texte(d, "CarClass", ""),
        "numero": _texte(d, "CarNumber"),
        "equipe": _texte(d, "TeamName"),
        "joueur": _texte(d, "isPlayer") == "1",
        "position": _entier(_texte(d, "Position")),
        "position_classe": _entier(_texte(d, "ClassPosition")),
        "statut": _texte(d, "FinishStatus"),
        "tours": tours,
        "meilleur_s": meilleur if meilleur and meilleur > 0 else (min(temps_valides) if temps_valides else None),
        "arrets": _entier(_texte(d, "Pitstops")) if _texte(d, "Pitstops") is not None else pit_flags,
    }


def lire_fichier(chemin):
    """Lit un fichier XML de résultats rF2 / LMU.

    Renvoie {circuit, lieu, trace, longueur_m, evenement, date (epoch s), date_texte, version_jeu,
             session ("Race", "Qualify", "Practice1"...), type_session ("course", "qualification",
             "essais", "warm-up"), duree_min, multiplicateurs {carburant, pneus},
             voitures: [{pilote, voiture, nom_engage, classe, numero, equipe, joueur, position,
                         position_classe, statut, meilleur_s, arrets,
                         tours: [{num, temps_s, s1, s2, s3, position, debut_s, carburant_pct,
                                  carburant_utilise, energie_pct, energie_utilisee,
                                  usure_pneus [AVG, AVD, ARG, ARD] (gomme restante %), compose,
                                  vitesse_max, aux_stands}]}],
             incidents, limites_piste, penalites, degats, evenements (tous, format de lire_flux)}
    Tolérant : un attribut ou un élément absent donne None. Lève ValueError si le fichier
    n'est pas un XML de résultats lisible.
    """
    octets = Path(chemin).read_bytes()
    try:
        racine = _analyser_xml(octets)
    except ET.ParseError as err:
        raise ValueError(f"XML illisible : {err}") from err
    rr = racine if racine.tag == "RaceResults" else racine.find("RaceResults")
    if rr is None:
        raise ValueError("pas de <RaceResults> : ce n'est pas un fichier de résultats")
    conteneur = next((rr.find(n) for n in CONTENEURS_SESSION if rr.find(n) is not None), None)
    nom_session = conteneur.tag if conteneur is not None else None
    lieu, trace = _texte(rr, "TrackVenue", ""), _texte(rr, "TrackCourse", "")
    evenements = []
    flux = conteneur.find("Stream") if conteneur is not None else None
    if flux is not None:
        for e in flux:
            if e.tag in BALISES_FLUX:
                evenements.append(_evenement(e.tag, dict(e.attrib), "".join(e.itertext())))
    date = _entier(_texte(conteneur, "DateTime")) or _entier(_texte(rr, "DateTime"))
    return {
        "circuit": trace or lieu,
        "lieu": lieu,
        "trace": trace,
        "longueur_m": _nombre(_texte(rr, "TrackLength")),
        "evenement": _texte(rr, "TrackEvent"),
        "date": date,
        "date_texte": _texte(conteneur, "TimeString") or _texte(rr, "TimeString"),
        "version_jeu": _texte(rr, "GameVersion"),
        "session": nom_session,
        "type_session": TYPES_SESSION.get(nom_session, "essais") if nom_session else None,
        "duree_min": _nombre(_texte(conteneur, "Minutes")),
        "multiplicateurs": {"carburant": _nombre(_texte(rr, "FuelMult")), "pneus": _nombre(_texte(rr, "TireMult"))},
        "voitures": [_lire_voiture(d) for d in (conteneur.findall("Driver") if conteneur is not None else [])],
        "incidents": [e for e in evenements if e["type"] == "incident"],
        "limites_piste": [e for e in evenements if e["type"] == "limites"],
        "penalites": [e for e in evenements if e["type"] == "penalite"],
        "degats": [e for e in evenements if e["type"] == "secteur" and e.get("degats")],
        "evenements": evenements,
    }
