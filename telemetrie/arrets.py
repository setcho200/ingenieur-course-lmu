"""
Les ARRÊTS des voitures de ma classe : ce qu'elles ont fait au dernier, et quand et où viendra le prochain.

PNEUS CHANGÉS OU NON. Quand le jeu montre l'usure d'un rival, c'est elle qui tranche. Sinon le temps passé immobile parle :
dans LMU on ravitaille PUIS on change les pneus, les deux durées s'ajoutent. On retire donc le temps de l'énergie remise,
et ce qui reste est le temps des pneus. Une réparation ou une pénalité allonge aussi l'arrêt : dans le doute, None.

D'où viennent les durées : telemetrie/arret_precis.py (essence et énergie remises en même temps, pneus ensuite).

LE PROCHAIN ARRÊT. Au plus tard : le tour où l'énergie est vide. Au plus tôt : s'arrêter avant obligerait à un arrêt de plus
d'ici l'arrivée. Entre les deux, le plus probable : quand il lui restera ce qu'il lui restait à ses arrêts précédents.
"""

import math
import statistics

from .arret_precis import PNEU_S, duree_energie
from .ecarts import classe_a_energie, ecart

FIXE_S = 0.7                   # la droite la plus proche de duree_energie entre 10 et 100 % : le plan de course compte en ligne droite
ENERGIE_S = 39.3               # un plein complet d'énergie
PNEUS_S = PNEU_S[4]            # quatre pneus : 12 s, confirmé en GT3 par le pilote (1er janv. 2027), supposé ailleurs


def pneus_surs(classe):
    return "gt3" in (classe or "").lower()


SANS_PNEUS_MAX_S = 2.5         # reste inexpliqué toléré : la voiture se pose et repart
AVEC_PNEUS_S = (3.5, 16.0)     # un pneu ... quatre pneus ; au-delà, il s'est passé autre chose
MARGE_TOURS = 0.1              # personne ne vise la dernière goutte
RESTE_MAXI_TOURS = 4           # arrêté avec plus que ça : full course yellow ou incident, pas son habitude
GOMME_FIN_PCT = 40             # même seuil que pour mes pneus (plan_course.PNEUS_USES_PCT)


def deduire_pneus(classe, arret):
    """Pneus changés, d'après le temps immobile : True, False, ou None si l'arrêt ne permet pas de le dire."""
    plein, immobile = arret.get("plein_ajoute_pct"), arret.get("duree_arret_s")
    if not classe_a_energie(classe) or plein is None or not immobile or arret.get("garage") or arret.get("reparation"):
        return None
    reste = immobile - duree_energie(plein)
    if -SANS_PNEUS_MAX_S <= reste <= SANS_PNEUS_MAX_S:
        return False
    return True if AVEC_PNEUS_S[0] <= reste <= AVEC_PNEUS_S[1] else None


def pneus_changes(arret):
    """(True, False ou None ; "vu" si le jeu l'a montré, "calcul" si c'est déduit du temps, None si inconnu)"""
    if arret.get("pneus") is not None:
        return arret["pneus"], "vu"
    d = arret.get("pneus_deduits")
    return d, None if d is None else "calcul"


def _mediane(x):
    x = [v for v in x if v is not None]
    return statistics.median(x) if x else None


def _usure(v):
    """(gomme restante, gomme perdue par tour) d'après ses passages sur la ligne, si le jeu les montre."""
    if not v.usure_vue:
        return None, None
    p = [x for x in v.passages if x.get("usure") is not None][-8:]
    pertes = [a["usure"] - b["usure"] for a, b in zip(p, p[1:]) if b["num"] == a["num"] + 1 and a["usure"] >= b["usure"]]
    return (p[-1]["usure"] if p else None), (sum(pertes) / len(pertes) if len(pertes) >= 3 else None)


def _pneus_au_prochain(v, dans, ensuite, reels):
    """Changera-t-il ses pneus ? Sa gomme d'abord : tiendrait-elle un relais de plus ? Sinon, son habitude."""
    reste, par_tour = _usure(v)
    if reste is not None and par_tour is not None and reste - par_tour * (dans + ensuite) < GOMME_FIN_PCT:
        return True
    faits = [pneus_changes(a)[0] for a in reels]
    if not faits or None in faits[-2:]:
        return None
    if all(faits):
        return True
    return not faits[-1]                    # il double ses pneus : un arrêt sur deux


