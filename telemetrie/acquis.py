"""Ce que les essais ont appris, prêt à servir en course dès le premier tour.

La mémoire longue garde chaque tour roulé (essais, courses, fichiers de résultats du jeu). Ici on en tire les
mesures dont les calculs ont besoin AVANT d'avoir roulé en course : conso d'essence et d'énergie, usure de chaque pneu,
temps perdu quand ils vieillissent, rythme, durée d'un arrêt. Même circuit, même voiture, même gomme, conditions
proches ; jamais la session en cours, jamais une qualification.

La course garde toujours le dernier mot : ces valeurs comblent les premiers tours et s'effacent au troisième tour
mesuré. Si la course les contredit nettement (autre réglage d'usure ou de carburant sur le serveur, autre façon de
rouler), elles sont écartées tout de suite.
"""

TOURS_POUR_JUGER = 3       # à partir de là, la course se suffit à elle-même
ECART_CONSO = 0.12         # au-delà de 12 % d'écart, la conso des essais ne décrit pas cette course
ECART_USURE = 0.40         # l'usure d'un seul tour est lue à 0,1 % près : on tolère davantage
POIDS_USURE_MAX = 25       # la dégradation des essais pèse au plus comme 25 tours de course


def charger(memoire, contexte, meteo, compose=None):
    """{tours, sessions, conso_l, conso_ve, usure {AVG..}, degradation, effet_essence, tour_s, arret, perte_arret,
    compose, conditions, relais_max}, ou {} si les essais n'ont pas au moins trois tours propres."""
    ref = memoire.references(contexte["cle_circuit"], contexte["voiture"], meteo, longueur_m=contexte.get("longueur_m"),
                             sauf_session=contexte.get("session"), compose=compose, sans_qualif=True)
    arret = memoire.cout_arret(contexte["circuit"], contexte.get("classe"), contexte.get("longueur_m"),
                               sauf_session=contexte.get("session"))
    if not ref["fiable"]:
        return {"arret": arret} if arret else {}
    return {"tours": ref["tours_propres"], "sessions": ref["sessions"], "conso_l": ref["conso_l_tour"],
            "conso_ve": ref["conso_ve_tour"], "usure": {r: u for r, u in ref["usure_par_roue"].items() if u is not None},
            "degradation": ref["degradation_s_par_tour"], "effet_essence": ref["effet_carburant_s_par_l"],
            "tour_s": ref["tour_median_propre_s"], "arret": arret, "perte_arret": ref["perte_arret_s"], "compose": ref["compose"],
            "conditions": ref["conditions_utilisees"], "relais_max": ref["relais_max_tours"]}


def completer(mesures, essais, ecart_maxi):
    """(valeur, les essais ont-ils servi ?) : moyenne des trois derniers tours, ceux qui manquent pris aux essais.

    mesures : ce que la course a mesuré, du plus ancien au plus récent."""
    m = list(mesures)[-TOURS_POUR_JUGER:]
    if not essais or len(m) >= TOURS_POUR_JUGER:
        return (sum(m) / len(m) if m else None), False
    if m and abs(sum(m) / len(m) / essais - 1) > ecart_maxi:
        return sum(m) / len(m), False
    manque = TOURS_POUR_JUGER - len(m)
    return (sum(m) + manque * essais) / TOURS_POUR_JUGER, True
