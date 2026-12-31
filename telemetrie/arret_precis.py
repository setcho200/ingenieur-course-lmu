"""
Ce qu'on met dans la voiture à un arrêt, et ce que l'arrêt coûte, à la seconde près.

LE RATIO. Dans le menu des stands de LMU on règle l'énergie (un niveau, en %) et le « fuel ratio ». L'essence s'en déduit :
niveau d'essence = énergie × ratio. Vérifié sur les huit réglages différents des enregistrements du 30 et du 31 décembre 2026 (51 % et 1,19 donnent
60,69 L ; 61 % et 1,19 donnent 72,59 L). Trop bas : l'essence finit avant l'énergie. Trop haut : des litres portés pour rien. Le bon ratio est
celui que la voiture brûle vraiment, plus une petite réserve, arrondi au centième au-dessus.

LA DURÉE. Estimation d'arrêt du jeu, relevée sur 257 points le 31 décembre 2026 (Huracán LMGT3) : l'essence prend 2,0 s + 0,294 s par litre,
l'énergie 0,400 s par %, les deux EN MÊME TEMPS (le jeu garde la plus longue). Les pneus et la réparation s'ajoutent ensuite :
un pneu 4,5 s, mesuré ; quatre pneus 12 s, d'après deux guides, pas encore mesuré.

LA RÉPARATION. Le jeu ne donne qu'un total. Relevé le 30 décembre : carrosserie seule 30,0 s (aéro à 8 comme à 18 %, suspension à 7 % ou moins) ;
avec une suspension à 24 % : 43,7 s ; à 25 % : 45,3 s. La carrosserie coûte donc 30 s d'un bloc et le reste revient à la suspension.
"""

import math

from .ecarts import classe_a_energie

ESSENCE_FIXE_S = 2.0
ESSENCE_S_PAR_L = 0.294
ENERGIE_S_PAR_PCT = 0.400
RATIO_USUEL = 1.18             # celui de sa Huracán au sec : sert seulement à estimer la durée quand le ratio est inconnu
PNEU_S = {0: 0.0, 1: 4.5, 2: 5.0, 3: 12.0, 4: 12.0}
CARROSSERIE_S = 30.0
SUSPENSION_S = 15.0            # estimation (mesuré : 13,7 et 15,3 s vers 25 % de dégâts), quand le jeu ne donne pas le total
SUSPENSION_GRATUITE_PCT = 7    # vue à 7 % sans une seconde de plus
RESERVE_L = 0.5                # essence gardée quand l'énergie arrive à zéro
MARGE_TOURS = 0.3              # énergie gardée au stand, en tours : à zéro, la pénalité est un stop-and-go
PAS_RATIO = 0.01
DUREES = {"energie_s": ENERGIE_S_PAR_PCT, "essence_fixe": ESSENCE_FIXE_S, "essence_s": ESSENCE_S_PAR_L, "ratio": RATIO_USUEL,   # pour la page
          "marge": MARGE_TOURS, "reserve": RESERVE_L, "carrosserie": CARROSSERIE_S, "suspension": SUSPENSION_S}


def duree_ravitaillement(energie_pct, litres):
    """Secondes pour remettre cette énergie et ces litres : les deux se font ensemble."""
    e, l = max(0.0, energie_pct or 0.0), max(0.0, litres or 0.0)
    return max(ENERGIE_S_PAR_PCT * e, ESSENCE_FIXE_S + ESSENCE_S_PAR_L * l if l > 0.05 else 0.0)


def duree_energie(energie_pct, ratio=RATIO_USUEL):
    """La même, quand on ne connaît que l'énergie remise (les rivaux)."""
    return duree_ravitaillement(energie_pct, (energie_pct or 0.0) * ratio)