def _voiture(suivi, l, drapeau, cout):
    """Prévision brute d'une voiture : tours, arrêts restants, temps perdu et moment de l'arrêt."""
    from .muret import conso_voiture
    from .plan_course import _passages
    v = suivi.voitures.get(l["_id"])
    if v is None:
        return {}, None
    reels = [a for a in v.arrets_mesures if not a.get("garage") and a["duree_arret_s"] > 0]
    derniers = [[a.get("rentree", a["tour"] + 1), round(a["duree_arret_s"]), *pneus_changes(a)] for a in reels[-3:]]
    p = {"tot": None, "tour": None, "tard": None, "restants": None, "pneus": None, "sortie": None, "derniers": derniers}
    c, energie = conso_voiture(v), classe_a_energie(l["classe"])
    reste, conso = (l.get("energie_virtuelle_pct"), c.get("conso_ve")) if energie else (l.get("carburant_pct"), c.get("conso_pct"))
    if l.get("aux_stands") or reste is None or not conso:
        return p, None
    f = min(1.0, max(0.0, (l.get("distance_tour_m") or 0) / suivi.longueur))
    en_cours, autonomie, relais = l["tours"] + 1, reste / conso, 100 / conso - MARGE_TOURS
    tour_s = _mediane([t["temps"] for t in list(v.tours)[-8:] if t.get("temps") and not t["stands"]]) or l.get("meilleur_tour_s")
    # Ce qu'il lui restait en rentrant, en tours. Un pilote déjà rentré à sec peut recommencer : l'entrée est avant la ligne.
    marges = [a["reste_avant_pct"] / conso for a in reels if a.get("reste_avant_pct") is not None]
    marges = [m for m in marges if m <= RESTE_MAXI_TOURS]
    tard = max(en_cours, l["tours"] + int(autonomie + f - min([MARGE_TOURS] + [m - 0.05 for m in marges])))
    tot, restants, a_faire = en_cours, None, None
    if drapeau and tour_s and relais > 1:
        a_faire = len(_passages(f, tour_s, autonomie, relais, sum(cout[k] for k in ("voie_s", "fixe_s", "plein_s")), drapeau)) - f
        restants = max(0, math.ceil((a_faire - autonomie) / relais))
        p["restants"] = restants
        if not restants:
            return p, None
        tot = min(tard, max(en_cours, l["tours"] + math.ceil(f + a_faire - restants * relais)))
    vise = tard if not marges else l["tours"] + int(autonomie + f - _mediane(marges) + 0.5)
    tour = min(tard, max(tot, vise))
    dans = tour - l["tours"] - f                               # tours à rouler avant d'entrer
    ensuite = relais if a_faire is None else min(relais, max(0.0, a_faire - dans))
    remis = min(100.0, ensuite * conso) - max(0.0, reste - dans * conso) if restants == 1 else 100 - max(0.0, reste - dans * conso)
    pneus = _pneus_au_prochain(v, dans, ensuite, reels)
    p.update(tot=tot, tour=tour, tard=tard, pneus=pneus)
    perte = cout["voie_s"] + cout["fixe_s"] + cout["plein_s"] * max(0.0, remis) / 100 + (0 if pneus is False else cout["pneus_s"])
    return p, {"dans_s": dans * tour_s, "perte": perte, "tour_s": tour_s} if tour_s else None


def prevoir(suivi):
    """{id de voiture: prévision} pour ma classe, en course seulement.

    tot, tour, tard : tour de rentrée (le tour en cours porte le numéro « tours bouclés + 1 »), dans le compteur de la voiture.
    sortie : sa place dans la classe un tour après sa sortie des stands, si chacun garde l'écart d'aujourd'hui et s'arrête quand on le prévoit."""
    from . import plan_course
    e = suivi.dernier
    moi = next((l for l in e.get("classement", []) if l.get("est_joueur")), None)
    if not moi or not e["session"].get("est_course") or not suivi.longueur:
        return {}
    lignes = [l for l in e["classement"] if l["classe"] == moi["classe"]]
    cout = plan_course.cout_arret(suivi)
    drapeau = None if suivi.drapeau_a_damier else plan_course.fin_leader(suivi) or e["session"].get("temps_restant_s")
    res, quand = {}, {}
    for l in lignes:
        res[l["_id"]], quand[l["_id"]] = _voiture(suivi, l, drapeau, cout)
    # Mon arrêt à moi est déjà calculé, avec bien plus de données : on montre le même partout.
    plan, p = (suivi.analyse().get("strategie_avancee") or {}).get("plan") or {}, res[moi["_id"]]
    if plan.get("arrets") is not None and not plan.get("infaisable") and p:
        a, q = next(iter(plan["arrets"]), None), quand[moi["_id"]]
        p["restants"] = len(plan["arrets"])
        if a is None:
            p.update(tot=None, tour=None, tard=None, pneus=None)
            quand[moi["_id"]] = None
        else:
            if q and p["tour"]:
                q["dans_s"] += (a["tour"] - p["tour"]) * q["dans_s"] / max(0.1, p["tour"] - moi["tours"] - moi["distance_tour_m"] / suivi.longueur)
            p.update(tour=a["tour"], pneus=bool(a["pneus"]), tot=min(p["tot"] or a["tour"], a["tour"]),
                     tard=max(p["tard"] or a["tour"], a["tour"]))
    for l in lignes:
        q = quand[l["_id"]]
        if not q or l.get("statut", "en course") != "en course":
            continue
        place, sur, fin = 1, True, q["dans_s"] + q["perte"] + q["tour_s"]    # vue un tour après sa sortie
        for autre in lignes:
            if autre is l or autre.get("statut", "en course") != "en course":
                continue
            s, tours = ecart(l, autre)                         # > 0 : l'autre est derrière lui
            if s is None:
                if not tours:
                    sur = False
                place += tours < 0
                continue
            qa = quand[autre["_id"]]
            place += s - q["perte"] + (qa["perte"] if qa and qa["dans_s"] < fin else 0) < 0
        res[l["_id"]]["sortie"] = place if sur else None
    return res
