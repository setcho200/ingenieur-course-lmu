"""
Le MURET des stands : ce que l'équipe voit des AUTRES voitures (V0.7).

LMU donne, pour chaque voiture et pas seulement la nôtre :
  - l'essence restante (mFuelFraction, 0-255 dans le classement, et mFuel dans la télémétrie) ;
  - l'énergie virtuelle restante (mVirtualEnergy) pour les Hypercar et les LMGT3 ;
  - les pneus montés (nom du composé), leur usure, les dégâts de carrosserie ;
  - le flux de résultats en ligne (scoringStream) : contacts, limites de piste et pénalités de TOUS.

Idée reprise de TinyPedal (historique carburant et énergie par tour de chaque voiture) et des
muret de stands réels : on relève l'essence et l'énergie de chaque voiture à chaque passage sur
la ligne. On en déduit sa conso par tour, son autonomie, le tour où elle devra s'arrêter, si elle
économise (relais plus long) ou non, l'âge de ses pneus, et la durée de ses arrêts.
Tout est calculé ici, en Python, sans aucun appel à l'IA. Le stratège lit ces chiffres à la radio.

HYPOTHÈSE à vérifier dans le vrai jeu : LMU remplit mFuel / mVirtualEnergy / mWear pour les autres
voitures (c'est ce que lit TinyPedal). Si ce n'est pas le cas, les champs restent vides et rien ne casse.
"""

import statistics

from .arrets import deduire_pneus, pneus_changes
from .ecarts import classe_a_energie, ecart

TOURS_CONSO = 3            # conso d'un rival = médiane de ses 3 derniers tours propres
SEUIL_ECONOMIE_PCT = 3.0   # « économise » : conso au moins 3 % sous la médiane de sa catégorie
VITESSE_ARRETEE_KMH = 3.0


def _med(valeurs):
    valeurs = [v for v in valeurs if v is not None]
    return statistics.median(valeurs) if valeurs else None


def _r(x, n=1):
    return round(x, n) if isinstance(x, (int, float)) else None


# ====================================================================== relevés (appelés par suivi.py)
def noter_passage(v, ligne):
    """Passage sur la ligne : on note l'essence, l'énergie et les pneus de la voiture `v`."""
    usure = ligne.get("usure_pneus_pct")
    p = {
        "num": ligne["tours"],
        "carbu_pct": ligne.get("carburant_pct"),
        "litres": ligne.get("litres"),
        "ve": ligne.get("energie_virtuelle_pct"),
        "usure": sum(usure) / len(usure) if usure else None,
        "stands": bool(v.stands_pendant_tour or ligne.get("aux_stands")),
        "compose": ligne.get("compose_avant"),
    }
    prec = v.passages[-1] if v.passages else None
    v.passages.append(p)
    v.degats = ligne.get("degats_carrosserie") or 0
    if p["compose"] and (not v.composes or v.composes[-1][1] != p["compose"]):
        v.composes.append((p["num"], p["compose"]))
    if prec is not None and p["usure"] is not None and prec["usure"] is not None and p["usure"] != prec["usure"]:
        v.usure_vue = True
    if prec is None or p["num"] != prec["num"] + 1:
        return
    # Pneus neufs ? (l'usure moyenne restante remonte nettement)
    if p["usure"] is not None and prec["usure"] is not None and p["usure"] > prec["usure"] + 3:
        v.tour_pneus_neufs = prec["num"]
    # Conso du tour, seulement si rien n'a été remis dans le réservoir et pas de passage aux stands
    if p["stands"] or prec["stands"]:
        return
    c = {"num": p["num"]}
    for cle, sortie, maxi in (("carbu_pct", "conso_pct", 40), ("litres", "conso_l", 40), ("ve", "conso_ve", 40)):
        if p[cle] is not None and prec[cle] is not None:
            d = prec[cle] - p[cle]
            if 0 < d < maxi:
                c[sortie] = round(d, 3)
    if len(c) > 1:
        v.conso.append(c)