def ratio_a_mettre(ratio_consomme, energie_pct, capacite_l=None):
    """{ratio, litres, consomme, limite} pour repartir avec cette énergie. limite : le réservoir est trop petit, l'essence
    finira avant l'énergie. None si le ratio brûlé n'est pas encore mesuré."""
    if not ratio_consomme or not energie_pct:
        return None
    voulu = ratio_consomme + RESERVE_L / energie_pct
    ratio = math.ceil(voulu / PAS_RATIO - 1e-6) * PAS_RATIO
    limite = False
    if capacite_l and ratio * energie_pct > capacite_l + 1e-6:
        ratio = math.floor(capacite_l / energie_pct / PAS_RATIO + 1e-6) * PAS_RATIO
        limite = ratio < ratio_consomme
    return {"ratio": round(ratio, 2), "litres": round(ratio * energie_pct, 1), "consomme": round(ratio_consomme, 3), "limite": limite}


def menu_a_ratio(etat):
    """Le menu des stands demande-t-il un ratio plutôt que des litres ? Le menu lu fait foi, sinon la classe de la voiture."""
    menu = (etat.get("carburant") or {}).get("menu_stands") or {}
    if menu:
        return any("ratio" in str(k).lower() for k in menu)
    return classe_a_energie((etat.get("joueur") or {}).get("classe")) and (etat.get("carburant") or {}).get("energie_virtuelle_pct") is not None


def energie_a_avoir(tours, conso):
    """Niveau (%) pour rouler tant de tours et revenir avec la marge."""
    return min(100, math.ceil((tours + MARGE_TOURS) * conso - 1e-6))


def seuil_de_rentree(conso):
    """Sur la ligne avec moins que ça : il faut rentrer à la fin du tour qui commence, le suivant ne passe plus."""
    return round((2 + MARGE_TOURS) * conso, 1)


# ====================================================================== réparer, pièce par pièce
def reparations(degats, tours_restants=None, perte_par_tour=None):
    """Les pièces abîmées : [{piece, duree_s, sur, seuil_s, verdict}].

    sur : durée donnée par le jeu ou mesurée (sinon estimée). seuil_s : perte par tour à partir de laquelle la réparer rapporte.
    Le chrono ne dit pas quelle pièce coûte quoi : avec une seule pièce à payer on tranche, avec deux on tranche pour l'ensemble."""
    d = degats or {}
    carrosserie = d.get("carrosserie") or {}
    tombees = any(carrosserie.values()) if isinstance(carrosserie, dict) else any(carrosserie)
    aero = d.get("aero_degats_pct") or 0
    susp = max([x for x in d.get("suspension_degats_pct") or [] if x is not None], default=0)
    total = d.get("reparation_estimee_s") or 0          # 0 : rien à réparer, ou « Ne pas réparer » choisi dans le menu
    pieces = []
    if aero > 0 or tombees:
        pieces.append({"piece": "Carrosserie et aéro", "degat": f"{aero} %" if aero else "touchée", "duree_s": CARROSSERIE_S,
                       "sur": total >= CARROSSERIE_S - 0.5})
    if susp > 0:
        reste = total - (CARROSSERIE_S if pieces else 0.0)
        gratuite = susp <= SUSPENSION_GRATUITE_PCT
        connue = total > 0 and reste >= -0.5
        pieces.append({"piece": "Suspension", "degat": f"{susp} %", "sur": connue or gratuite,
                       "duree_s": round(max(0.0, reste), 1) if connue else 0.0 if gratuite else SUSPENSION_S})
    payantes = [p for p in pieces if p["duree_s"] > 0.5]
    somme = sum(p["duree_s"] for p in payantes)
    for p in pieces:
        p["seuil_s"] = round(p["duree_s"] / tours_restants, 2) if tours_restants and tours_restants >= 1 else None
        if p not in payantes:
            p["verdict"] = "gratuit"
        elif perte_par_tour is None or not tours_restants:
            p["verdict"] = "à mesurer"
        else:
            p["verdict"] = "réparer" if perte_par_tour * tours_restants > somme else "laisser"
    return pieces


