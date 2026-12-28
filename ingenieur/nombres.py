"""Chiffres et nombres écrits en toutes lettres, en français, avant de passer à la voix.

Les voix lisent mal les chiffres (elles bégaient ou bafouillent sur « 1:32.4 », « 6,9 », « 35 % », « P3 »...).
On lui donne donc du texte déjà prononçable : « une minute trente-deux virgule quatre », « six virgule neuf »,
« trente-cinq pour cent », « P trois ». Aucune bibliothèque externe : les règles du français sont ici.
"""

import re

_UNITES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze",
           "treize", "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]
_DIZAINES = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _moins_de_cent(n):
    if n < 20:
        return _UNITES[n]
    d, u = divmod(n, 10)
    if d in (7, 9):  # soixante-dix..., quatre-vingt-dix...
        base = "soixante" if d == 7 else "quatre-vingt"
        reste = 10 + u
        if d == 7 and u == 1:
            return "soixante et onze"
        return f"{base}-{_UNITES[reste]}"
    if d == 8:
        return "quatre-vingts" if u == 0 else f"quatre-vingt-{_UNITES[u]}"
    if u == 0:
        return _DIZAINES[d]
    if u == 1:
        return f"{_DIZAINES[d]} et un"
    return f"{_DIZAINES[d]}-{_UNITES[u]}"


def _moins_de_mille(n):
    c, r = divmod(n, 100)
    if c == 0:
        return _moins_de_cent(r)
    tete = "cent" if c == 1 else f"{_UNITES[c]} cent" + ("s" if r == 0 else "")
    return tete if r == 0 else f"{tete} {_moins_de_cent(r)}"


def entier(n):
    """123 -> « cent vingt-trois » (entiers positifs ou nuls, jusqu'aux milliards)."""
    n = int(n)
    if n < 1000:
        return _moins_de_mille(n)
    morceaux = []
    for valeur, nom in ((10 ** 9, "milliard"), (10 ** 6, "million")):
        q, n = divmod(n, valeur)
        if q:
            morceaux.append(f"{entier(q)} {nom}" + ("s" if q > 1 else ""))
    q, n = divmod(n, 1000)
    if q:
        devant = _moins_de_mille(q)
        if devant.endswith(("cents", "vingts")):
            devant = devant[:-1]  # « deux cent mille », « quatre-vingt mille »
        morceaux.append("mille" if q == 1 else f"{devant} mille")
    if n:
        morceaux.append(_moins_de_mille(n))
    return " ".join(morceaux)


def decimales(chiffres):
    """« 05 » -> « zéro cinq », « 45 » -> « quarante-cinq » (partie après la virgule)."""
    zeros = len(chiffres) - len(chiffres.lstrip("0"))
    reste = chiffres.lstrip("0")
    mots = ["zéro"] * zeros
    if reste:
        mots.append(entier(reste))
    return " ".join(mots) or "zéro"


def ordinal(n, feminin=False):
    n = int(n)
    if n == 1:
        return "première" if feminin else "premier"
    mot = entier(n)
    if mot.endswith("cinq"):
        mot += "u"  # cinquième
    elif mot.endswith("neuf"):
        mot = mot[:-1] + "v"  # neuvième
    elif mot.endswith(("vingts", "cents")):
        mot = mot[:-1]  # quatre-vingtième, deux centième
    elif mot.endswith("e"):
        mot = mot[:-1]  # quatrième, onzième, trentième, millième
    return mot + "ième"