def suivre_arret(v, ligne, et, longueur=None):
    """Mesure chaque arrêt d'une voiture : temps dans la voie, temps à l'arrêt, pneus et essence."""
    a = v._arret_en_cours
    if ligne.get("aux_stands"):
        if a is None:
            usure = ligne.get("usure_pneus_pct")
            v._arret_en_cours = a = {"tour": ligne["tours"], "ou_m": ligne.get("distance_tour_m"), "entree_et": et, "arrete_s": 0.0, "dernier_et": et,
                                     "carbu_avant": ligne.get("carburant_pct"),
                                     "ve_avant": ligne.get("energie_virtuelle_pct"),
                                     "usure_avant": sum(usure) / len(usure) if usure else None,
                                     "compose_avant": ligne.get("compose_avant"),
                                     "degats_avant": ligne.get("degats_carrosserie") or 0}
        if (ligne.get("vitesse_kmh") or 0) < VITESSE_ARRETEE_KMH:
            a["arrete_s"] += max(0.0, et - a["dernier_et"])
        a["dernier_et"] = et
        a["garage"] = a.get("garage", False) or bool(ligne.get("au_garage"))
        a["carbu_apres"] = ligne.get("carburant_pct")
        a["ve_apres"] = ligne.get("energie_virtuelle_pct")
        usure = ligne.get("usure_pneus_pct")
        a["usure_apres"] = sum(usure) / len(usure) if usure else None
        a["compose_apres"] = ligne.get("compose_avant")
        a["degats_apres"] = ligne.get("degats_carrosserie") or 0
    elif a is not None:
        v._arret_en_cours = None
        if et - a["entree_et"] < 5:   # simple passage de la ligne d'entrée, pas un arrêt
            return
        # Pneus changés ? Vrai si l'usure est remontée, faux si elle n'a pas bougé ALORS qu'on la voit vivre
        # d'habitude, None sinon : une usure figée à 100 % n'est pas la preuve qu'il a gardé ses pneus.
        # Après un relais court la gomme n'a perdu que 1 ou 2 % : on compare à ce qu'elle avait perdu.
        avant, apres = a.get("usure_avant"), a.get("usure_apres")
        remontee = avant is not None and apres is not None and apres > avant + min(3.0, max(0.8, (100 - avant) / 3))
        pneus = True if remontee or (a.get("compose_apres") != a.get("compose_avant")) else False if v.usure_vue else None
        ajout = None
        if a.get("carbu_apres") is not None and a.get("carbu_avant") is not None:
            ajout = round(a["carbu_apres"] - a["carbu_avant"], 1)
        # Part du plein remise : l'énergie virtuelle d'abord, seule valeur que LMU montre à coup sûr pour les
        # rivaux Hypercar et GT3. Une essence qui ne bouge pas (0 -> 0) veut dire « pas transmise », pas « rien remis ».
        energie = None
        if a.get("ve_apres") is not None and a.get("ve_avant") is not None:
            energie = round(a["ve_apres"] - a["ve_avant"], 1)
        plein = next((x for x in (energie, ajout) if x is not None and x > 0.5), None)
        arret = {
            "tour": a["tour"], "duree_voie_s": round(et - a["entree_et"], 1),
            "duree_arret_s": round(a["arrete_s"], 1), "pneus": pneus,
            "garage": a.get("garage", False),       # essais : retour au garage, pas un arrêt de course
            "reparation": a.get("degats_apres", 0) < a.get("degats_avant", 0),
            "essence_ajoutee_pct": ajout, "plein_ajoute_pct": plein,
            "compose": a.get("compose_apres") if a.get("compose_apres") != a.get("compose_avant") else None,
            # Tour de rentrée. Sur certains circuits la voie des stands s'ouvre après la ligne : ce tour est déjà compté.
            "rentree": a["tour"] + (0 if a["tour"] and longueur and (a.get("ou_m") or 0) < longueur / 2 and a.get("ou_m") is not None else 1),
            "reste_avant_pct": a.get("ve_avant") if a.get("ve_avant") is not None else a.get("carbu_avant") or None,
        }
        if pneus is None:                       # le jeu ne montre pas ses pneus : le temps immobile le dit souvent
            arret["pneus_deduits"] = deduire_pneus(ligne["classe"], arret)
        v.arrets_mesures.append(arret)
        change = pneus_changes(arret)[0]
        if change is not False:
            v.tour_pneus_neufs = ligne["tours"] if change else None


# ====================================================================== analyses
def conso_voiture(v):
    """Conso médiane des derniers tours propres : {conso_pct, conso_l, conso_ve, nb}."""
    derniers = list(v.conso)[-TOURS_CONSO:]
    if not derniers:
        return {}
    res = {"nb": len(derniers)}
    for cle in ("conso_pct", "conso_l", "conso_ve"):
        m = _med([c.get(cle) for c in derniers])
        if m:
            res[cle] = round(m, 3)
    return res


