"""Où je gagne et où je perds du temps face à une autre voiture, virage par virage.

Le jeu ne donne que des temps par secteur. Les heures de passage tous les 50 m (Voiture.cp) permettent de descendre au
virage : on compare le temps médian de mes derniers tours lancés à celui des siens, au même endroit de la piste."""

from statistics import median

from telemetrie.archive import _combler

PAS_M = 50.0
TOURS = 6            # derniers tours comparés, pour chacun
TOURS_MINI = 3       # en dessous, un seul tour raté fausserait tout
LENT = 1.04          # au-delà de la médiane : trafic, drapeau jaune, faute
SEUIL_S = 0.05       # en dessous : à égalité
DROITE_MINI_M = 250  # plus court, un bout droit appartient au virage d'où l'on sort


def _num(texte):
    """« 5-6 » → [5, 6] ; « 9A » → [9]"""
    res = []
    for m in str(texte).split("-"):
        chiffres = "".join(c for c in m if c.isdigit())
        if chiffres:
            res.append(int(chiffres))
    return res


def morceaux(carte):
    """[(début m, fin m, étiquette, nom, virage ?)] : le tour découpé en virages et en lignes droites, ou []."""
    if carte is None or not carte.recale or not carte.virages:
        return []
    L, numeros, virages = carte.longueur, carte.numeros(), []
    for v in sorted(carte.virages, key=lambda v: v["apex"]):
        a, b = carte.zone_virage(v)
        dedans = [(n, d) for n, d in numeros if v["debut"] <= d < v["fin"]]
        if dedans:
            a, b = min(a, dedans[0][1] - 50), max(b, dedans[-1][1] + 50)
        a, b = max(a, virages[-1][1] if virages else 0.0), min(b, L)
        n = sorted({x for t, _ in dedans for x in _num(t)}) or ([v["numero"]] if v["numero"] else [])
        if b - a < 2 * PAS_M:      # deux virages collés : un seul morceau
            if virages:
                p = virages[-1]
                virages[-1] = (p[0], max(p[1], b), sorted({*p[2], *n}), p[3])
            continue
        virages.append((a, b, n, v["court"]))
    res, fin = [], 0.0
    for a, b, n, nom in virages:
        if a - fin >= DROITE_MINI_M:
            res.append((fin, a, "", "la " + (carte.nom_ligne_droite((fin + a) / 2) or "ligne droite"), False))
        elif res:
            res[-1] = (res[-1][0], a, *res[-1][2:])
        else:
            a = fin
        texte = "" if not n else str(n[0]) if len(n) == 1 else f"{n[0]}-{n[-1]}"
        dit = nom if not n else f"virage {n[0]}" if len(n) == 1 else f"virages {n[0]} {'et' if n[-1] - n[0] == 1 else 'à'} {n[-1]}"
        res.append((a, b, texte, dit, True))
        fin = b
    if L - fin >= DROITE_MINI_M:
        res.append((fin, L, "", "la dernière ligne droite", False))
    elif res:
        res[-1] = (res[-1][0], L, *res[-1][2:])
    return res


def tours_a_part(suivi):
    """Mes tours qui ne disent rien de mon rythme (sortie, chauffe, erreur, jaune...) : le tri commun de telemetrie/tours.py."""
    return {t["num"] for t in suivi.tours_joueur if t.get("genre") not in (None, "normal", "trafic")}


def tours_lances(v, longueur, exclus=(), mouille=None):
    """Heures de passage des derniers tours lancés, sans stands ni tour nettement trop lent, tous sur la même piste
    (mouille : celle de mon dernier tour). Le dernier point est la ligne."""
    cp = {**v.cp_anciens, **v.cp}
    bons = [t for t in v.tours if t.get("temps") and not t["stands"] and t["num"] > 1 and t["num"] not in exclus
            and t.get("mouille") == mouille]
    if len(bons) < TOURS_MINI:
        return []
    ref, res = median(t["temps"] for t in bons), []
    for t in reversed(bons):
        p = _combler(cp.get(t["num"] - 1)) if t["temps"] <= ref * LENT else None
        if p is None or None in p:
            continue
        suivant = (cp.get(t["num"]) or [None])[0]
        res.append((p, suivant if suivant is not None and suivant > p[-1] else None))
        if len(res) == TOURS:
            break
    return res


