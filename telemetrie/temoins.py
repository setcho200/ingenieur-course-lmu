"""Toi ou la piste ? Les autres voitures servent de témoins.

Le jeu donne des temps au tour, jamais la raison. Quand je ralentis, on regarde les voitures parties en même temps que moi
sur leurs pneus et leur plein : si elles ralentissent aussi, c'est la piste, les pneus ou la chaleur, pour tout le monde.

Chaque voiture est comparée à elle-même, en pourcentage de son propre rythme : une Hypercar peut servir de témoin à une GT3.
Une voiture qui s'est arrêtée depuis la référence ne compte plus : pneus neufs et plein changent son rythme à eux seuls."""

from statistics import median

from .face_a_face import tours_a_part

REFERENCE = 3        # premiers tours propres de mon relais
TEMOINS_MINI = 4     # en dessous, une seule voiture gênée ferait « la piste »
LENT = 1.04          # au-delà de la médiane de la voiture : trafic, faute, jaune
NET_S = 0.2          # en dessous, on dit « stable »
DERNIERS = 3


def _propres(v, eau):
    """Ses tours sur la même piste, sans les deux premiers (le peloton est groupé) ni les tours nettement ratés."""
    t = [x for x in v.tours if x.get("temps") and x["num"] > 2 and x.get("fin_et") is not None and x.get("mouille") == eau]
    bons = [x["temps"] for x in t if not x["stands"]]
    maxi = median(bons) * LENT if bons else 0
    return [x for x in t if x["stands"] or x["temps"] <= maxi]


def _s(x):
    return f"{abs(x):.1f}".replace(".", ",") + " s"


def verdict(moi, eux):
    """La phrase. moi, eux : secondes par tour perdues (+) ou gagnées (-) depuis le début du relais."""
    d = moi - eux
    if abs(eux) < NET_S:
        if abs(moi) < NET_S:
            return "Rien ne bouge, ni pour toi ni pour les autres."
        return (f"Tu perds {_s(moi)} par tour, pas les autres : c'est toi ou ta voiture." if moi > 0
                else f"Tu gagnes {_s(moi)} par tour, pas les autres : ça vient de toi.")
    if eux > 0:
        if abs(d) < NET_S:
            return f"Tout le monde perd {_s(eux)} par tour, toi aussi : c'est la piste ou les pneus, pas toi."
        if d > 0:
            return f"Tout le monde perd {_s(eux)} par tour, et toi {_s(moi)} : {_s(d)} viennent de toi ou de ta voiture."
        return f"Tout le monde perd {_s(eux)} par tour. " + ("Pas toi." if moi < NET_S else f"Toi, seulement {_s(moi)}.")
    if abs(d) < NET_S:
        return f"Tout le monde gagne {_s(eux)} par tour, toi aussi : c'est la piste, pas toi."
    if d < 0:
        return f"Tout le monde gagne {_s(eux)} par tour, et toi {_s(moi)} : tu fais mieux que la piste."
    return f"Tout le monde gagne {_s(eux)} par tour. " + ("Pas toi." if moi > -NET_S else f"Toi, seulement {_s(moi)}.")


def analyser(suivi):
    """{"l": [[tour, moi, eux, nombre de témoins]], "moi", "eux", "de", "a", "dit"} ou None. Secondes par tour, 0 = début du relais."""
    moi = suivi.voitures.get(suivi.dernier["joueur"]["_id"])
    if moi is None or not moi.tours:
        return None
    eau, exclus = moi.tours[-1].get("mouille"), tours_a_part(suivi)
    miens = _propres(moi, eau)
    dernier_arret = max((i for i, t in enumerate(miens) if t["stands"]), default=-1)
    miens = [t for t in miens[dernier_arret + 1:] if t["num"] not in exclus]
    if len(miens) < REFERENCE + 1:
        return None
    ref, base = miens[:REFERENCE], median(t["temps"] for t in miens[:REFERENCE])
    debut, fin = ref[0]["fin_et"] - 1.5 * base, ref[-1]["fin_et"] + 0.5 * base
    temoins = []
    for v in suivi.voitures.values():
        if v is moi:
            continue
        t = [x for x in _propres(v, eau) if x["fin_et"] > debut]
        arret = next((x["fin_et"] for x in t if x["stands"]), None)
        t = [x for x in t if not x["stands"] and (arret is None or x["fin_et"] < arret)]
        r = [x["temps"] for x in t if x["fin_et"] <= fin]
        if len(r) >= 2:
            temoins.append((v.classe == moi.classe, median(r), t))
    if sum(c for c, *_ in temoins) >= TEMOINS_MINI:      # sa classe d'abord : même gomme, même rythme
        temoins = [x for x in temoins if x[0]]
    lignes = []
    for t in miens:
        eux = []
        for _, r, tours in temoins:
            x = min(tours, key=lambda y: abs(y["fin_et"] - t["fin_et"]))
            if abs(x["fin_et"] - t["fin_et"]) <= 0.75 * max(base, r):
                eux.append((x["temps"] / r - 1) * base)
        lignes.append([t["num"], round(t["temps"] - base, 2), round(median(eux), 2) if len(eux) >= TEMOINS_MINI else None, len(eux)])
    recents = [x for x in lignes[REFERENCE:][-DERNIERS:] if x[2] is not None]
    if len(recents) < min(DERNIERS, len(lignes) - REFERENCE):
        recents = []
    a, b = (median(x[1] for x in recents), median(x[2] for x in recents)) if recents else (None, None)
    return {"l": lignes[-30:], "moi": a if a is None else round(a, 2), "eux": b if b is None else round(b, 2),
            "de": ref[0]["num"], "a": ref[-1]["num"],
            "dit": verdict(a, b) if recents else "Pas assez de voitures parties en même temps que toi pour comparer."}