def perte_stands_voiture(v):
    """Temps perdu par un arrêt de cette voiture (tours d'entrée + sortie − 2 tours normaux), médiane."""
    tours = [t for t in v.tours if t.get("temps")]
    normaux = [t["temps"] for t in tours if not t["stands"]]
    if len(normaux) < 2:
        return None
    ref = _med(normaux[-5:])
    pertes = []
    i = 0
    while i < len(tours) - 1:
        if tours[i]["stands"] and tours[i + 1]["stands"] and tours[i + 1]["num"] == tours[i]["num"] + 1:
            p = tours[i]["temps"] + tours[i + 1]["temps"] - 2 * ref
            if 5 < p < 300:
                pertes.append(p)
            i += 2
        else:
            i += 1
    return round(_med(pertes), 1) if pertes else None


def fiche_rival(suivi, l, mon_autonomie=None):
    """Tout ce que le muret sait d'une voiture (ligne du classement `l`)."""
    v = suivi.voitures.get(l["_id"])
    f = {"voiture": l["voiture"], "pilote": l["pilote"], "classe": l["classe"],
         "position_classe": l["position_classe"], "tours": l["tours"],
         "carburant_pct": l.get("carburant_pct"), "litres": l.get("litres"),
         "ve_pct": l.get("energie_virtuelle_pct"), "compose": l.get("compose_avant"),
         "aux_stands": l.get("aux_stands"), "arrets": l.get("arrets"), "penalites": l.get("penalites"),
         "degats": l.get("degats_carrosserie") or 0}
    usure = l.get("usure_pneus_pct")
    if usure and v is not None and v.usure_vue:
        f["usure_pneus_min_pct"] = round(min(usure), 1)
    if v is None:
        return f
    c = conso_voiture(v)
    f.update({k: c[k] for k in ("conso_pct", "conso_l", "conso_ve") if k in c})
    autonomies = []
    # Rival à énergie virtuelle (Hypercar, GT3) : on ne compte que l'énergie. Son essence n'est pas montrée par
    # le jeu, et l'énergie suffit : « au plus tard » reste vrai s'il a mis moins d'essence.
    # Énergie pas (encore) transmise pour une voiture qui en a : autonomie inconnue, surtout pas celle de l'essence.
    a_energie = (l.get("energie_virtuelle_pct") is not None or classe_a_energie(l["classe"])) and not l.get("est_joueur")
    if a_energie:
        f["litres"] = f["carburant_pct"] = None
        for cle in ("conso_l", "conso_pct"):
            f.pop(cle, None)
    elif c.get("conso_l") and l.get("litres"):
        autonomies.append((l["litres"] / c["conso_l"], "essence"))
    elif c.get("conso_pct") and l.get("carburant_pct") is not None:
        autonomies.append((l["carburant_pct"] / c["conso_pct"], "essence"))
    if c.get("conso_ve") and l.get("energie_virtuelle_pct") is not None:
        autonomies.append((l["energie_virtuelle_pct"] / c["conso_ve"], "énergie"))
    if autonomies:
        aut, limite = min(autonomies)
        f["autonomie_tours"] = round(aut, 1)
        f["limite_par"] = limite
        # tour (dans SON compteur) où il doit passer aux stands : au plus tard le tour qui vide le réservoir
        f["arret_au_plus_tard_tour"] = l["tours"] + int(aut)
        f["arret_dans_tours"] = int(aut)
        if mon_autonomie is not None:
            f["relais_plus_long_que_moi_tours"] = round(aut - mon_autonomie, 1) + 0.0
    if v.tour_pneus_neufs is not None:
        f["tours_sur_pneus"] = l["tours"] - v.tour_pneus_neufs
    if v.tour_dernier_arret is not None:
        f["tours_depuis_arret"] = l["tours"] - v.tour_dernier_arret
    if v.arrets_mesures:
        dernier = v.arrets_mesures[-1]
        f["dernier_arret"] = dernier
        change, source = pneus_changes(dernier)
        if change is False:
            f["pneus_doubles"] = True   # dernier arrêt sans changer les pneus
        if source == "calcul":
            f["pneus_probables"] = True     # déduit du temps immobile, pas vu dans le jeu
        f["duree_arret_moy_s"] = _r(_med([a["duree_arret_s"] for a in v.arrets_mesures]), 1)
    perte = perte_stands_voiture(v)
    if perte:
        f["perte_stands_s"] = perte
    if len(v.composes) > 1:
        f["composes_utilises"] = [c for _, c in v.composes]
    if v.longueurs_relais:
        f["relais_typique_tours"] = round(sum(v.longueurs_relais[-3:]) / len(v.longueurs_relais[-3:]))
    return f


