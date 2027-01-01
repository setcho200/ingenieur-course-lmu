"""
À quoi sert chaque tour : un seul tri pour toute l'appli.

Un tour de sortie, un tour d'entrée, un tour sur pneus froids ou une faute ne disent rien du rythme normal. Chaque tour reçoit
donc un genre, et les calculs prennent ceux dont ils ont besoin :

  sortie      il commence dans la voie des stands          entrée      il y finit
  départ      le premier tour vu, départ de course compris  neutralisé  full course yellow, ou jaune qui l'a ralenti
  chauffe     pneus neufs, pas encore à CHAUFFE_S du rythme normal
  erreur      sortie de piste, choc, tour annulé, ou tour bien trop lent sans explication
  trafic      gêné, et lent                                 normal      le reste

Le sec et la pluie ne se mélangent jamais : deux rythmes normaux, deux temps de chauffe. Le temps perdu d'un tour se compte sans
le poids de l'essence ni l'âge des pneus, sinon une voiture qui s'allège paraîtrait chauffer ses pneus pendant dix tours.
Les tours anormaux sont ceux de telemetrie/usure.py, le même calcul que pour la droite d'usure.
"""

import statistics

from . import usure
from .memoire_longue import EFFET_CARBURANT_DEFAUT, tour_mouille

CHAUFFE_S = usure.CHAUFFE_S    # règle du pilote (31 déc. 2026) : performant = à moins de cinq dixièmes de ses temps normaux
CHAUFFE_MAX = 6                # au-delà, ce ne sont plus les pneus froids
TRAFIC_S = 2.0
FAUTE_SECTEUR_S = 0.8          # des pneus froids coûtent partout ; une faute coûte surtout dans un secteur
SORTIE_DEFAUT_S = 1.5          # HYPOTHÈSE : tour de sortie sur pneus froids, tant qu'aucun n'est chronométré


def _mediane(v):
    return statistics.median(v) if v else None


def _brut(t, premier):
    """Le genre que le jeu donne à lui seul, ou None s'il faut regarder le temps."""
    if t.get("sortie_stands"):
        return "sortie"
    if t.get("entree_stands"):
        return "entrée"
    if premier or not t.get("complet"):
        return "départ"
    if t.get("jaune"):
        return "neutralisé"
    if t.get("invalide") or t.get("choc"):
        return "erreur"
    return None


def classer(tours, k=EFFET_CARBURANT_DEFAUT, pente=None):
    """[{num, genre, eau, perte_s, secteurs_perdus}] dans l'ordre des tours chronométrés. perte_s : secondes perdues sur le rythme
    normal, à essence et âge de pneus égaux ; None s'il n'y a pas encore de rythme normal sur cette piste."""
    tours = [t for t in tours if t.get("temps")]
    res = [{"num": t["num"], "genre": _brut(t, not i and (t.get("num") or 0) <= 1), "eau": tour_mouille(t), "perte_s": None,
            "secteurs_perdus": None} for i, t in enumerate(tours)]
    net = lambda t: t["temps"] - k * (t.get("carbu_fin_l") or 0)
    for eau in (False, True):
        for pilote in dict.fromkeys(t.get("pilote") for t in tours):
            ici = [(t, r) for t, r in zip(tours, res) if r["eau"] == eau and t.get("pilote") == pilote]
            vus = [(t, r) for t, r in ici if r["genre"] is None]
            if len(vus) < 3:
                for _, r in vus:
                    r["genre"] = "normal"
                continue
            points = [(t.get("age_pneus") or 0, net(t)) for t, _ in vus]
            p, gardes = usure.pente([points])
            p = max(0.0, p if p is not None else pente or 0.0)
            bons = [(t, y - p * a) for (t, _), (a, y), ok in zip(vus, points, gardes[0]) if ok]
            murs = [x for x in bons if (x[0].get("age_pneus") or 99) > usure.CHAUFFE_AGE]
            bons = murs if len(murs) >= 3 else bons
            base = _mediane([y for _, y in bons])
            sect = [_mediane([t["secteurs"][i] for t, _ in bons if _trois(t)]) for i in range(3)]
            for t, r in ici:
                r["perte_s"] = round(net(t) - p * (t.get("age_pneus") or 0) - base, 3)
                if _trois(t) and None not in sect:
                    r["secteurs_perdus"] = [round(a - b, 3) for a, b in zip(t["secteurs"], sect)]
            for (t, r), ok in zip(vus, gardes[0]):
                lent = r["perte_s"] >= CHAUFFE_S
                r["genre"] = ("neutralisé" if lent and t.get("secteur_jaune") else "trafic" if lent and (t.get("trafic_s") or 0) >= TRAFIC_S
                              else "erreur" if not ok and lent else "normal")
    _marquer_chauffe(tours, res)
    return res


def _trois(t):
    s = t.get("secteurs") or []
    return len(s) == 3 and all(s)


def _trains(tours, res):
    """Les débuts de train : (indice du premier tour vu sur ces pneus, son tour de sortie est-il chronométré ?)."""
    for i, (t, r) in enumerate(zip(tours, res)):
        age, avant = t.get("age_pneus"), tours[i - 1].get("age_pneus") if i else None
        if age is not None and age <= 2 and (avant is None or age <= avant):
            yield i, r["genre"] == "sortie"


