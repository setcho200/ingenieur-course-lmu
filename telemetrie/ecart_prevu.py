"""Dans trois tours : l'écart avec un rival, avec sa marge.

Prolonger la tendance des derniers tours se trompe davantage que de supposer que l'écart ne bouge pas (course du 30 décembre
2026 : 0,55 s contre 0,31 s d'erreur médiane). On part donc de l'écart d'aujourd'hui, et on mesure dans CETTE course de combien
les écarts bougent d'habitude en un, deux et trois tours : la fourchette contient huit cas sur dix.

La fourchette se contrôle toute seule : on refait chaque prévision passée avec ce qu'on savait alors, et on compte les bonnes."""

TOURS = 3
CAS_MINI = 25
PROCHE_S = 30.0       # au-delà, l'écart avec la voiture de devant ne raconte plus un duel
BAS, HAUT = 0.1, 0.9


def _quantile(x, q):
    x = sorted(x)
    i = (len(x) - 1) * q
    k = int(i)
    return x[k] + (x[min(k + 1, len(x) - 1)] - x[k]) * (i - k)


def _passages(voitures):
    """{id: {tour: (heure de passage, arrêt pendant ce tour ?)}}"""
    return {v.id: {p["num"]: (p["et"], p["stands"]) for p in v.passages if p.get("et") is not None} for v in voitures}


def _ecart(P, a, b, n):
    """Secondes entre a et b sur la ligne à la fin du tour n. Positif = a est devant."""
    x, y = P.get(a, {}).get(n), P.get(b, {}).get(n)
    return None if x is None or y is None else y[0] - x[0]


def _libre(P, a, b, n, k):
    """Aucun des deux ne s'arrête entre la fin du tour n et celle du tour n + k (le tour d'après compris n'est pas su)."""
    return all(P[i].get(m, (0, True))[1] is False for i in (a, b) for m in range(n + 1, n + k + 1))


def variations(P, gel=()):
    """[(heure où on le sait, k, de combien l'écart avec la voiture de devant a bougé en k tours)]"""
    res = []
    for n in sorted({n for p in P.values() for n in p if n > 1}):
        ordre = sorted((p[n][0], i) for i, p in P.items() if n in p)
        for (t, a), (u, b) in zip(ordre, ordre[1:]):
            if u - t > PROCHE_S:
                continue
            for k in range(1, TOURS + 1):
                e = _ecart(P, a, b, n + k)
                if e is not None and _libre(P, a, b, n, k) and not any(d < max(P[a][n + k][0], P[b][n + k][0]) and f > t for d, f in gel):
                    res.append((max(P[a][n + k][0], P[b][n + k][0]), k, e - (u - t)))
    return res


def _fourchette(V, k, avant=None):
    x = [d for t, j, d in V if j == k and (avant is None or t <= avant)]
    return (_quantile(x, BAS), _quantile(x, HAUT)) if len(x) >= CAS_MINI else None


def _borne(e, f):
    """Écart signé (+ = il est derrière moi) après la variation, du point de vue de celui qui suit."""
    a, b = (e + f[0], e + f[1]) if e >= 0 else (e - f[1], e - f[0])
    return a, b


def controle(P, V, moi, gel=()):
    """(bonnes, faites) : mes fourchettes à trois tours avec mes voisins immédiats, refaites avec ce qu'on savait alors."""
    bonnes = faites = 0
    for n in sorted(P.get(moi, {})):
        e = [(_ecart(P, moi, i, n), i) for i in P if i != moi]
        e = [(x, i) for x, i in e if x is not None and abs(x) <= PROCHE_S]
        for cote in (min((x for x in e if x[0] >= 0), default=None), max((x for x in e if x[0] < 0), default=None)):
            if cote is None:
                continue
            x, i = cote
            vrai, su = _ecart(P, moi, i, n + TOURS), max(P[moi][n][0], P[i][n][0])
            f = _fourchette(V, TOURS, su)
            if vrai is None or f is None or not _libre(P, moi, i, n, TOURS) or any(d < P[moi][n + TOURS][0] and z > su for d, z in gel):
                continue
            a, b = _borne(x, f)
            faites += 1
            bonnes += a - 0.05 <= vrai <= b + 0.05
    return bonnes, faites


def phrase(e, bornes):
    a, b = bornes
    s = lambda x: f"{abs(x):.1f}".replace(".", ",")
    if a <= 0 <= b:
        return (f"Dans 3 tours, il peut t'avoir passé, ou être encore à {s(b)} s derrière." if e >= 0
                else f"Dans 3 tours, tu peux l'avoir passé, ou être encore à {s(a)} s derrière lui.")
    lo, hi = sorted((abs(a), abs(b)))
    return f"Dans 3 tours : entre {s(lo)} et {s(hi)} s {'derrière' if e > 0 else 'devant'} toi, 8 fois sur 10."


def prevoir(suivi):
    """{"q": [[bas, haut] à 1, 2 et 3 tours], "cas", "juste": [bonnes, faites], "v": {id: {"l": [[tour, écart]], "b", "dit"}}} ou None.
    Écart positif = il est derrière moi. Course seulement."""
    e = suivi.dernier
    if not e["session"].get("est_course"):
        return None
    moi = suivi.voitures.get(e["joueur"]["_id"])
    voitures = [v for v in suivi.voitures.values() if moi and v.classe == moi.classe]
    if moi is None or not moi.passages:
        return None
    P, gel = _passages(voitures), [(d, f if f is not None else 1e12) for d, f in suivi.periodes_fcy]
    V = variations(P, gel)
    f = [_fourchette(V, k) for k in range(1, TOURS + 1)]
    ok = all(f)
    res = {"q": [[round(x, 2) for x in y] for y in f] if ok else None, "cas": sum(1 for x in V if x[1] == TOURS), "mini": CAS_MINI,
           "juste": list(controle(P, V, moi.id, gel)), "v": {}}
    for v in voitures:
        if v is moi:
            continue
        l = [(n, _ecart(P, moi.id, v.id, n)) for n in sorted(P[moi.id])[-10:]]
        l = [[n, round(x, 2)] for n, x in l if x is not None]
        if not l or l[-1][0] < moi.passages[-1]["num"] - 1:
            continue
        bornes = [[round(x, 2) for x in _borne(l[-1][1], y)] for y in f] if ok else None
        res["v"][str(v.id)] = {"l": l, "b": bornes, "dit": phrase(l[-1][1], _borne(l[-1][1], f[-1])) if ok else ""}
    return res