def references_classe(suivi, classe):
    """Conso médiane par modèle de voiture et pour toute la classe (pour repérer qui économise)."""
    par_modele, toute = {}, {"conso_pct": [], "conso_ve": []}
    for v in suivi.voitures.values():
        if v.classe != classe:
            continue
        c = conso_voiture(v)
        if not c:
            continue
        modele = modele_voiture(v.voiture)
        m = par_modele.setdefault(modele, {"conso_pct": [], "conso_ve": [], "conso_l": []})
        for cle in ("conso_pct", "conso_ve", "conso_l"):
            if c.get(cle):
                m[cle].append(c[cle])
                if cle in toute:
                    toute[cle].append(c[cle])
    return ({mod: {k: _r(_med(x), 3) for k, x in d.items() if x} for mod, d in par_modele.items()},
            {k: _r(_med(x), 3) for k, x in toute.items() if x})


def modele_voiture(nom):
    """« Toyota GR010 #8 » -> « Toyota GR010 » (même modèle = même conso de base)."""
    return (nom or "").split("#")[0].split(":")[0].strip()


def analyse_muret(suivi):
    """Le tableau du muret : toutes les voitures de MA classe + celles autour de moi sur la piste."""
    e = suivi.dernier
    cl = e.get("classement", [])
    moi = next((l for l in cl if l.get("est_joueur")), None)
    if not moi:
        return {}
    cb = suivi.analyse_carburant()
    mon_aut = cb.get("tours_restants")
    modeles, ref = references_classe(suivi, moi["classe"])
    fiches = []
    for l in cl:
        if l.get("est_joueur") or l["classe"] != moi["classe"]:
            continue
        f = fiche_rival(suivi, l, mon_aut)
        # Économise-t-il ? Comparé aux AUTRES voitures du même modèle (s'il y en a 2), sinon à la classe
        autres = [c for c in (conso_voiture(x) for x in suivi.voitures.values()
                              if x.classe == l["classe"] and x.id != l["_id"] and not _est_moi(x, moi))
                  if c]
        meme = [conso_voiture(x) for x in _voitures_modele(suivi, l) if x.id != l["_id"] and not _est_moi(x, moi)]
        meme = [c for c in meme if c]
        for cle in ("conso_ve", "conso_pct"):
            base = meme if len(meme) >= 2 else autres
            cible = _med([c.get(cle) for c in base])
            if f.get(cle) and cible:
                de_plus = (f[cle] / cible - 1) * 100
                f["conso_vs_classe_pct"] = round(de_plus, 1)
                if de_plus <= -SEUIL_ECONOMIE_PCT:
                    f["economise"] = True
                elif de_plus >= SEUIL_ECONOMIE_PCT:
                    f["pousse"] = True
                break
        s, _ = ecart(moi, l) if e.get("session", {}).get("est_course", True) else (None, None)
        f["ecart_s"] = round(s, 1) if s is not None else None
        fiches.append(f)
    fiches.sort(key=lambda f: f["position_classe"])
    proches = [f for f in fiches if abs(f["position_classe"] - moi["position_classe"]) <= 2]
    # Qui va s'arrêter avant / après moi
    avant_moi, apres_moi = [], []
    for f in proches:
        if f.get("arret_dans_tours") is not None and mon_aut is not None:
            (avant_moi if f["arret_dans_tours"] < int(mon_aut) else apres_moi).append(f["voiture"])
    return {
        "classe": moi["classe"],
        "conso_classe": ref,
        "conso_par_modele": modeles,
        "mon_autonomie_tours": mon_aut,
        "voitures": fiches,
        "proches": proches,
        "s_arretent_avant_moi": avant_moi,
        "s_arretent_apres_moi": apres_moi,
        "economisent": [f["voiture"] for f in fiches if f.get("economise")],
    }


def _est_moi(v, moi):
    return moi is not None and v.id == moi["_id"]


def _voitures_modele(suivi, l):
    m = modele_voiture(l["voiture"])
    return [v for v in suivi.voitures.values() if v.classe == l["classe"] and modele_voiture(v.voiture) == m]