# ====================================================================== le prochain arrêt, prêt à afficher
def fiche(suivi, plan, cout, froid):
    """Tout ce que l'équipe doit savoir sur le prochain arrêt, ou None. En essais : l'arrêt si on rentrait à la fin de ce tour."""
    e = suivi.dernier
    j, cb = e["joueur"], suivi.analyse_carburant()
    st = suivi.analyse_strategie()
    course = bool(e["session"].get("est_course"))
    a = next(iter((plan or {}).get("arrets") or []), None)
    if course and a is None:
        return None
    energie, conso = cb.get("ve_pct") is not None, cb.get("conso_ve_moy")
    a_ratio = menu_a_ratio(e)
    if a is None:
        if not (conso if energie else cb.get("conso_moy")):
            return None
        reste = lambda x, c: None if x is None or not c else max(0.0, x - c * max(0.0, 1 - cb["fraction_tour"]))
        a = {"dans_tours": 0, "tour": j["tours_completes"] + 1, "pneus": True, "plein": True,
             "energie_entree_pct": reste(cb.get("ve_pct"), conso), "essence_entree_l": reste(cb.get("litres"), cb.get("conso_moy")),
             "niveau_energie_pct": 100 if energie else None, "niveau_essence_l": cb.get("capacite_l")}
        completer(a, suivi, cb)
    n_e, n_l = a.get("niveau_energie_pct"), a.get("litres_ratio") if a_ratio and a.get("litres_ratio") else a.get("niveau_essence_l")
    e0, l0 = a.get("energie_entree_pct"), a.get("essence_entree_l")
    ajout_e = None if not energie or n_e is None or e0 is None else max(0.0, n_e - e0)
    ajout_l = None if n_l is None or l0 is None else max(0.0, n_l - l0)
    plein_s = ravitaillement(cout, ajout_e, ajout_l, cb)
    apres = None if st.get("tours_avant_arrivee") is None else max(0.0, st["tours_avant_arrivee"] - a["dans_tours"])
    urgence = getattr(suivi, "urgence", None)
    pieces = reparations(e.get("degats"), apres if course else None, urgence.perte_par_tour if urgence else None)
    pilote_reparer = [p for p in pieces if p["verdict"] == "réparer" or (urgence and urgence.immediat and p["duree_s"] > 0.5)]
    for p in pilote_reparer:
        p["verdict"] = "réparer"
    return {
        "tour": a["tour"], "dans": a["dans_tours"], "essais": not course, "energie_entree": _r(e0), "essence_entree": _r(l0),
        "seuil": seuil_de_rentree(conso) if energie and conso else None, "niveau": n_e, "a_ratio": a_ratio, "ratio": a.get("ratio"),
        "ratio_consomme": a.get("ratio_consomme"), "ratio_limite": bool(a.get("ratio_limite")), "litres": _r(n_l), "ajout_e": _r(ajout_e), "ajout_l": _r(ajout_l),
        "pneus": bool(a.get("pneus")), "ravitaillement_s": _r(plein_s), "pneus_s": _r(cout["pneus_s"]),
        "reparation_s": _r(sum(p["duree_s"] for p in pilote_reparer)), "voie_s": _r(cout["voie_s"]), "froid": froid,
        "pieces": pieces, "menu": ecart_menu(e, a, a_ratio, bool(pilote_reparer)),
        "arrets_mesures": cout["arrets_mesures"], "voie_mesuree": bool(cout.get("voie_mesuree"))}


