"""
Le PLAN DE COURSE : la suite d'arrêts qui coûte le moins de temps d'ici l'arrivée, recalculée à chaque tour.

L'ancien calcul comparait trois options (maintenant, au plus tôt, au plus tard) avec un plein à chaque fois.
Ici on cherche parmi TOUTES les suites possibles : à chaque passage devant les stands, rester ou s'arrêter,
combien remettre, changer les pneus ou non. C'est une programmation dynamique : on part de l'arrivée et on
remonte tour par tour, en gardant pour chaque situation (autonomie, âge des pneus) le meilleur choix.
Le hasard est compté : un full course yellow peut offrir un arrêt à moitié prix et raccourcir la course d'un tour,
donc rester dehors ou remplir un peu plus garde parfois une chance d'économiser un arrêt.

Tout est mesuré en course (arrêts de toutes les voitures de la classe, conso, usure, FCY déjà vus). Quand une
valeur n'a pas encore été vue, on prend celle des essais (telemetrie/acquis.py), sinon une hypothèse, et `sources` le dit.
Aucune IA : l'ingénieur reçoit la décision et son coût en secondes, il n'a plus qu'à la dire.

Ce que le plan ne sait pas : pluie, trafic à la sortie, trains de pneus restants, bagarre avec un rival précis.
"""

import copy
import math

import numpy as np

from . import arret_precis, stock_pneus, tours as tri, usure
from .arrets import ENERGIE_S, FIXE_S, PNEUS_S, pneus_surs
from .ecarts import classe_a_energie
from .acquis import ECART_USURE, POIDS_USURE_MAX, TOURS_POUR_JUGER, completer
from .memoire_longue import EFFET_CARBURANT_DEFAUT, _estimer_effets, sans_anomalies, tour_mouille

PAS = 0.125                    # l'autonomie est comptée par huitièmes de tour
MARGE_RELAIS = 0.2             # tours gardés en réserve pour rejoindre les stands
MARGE_ARRIVEE = 0.3            # tours gardés en réserve pour l'arrivée
PNEUS_USES_PCT = 40            # gomme restante sous laquelle changer est une évidence
PNEUS_FROIDS_S = tri.SORTIE_DEFAUT_S   # HYPOTHÈSE : ce que coûtent des pneus neufs et froids, tant que rien n'est mesuré (suivi.chauffe_pneus)
DEGRADATION_DEFAUT = 0.05      # HYPOTHÈSE : s par tour d'âge, tant que rien n'est mesuré
USURE_MINI_PCT = 25            # on ne prévoit jamais de descendre sous ce reste de gomme
VOIE_STANDS_DEFAUT_S = 25.0    # HYPOTHÈSE : perte dans la voie des stands, sans l'arrêt
ARRET_DEFAUT = (FIXE_S, ENERGIE_S, PNEUS_S)   # fixe, plein complet, quatre pneus (s) : relevés dans LMU, voir arrets.py
FCY_COUT = 0.42                # sous FCY, une seconde aux stands n'en coûte que 0,42 (les autres sont à 80 km/h)
FCY_COUT_ATTENDU = 0.55        # au moment de décider : il peut finir pendant l'arrêt, qui redevient plus cher
FCY_DUREE_S = 300.0            # HYPOTHÈSE : passé ce temps, il risque de finir d'une seconde à l'autre
FCY_A_PRIORI = (1.0, 3 * 3600.0)   # HYPOTHÈSE de départ : 1 FCY toutes les 3 heures, corrigée par ce qu'on voit
FCY_PART_UTILE = 0.45          # part des FCY pendant lesquels on passe vraiment devant l'entrée des stands
FCY_TOURS_PERDUS = 0.9         # HYPOTHÈSE : un FCY de 4 à 5 minutes supprime environ un tour de course
FCY_RESTE_S = 90.0             # HYPOTHÈSE : temps que le FCY en cours va encore coûter à tout le monde
DERIVE = 0.01                  # le reste (petites fautes, trafic) : un tour de moins tous les 100 tours
ECONOMIE_MAXI = 0.04           # lever le pied : on ne demande jamais plus de 4 % d'économie
PRIX_ECONOMIE_S = 60.0         # HYPOTHÈSE : économiser l'équivalent d'un tour coûte 60 s (0,6 s par tour pour 1 %)
PRIX_RESERVE_S = 20.0          # entamer toute la réserve d'arrivée « vaut » 20 s de risque : moins qu'un arrêt
RISQUE_TOUR_DE_PLUS = 0.15     # à moins de 0,15 tour de la limite, on prévoit le tour de plus
IMPOSSIBLE = 1e5
PRIX_AUCUN_TRAIN_S = 2e4       # plus cher que tout ce que des pneus neufs peuvent rapporter : on ne change plus