# Unités écrites juste après un nombre : (singulier, pluriel, féminin ?)
_NOMS_UNITES = {
    "%": ("pour cent", "pour cent", False),
    "°c": ("degré", "degrés", False), "°": ("degré", "degrés", False),
    "kpa": ("kilopascal", "kilopascals", False), "psi": ("PSI", "PSI", False), "bar": ("bar", "bars", False),
    "km/h": ("kilomètre heure", "kilomètres heure", False), "kph": ("kilomètre heure", "kilomètres heure", False),
    "kwh": ("kilowattheure", "kilowattheures", False), "kw": ("kilowatt", "kilowatts", False),
    "mj": ("mégajoule", "mégajoules", False),
    "ms": ("milliseconde", "millisecondes", True), "sec": ("seconde", "secondes", True), "s": ("seconde", "secondes", True),
    "min": ("minute", "minutes", True), "h": ("heure", "heures", True),
    "km": ("kilomètre", "kilomètres", False), "m": ("mètre", "mètres", False),
    "l": ("litre", "litres", False),
}
_MOTIF_UNITE = "|".join(sorted((re.escape(u) for u in _NOMS_UNITES), key=len, reverse=True))

_TEMPS = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?(?![\d:])")
_NOMBRE = re.compile(
    r"(?<![\w.,])([+\-−]?)(\d{1,3}(?:[  ]\d{3})+|\d+)(?:[.,](\d+))?"
    rf"(?:\s?({_MOTIF_UNITE})(?![\w/]))?",
    re.IGNORECASE,
)
_ORDINAL = re.compile(r"\b(\d+)(ère|ere|re|er|ème|eme|e|è)\b", re.IGNORECASE)
_REPERE = re.compile(r"\b([PSTV])(\d{1,2})\b")  # P3, S2, T12, V5
_NUMERO = re.compile(r"#\s?(\d+)")
_FRACTION = re.compile(r"(?<=\d)\s?/\s?(?=\d)")


def _temps(m):
    a, b, dec = int(m.group(1)), int(m.group(2)), m.group(3)
    if dec is None and a >= 10:  # « 14:30 » = une heure de la journée
        return f"{entier(a)} heures" + (f" {entier(b)}" if b else "")
    minutes = "une minute" if a == 1 else f"{entier(a)} minutes"
    texte = f"{minutes} {entier(b)}" if a else f"{entier(b)} secondes"
    if dec:
        texte += f" virgule {decimales(dec)}"
    return texte


def _nombre(m):
    signe, ent, dec, unite = m.group(1), m.group(2), m.group(3), m.group(4)
    valeur = int(re.sub(r"\D", "", ent))
    nom = _NOMS_UNITES.get(unite.lower()) if unite else None
    if nom and nom[2] and valeur == 1 and not dec:
        mots = "une"
    else:
        mots = entier(valeur)
    if dec:
        mots += f" virgule {decimales(dec)}"
    if signe:
        mots = ("plus " if signe == "+" else "moins ") + mots
    if nom:
        mots += " " + (nom[0] if valeur < 2 and not dec else nom[1])
    return mots


def _ordinal(m):
    return ordinal(m.group(1), feminin=m.group(2).lower() in ("ère", "ere", "re"))


# « un » devant un nom féminin courant à la radio devient « une » (une voiture, vingt et une secondes...).
_FEMININ = re.compile(r"\b(et )?un (?=(voitures?|places?|fois|positions?|pénalités?|roues?|secondes?|minutes?|heures?|"
                      r"crevaisons?|lignes?|vitesses?|chances?|relances?|stratégies?|minutes?)\b)")

_REPERES = {"P": "P", "S": "secteur", "T": "virage", "V": "virage"}


def en_toutes_lettres(texte):
    """Phrase -> la même phrase, avec tous les nombres écrits en lettres."""
    texte = _TEMPS.sub(_temps, texte)
    texte = _REPERE.sub(lambda m: f"{_REPERES[m.group(1)]} {entier(m.group(2))}", texte)
    texte = _NUMERO.sub(lambda m: f"numéro {entier(m.group(1))}", texte)
    texte = _ORDINAL.sub(_ordinal, texte)
    texte = _FRACTION.sub(" sur ", texte)
    texte = _NOMBRE.sub(_nombre, texte)
    texte = _FEMININ.sub(lambda m: (m.group(1) or "") + "une ", texte)
    return re.sub(r"\s{2,}", " ", texte).strip()