def lignes(f):
    """La fiche pour le tableau de bord de l'IA."""
    if not f:
        return []
    u = lambda x, n=0: "?" if x is None else f"{x:.{n}f}".replace(".", ",")
    res = [("si on rentrait à la fin de ce tour" if f["essais"] else f"fin du tour {f['tour']}")
           + (f" : arrivée au stand avec environ {u(f['energie_entree'], 1)} % d'énergie, régler l'énergie à {f['niveau']} %" if f["niveau"] else "")
           + (f", fuel ratio {u(f['ratio'], 2)} (donc {u(f['litres'])} litres ; la voiture brûle {u(f['ratio_consomme'], 3)} L pour 1 %)" if f["ratio"] else
              f", essence jusqu'à {u(f['litres'])} litres" if f["litres"] else "")
           + (" ; réservoir trop petit : l'essence finira avant l'énergie" if f["ratio_limite"] else "")]
    if f["ravitaillement_s"] is not None:
        res.append(f"immobile : ravitaillement {u(f['ravitaillement_s'])} s" + (f" + pneus {u(f['pneus_s'])} s" if f["pneus"] else ", pneus gardés")
                   + (f" + réparation {u(f['reparation_s'])} s" if f["reparation_s"] else "") + f" ; voie des stands {u(f['voie_s'])} s de plus"
                   + ("" if f["arrets_mesures"] else " (durées du jeu, pas encore mesurées en course)"))
    c = f["froid"]
    if (c or {}).get("trains") and f["pneus"]:
        res.append(f"pneus froids : {u(c['cout_s'], 1)} s perdues, entre {u(c['bas_s'], 1)} et {u(c['haut_s'], 1)} fautes comprises, à moins de 5 dixièmes "
                   f"du rythme normal après {c['tours']} tour(s), sortie comprise" + ("" if c["sortie_vue"] else " (tour de sortie supposé, jamais chronométré)"))
    if f["seuil"] and not f["essais"]:
        res.append(f"sur la ligne avec moins de {u(f['seuil'], 1)} % d'énergie : rentrer à la fin du tour qui commence")
    for p in f["pieces"]:
        res.append(f"{p['piece']} ({p['degat']}) : {u(p['duree_s'])} s à réparer{'' if p['sur'] else ', estimation'}, {p['verdict']}"
                   + (f", rentable si elle coûte plus de {u(p['seuil_s'], 2)} s par tour" if p["seuil_s"] else ""))
    if f["menu"]:
        res.append("menu du jeu à corriger : " + ", ".join(f"{n} {a} au lieu de {b}" for n, a, b in f["menu"]))
    return res


def ravitaillement(cout, ajout_e, ajout_l, cb):
    """Durée du plein : mesurée en course dès deux arrêts de la classe, sinon celle relevée dans le jeu."""
    if cout.get("arrets_mesures", 0) >= 2:
        plein = cb.get("capacite_l") if ajout_e is None else 100
        ajout = ajout_l if ajout_e is None else ajout_e
        if plein and ajout is not None:
            return cout["fixe_s"] + cout["plein_s"] * min(1.0, ajout / plein)
    return duree_ravitaillement(ajout_e, ajout_l)


def completer(a, suivi, cb):
    """Ajoute à un arrêt du plan le ratio à afficher dans le menu."""
    if not a.get("niveau_energie_pct") or not menu_a_ratio(suivi.dernier):
        return
    r = ratio_a_mettre(cb.get("ratio_consomme"), a["niveau_energie_pct"], cb.get("capacite_l"))
    if r:
        a.update(ratio=r["ratio"], litres_ratio=r["litres"], ratio_consomme=r["consomme"], ratio_limite=r["limite"])


def ecart_menu(etat, a, a_ratio, reparer):
    """Ce qui est réglé dans le menu du jeu et ne correspond pas : [[réglage, valeur du menu, valeur conseillée]]."""
    menu = {str(k).lower(): str(v) for k, v in ((etat.get("carburant") or {}).get("menu_stands") or {}).items()}
    res = []
    v = _nombre(menu.get("virtual energy"))
    if v is not None and a.get("niveau_energie_pct") and abs(v - a["niveau_energie_pct"]) >= 1:
        res.append(["Énergie", f"{v:.0f} %", f"{a['niveau_energie_pct']} %"])
    v = _nombre(menu.get("fuel ratio"))
    if a_ratio and v is not None and a.get("ratio") and abs(v - a["ratio"]) >= 0.005:
        res.append(["Ratio", _virgule(v), _virgule(a["ratio"])])
    return res


def _nombre(texte):
    try:
        return float(str(texte).split("%")[0].split()[0].replace(",", "."))
    except (IndexError, ValueError):
        return None


def _virgule(x):
    return f"{x:.2f}".replace(".", ",")


def _r(x):
    return None if x is None else round(x, 1)