def _mediane(x):
    x = sorted(v for v in x if v is not None)
    if not x:
        return None
    n = len(x)
    return x[n // 2] if n % 2 else (x[n // 2 - 1] + x[n // 2]) / 2


# ====================================================================== l'arrivée
def _passages(fraction, tour_s, autonomie, relais, perte, jusqua):
    """Temps (s, à partir de maintenant) des prochains passages sur la ligne, arrêts prévisibles compris."""
    t, reste, passages = 0.0, autonomie, []
    a_faire = 1.0 - fraction
    while not passages or passages[-1] < jusqua:
        t += a_faire * tour_s
        if reste is not None and relais and perte:
            reste -= a_faire
            if reste < 1.0 and t < jusqua - (reste + 0.1) * tour_s:   # il ne peut pas finir sans s'arrêter
                t += perte
                reste = relais
        passages.append(t)
        a_faire = 1.0
        if len(passages) > 2000:
            break
    return passages


def fin_leader(suivi, relais=None, perte=None):
    """Dans combien de secondes le leader passera la ligne une fois le chrono écoulé, ou None (inconnu, ou c'est moi)."""
    from .muret import fiche_rival
    e = suivi.dernier
    chrono, L, fin = e["session"].get("temps_restant_s"), suivi.longueur or 1.0, None
    if chrono is None:
        return None
    tete = next((l for l in e.get("classement", []) if l.get("position") == 1), None)
    if tete and not tete.get("est_joueur"):
        v = suivi.voitures.get(tete["_id"])
        tours = [t["temps"] for t in list(v.tours)[-8:] if not t["stands"] and t.get("temps")] if v else []
        son_tour = _mediane(tours) or tete.get("meilleur_tour_s")
        if son_tour:
            fiche = fiche_rival(suivi, tete)
            fin = _passages(min(1.0, (tete.get("distance_tour_m") or 0) / L), son_tour,
                                   fiche.get("autonomie_tours"), fiche.get("relais_typique_tours") or relais,
                                   fiche.get("perte_stands_s") or perte, chrono)[-1]
    return fin


def fin_de_course(suivi, tour_moyen, autonomie=None, relais=None, perte=None):
    """Tours restants dans une course au temps.

    La course s'arrête quand le LEADER passe la ligne une fois le chrono écoulé ; je termine à mon passage
    suivant. Compter à mon seul rythme se trompe d'un tour dès que je suis loin derrière lui, et oublier les
    arrêts à venir annonce des tours qui n'existeront pas."""
    e = suivi.dernier
    chrono = e["session"].get("temps_restant_s")
    j = e["joueur"]
    if chrono is None or not tour_moyen:
        return None
    L = suivi.longueur or 1.0
    f = min(1.0, max(0.0, (j.get("distance_tour_m") or 0) / L))
    fin_tete = fin_leader(suivi, relais, perte)
    if e.get("drapeaux", {}).get("full_course_yellow"):     # au ralenti, il passera moins de tours
        chrono = max(0.0, chrono - FCY_RESTE_S)
        fin_tete = None if fin_tete is None else max(0.0, fin_tete - FCY_RESTE_S)
    if suivi.drapeau_a_damier:                              # le leader a fini : ce tour est le dernier
        return {"tours_avant_arrivee": 1 - f, "tour_arrivee": j["tours_completes"] + 1,
                "risque_tour_de_plus": False, "avance_sur_drapeau": 0.5}
    drapeau = fin_tete if fin_tete is not None else chrono
    miens = _passages(f, tour_moyen, autonomie, relais, perte, drapeau)
    n = len(miens)
    return {"tours_avant_arrivee": n - f, "tour_arrivee": j["tours_completes"] + n,
            # ma dernière ligne tombe juste après le drapeau : un rien plus vite et il y a un tour de plus
            "risque_tour_de_plus": (miens[-1] - drapeau) / tour_moyen < RISQUE_TOUR_DE_PLUS,
            "avance_sur_drapeau": min(1.0, max(0.0, (miens[-1] - drapeau) / tour_moyen))}


# ====================================================================== ce qu'on mesure
def cout_arret(suivi, avec_main=True):
    """Décompose un arrêt : voie des stands, part fixe, plein complet, pneus (s). Mesuré sur toute la classe.
    avec_main=False : sans ce que le pilote a donné à la main, qui ne doit jamais être rangé comme une mesure."""
    moi = suivi.voitures.get(suivi.dernier["joueur"]["_id"])
    voitures = [v for v in suivi.voitures.values() if moi is None or v.classe == moi.classe]
    lignes, voies = [], []
    for v in voitures:
        for a in v.arrets_mesures:
            if a.get("reparation") or a.get("garage"):     # leur durée ne dit rien des arrêts suivants
                continue
            if a.get("plein_ajoute_pct") is not None and a["pneus"] is not None and 0 < a["duree_arret_s"] < 180:
                lignes.append((1.0, a["plein_ajoute_pct"] / 100, float(bool(a["pneus"])), a["duree_arret_s"]))
        voies += _pertes_voie(suivi, v)
    # Moindres carrés, tirés vers l'hypothèse de départ : quelques arrêts suffisent à corriger, un seul arrêt
    # bizarre ne renverse pas tout.
    appris = suivi.acquis.get("arret") or {}
    a_priori = np.array([appris[k] for k in ("fixe_s", "plein_s", "pneus_s")] if appris else arret_defaut(suivi.dernier))
    poids = np.diag([min(2.0, appris["arrets"] / 3)] * 3 if appris else [0.02, 0.1, 0.1])
    if lignes:
        M = np.array(lignes)
        X, y = M[:, :3], M[:, 3]
        coef = np.linalg.solve(X.T @ X + poids, X.T @ y + poids @ a_priori)
        coef = np.clip(coef, [0.0, 0.0, 0.0], [120.0, 150.0, 60.0])
    else:
        coef = a_priori
    voie = _mediane(voies)
    if voie is None and appris:
        voie = appris.get("voie_s")
    if voie is None and suivi.carte:
        voie = suivi.carte.voie_s()
    main = stock_pneus.regle(suivi) if avec_main else {}
    return {"voie_s": main.get("voie_s") or (VOIE_STANDS_DEFAUT_S if voie is None else voie), "fixe_s": float(coef[0]),
            "plein_s": float(coef[1]), "pneus_s": float(main.get("pneus_s") or coef[2]), "arrets_mesures": len(lignes),
            "froid_s": froid(suivi, avec_main)["cout_s"], "voie_connue": voie is not None, "regle": main,
            "voie_mesuree": bool(voies), "pneus_surs": pneus_surs(moi and moi.classe), "des_essais": bool(appris) and appris.get("voie_s") is not None}


def froid(suivi, avec_main=True):
    """Ce que coûte un train neuf : donné par le pilote, sinon chronométré, sinon supposé (sans « trains »)."""
    dit = stock_pneus.regle(suivi).get("froid_s") if avec_main else None
    return {"cout_s": dit, "regle": True} if dit else suivi.chauffe_pneus() or {"cout_s": PNEUS_FROIDS_S}


def arret_defaut(etat):
    """Un arrêt jamais mesuré : (fixe, plein complet, quatre pneus). Sans énergie virtuelle, le plein dépend du réservoir."""
    capacite = (etat.get("carburant") or {}).get("capacite_l")
    if capacite and not classe_a_energie((etat.get("joueur") or {}).get("classe")):
        return arret_precis.ESSENCE_FIXE_S, arret_precis.ESSENCE_S_PAR_L * capacite, PNEUS_S
    return ARRET_DEFAUT


def _pertes_voie(suivi, v):
    """Perte d'un arrêt moins le temps immobile : ce que coûte la voie des stands. Les tours sous FCY sont exclus.
    Les pneus froids se voient dans les secteurs 2 et 3 du tour de sortie : ils sont comptés à part (froid_s), donc retirés ici."""
    tours = {t["num"]: t for t in v.tours if t.get("temps")}
    normaux = [t["temps"] for t in tours.values() if not t["stands"] and not _sous_fcy(suivi, t)]
    if len(normaux) < 2:
        return []
    ref, res = _mediane(normaux), []
    fins = [sum(t["secteurs"][1:]) for t in tours.values() if not t["stands"] and t.get("secteurs") and all(t["secteurs"])]
    for a in v.arrets_mesures:
        if a.get("garage"):
            continue
        # selon le circuit, l'arrêt est compté dans le tour d'entrée ou dans celui de sortie
        for n in (a["tour"], a["tour"] + 1):
            t1, t2 = tours.get(n), tours.get(n + 1)
            if t1 and t2 and t1["stands"] and t2["stands"] and not _sous_fcy(suivi, t1) and not _sous_fcy(suivi, t2):
                p = t1["temps"] + t2["temps"] - 2 * ref - a["duree_arret_s"]
                if a.get("pneus") and fins and t2.get("secteurs") and all(t2["secteurs"][1:]):
                    p -= min(5.0, max(0.0, sum(t2["secteurs"][1:]) - _mediane(fins)))
                if 0 < p < 90:
                    res.append(p)
                break
    return res


def _sous_fcy(suivi, tour):
    fin = tour.get("fin_et")
    if fin is None:
        return False
    debut = fin - (tour.get("temps") or 0)
    return any(a < fin and (b is None or b > debut) for a, b in suivi.periodes_fcy)


def tours_pneus(suivi):
    """Mes tours propres, avec l'âge des pneus et l'essence à bord : c'est sur eux que se mesure l'usure."""
    tours = [t for t in suivi.tours_joueur if t.get("propre") and t.get("temps") and t.get("age_pneus") is not None]
    # une piste mouillée ou qui sèche change bien plus vite que les pneus : dès qu'il y a des tours au sec, eux seuls comptent
    tours = [t for t in tours if not (t.get("pluie_pct") or 0) > 0 and not tour_mouille(t)] or tours
    lignes = [{"temps": t["temps"], "age": t["age_pneus"], "carbu": t.get("carbu_fin_l"), "session": 0} for t in tours]
    return sans_anomalies(lignes)


def pneus(suivi):
    """LA référence de l'usure : le plan, l'écran et l'IA partent tous de cette pente.
    (s perdues par tour d'âge, s par litre à bord, âge maxi, d'où ça vient : "course", "essais", "toi" ou None)"""
    lignes = tours_pneus(suivi)
    eff = _estimer_effets(lignes) if len(lignes) >= 6 else {}
    n, b = len(lignes), eff.get("degradation")
    k = eff.get("effet_carburant") or EFFET_CARBURANT_DEFAUT
    usures = [max(t["usure_pct"].values()) for t in suivi.tours_joueur[-12:]
              if t.get("usure_pct") and not t["sortie_stands"] and not t["jaune"]]
    connu = suivi.acquis
    usure_essais = max(connu["usure"].values()) if connu.get("usure") else None
    par_tour = _mediane(usures)
    # L'usure en course n'a rien à voir avec celle des essais (autre réglage du serveur) : on oublie les essais.
    comparable = not (usure_essais and len(usures) >= 3 and abs(par_tour / usure_essais - 1) > ECART_USURE)
    depart, poids, source = DEGRADATION_DEFAUT, 8, None
    if connu.get("degradation") is not None and connu["tours"] >= 6 and comparable:
        depart, poids, source = max(0.0, connu["degradation"]), min(POIDS_USURE_MAX, connu["tours"]), "essais"
    dit = (stock_pneus.regle(suivi).get("hyp") or {}).get("usure")
    if source is None and dit is not None and not suivi.piste_mouillee():       # rien de mesuré avant la course : ce que le pilote a donné
        depart, source = dit, "toi"
    if b is None:
        deg = depart
    else:
        # Peu de tours : la pente mesurée est bruitée, on la mélange à celle des essais ou à l'hypothèse de départ.
        deg = (max(0.0, b) * n + depart * poids) / (n + poids)
        source = source if source and n < poids else "course"
    if len(usures) < TOURS_POUR_JUGER:
        par_tour = completer(usures, usure_essais, ECART_USURE)[0]
    age_maxi = int((100 - USURE_MINI_PCT) / par_tour) if par_tour else 40
    return deg, k, max(8, min(80, age_maxi)), source


def age_vu(suivi):
    """Le plus vieux âge de pneus vraiment roulé dans cette session."""
    return max((l["age"] for l in tours_pneus(suivi)), default=0)


def chance_fcy(suivi, tour_s):
    """À chaque tour : (chance d'arriver devant les stands pendant un FCY, chance que la course perde un tour)."""
    ecoule = max(0.0, (suivi.dernier_et or 0.0) - (suivi.debut_et or 0.0))
    k0, t0 = FCY_A_PRIORI
    par_s = (k0 + len(suivi.periodes_fcy)) / (t0 + ecoule)
    return min(0.25, par_s * tour_s * FCY_PART_UTILE), min(0.3, par_s * tour_s * FCY_TOURS_PERDUS + DERIVE)


def cout_sous_fcy(suivi):
    """Part du prix normal d'un arrêt décidé maintenant : plus le FCY est vieux, plus il risque de finir avant."""
    age = (suivi.dernier_et or 0.0) - suivi.periodes_fcy[-1][0] if suivi.periodes_fcy else 0.0
    return FCY_COUT + (1.0 - FCY_COUT) * min(0.8, 0.2 + 0.6 * max(0.0, age) / FCY_DUREE_S)


def chances_tours(avance, restant):
    """Chances que la course fasse (un tour de moins, le compte prévu, un tour de plus).

    avance : de combien (en tours) ma dernière ligne tombe après le drapeau. L'incertitude grandit avec la
    distance qui reste : environ 0,15 tour, plus deux centièmes par tour (erreurs constatées)."""
    if restant <= 1.0:               # dernier tour : le compte ne bouge plus
        return 0.0, 1.0, 0.0
    ecart = 0.15 + 0.02 * max(0.0, restant)
    queue = lambda x: 0.5 * math.erfc(x / ecart / math.sqrt(2))
    plus, moins = queue(avance), queue(1.0 - avance)
    return moins, max(0.0, 1.0 - moins - plus), plus


# ====================================================================== la recherche
def optimiser(tours_restants, autonomie, relais, age, arret, deg, k_tour, age_maxi, p_fcy, fcy=None,
              p_tour_perdu=0.0, chances=(0.0, 1.0, 0.0), trains=None, rarete=0.0, vu=None):
    """Meilleure décision MAINTENANT (juste avant l'entrée des stands), et ce que coûte l'autre choix.

    tours_restants : jusqu'au drapeau, depuis ici ; autonomie et relais en tours ; k_tour : s perdues par tour
    pour chaque tour d'essence à bord ; fcy : part du prix normal d'un arrêt maintenant (None : drapeau vert).
    vu : plus vieux pneus roulés ; au-delà, la perte s'aplatit (usure.perte). None : une droite sans fin.
    trains : trains de pneus encore disponibles (None : pas de limite connue). rarete : prix d'un train quand il en manque.
    Renvoie {box, cout_s, avantage_s, remettre_tours, plein, pneus, arrets}."""
    if trains is not None:
        return _avec_stock(trains, rarete, (tours_restants, autonomie, relais, age, arret, deg, k_tour, age_maxi, p_fcy, fcy, p_tour_perdu, chances), vu)
    nE = int(relais / PAS) + 1
    m = max(0, int(math.floor(tours_restants)))          # passages devant les stands encore à venir
    phi = tours_restants - m                              # bout de tour entre ici et la ligne
    nA = max(age_maxi, age + 1) + 2
    E = np.arange(nE) * PAS
    A = np.arange(nA)
    un = int(round(1 / PAS))
    roule = _perte(A, deg, vu)[None, :] + k_tour * E[:, None]
    roule = roule + np.where(A[None, :] >= age_maxi, 30.0, 0.0)   # pneus au bout : très cher
    fixe, plein = arret["voie_s"] + arret["fixe_s"], arret["plein_s"] / max(relais, 1.0)
    gomme = arret["pneus_s"] + arret.get("froid_s", PNEUS_FROIDS_S) + rarete

    # Ce qu'il manque en fin de relais peut se gagner en levant le pied AVANT, dans la limite de 4 %.
    # Dans le relais en cours, il ne reste que l'autonomie actuelle pour le faire.
    def dette_maxi(k):
        return ECONOMIE_MAXI * (autonomie if m - k <= autonomie + 1 else relais)

    def finir(k):
        """Rouler jusqu'au drapeau sans s'arrêter : gratuit, ou au prix d'une économie, ou sur la réserve."""
        manque = phi + MARGE_ARRIVEE - E
        reserve = np.where(E >= phi, PRIX_RESERVE_S * np.clip(manque / MARGE_ARRIVEE, 0.0, 1.0), IMPOSSIBLE)
        eco = np.where(manque <= dette_maxi(k), PRIX_ECONOMIE_S * np.maximum(0.0, manque), IMPOSSIBLE)
        return np.minimum(reserve, eco)[:, None] * np.ones((1, nA))
    couches, V, V_moins = [], None, None                  # V_moins : la même situation avec un tour de moins à faire
    for k in range(m + 2):          # un tour de plus que prévu, au cas où
        if k == 0:
            C = finir(k)
        else:
            W = V if V_moins is None else (1 - p_tour_perdu) * V + p_tour_perdu * V_moins
            futur = np.full((nE, nA), IMPOSSIBLE)
            futur[un:, :-1] = W[:-un, 1:]
            futur[un:, -1] = W[:-un, -1]
            C = roule + futur
            manque = 1 + MARGE_RELAIS - E
            eco = (manque > 0) & (manque <= dette_maxi(k))
            ici = int(round(MARGE_RELAIS / PAS))
            apres = np.append(W[ici, 1:], W[ici, -1])
            C[manque > 0, :] = IMPOSSIBLE
            C[eco, :] = roule[eco, :] + PRIX_ECONOMIE_S * manque[eco, None] + apres[None, :]
            tendu = (manque > 0) & (E >= 1.0)            # ou entamer la réserve, sans économiser
            C[tendu, :] = np.minimum(C[tendu, :], roule[tendu, :] + futur[tendu, :]
                                     + PRIX_RESERVE_S * manque[tendu, None] / MARGE_RELAIS)
        V_moins = V
        V, choix = _etape(C, E, fixe, plein, gomme, p_fcy)
        couches.append((C, choix))
    # Le nombre de tours n'est pas sûr : on pèse chaque choix sur un tour de moins, le compte prévu, un de plus.
    C = sum(p * couches[max(0, m + d)][0] for p, d in zip(chances, (-1, 0, 1)) if p > 0)
    e0 = min(nE - 1, max(0, int(math.floor(autonomie / PAS + 1e-6))))
    a0 = min(nA - 1, int(age))
    cout = 1.0 if fcy is None else fcy
    rester = float(C[e0, a0])
    options = []
    for change, col in ((True, 0), (False, a0)):
        total = C[e0:, col] + cout * plein * (E[e0:] - E[e0])
        i = int(np.argmin(total))
        options.append((float(total[i]) + cout * (fixe + (gomme if change else 0.0)), change, e0 + i))
    stop, change, cible = min(options)
    box = stop < rester
    # Déroulé du plan si tout se passe normalement (sans FCY) : (dans combien de tours, remettre, pneus)
    plan, e, a, force = [], e0, a0, (box, cible, change)
    dette, longueur = 0.0, 0                             # économie à faire sur le relais en cours
    for k in range(m, -1, -1):
        s, c, ch = force if k == m else tuple(x[e, a] for x in couches[k][1])
        if s:
            C = couches[k][0]
            garde, neufs = (float(np.min(C[e:, col] + plein * (E[e:] - E[e]))) for col in (a, 0))
            ecart = neufs + gomme - garde
            plan.append({"dans_tours": m - k, "remettre_tours": round((int(c) - e) * PAS, 2),
                         "plein": int(c) >= nE - 1, "pneus": bool(ch),
                         # ce que changer les pneus à cet arrêt coûte (+) ou rapporte (-) d'ici l'arrivée
                         "pneus_ecart_s": round(ecart, 1) if abs(ecart) < IMPOSSIBLE / 2 else None})
            e, a = int(c), 0 if ch else a
        besoin = (1 + MARGE_RELAIS) if k else phi
        manque = besoin - E[e]
        if len(plan) == (1 if box else 0):
            longueur += 1
            if manque > 1e-9 and not s:
                dette = max(dette, manque)
        e, a = max(int(round(MARGE_RELAIS / PAS)) if manque > 0 else 0, e - un), min(nA - 1, a + 1)
    economie = min(100 * ECONOMIE_MAXI, 100 * dette / max(1, longueur))
    return {"box": bool(box), "cout_s": round(min(rester, stop), 2), "avantage_s": round(min(999.0, abs(rester - stop)), 1),
            "economie_pct": round(economie, 1),
            "obligatoire": rester >= IMPOSSIBLE / 2, "remettre_tours": round(max(0.0, cible * PAS - autonomie), 2),
            "plein": cible >= nE - 1, "pneus": bool(change), "arrets": plan,
            # les deux choix chiffrés, même celui qu'on ne retient pas (telemetrie/force_majeure.py)
            "rester_s": rester, "arret_s": stop,
            "arret": {"dans_tours": 0, "remettre_tours": round(max(0.0, cible * PAS - autonomie), 2),
                      "plein": cible >= nE - 1, "pneus": bool(change)},
            "infaisable": min(rester, stop) >= IMPOSSIBLE / 2}


def _avec_stock(trains, depart, args, vu=None):
    """Le meilleur plan qui ne monte pas plus de trains qu'il n'en reste. On donne un prix aux pneus et on cherche le plus petit qui
    suffise : les trains vont alors là où ils rapportent le plus. depart : le prix du calcul d'avant, pour en refaire moins."""
    def essai(prix):
        r = optimiser(*args, rarete=prix, vu=vu)
        n = sum(a["pneus"] for a in r["arrets"])
        r.update(rarete_s=round(prix, 1), trains_prevus=n, pneus_limites=prix > 0, cout_s=round(r["cout_s"] - prix * n, 2))
        return r
    if trains == 0:
        return essai(PRIX_AUCUN_TRAIN_S)
    if depart > 0:
        r = essai(depart)
        if r["trains_prevus"] == trains:        # le stock est juste employé : aucun autre plan ne fait mieux
            return r
        if r["trains_prevus"] < trains and essai(0.8 * depart)["trains_prevus"] > trains:
            return _reste_du_stock(r, trains, args, vu)      # un prix à peine plus bas dépasserait déjà : le stock ne tombe pas juste
    bon = essai(0.0)
    if bon["trains_prevus"] <= trains:
        return bon
    bas, haut, bon = 0.0, max(30.0, depart), None
    while bon is None:
        x = essai(min(haut, PRIX_AUCUN_TRAIN_S))
        if x["trains_prevus"] <= trains or haut >= PRIX_AUCUN_TRAIN_S:
            bon = x
        else:
            bas, haut = haut, haut * 4
    for _ in range(6):                          # en rendre un peu, sans dépasser le stock
        if bon["trains_prevus"] == trains or haut - bas <= 2:
            break
        x = essai((bas + haut) / 2)
        if x["trains_prevus"] <= trains:
            haut, bon = (bas + haut) / 2, x
        else:
            bas = (bas + haut) / 2
    return _reste_du_stock(bon, trains, args, vu)


def _perte(age, deg, vu):
    return deg * age if vu is None else usure.perte(age, deg, vu)


def _reste_du_stock(r, trains, args, vu=None):
    """Le prix par train laisse parfois un train inutilisé (à un prix il en manque, juste au-dessus il en reste). Les arrêts
    ne bougent plus : on cherche seulement auxquels monter les trains, tous comptés."""
    restant, _, _, age, arret, deg, _, age_maxi, *_ = args
    tours = [a["dans_tours"] for a in r["arrets"]] + [int(restant)]
    prix = arret["pneus_s"] + arret.get("froid_s", PNEUS_FROIDS_S)

    cumul = np.concatenate([[0.0], np.cumsum(_perte(np.arange(int(age) + int(restant) + 3), deg, vu))])

    def use(age0, n):
        fin = age0 + n
        return float(cumul[int(fin)] - cumul[int(age0)]) + 30.0 * max(0, fin - max(age0, age_maxi))
    # plans[i] : le meilleur plan dont le dernier train monté l'est à l'arrêt i (-1 : celui d'aujourd'hui), par nombre de trains
    plans = {-1: (0.0, ())}
    finir = lambda i, c: c + (use(age, tours[-1]) if i < 0 else use(0, tours[-1] - tours[i]))
    choix = [(finir(-1, 0.0), ())]
    for _ in range(trains):
        plans = {k: min((c + prix + (use(age, tours[k]) if i < 0 else use(0, tours[k] - tours[i])), l + (k,)) for i, (c, l) in plans.items() if i < k)
                 for k in range(len(tours) - 1) if any(i < k for i in plans)}
        choix += [(finir(i, c), l) for i, (c, l) in plans.items()]
    avant, dernier, t = 0.0, None, tuple(i for i, a in enumerate(r["arrets"]) if a["pneus"])
    for k in t:
        avant += prix + (use(age, tours[k]) if dernier is None else use(0, tours[k] - tours[dernier]))
        dernier = k
    avant = finir(-1 if dernier is None else dernier, avant)
    mieux, l = min(choix)
    if avant - mieux < 1.0:
        return r
    for i, a in enumerate(r["arrets"]):
        if a["pneus"] != (i in l):
            a["pneus"], a["pneus_ecart_s"] = i in l, None
    if r["box"]:
        r["pneus"] = r["arret"]["pneus"] = r["arrets"][0]["pneus"]
    return {**r, "trains_prevus": len(l), "cout_s": round(r["cout_s"] - avant + mieux, 2)}


def _etape(C, E, fixe, plein, gomme, p_fcy):
    """Une couche : valeur attendue de chaque situation, et le choix sous drapeau vert."""
    nE, nA = C.shape
    valeurs, choix = [], None
    for cout in (1.0, FCY_COUT_ATTENDU):
        T = C + cout * plein * E[:, None]
        # meilleur niveau de remplissage au-dessus de l'autonomie actuelle : minimum cumulé depuis le haut
        mini = np.minimum.accumulate(T[::-1], axis=0)[::-1]
        garder = mini - cout * plein * E[:, None] + cout * fixe
        neufs = garder[:, :1] + cout * gomme
        S = np.minimum(garder, neufs)
        valeurs.append(np.minimum(C, S))
        if cout == 1.0:
            change = neufs < garder
            egal = T[::-1] <= mini[::-1]
            ou = np.where(egal, np.arange(nE)[:, None], 0)
            cible = (nE - 1) - np.maximum.accumulate(ou, axis=0)[::-1]
            choix = (S < C, np.where(change, cible[:, :1], cible), change & np.ones((nE, nA), bool))
    return (1 - p_fcy) * valeurs[0] + p_fcy * valeurs[1], choix


# ====================================================================== pour l'appli
def analyse(suivi):
    """La décision du moment et le plan jusqu'à l'arrivée, ou {} s'il manque une donnée indispensable."""
    if "plan" in suivi._memo:
        return suivi._memo["plan"]
    suivi._memo["plan"] = res = _analyse(suivi)
    return res


def _optimiser_garde(suivi, args, vu=None):
    """optimiser(), refait au plus toutes les 10 s tant que rien n'a bougé : sur 8 h d'Indianapolis (330 tours) un calcul
    prend près de 0,3 s, et la page le redemande plusieurs fois par seconde."""
    restant, autonomie, relais, age, arret, deg, k_tour, age_maxi, _, fcy, *_ = args
    s = stock_pneus.stock(suivi)
    trains = None if suivi.piste_mouillee() else s["trains"]         # pneus pluie : hors du compte
    fixes = (age, dict(arret), age_maxi, fcy is None, suivi.dernier["joueur"]["tours_completes"], trains)
    mesures, et = (restant, autonomie, relais, deg, k_tour), suivi.dernier_et or 0.0
    g = getattr(suivi, "_plan_garde", None)
    if not (g and 0 <= et - g[0] < 10 and g[1] == fixes
            and all(abs(x - y) <= ecart for x, y, ecart in zip(mesures, g[2], (0.1, 0.1, 0.1, 0.005, 0.005)))):
        g = suivi._plan_garde = (et, fixes, mesures, optimiser(*args, trains=trains, vu=vu, rarete=g[3].get("rarete_s", 0.0) if g else 0.0))
    return copy.deepcopy(g[3])          # l'appelant complète le résultat


def _analyse(suivi):
    e = suivi.dernier
    j = e.get("joueur")
    if not j or not e["session"].get("est_course") or j.get("aux_stands"):
        return {}
    st, cb = suivi.analyse_strategie(), suivi.analyse_carburant()
    restant, relais = st.get("tours_avant_arrivee"), st.get("tours_par_relais_plein")
    tour_s = suivi.rythme_prevu()
    autonomie = suivi.autonomie_precise()
    if restant is None or not relais or relais < 2 or not tour_s or autonomie is None or cb.get("estimation_provisoire"):
        return {}
    f = cb["fraction_tour"]
    # On se place au prochain passage devant les stands, en fin de tour.
    avant_entree = max(0.0, 0.95 - f)
    restant_ici = restant - avant_entree
    deg, k_l, age_maxi, source_pneus = pneus(suivi)
    vu = age_vu(suivi)
    arret = cout_arret(suivi)
    age = max(0, j["tours_completes"] - suivi.tour_debut_pneus)
    fcy = bool(e.get("drapeaux", {}).get("full_course_yellow"))
    p_fcy, p_tour = chance_fcy(suivi, tour_s)
    r = _optimiser_garde(suivi, (restant_ici, max(0.0, autonomie - avant_entree), relais, age, arret, deg,
                                 k_l * (cb.get("conso_moy") or 0), age_maxi, p_fcy, cout_sous_fcy(suivi) if fcy else None, p_tour,
                                 chances_tours(st.get("avance_sur_drapeau", 0.5), restant) if st.get("base_fin") == "temps" else (0, 1, 0)), vu)
    trains = None if suivi.piste_mouillee() else stock_pneus.stock(suivi)["trains"]
    r["trains"] = trains
    tour = j["tours_completes"] + 1
    r["tour"] = tour
    r["fcy"] = fcy
    _niveaux(r["arrets"], cb, tour, f)
    _niveaux([r["arret"]], cb, tour, f)
    for a in r["arrets"][:1] + [r["arret"]]:
        # quand les trains sont comptés, c'est leur répartition sur la course qui décide, pas l'évidence du moment
        a["pneus_uses"] = not r.get("pneus_limites") and pneus_uses(suivi, a, restant_ici, relais)
        a["pneus"] = bool(a["pneus"] or a["pneus_uses"])
    for a in r["arrets"] + [r["arret"]]:
        arret_precis.completer(a, suivi, cb)
    r["cout_arret"] = arret
    suivi.arret_prevu = (j["tours_completes"], r["arret"])      # il demandera peut-être dans la voie des stands
    r["degradation_s_par_tour"] = round(deg, 3)
    r["sources"] = {"arret": arret["arrets_mesures"] > 0 and arret["voie_mesuree"], "pneus": source_pneus == "course"}
    r["des_essais"] = {"arret": arret["des_essais"], "pneus": source_pneus == "essais",
                       "conso": bool(cb.get("conso_des_essais"))}
    return r


def pneus_uses(suivi, a, restant, relais):
    """Le changement saute aux yeux (règle du pilote, 26 déc. 2026) : un pneu à 40 % ou moins en arrivant au stand,
    et encore plus d'un tiers de relais à faire après."""
    if restant - a["dans_tours"] <= relais / 3:
        return False
    roues = (suivi.analyse_pneus().get("roues") or {}).values()
    restes = [r["usure_restante"] - (r.get("usure_par_tour") or 0) * a["dans_tours"]
              for r in roues if r.get("usure_restante") is not None]
    return bool(restes) and min(restes) <= PNEUS_USES_PCT


ENTREES = {"niveau_energie_pct": "energie_entree_pct", "niveau_essence_l": "essence_entree_l"}   # ce qu'il reste en arrivant


def _niveaux(arrets, cb, tour, f):
    """Dans LMU le menu des stands demande un NIVEAU à atteindre, pas une quantité à ajouter : on suit donc la
    jauge jusqu'à chaque arrêt. (reste à mon arrivée au stand, conso par tour, maximum, clé, tour du dernier point)"""
    jauges = [["niveau_energie_pct", cb.get("ve_pct"), cb.get("conso_ve_moy"), 100.0],
              ["niveau_essence_l", cb.get("litres"), cb.get("conso_moy"), cb.get("capacite_l")]]
    dernier = tour - 1 + f
    for a in arrets:
        a["tour"] = tour + a["dans_tours"]
        for g in jauges:
            cle, reste, conso, maxi = g
            if reste is None or not conso:
                continue
            arrivee = max(0.0, reste - conso * max(0.0, a["tour"] - dernier))
            a[ENTREES[cle]] = round(arrivee, 1)
            niveau = maxi if a.get("plein") and maxi else arrivee + a["remettre_tours"] * conso
            a[cle] = min(math.ceil(niveau), int(maxi)) if maxi else math.ceil(niveau)
            g[1] = niveau
        dernier = a["tour"]
        a["essence_l"] = round(a["remettre_tours"] * cb["conso_moy"], 1) if cb.get("conso_moy") else None
        a["energie_pct"] = round(a["remettre_tours"] * cb["conso_ve_moy"]) if cb.get("conso_ve_moy") else None


def fiche_arret(suivi):
    """Le prochain arrêt en détail (arret_precis.fiche), ou None. Le même pour l'écran et pour l'ingénieur."""
    if "fiche_arret" not in suivi._memo:
        try:
            p = analyse(suivi)
            suivi._memo["fiche_arret"] = None if p.get("infaisable") else arret_precis.fiche(
                suivi, p, cout_arret(suivi), froid(suivi))
        except (KeyError, TypeError, ZeroDivisionError):      # une donnée manque : mieux vaut rien qu'un chiffre faux
            suivi._memo["fiche_arret"] = None
    return suivi._memo["fiche_arret"]


# ====================================================================== en mots
AVANTAGE_MINI_S = 3.0          # en dessous, l'écart est dans le bruit des mesures : on ne le chiffre pas


def reglages(a, cb, essence=True, energie=True):
    """« Énergie 82 pour cent, ratio 1,19 » (ou « essence 72 litres » si le menu demande des litres) : ce qu'on règle, ou None."""
    e, l = a.get("niveau_energie_pct"), a.get("niveau_essence_l")
    if cb.get("energie_inconnue"):
        return None
    if a.get("plein") and e and l and cb.get("conso_moy") and cb.get("conso_ve_moy"):
        # L'énergie finit le relais : l'essence qui dure autant (plus un demi-tour) suffit, le reste n'est que du poids
        l = min(l, math.ceil(cb["conso_moy"] * (e / cb["conso_ve_moy"] + 0.5)))
    if a.get("ratio"):
        r = f"ratio {a['ratio']:.2f}".replace(".", ",") + ("" if energie else f", soit {a['litres_ratio']:.0f} litres")   # « combien d'essence ? »
        return ", ".join(([f"énergie {e} pour cent"] if e and energie else []) + ([r] if essence else [])) or None
    dit = ([f"énergie {e} pour cent"] if e and energie else []) + ([f"essence {l} litres"] if l and essence else [])
    if not dit or (essence and not l):
        return None
    return ", ".join(dit)


def quoi_faire(a):
    """« plein, pneus neufs » / « règle l'énergie à 82 pour cent, garde les pneus » pour un arrêt du plan.
    Le chiffre est celui à afficher dans le menu des stands (niveau visé), jamais la quantité à ajouter."""
    if a.get("plein"):
        quantite = "plein"
    elif a.get("niveau_energie_pct"):
        quantite = "plein" if a["niveau_energie_pct"] >= 100 else f"règle l'énergie à {a['niveau_energie_pct']} pour cent"
    elif a.get("niveau_essence_l"):
        quantite = f"règle l'essence à {a['niveau_essence_l']} litres"
    else:
        quantite = "plein"
    return quantite + (", pneus neufs" if a["pneus"] else ", garde les pneus")


def lignes(p):
    """Le plan pour le tableau de bord de l'IA."""
    if not p or p.get("infaisable"):
        return []
    res = []
    a = p["arrets"]
    if p["box"]:
        res.append(f"DÉCISION : BOX À LA FIN DE CE TOUR (tour {p['tour']}), {quoi_faire(a[0])}"
                   + ("" if p["obligatoire"] or p["avantage_s"] < AVANTAGE_MINI_S else f" ; rester dehors coûterait environ {p['avantage_s']:.0f} s"))
    elif not a:
        res.append("DÉCISION : plus d'arrêt, aller au bout")
    else:
        res.append(f"DÉCISION : RESTER DEHORS, prochain arrêt à la fin du tour {a[0]['tour']}, {quoi_faire(a[0])}"
                   + (f" ; s'arrêter maintenant coûterait environ {p['avantage_s']:.0f} s"
                      if not p["box"] and p["avantage_s"] >= AVANTAGE_MINI_S and p["avantage_s"] < 999 else ""))
    if p.get("economie_pct", 0) >= 0.5:
        res.append(f"lever le pied : {p['economie_pct']:.1f} % d'économie jusqu'à la fin du relais pour tenir ce plan")
    if len(a) > 1:
        res.append("arrêts suivants : " + " ; ".join(f"tour {x['tour']}, {quoi_faire(x)}" for x in a[1:4])
                   + (f" ; puis {len(a) - 4} autre(s)" if len(a) > 4 else ""))
    if p.get("pneus_limites"):
        n = sum(x["pneus"] for x in a)
        res.append(f"PNEUS LIMITÉS : {p['trains']} train(s) neuf(s) pour {len(a)} arrêt(s), donc ne pas changer à chaque arrêt ; ce plan en monte {n}, "
                   "là où ils rapportent le plus")
    noms = {"conso": "la conso", "arret": "la durée des arrêts", "pneus": "l'usure des pneus"}
    essais = p.get("des_essais") or {}
    appris = [t for k, t in noms.items() if essais.get(k) and not p["sources"].get(k)]
    inconnus = [t for k, t in noms.items() if not p["sources"].get(k, True) and not essais.get(k)]
    if appris:
        res.append("connu par ses essais, la course n'a pas encore tout mesuré : " + ", ".join(appris))
    if inconnus:
        res.append("plan provisoire : " + " et ".join(inconnus) + " pas encore mesurée en course")
    return res