def _suite(tours, res, i):
    """Les tours qui suivent sur le même train, sans trou de plus d'un tour ni changement de piste."""
    k = i
    while k < len(tours) and k - i < CHAUFFE_MAX and (k == i or (tours[k].get("age_pneus") or 0) > (tours[k - 1].get("age_pneus") or 0)
                                                      and res[k]["eau"] == res[i]["eau"]):
        yield k
        k += 1


def _marquer_chauffe(tours, res):
    for i, _ in _trains(tours, res):
        for k in _suite(tours, res, i):
            r = res[k]
            if r["genre"] in ("sortie", "départ"):
                continue
            if r["perte_s"] is None or r["perte_s"] < CHAUFFE_S or r["genre"] not in ("normal", "erreur"):
                break
            if tours[k].get("invalide") or tours[k].get("choc") or _faute(r):
                r["genre"] = "erreur"
                continue                      # une faute ne dit pas si les pneus sont chauds : on regarde le tour d'après
            r["genre"] = "chauffe"


def _faute(r, depuis=0):
    """Presque tout le temps perdu dans un seul secteur : une faute, pas des pneus froids."""
    s = (r["secteurs_perdus"] or [])[depuis:]
    if len(s) < 2:
        return False
    s = sorted(s, reverse=True)
    return s[0] >= FAUTE_SECTEUR_S and s[0] - s[1] >= FAUTE_SECTEUR_S and s[1] < s[0] / 3


def chauffe(sessions, eau, k=EFFET_CARBURANT_DEFAUT, pente=None, classes=None):
    """Ce que coûte un train neuf, d'après tous ceux déjà montés sur cette piste (sessions : listes de tours).

    {tours : tours avant d'être performant, tour de sortie compris ; cout_s : temps perdu sans faute (médiane) ; bas_s, haut_s :
    la fourchette, fautes comprises ; trains, fautes ; sortie_vue : un vrai tour de sortie a été chronométré}. {} si rien n'est vu.

    Le tour de sortie se mesure sur ses secteurs 2 et 3 : le premier contient la voie des stands, comptée à part."""
    vus = []
    for n, tours in enumerate(sessions):
        tours = [t for t in tours if t.get("temps")]
        res = classes[n] if classes else classer(tours, k, pente)
        for i, sortie in _trains(tours, res):
            if res[i]["eau"] != eau or res[i]["perte_s"] is None:
                continue
            propre = brut = 0.0
            nb, faute, fini = 1, False, False
            for q in _suite(tours, res, i):
                r = res[q]
                if r["genre"] == "sortie":
                    s = (r["secteurs_perdus"] or [])[1:]
                    if len(s) == 2:
                        brut += max(0.0, sum(s))
                        if _faute(r, 1):       # le secteur raté compte comme l'autre
                            faute, s = True, [min(s)] * 2
                        propre += max(0.0, sum(s))
                    else:
                        sortie = False
                elif r["genre"] == "chauffe":
                    propre, brut, nb = propre + r["perte_s"], brut + r["perte_s"], nb + 1
                elif r["genre"] == "erreur":
                    faute, brut = True, brut + max(0.0, r["perte_s"])
                elif r["genre"] == "départ":
                    continue
                else:                         # normal : les pneus y sont ; trafic ou jaune : on n'en saura pas plus
                    fini = r["genre"] == "normal"
                    break
            if fini:
                vus.append((nb, propre, brut, faute, sortie))
    if not vus:
        return {}
    avec = [v for v in vus if v[4]]
    ref = avec or vus                         # un train sorti du garage n'a pas de tour de sortie chronométré
    ajout = 0.0 if avec else SORTIE_DEFAUT_S
    return {"tours": round(_mediane([v[0] for v in vus])), "cout_s": round(_mediane([v[1] for v in ref]) + ajout, 1),
            "bas_s": round(min(v[1] for v in ref) + ajout, 1), "haut_s": round(max(v[2] for v in ref) + ajout, 1),
            "trains": len(vus), "fautes": sum(v[3] for v in vus), "sortie_vue": bool(avec), "suppose_s": ajout}


def par_piste(sessions, k=EFFET_CARBURANT_DEFAUT, pente=None):
    classes = [classer(t, k, pente) for t in sessions]
    return {"sec": chauffe(sessions, False, classes=classes), "pluie": chauffe(sessions, True, classes=classes)}


def ratio_consomme(tours):
    """Litres d'essence brûlés pour 1 % d'énergie, sur tous les tours mesurés donnés, ou None. Somme sur somme : l'arrondi du jeu
    (un centième de litre, un centième de pour cent) ne pèse plus rien au bout de quelques tours."""
    les = [t for t in tours if t.get("conso_l") and t.get("conso_ve_pct") and t.get("complet")
           and not t.get("sortie_stands") and not t.get("entree_stands") and not t.get("jaune")]
    ve = sum(t["conso_ve_pct"] for t in les)
    return round(sum(t["conso_l"] for t in les) / ve, 4) if ve >= 2 else None
