"""La courbe de n'importe quel tour enregistré : {"v": 400 vitesses, "t": 400 temps depuis la ligne}, à distances régulières.

Depuis la 0.15.2, le fichier de la session garde la courbe de chaque tour complet. Pour les sessions d'avant, elle est
relue dans la boîte noire du même jour. Sinon il reste celle du meilleur tour de chaque relais, sans les temps.
Rien n'est reconstruit : un tour dont la courbe n'existe plus n'est pas proposé.
"""

import json
import re
import time
from pathlib import Path

from telemetrie import archive
from telemetrie.boite_noire import EXTENSION, _lignes

CHAMPS = ("t", "tour", "d", "vitesse_kmh")
DECALAGE_S = 5        # la boîte noire et la session s'ouvrent à la même lecture, à une seconde près
TOLERANCE_S = 0.5     # entre la durée relue et le temps officiel du tour : au-delà, ce n'est pas le même tour
GARDES = 6            # boîtes noires gardées en mémoire une fois relues


def instant(texte):
    """« 2026-12-30 16:05:33 » ou « 2026-12-30_16h05m33_... » -> secondes, ou None."""
    n = re.findall(r"\d+", str(texte))[:6]
    try:
        return time.mktime((*map(int, n), 0, 0, -1)) if len(n) == 6 else None
    except (ValueError, OverflowError):
        return None


def courbe(points, longueur):
    """[(distance, vitesse, instant)] -> {"v", "t"}, ou None si le tour n'a pas été vu en entier."""
    if not points or any(None in p for p in points[:1]):
        return None
    d0, v0, debut = points[0]
    if v0 > 20:
        debut -= d0 / (v0 / 3.6)       # la première lecture tombe un peu après la ligne
    r = archive.reechantillonner([(d, v, None if t is None else (t - debut) * 1000) for d, v, t in points], longueur)
    return {"v": [x[0] for x in r], "t": [0.0, *(round(x[1] / 1000, 2) for x in r[1:])]} if r else None


def relire(fichier, longueur):
    """{numéro du tour: {"v", "t", "duree"}} d'après une boîte noire. Environ une seconde pour une demi-heure de piste."""
    res, e, points, ici = {}, {}, [], None

    def finir():
        c = courbe(points, longueur)
        if c:
            res[ici] = {**c, "duree": points[-1][2] - points[0][2]}
    for x in _lignes(fichier):
        if not isinstance(x, list) or x[0] != "R" or not x[2]:
            continue
        c = x[2]
        if "=" in c:
            e = {k: (c["="] or {}).get(k) for k in CHAMPS}
        else:
            for k in CHAMPS:
                q = c.get("d", {}).get(k)
                if q and "=" in q:
                    e[k] = q["="]
        if None in (e.get("d"), e.get("vitesse_kmh"), e.get("t"), e.get("tour")):
            continue
        if e["tour"] != ici:
            finir()
            ici, points = e["tour"], []
        points.append((e["d"], e["vitesse_kmh"], e["t"]))
    finir()
    return res


class Courbes:
    """Va chercher la courbe d'un tour là où elle existe."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self._lues = {}       # fichier -> (taille, tours)

    def boites(self):
        """[(instant d'ouverture, fichier)] : à lire une fois avant d'en chercher plusieurs."""
        L = [(instant(f.name), f) for f in self.dossier.glob("*" + EXTENSION)] if self.dossier.is_dir() else []
        return [x for x in L if x[0] is not None]

    @staticmethod
    def boite(c, boites):
        d = instant(c.get("debut"))
        proches = [(abs(t - d), f) for t, f in boites if d is not None and abs(t - d) <= DECALAGE_S]
        return min(proches)[1] if proches else None

    @staticmethod
    def gardees(c):
        """{numéro: courbe} déjà dans le fichier de la session."""
        x = c.get("comparaison") or {}
        vieilles = [*(c.get("vitesses") or {}).values(), x.get("dernier"), x.get("meilleur")]
        return {**{v["tour"]: {"v": v["v"], "t": v.get("t")} for v in vieilles if v and v.get("v")},
                **{int(n): v for n, v in (c.get("courbes") or {}).items()}}

    def dessinables(self, c, boites):
        """Les numéros des tours de cette session dont la courbe existe quelque part."""
        return {t["num"] for t in c["tours"]} if self.boite(c, boites) else set(self.gardees(c))

    def tour(self, c, num):
        """La courbe du tour num de la session c, ou None."""
        ici = self.gardees(c).get(num)
        if ici and ici.get("t"):
            return ici
        t, f = next((t for t in c["tours"] if t["num"] == num), None), self.boite(c, self.boites())
        if t and f:
            try:
                taille = f.stat().st_size
                if self._lues.get(f, (None,))[0] != taille:
                    lus = relire(f, c.get("longueur_m") or 0)
                    self._lues.pop(f, None)
                    self._lues[f] = (taille, lus)
                    while len(self._lues) > GARDES:
                        self._lues.pop(next(iter(self._lues)))
                lu = self._lues[f][1].get(num)
                if lu and abs(lu["duree"] - (t.get("temps") or 0)) <= TOLERANCE_S:
                    return {"v": lu["v"], "t": lu["t"]}
            except (OSError, ValueError, EOFError, KeyError, TypeError, json.JSONDecodeError):
                pass        # boîte noire abîmée ou effacée : il reste ce que la session a gardé
        return ici