def _heure(tour, d, longueur):
    p, ligne = tour
    i = int(d // PAS_M)
    if i < len(p) - 1:
        return p[i] + (d / PAS_M - i) * (p[i + 1] - p[i])
    x = (len(p) - 1) * PAS_M
    if d - x < 1:
        return p[-1]
    return None if ligne is None else p[-1] + (d - x) / (longueur - x) * (ligne - p[-1])


def _temps(tours, a, b, longueur):
    res = [(_heure(t, a, longueur), _heure(t, b, longueur)) for t in tours]
    return [y - x for x, y in res if x is not None and y is not None]


def _flou(t):
    m = median(t)
    return 1.4826 * median(abs(x - m) for x in t) / len(t) ** 0.5


def comparer(moi, lui, zones, longueur, exclus=()):
    """{"n": [mes tours, les siens], "g": [gain par morceau, ou None], "net": [écart net ?]}. Gain positif = je suis plus rapide.
    None tant qu'il manque des tours lancés à l'un des deux."""
    eau = moi.tours[-1].get("mouille") if moi.tours else None
    miens, siens = tours_lances(moi, longueur, exclus, eau), tours_lances(lui, longueur, mouille=eau)
    if not zones or min(len(miens), len(siens)) < TOURS_MINI:
        return None
    gains, nets = [], []
    for a, b, *_ in zones:
        m, s = _temps(miens, a, b, longueur), _temps(siens, a, b, longueur)
        if min(len(m), len(s)) < TOURS_MINI:
            gains.append(None)
            nets.append(False)
            continue
        g = median(s) - median(m)
        gains.append(round(g, 2))
        nets.append(abs(g) >= max(SEUIL_S, 1.5 * (_flou(m) ** 2 + _flou(s) ** 2) ** 0.5))
    return {"n": [len(miens), len(siens)], "g": gains, "net": nets}


def lieux(liste):
    """« au virage 7 et aux virages 10 et 11 » """
    mots = [("dans " if z[3].startswith("la ") else "aux " if z[3].startswith("virages") else "au " if z[3].startswith("virage")
             else "à ") + z[3] for z in liste]
    return mots[0] if len(mots) == 1 else ", ".join(mots[:-1]) + " et " + mots[-1]


def phrase(zones, c):
    """Les deux endroits où je gagne le plus, les deux où je perds le plus."""
    tri = sorted((g, i) for i, (g, net) in enumerate(zip(c["g"], c["net"])) if net)
    perd = [zones[i] for g, i in tri if g < 0][:2]
    gagne = [zones[i] for g, i in reversed(tri) if g > 0][:2]
    if not perd and not gagne:
        return "Aucun écart net entre vous pour l'instant."
    if not perd:
        return f"Tu gagnes surtout {lieux(gagne)}."
    if not gagne:
        return f"Tu perds surtout {lieux(perd)}."
    return f"Tu gagnes surtout {lieux(gagne)}. Tu perds surtout {lieux(perd)}."


def classe(suivi, devant, derriere, course):
    """Face à chaque voiture de ma classe. devant, derriere : lignes du classement, la plus proche d'abord.
    {"z": morceaux, "v": {id: {"n", "g", "dit"}}, "devant": id, "derriere": id}. Un gain vaut None quand l'écart n'est pas net.
    En essais, un voisin qui n'a pas assez roulé laisse sa place au suivant ; en course, seul le vrai voisin compte."""
    moi = suivi.voitures.get(suivi.dernier["joueur"]["_id"])
    zones = morceaux(suivi.carte)
    if moi is None or not zones:
        return None
    exclus = tours_a_part(suivi)
    faces = {}
    for l in [*devant, *derriere]:
        lui = suivi.voitures.get(l["_id"])
        c = lui and comparer(moi, lui, zones, suivi.longueur, exclus)
        if c:
            faces[str(l["_id"])] = {"n": c["n"], "g": [g if net else None for g, net in zip(c["g"], c["net"])], "dit": phrase(zones, c)}

    def voisin(lignes):
        return next((l["_id"] for l in (lignes[:1] if course else lignes) if course or str(l["_id"]) in faces), None)
    return {"z": [[round(a / suivi.longueur, 4), round(b / suivi.longueur, 4), texte, nom] for a, b, texte, nom, _ in zones],
            "v": faces, "devant": voisin(devant), "derriere": voisin(derriere)}


def contre_soi(suivi, v):
    """Où cette voiture a changé : ses 3 derniers tours face à ses 3 d'avant. [(gain en s, morceau)], le plus grand écart d'abord."""
    zones = morceaux(suivi.carte)
    tours = tours_lances(v, suivi.longueur, mouille=v.tours[-1].get("mouille") if v.tours else None)
    if not zones or len(tours) < 2 * TOURS_MINI:
        return []
    res = []
    for z in zones:
        a, b = _temps(tours[:TOURS_MINI], z[0], z[1], suivi.longueur), _temps(tours[TOURS_MINI:], z[0], z[1], suivi.longueur)
        if min(len(a), len(b)) == TOURS_MINI:
            g = median(b) - median(a)
            if abs(g) >= max(SEUIL_S, 1.5 * (_flou(a) ** 2 + _flou(b) ** 2) ** 0.5):
                res.append((g, z))
    return sorted(res, key=lambda x: -abs(x[0]))
