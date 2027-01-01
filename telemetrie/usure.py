"""
Les tours qui disent l'usure des pneus, et ceux qui la cachent.

Une sortie de piste, un tête-à-queue ou un gros trafic laisse un tour « propre » pour le jeu, mais dix secondes trop lent. Un seul
de ces tours en fin de relais suffit à tripler la pente (31 déc. 2026 : 0,23 s par tour au lieu de 0,07). On trace donc d'abord
une droite que quelques tours faux ne déplacent pas, puis on écarte ce qui en est trop loin.
"""

import numpy as np

ECART_NORMAL = 2.5             # au-delà de 2,5 fois la dispersion habituelle du pilote, ce tour raconte autre chose
ECART_MINI_S = 0.4             # un pilote très régulier a droit à quatre dixièmes
CHAUFFE_S = 0.5                # performant = à moins de cinq dixièmes de ses temps normaux (règle du pilote, 31 déc. 2026)
CHAUFFE_AGE = 3                # un train neuf peut encore chauffer jusqu'à son troisième tour
PAIRES_MAX = 150               # tours par session pour la première droite : les paires se comptent au carré


VU_MINI = 15                   # tours d'âge : la droite est crue au moins jusque-là


def perte(age, pente, vu):
    """Secondes perdues par tour sur des pneus de cet âge. Droite jusqu'au plus vieux tour roulé (vu), puis ESTIMATION : la perte
    continue de monter, mais de moins en moins (demandé par le pilote, 1er janv. 2027 : une droite sans fin n'est pas réaliste).
    Même calcul dans la page : perteAge (endurance.js)."""
    v = max(VU_MINI, vu or 0)
    au_dela = np.maximum(0.0, np.asarray(age, float) - v)
    return pente * (np.minimum(age, v) + 2 * v * (1 - np.exp(-au_dela / (2 * v))))


def pente_sure(groupes):
    """Pente (s par tour d'âge) médiane entre toutes les paires de tours d'une même session, ou None."""
    pentes, poids = [], []
    for g in groupes:
        g = g[-PAIRES_MAX:]
        i, j = np.triu_indices(len(g), 1)
        d = g[j, 0] - g[i, 0]
        vu = d != 0
        pentes.append((g[j, 1] - g[i, 1])[vu] / d[vu])
        poids.append(np.abs(d[vu]))
    pentes, poids = (np.concatenate(x) if x else np.array([]) for x in (pentes, poids))
    if not len(pentes):
        return None
    ordre = np.argsort(pentes)
    cumul = np.cumsum(poids[ordre])
    return float(pentes[ordre][np.searchsorted(cumul, cumul[-1] / 2)])


def normaux(groupes):
    """groupes : une liste par session de (âge des pneus, temps sans le poids de l'essence).
    Renvoie la même forme avec True pour les tours à garder."""
    G = [np.array(g, float).reshape(-1, 2) for g in groupes]
    b = pente_sure(G)
    if b is None or sum(map(len, G)) < 5:
        return [[True] * len(g) for g in G]
    restes = [g[:, 1] - b * g[:, 0] for g in G]
    restes = [r - np.median(r) if len(r) else r for r in restes]
    seuil = max(ECART_MINI_S, ECART_NORMAL * 1.4826 * float(np.median(np.abs(np.concatenate(restes)))))
    # Un des premiers tours, plus lent que la droite : pneus froids. Le garder ferait croire que les pneus s'améliorent en vieillissant.
    return [[bool(abs(x) <= seuil and not (a <= CHAUFFE_AGE and x >= CHAUFFE_S)) for x, a in zip(r, g[:, 0])] for r, g in zip(restes, G)]


def pente(groupes):
    """(pente en s par tour d'âge, tours à garder) : moindres carrés sur les tours normaux. None s'ils ne suffisent pas."""
    gardes = normaux(groupes)
    haut = bas = 0.0
    n = 0
    for g, ok in zip(groupes, gardes):
        les = [p for p, o in zip(g, ok) if o]
        if len(les) < 2:
            continue
        ma, mt = (sum(p[i] for p in les) / len(les) for i in (0, 1))
        haut += sum((a - ma) * (t - mt) for a, t in les)
        bas += sum((a - ma) ** 2 for a, t in les)
        n += len(les)
    return (haut / bas if n >= 12 and bas > 50 else None), gardes