# ====================================================================== flux de résultats (incidents de tous)
def suivre_flux(suivi, etat, et):
    """Range les nouveaux événements du flux et prépare les annonces utiles (pas tout : seulement ce
    qui me concerne, mes rivaux directs, ou un gros accident devant moi)."""
    evs = etat.get("flux_evenements") or []
    if not evs:
        return
    cl = etat.get("classement", [])
    moi = next((l for l in cl if l.get("est_joueur")), None)
    mon_nom = moi["pilote"] if moi else None
    par_pilote = {l["pilote"]: l for l in cl}
    for ev in evs:
        suivi.flux.append(ev)
        pilote = ev.get("pilote")
        stat = suivi.flux_par_pilote.setdefault(pilote or "?", {"incidents": 0, "limites": 0, "points": 0,
                                                                  "penalites": 0})
        tour = (moi or {}).get("tours", 0) + 1
        l = par_pilote.get(pilote)
        proche = bool(moi and l and l["classe"] == moi["classe"]
                      and abs(l["position_classe"] - moi["position_classe"]) <= 2)
        nom = l["voiture"] if l else pilote
        if ev["type"] == "incident":
            stat["incidents"] += 1
            autre = ev.get("autre_pilote")
            if autre:
                suivi.flux_par_pilote.setdefault(autre, {"incidents": 0, "limites": 0, "points": 0,
                                                         "penalites": 0})["incidents"] += 1
            if mon_nom and (pilote == mon_nom or autre == mon_nom):
                continue  # mon propre contact : déjà annoncé par les dégâts
            force = ev.get("force") or 0
            l2 = par_pilote.get(autre)
            proche2 = bool(moi and l2 and l2["classe"] == moi["classe"]
                           and abs(l2["position_classe"] - moi["position_classe"]) <= 2)
            if proche or proche2:
                qui, rang = (nom, l) if proche else (l2["voiture"], l2)
                suivi._evenement(et, tour, f"Contact pour {qui}.")
                suivi._alerte(("flux_contact", pilote, ev.get("temps_s")), 3, "rivaux",
                              f"Contact pour le P{rang['position_classe']}, surveille ses dégâts.")
            elif force >= 8000 and l and moi and _devant_sur_piste(l, moi, suivi.longueur):
                suivi._evenement(et, tour, f"Gros accident devant : {nom}.")
                suivi._alerte(("flux_accident", pilote, ev.get("temps_s")), 2, "incident",
                              "Gros accident devant toi, prudence.")
        elif ev["type"] == "limites":
            if ev.get("sans_suite"):    # « No Further Action » : examiné, rien de compté
                continue
            stat["limites"] += 1
            if ev.get("points") is not None:
                stat["points"] = ev["points"]
            if proche and ev.get("points") and suivi.dernier.get("session", {}).get("limites_piste_points_par_penalite"):
                seuil = suivi.dernier["session"]["limites_piste_points_par_penalite"]
                if seuil - 1 <= ev["points"] < seuil:
                    suivi._alerte(("flux_limites", pilote, ev["points"]), 3, "rivaux",
                                  f"Le P{l['position_classe']} est à {ev['points']:g} points de limites, presque pénalisé.")
        elif ev["type"] == "penalite":
            if ev.get("purgee"):
                continue
            stat["penalites"] += 1
            if proche:
                quoi = (ev.get("penalite") or "une pénalité").lower()
                suivi._evenement(et, tour, f"Pénalité pour {nom} : {quoi}.")
                suivi._alerte(("flux_penalite", pilote, ev.get("temps_s")), 2, "rivaux",
                              f"Le P{l['position_classe']} prend {quoi}.")


def _devant_sur_piste(l, moi, longueur):
    """Vrai si la voiture `l` est dans les 2 km devant moi sur la piste (accident sur ma route)."""
    if not longueur:
        return False
    d = (l["distance_tour_m"] - moi["distance_tour_m"]) % longueur
    return 0 < d < 2000


def resume_flux(suivi, n=6):
    """Les derniers événements du flux + le bilan par pilote de ma classe."""
    cl = suivi.dernier.get("classement", [])
    moi = next((l for l in cl if l.get("est_joueur")), None)
    classe = moi["classe"] if moi else None
    noms_classe = {l["pilote"]: l["voiture"] for l in cl if l["classe"] == classe}
    recents = []
    for ev in list(suivi.flux)[-n:]:
        recents.append({k: ev.get(k) for k in ("type", "temps_s", "pilote", "autre_pilote", "points", "penalite",
                                                "force") if ev.get(k) is not None})
    bilan = {noms_classe[p]: s for p, s in suivi.flux_par_pilote.items() if p in noms_classe and any(s.values())}
    return {"recents": recents, "bilan_classe": bilan, "total": len(suivi.flux)}
