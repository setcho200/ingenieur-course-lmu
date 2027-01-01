"""Les chiffres des écrans d'endurance (Préparer, En direct, Revoir), prêts à dessiner par la page fenetre/.

Aucun dessin ici, et aucun chiffre inventé : ce que l'appli ne sait pas vaut None, et la page écrit « n.c. ».
- direct(suivi) : la course en cours, d'après telemetrie/suivi.py ;
- revoir(archive) : une session enregistrée (telemetrie/archive.py) ;
- essais(archives, circuit) : les relais déjà roulés sur un circuit, pour préparer la course suivante.
"""

import re
import unicodedata
import statistics

from telemetrie import arret_precis, stock_pneus, tours as tri
from telemetrie import arrets as arrets_classe, plan_course, usure
from telemetrie.archive import temps_entre, tour_mouille
from telemetrie.circuits import CIRCUITS, CarteCircuit, identifiant, longueur_circuit, nom_circuit
from telemetrie.ecarts import classe_a_energie
from telemetrie.arrets import pneus_surs
from telemetrie.memoire_longue import EFFET_CARBURANT_DEFAUT, _estimer_effets

ROUES = ("AVG", "AVD", "ARG", "ARD")
TOURS_GRAPHE = 60        # tours affichés sur le graphique du direct
TRAFIC_S = 2.0           # au-delà, le tour compte comme gêné
PERTE_TOUR = 0.008       # tour plus lent que ses voisins de 0,8 % : temps perdu à expliquer
PERTE_ARRET_S = 2.0
VOISINS = 4              # tours propres de chaque côté pour estimer le rythme normal d'un tour
PNEUS_NEUFS_PCT = 97
MEME_COURSE_S = 600      # deux PC de la même course donnent la même heure de départ, à l'horloge près


def _moy(v):
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else None


def _r(x, n=2):
    return None if x is None else round(x, n)


def _regularite(temps):
    return _r(statistics.pstdev(temps)) if len(temps) > 1 else None


def numero(nom):
    """« Ferrari 499P #50 » -> « 50 »"""
    m = re.search(r"#\s*(\d{1,3})\b", nom or "")
    return m.group(1) if m else ""


def modele(nom):
    return re.sub(r"\s*#\s*\d{1,3}\b", "", nom or "").strip()


def cle_session(c):
    """Le circuit d'une session enregistrée : la longueur mesurée par le jeu sépare les tracés d'un même lieu."""
    return identifiant(c.get("circuit"), c.get("longueur_m"))


def nom_court(circuit, longueur=None):
    return nom_circuit(identifiant(circuit, longueur), circuit)


def liste_circuits(archives=()):
    """Les circuits de LMU, puis ceux que l'appli ne connaît pas mais où on a déjà roulé."""
    res = {cle: [cle, c["nom"], longueur_circuit(cle)] for cle, c in CIRCUITS.items()}
    for _, c in archives:
        if c.get("circuit"):
            res.setdefault(cle_session(c), [cle_session(c), c["circuit"], c.get("longueur_m")])
    return sorted(res.values(), key=lambda x: x[1].lower())


# ====================================================================== tours
def etiquette(t):
    """Ce qui explique un tour pas comme les autres."""
    if t.get("entree_stands"):
        return "Stand"
    if t.get("sortie_stands"):
        return "Sortie"
    if t.get("jaune") or t.get("secteur_jaune"):
        return "Jaune"
    if t.get("invalide"):
        return "Invalidé"
    if t.get("genre") == "chauffe":
        return "Chauffe"
    if (t.get("pluie_pct") or 0) > 0 or tour_mouille(t):
        return "Pluie"
    if (t.get("trafic_s") or 0) >= TRAFIC_S:
        return "Trafic"
    return ""


def _bons(tours):
    """Les tours qui servent de référence : les propres sur piste sèche, pneus chauds ; s'il n'y en a aucun (course sous la pluie),
    les propres sous la pluie."""
    complets = [t for t in tours if t.get("complet") and t.get("temps")]
    bons = [t for t in complets if not etiquette(t)] or [t for t in complets if etiquette(t) == "Pluie"]
    if not bons:
        return []
    if len(bons) >= 5:      # une sortie de piste reste « propre » pour le jeu : elle ne dit rien de son rythme
        m = statistics.median(t["temps"] for t in bons)
        marge = max(0.015 * m, 7.4 * statistics.median(abs(t["temps"] - m) for t in bons))
        bons = [t for t in bons if t["temps"] <= m + marge]
    else:
        m = min(t["temps"] for t in bons)
        bons = [t for t in bons if t["temps"] <= 1.05 * m]
    # Un jaune ailleurs sur le circuit ne l'a pas ralenti : son record compte (sinon « tour idéal » plus lent que son meilleur tour)
    seuil = statistics.median(t["temps"] for t in bons)
    ok = {id(t) for t in bons} | {id(t) for t in complets if etiquette(t) == "Jaune" and not t.get("jaune")
                                  and not t.get("invalide") and t["temps"] <= seuil}
    return [t for t in complets if id(t) in ok]


def _mots(nom):
    nom = unicodedata.normalize("NFD", nom or "").encode("ascii", "ignore").decode().lower()
    return set(re.findall(r"[a-z0-9]+", nom))


def nom_equipe(nom, equipe):
    """Le prénom du planning pour le nom donné par le jeu (« Zoé Martin » -> « Zoé »), s'il n'y en a qu'un possible."""
    p = [n for n in (equipe or {}).get("pil") or [] if _mots(n) and _mots(n) <= _mots(nom)]
    return p[0] if len(p) == 1 else nom


def pilotes_de(tours):
    return list(dict.fromkeys(t.get("pilote") or "Pilote" for t in tours))


def ranger(tours):
    """Les tours avec leur genre (telemetrie/tours.py). Une session enregistrée avant ce tri le reçoit ici."""
    tours = [t for t in tours if t.get("temps")]
    if all("genre" in t for t in tours):
        return tours
    return [{**t, "genre": r["genre"]} for t, r in zip(tours, tri.classer(tours))]


def tours_page(tours, pilotes):
    """Les tours du pilote, au format des graphiques et du tableau tour par tour."""
    tours = ranger(tours)
    res, bons = [], {id(t) for t in _bons(tours)}
    for t in tours:
        if not t.get("temps"):
            continue
        note = etiquette(t) or ("Lent" if t.get("complet") and id(t) not in bons else "")
        sec = t.get("secteurs") or []
        res.append({
            "n": t["num"], "d": pilotes.index(t.get("pilote") or "Pilote"), "s": round(t["temps"], 3),
            "sec": sec if len(sec) == 3 and all(sec) else None, "h": _r((t.get("fin_et") or 0) / 3600, 4),
            "ok": id(t) in bons, "note": note, "e": t.get("ve_fin_pct"), "l": t.get("carbu_fin_l"),
            "age": t.get("age_pneus"), "rel": t.get("relais"),
        })
    return res


def _consommation(tours, energie):
    cle = "conso_ve_pct" if energie else "conso_l"
    return _r(_moy([t.get(cle) for t in tours if not t.get("jaune")]))


def _a_energie(tours):
    return any(t.get("conso_ve_pct") for t in tours)


def _usure_par_tour(tours):
    """Usure moyenne par tour du pneu qui s'use le plus."""
    par_roue = [_moy([(t.get("usure_pct") or {}).get(r) for t in tours]) for r in ROUES]
    par_roue = [x for x in par_roue if x is not None]
    return _r(max(par_roue)) if par_roue else None


def relais_faits(tours, pilotes):
    """Un dict par relais roulé : qui, quels tours, à quel rythme, avec quels pneus."""
    groupes, energie = {}, _a_energie(tours)
    for t in tours:
        if t.get("temps"):
            groupes.setdefault(t.get("relais") or 1, []).append(t)
    res = []
    for num, g in groupes.items():
        bons = _bons(g)
        propres = [t["temps"] for t in bons]
        noms = [t.get("pilote") or "Pilote" for t in g]
        age = g[0].get("age_pneus")
        secteurs = [t["secteurs"] for t in bons if t.get("secteurs") and all(t["secteurs"])]
        res.append({
            "num": num, "d": pilotes.index(max(set(noms), key=noms.count)), "de": g[0]["num"], "a": g[-1]["num"],
            # le jeu ne chronomètre pas toujours le premier tour : le relais du départ peut commencer au tour 2
            "neufs": None if age is None else age <= (g[0]["num"] if num == 1 else 1), "moyen": _r(_moy(propres), 3),
            "meilleur": _r(min(propres), 3) if propres else None, "regularite": _regularite(propres),
            "propres": len(propres), "conso": _consommation(g, energie), "usure": _usure_par_tour(g),
            "secteurs": [_r(_moy(x), 3) for x in zip(*secteurs)] if secteurs else None,
            "debut_h": _r(((g[0].get("fin_et") or 0) - g[0]["temps"]) / 3600, 4),
            "fin_h": _r((g[-1].get("fin_et") or 0) / 3600, 4),
        })
    return res


def _heure_depart(heure, ecoule_s):
    """Heure du jeu au départ de la session, en heures (14.5 = 14 h 30)."""
    if not heure or ecoule_s is None:
        return None
    h, m = heure.split(":")
    minutes = int(h) * 60 + int(m) + 0.5 - ecoule_s / 60   # le jeu donne l'heure sans les secondes
    rond = round(minutes / 5) * 5                          # un départ se donne à une heure ronde
    return round((rond if abs(rond - minutes) <= 1 else minutes) / 60 % 24, 3)


# ====================================================================== en direct
def _blocs(suivi, relais, pilotes, plan, equipe, pilote):
    """Relais faits, en cours et prévus, en heures de course. Les prévus suivent le plan de course calculé ;
    le pilote prévu vient du planning préparé par l'équipe, s'il y en a un."""
    s = suivi.dernier["session"]
    maintenant = (s.get("temps_ecoule_s") or 0) / 3600
    fin = maintenant + s["temps_restant_s"] / 3600 if s.get("temps_restant_s") else None
    tour = suivi.dernier["joueur"]["tours_completes"] + 1
    rythme = suivi.analyse_rythme().get("moyenne_5") or suivi.analyse_rythme().get("moyenne_3")
    perte = suivi.analyse_strategie().get("perte_arret_s") or 0
    dans_le_tour = suivi.dernier["joueur"]["distance_tour_m"] / suivi.longueur
    autonomie = (suivi.analyse().get("carburant") or {}).get("tours_restants")
    noms = list(pilotes)
    blocs = [{"d": r["d"], "a": r["debut_h"], "b": r["fin_h"], "de": r["de"], "z": r["a"], "etat": "fini",
              "neufs": r["neufs"], "num": r["num"]} for r in relais]
    actuel = suivi.relais[-1]["num"] if suivi.relais else 1
    if pilote not in noms:
        noms.append(pilote)
    if not blocs or blocs[-1]["num"] != actuel:   # premier tour du relais pas encore bouclé
        age = tour - suivi.tour_debut_pneus if suivi.age_pneus_connu else None
        blocs.append({"d": noms.index(pilote), "a": blocs[-1]["b"] if blocs else 0, "de": tour, "num": actuel,
                      "neufs": None if age is None else age <= 1})
    blocs[-1].update(etat="en piste", b=max(maintenant, blocs[-1].get("b") or 0), z=tour)
    arrets = (plan or {}).get("arrets") or []
    if not rythme:
        return blocs, noms, maintenant, fin
    for i, a in enumerate(arrets):
        debut = maintenant + ((a["dans_tours"] + 1 - dans_le_tour) * rythme + i * perte) / 3600
        blocs[-1].update(b=round(debut, 4), z=a["tour"])
        d = blocs[-1]["d"]
        if equipe:
            nom = pilote_prevu(equipe, debut)
            if nom and nom not in noms:
                noms.append(nom)
            d = noms.index(nom) if nom else d
        blocs.append({"d": d, "a": round(debut, 4), "de": a["tour"] + 1, "etat": "prévu", "neufs": bool(a["pneus"])})
    if fin and s.get("est_course"):
        blocs[-1]["b"] = round(max(fin, blocs[-1]["a"]), 4)
        blocs[-1].setdefault("z", None)
    elif autonomie and not suivi.dernier["joueur"].get("au_garage"):     # essais : le relais va jusqu'à la panne, ou au drapeau
        panne = maintenant + autonomie * rythme / 3600
        blocs[-1].update(b=round(min(panne, fin) if fin else panne, 4),
                         z=max(tour, tour - 1 + int(dans_le_tour + (min(panne, fin or panne) - maintenant) * 3600 / rythme)))
    blocs[-1].setdefault("b", None)
    return blocs, noms, maintenant, fin


def pilote_prevu(equipe, heure):
    """Le pilote du planning de l'équipe juste après cette heure de course."""
    for d, a, b in equipe.get("blocs") or []:
        if a <= heure + 0.1 < b:
            return equipe["pil"][d]
    return None


def _a_dire(plan, joueur, derriere, devant, gomme=None):
    """Trois phrases courtes qu'un équipier peut lire au pilote, tirées des chiffres affichés."""
    phrases = []
    arrets = (plan or {}).get("arrets") or []
    if arrets:
        n = arrets[0]["dans_tours"]
        quand = "à la fin de ce tour" if n <= 0 else "au prochain tour" if n == 1 else f"dans {n} tours"
        quoi = plan_course.quoi_faire(arrets[0])
        if gomme:   # la piste a changé : le plan calculé sur le sec ne choisit pas la bonne gomme
            quoi = quoi.replace("pneus neufs", gomme).replace("garde les pneus", gomme)
        phrases.append(f"On t'arrête {quand}, {quoi}.")
    elif plan and not plan.get("infaisable"):
        phrases.append("Plus d'arrêt, tu vas au bout.")
    for l, ou in ((derriere, "Derrière"), (devant, "Devant")):
        if l and l["g"] is not None:
            s = f"{abs(l['g']):.1f}".replace(".", ",")
            phrases.append(f"{ou}, la {l['num'] or l['nom']} est à {s} secondes.")
    if joueur.get("position_classe"):
        phrases.append(f"Tu es P{joueur['position_classe']} de ta classe.")
    return phrases[:3]


def _pluriel(texte):
    """« Gagne 1 place(s) » -> « Gagne 1 place »"""
    return re.sub(r"(\d+) (\w+)\(s\)", lambda m: f"{m[1]} {m[2]}" + ("s" if int(m[1]) > 1 else ""), texte or "")


def direct(suivi, equipe=None):
    """Tout l'écran En direct, ou None tant que la voiture n'est pas en piste."""
    if suivi is None or not suivi.pret():
        return None
    with suivi._verrou:
        a, e = suivi.analyse(), suivi.dernier
        s, j = e["session"], e["joueur"]
        tours = [{**t, "pilote": nom_equipe(t.get("pilote"), equipe)} for t in suivi.tours_joueur if t.get("temps")]
        pilote = nom_equipe(j.get("pilote"), equipe) or "Pilote"
        # l'équipe d'abord, dans l'ordre du planning : même ligne et même couleur qu'à la préparation
        pilotes = list(dict.fromkeys([*((equipe or {}).get("pil") or []), *pilotes_de(tours)]))
        relais = relais_faits(tours, pilotes)
        plan = (a.get("strategie_avancee") or {}).get("plan") or {}
        course = bool(s.get("est_course"))
        blocs, pilotes, maintenant, fin = _blocs(suivi, relais, pilotes, plan if course else {}, equipe, pilote)
        lignes = [l for l in e.get("classement", []) if l.get("classe") == j.get("classe")]
        moi = next(l for l in lignes if l.get("est_joueur"))
        muret = {(v["voiture"], v["pilote"]): v for v in (a.get("muret") or {}).get("voitures", [])}
        prevus = arrets_classe.prevoir(suivi) if course else {}
        classement = []
        for l in lignes:
            m, v = muret.get((l["voiture"], l["pilote"]), {}), suivi.voitures.get(l["_id"])
            g, tours_ecart = (0, 0) if l is moi else ecart_classe(moi, l, course)
            classement.append({
                "id": l["_id"], "p": l["position_classe"], "num": numero(l["voiture"]), "nom": modele(l["voiture"]),
                "moi": l is moi, "g": _r(g, 1), "tours": tours_ecart, "s": l.get("dernier_tour_s"),
                # essais : le jeu ne donne aucun écart entre voitures, on compare les meilleurs tours
                "m": l.get("meilleur_tour_s"), "c": _chrono(moi, l),
                "e": l.get("carburant_pct") if not classe_a_energie(j.get("classe"))
                else l.get("energie_virtuelle_pct") if l is moi else m.get("ve_pct"),
                "arret": (a.get("carburant") or {}).get("tours_restants") if l is moi else m.get("autonomie_tours"),
                "age": (a.get("pneus") or {}).get("tours_sur_ces_pneus") if l is moi else m.get("tours_sur_pneus"), "x": l.get("arrets"),
                "stand": bool(l.get("aux_stands")), "f": _r(l["distance_tour_m"] / suivi.longueur, 4),
                "l": [[t["num"], t["temps"]] for t in v.tours if t.get("temps") and not t["stands"]][-TOURS_GRAPHE:]
                if v and l is not moi and abs(l["position_classe"] - moi["position_classe"]) == 1 else None,
                "sec": _meilleurs_secteurs(v), "inf": _fiche(l, m, v), "prevu": prevus.get(l["_id"])})
        i = lignes.index(moi)
        devant = classement[i - 1] if i else None
        derriere = classement[i + 1] if i + 1 < len(classement) else None
        carburant = a.get("carburant") or {}
        energie = classe_a_energie(j.get("classe")) and carburant.get("ve_pct") is not None
        strategie = a.get("strategie") or {}
        try:
            cout = {k: _r(v, 1) if isinstance(v, float) else v for k, v in plan_course.cout_arret(suivi).items()}
        except Exception:
            cout = None
        meteo = a.get("meteo") or {}
        gomme = meteo.get("avis_pneus") and ("pneus pluie" if meteo.get("pneus_pluie_conseilles") else "repasse en slicks")
        duree = (maintenant + s["temps_restant_s"] / 3600) if s.get("temps_restant_s") else None
        return {
            "circuit": nom_court(s.get("circuit"), s.get("longueur_circuit_m")), "type": s.get("type"), "course": course,
            "simulation": bool(e.get("simulation")), "classe": j.get("classe"), "voiture": j.get("voiture"),
            "heure": s.get("heure_du_jour"), "h0": _heure_depart(suivi.heure_fiable(), s.get("temps_ecoule_s")),
            "ecoule_h": _r(maintenant, 4), "duree_h": _r(duree, 4), "fige_s": e.get("fige_depuis_s"),
            "erreur": suivi.erreur, "position": j.get("position_classe"), "tour": j["tours_completes"] + 1,
            "tour_arrivee": strategie.get("tour_arrivee"), "dernier": j.get("dernier_tour_s"),
            "meilleur": j.get("meilleur_tour_s"), "f": _r(j["distance_tour_m"] / suivi.longueur, 4),
            "pil": pilotes, "pilote": pilote, "blocs": blocs, "relais": relais, "fin_h": _r(fin, 4),
            "equipe": equipe and {"T": equipe.get("T"), "inconnu": pilote not in equipe["pil"]}, "tours": tours_page(tours, pilotes)[-TOURS_GRAPHE:], "tops": tops(tours), "debut": suivi.debut_reel,
            "meilleurs": _records(tours, pilotes), "classement": classement,
            "devant": devant and [devant["num"], devant["g"], devant["tours"], devant["c"]],
            "derriere": derriere and [derriere["num"], derriere["g"], derriere["tours"], derriere["c"]],
            "carburant": {"energie": energie, "reste": carburant.get("ve_pct") if energie else carburant.get("litres"),
                          "conso": carburant.get("conso_ve_moy") if energie else carburant.get("conso_moy"),
                          "conso_derniers": carburant.get("conso_ve_derniers" if energie else "conso_derniers"),
                          "plein": 100 if energie else carburant.get("capacite_l"),
                          "autonomie": carburant.get("tours_restants")},
            "plan": {k: plan.get(k) for k in ("arrets", "infaisable", "box", "avantage_s", "economie_pct", "sources")} | {"limites": plan.get("pneus_limites")},
            "fenetre": strategie.get("fenetre_prochain_arret"), "tours_restants": strategie.get("tours_avant_arrivee"),
            "cout": cout, "prochain": plan_course.fiche_arret(suivi), "durees": arret_precis.DUREES, "pneus": _pneus(a.get("pneus") or {}),
            "stock": stock_pneus.stock(suivi), "usure": _courbe_usure(tours), "secteurs_classe": _secteurs_classe(classement),
            "meteo": {"piste": meteo.get("temp_piste_c"), "air": meteo.get("temp_air_c"),
                      "pluie": meteo.get("pluie_pct"), "eau": meteo.get("humidite_piste_moy_pct"),
                      "avis": meteo.get("avis_pneus"), "mouille": bool(meteo.get("pneus_pluie_conseilles")),
                      "monte": meteo.get("compose_monte"),
                      "dementie": (meteo.get("prevision_dementie") or {}).get("risque_annonce_pct"),
                      "previsions": [[p["debut"], p.get("risque_pluie_pct"), p.get("temp_c"), p.get("ciel")]
                                     for p in meteo.get("previsions") or []]},
            "trace": suivi.plan_circuit, "numeros": [[n, _r(d / suivi.longueur, 4)] for n, d in suivi.carte.numeros()] if suivi.carte else [],
            "moi": _ma_voiture(e), "age_pneus": _age_pneus(suivi),
            "bornes": [_r(b / suivi.longueur, 4) if b else None for b in suivi.carte.bornes_secteurs]
            if suivi.carte else [None, None],
            "journal": [[_r((x.get("et") or 0) / 3600, 4), _pluriel(x.get("texte"))] for x in list(suivi.evenements)[-12:]][::-1],
            "dire": _a_dire(plan if course else None, j, derriere, devant, gomme),
        }


def raccorder(d, avant):
    """Au changement de pilote, le PC du nouveau n'a pas toujours vu les relais d'avant. On les reprend du dernier tableau
    reçu de l'équipe (avant), seulement si c'est la même course, et seulement les tours qui manquent : les valeurs du
    moment viennent toujours d'un seul PC, celui qui conduit."""
    if not avant or not d.get("course") or any(d.get(k) != avant.get(k) for k in ("circuit", "voiture", "course")) \
            or abs((d.get("depart") or 0) - (avant.get("depart") or 1e12)) > MEME_COURSE_S or avant["tour"] > d["tour"]:
        return d
    premier = min([t["n"] for t in d["tours"]] + [b["de"] for b in d["blocs"]])
    relais = [r for r in avant["relais"] if r["de"] < premier]
    vus = [b for b in avant["blocs"] if b["etat"] != "prévu" and b["de"] < premier]
    if not vus:
        return d
    d = {**d, "pil": list(d["pil"])}
    for n in avant["pil"]:
        if n not in d["pil"] and any(avant["pil"][x["d"]] == n for x in (*vus, *relais)):
            d["pil"].append(n)
    ou = {i: d["pil"].index(n) for i, n in enumerate(avant["pil"]) if n in d["pil"]}
    saut = max(b["num"] for b in vus) - min([b["num"] for b in d["blocs"] if b.get("num")] or [1]) + 1
    saut = max(0, saut)
    vus = [{**b, "d": ou[b["d"]], "etat": "fini", "z": min(b.get("z") or premier - 1, premier - 1)} for b in vus]
    blocs = [{**b, **({"num": b["num"] + saut} if b.get("num") else {})} for b in d["blocs"]]
    fin = vus[-1].get("b") or 0
    blocs[0]["a"] = max(blocs[0]["a"] or 0, fin)
    vus[-1]["b"] = blocs[0]["a"] = min(blocs[0]["a"], blocs[0].get("b") or blocs[0]["a"])
    d["blocs"] = vus + blocs
    d["relais"] = [{**r, "d": ou[r["d"]], "a": min(r["a"], premier - 1)} for r in relais] \
        + [{**r, "num": r["num"] + saut} for r in d["relais"]]
    d["tours"] = ([{**t, "d": ou[t["d"]]} for t in avant["tours"] if t["n"] < premier and t["d"] in ou]
                  + [{**t, "rel": (t["rel"] or 1) + saut} for t in d["tours"]])[-TOURS_GRAPHE:]
    if avant.get("tops") and d.get("tops"):      # un PC encore en 0.13.3 ne les envoie pas
        d["tops"] = [sorted([*(x for x in la if x["n"] < premier), *ici], key=lambda x: x["s"])[:10] for la, ici in zip(avant["tops"], d["tops"])]
    m, a = d["meilleurs"], avant["meilleurs"]
    pil = list(m["pil"]) + [None] * (len(d["pil"]) - len(m["pil"]))
    for i, x in enumerate(a["pil"]):
        if i in ou:
            pil[ou[i]] = _mieux(pil[ou[i]], x)
    d["meilleurs"] = {"tous": _mieux(m["tous"], a["tous"]), "pil": pil}
    return d


def _mieux(a, b):
    return {"s": [min(x) for x in zip(a["s"], b["s"])], "t": min(a["t"], b["t"])} if a and b else a or b


def _age_pneus(suivi):
    """La droite d'usure : ce que chaque tour d'âge coûte, et les tours roulés qui la calent (g : [âge, temps, litres à bord] ;
    k : s par litre). Les tours anormaux n'y sont pas.
    C'est la pente du plan de course : celle qui décide de changer les pneus ou de les garder."""
    try:
        pente, k, _, source = plan_course.pneus(suivi)
    except Exception:
        return None
    les = plan_course.tours_pneus(suivi)
    return {"pente": _r(pente, 4), "source": source, "mouille": all(etiquette(t) == "Pluie" or tour_mouille(t) for t in suivi.tours_joueur if t.get("propre")), "tours": len(les), "changer": plan_course.froid(suivi)["cout_s"],
            "vu": max((x["age"] for x in les), default=0), "k": _r(k, 4), "g": [[[x["age"], _r(x["temps"], 3), _r(x["carbu"], 1)] for x in les[-60:]]]}


POIDS_CREDIBLE = (0.003, 0.04)       # s par litre : en dehors, la mesure raconte autre chose (trafic, piste qui change)


def usure_essais(liste):
    """La droite d'usure des essais de la voiture du dernier essai (jamais mêlée à une autre ni à la fausse course).
    Les qualifications n'y comptent pas."""
    liste = [e for e in liste if not e["qualif"]]
    ref = next((e for e in liste if not e["simulation"]), liste[0] if liste else None)
    les = [e for e in liste if e["voiture"] == ref["voiture"] and bool(e["simulation"]) == bool(ref["simulation"])] if ref else []
    p, gardes = usure.pente([[(a, corr) for a, _, corr in e["l"]] for e in les])
    p = None if p is None else max(0.0, p)
    litres = lambda t, corr: (t - corr) / EFFET_CARBURANT_DEFAUT
    points = [[[a, t, _r(litres(t, corr), 1)] for (a, t, corr), o in zip(e["l"], ok) if o] for e, ok in zip(les, gardes)]
    # Dans une même séance, un relais lourd et un relais léger sur des pneus du même âge : le poids de l'essence se mesure, sinon il est supposé.
    k, mesure = EFFET_CARBURANT_DEFAUT, _estimer_effets([{"temps": t, "age": a, "carbu": l, "session": e["date"]} for e, L in zip(les, points) for a, t, l in L])
    if mesure["methode"] == "regression" and mesure["n"] >= 12 and POIDS_CREDIBLE[0] <= mesure["effet_carburant"] <= POIDS_CREDIBLE[1]:
        k, p = mesure["effet_carburant"], max(0.0, mesure["degradation"])
    return {"pente": _r(p, 4), "tours": sum(map(len, points)), "ecartes": sum(not o for ok in gardes for o in ok) + sum(e["ecartes"] for e in les),
            "k": _r(k, 4), "k_mesure": k != EFFET_CARBURANT_DEFAUT, "g": points}


def _chrono(moi, lui):
    """Son meilleur tour moins le mien (s). Négatif = plus rapide que moi."""
    a, b = moi.get("meilleur_tour_s"), lui.get("meilleur_tour_s")
    return round(b - a, 3) if a and b else None


def ecart_classe(moi, lui, course):
    """(secondes, tours d'écart). Positif = derrière moi. Hors course, l'écart n'a pas de sens : None."""
    from telemetrie.ecarts import ecart
    return ecart(moi, lui) if course else (None, 0)


def _meilleurs_secteurs(v):
    s = [t["secteurs"] for t in v.tours if t.get("secteurs") and all(t["secteurs"]) and not t["stands"]] if v else []
    return [min(x) for x in zip(*s)] if s else None


def _secteurs_classe(classement):
    """[[meilleur de la classe, n° de la voiture, le mien]] par secteur."""
    res = []
    moi = next(l for l in classement if l["moi"])["sec"]
    for i in range(3):
        v = [(l["sec"][i], l["num"]) for l in classement if l["sec"]]
        res.append([*min(v), moi[i] if moi else None] if v else [None, "", None])
    return res


def _records(tours, pilotes):
    """Meilleurs secteurs et meilleur tour : de tous les pilotes, puis de chacun."""
    bons = {id(t) for t in _bons(tours)}

    def de(liste):
        p = [t for t in liste if id(t) in bons and t.get("secteurs") and all(t["secteurs"])]
        return {"s": [min(x) for x in zip(*(t["secteurs"] for t in p))], "t": min(t["temps"] for t in p)} if p else None
    return {"tous": de(tours), "pil": [de([t for t in tours if (t.get("pilote") or "Pilote") == n]) for n in pilotes]}


def _fiche(l, m, v):
    """Ce que montre la fiche d'une voiture, en plus de sa ligne au classement. Noms courts : ce tableau part toutes les
    deux secondes chez les équipiers."""
    tours = list(v.tours) if v else []
    nets = [t["temps"] for t in tours if t.get("temps") and not t["stands"]][-5:]
    pointes = [t["vmax"] for t in tours if t.get("vmax")]
    return {"pi": l.get("pilote"), "eq": re.sub(r"\s*#\d+(:\w+)?\s*$", "", l.get("equipe") or ""), "to": l.get("tours"),
            "ms": l.get("secteurs_meilleur_tour"), "ds": l.get("secteurs_dernier_tour"), "m5": _r(_moy(nets), 3) if nets else None,
            "vm": max(pointes) if pointes else None, "co": m.get("conso_ve") or m.get("conso_pct"), "at": m.get("arret_au_plus_tard_tour"),
            "go": m.get("compose") or l.get("compose_avant"), "us": [_r(x, 0) for x in l["usure_pneus_pct"]] if l.get("usure_pneus_pct") else None,
            "de": l.get("degats_carrosserie"), "cr": l.get("pneus_creves"), "pe": l.get("penalites"),
            "ar": [[a.get("tour"), _r(a.get("duree_arret_s"), 0), _r(a.get("duree_voie_s"), 0), a.get("pneus")] for a in v.arrets_mesures[-4:]] if v else [],
            "h": [[t["num"], _r(t["temps"], 3), int(bool(t["stands"]))] for t in tours if t.get("temps")][-10:]}


def _ma_voiture(e):
    """Ce que le jeu ne dit que de ma voiture : dégâts, températures, réglages au volant."""
    v, d = e.get("voiture") or {}, e.get("degats") or {}
    sur = lambda a: None if v.get(a) is None else f"{v[a]} sur {v[a + '_max']}" if v.get(a + "_max") else v[a]
    return {"carrosserie": [k for k, x in (d.get("carrosserie") or {}).items() if x], "aero": d.get("aero_degats_pct"),
            "suspension": max(d["suspension_degats_pct"]) if d.get("suspension_degats_pct") and None not in d["suspension_degats_pct"] else None,
            "reparation": d.get("reparation_estimee_s"), "limites": v.get("limites_piste_points"),
            "limites_max": (e.get("session") or {}).get("limites_piste_points_par_penalite"),
            "eau": v.get("temp_eau_c"), "huile": v.get("temp_huile_c"), "litres": (e.get("carburant") or {}).get("litres"),
            "tc": sur("tc"), "abs": sur("abs"), "carto": sur("carto_moteur"), "frein_av": v.get("repartition_frein_avant_pct"),
            "barre_av": v.get("anti_roulis_av"), "barre_ar": v.get("anti_roulis_ar")}


def _pneus(p):
    return {"age": p.get("tours_sur_ces_pneus") if p.get("age_connu") else None, "compose": p.get("compose"),
            "roues": [{"u": x.get("usure_restante"), "t": x.get("temp_int_centre_ext"), "o": x.get("temp_optimale"), "c": x.get("temp_interne"),
                       "k": x.get("pression_kpa"), "f": x.get("temp_frein"), "par_tour": x.get("usure_par_tour"),
                       "fin": x.get("usure_fin_relais"), "double": x.get("usure_fin_double_relais"),
                       "creve": x.get("creve")} for x in ((p.get("roues") or {}).get(r) or {} for r in ROUES)]}


def _courbe_usure(tours):
    """[[tour, AVG, AVD, ARG, ARD]] depuis le dernier changement de pneus."""
    res = []
    for t in tours:
        u = t.get("usure_restante") or {}
        if t.get("age_pneus") is not None and t["age_pneus"] <= 1:
            res = []
        if len(u) == 4:
            res.append([t["num"], *(u[r] for r in ROUES)])
    return res


# ====================================================================== revoir
def _rythme_normal(tours, i):
    """Temps attendu au tour i : médiane des tours propres voisins. Suit la pluie et l'usure sans les compter."""
    voisins = []
    for sens in (-1, 1):
        k, n = i + sens, 0
        while 0 <= k < len(tours) and n < VOISINS:
            if tours[k].get("complet") and not etiquette(tours[k]).startswith(("Stand", "Sortie", "Jaune", "Inval", "Trafic", "Chauffe")):
                voisins.append(tours[k]["temps"])
                n += 1
            k += sens
    return statistics.median(voisins) if len(voisins) >= 3 else None


def _arrets(c):
    """Mes vrais arrêts : en essais, sortir du garage ou y rentrer n'en est pas un."""
    return [a for a in c.get("arrets") or [] if not a.get("garage")]


def _temps_arret(c, a):
    """Temps immobile prévu pour cet arrêt, d'après tous les arrêts mesurés de la classe."""
    cout = c.get("cout_arret")
    if not cout or not cout.get("arrets_mesures") or a.get("plein_ajoute_pct") is None or a.get("pneus") is None:
        return None
    return cout["fixe_s"] + cout["plein_s"] * a["plein_ajoute_pct"] / 100 + (cout["pneus_s"] if a["pneus"] else 0)


def pertes(c, pilotes):
    """Les moments où du temps s'est perdu : [{n, s, titre, detail, d}], du plus coûteux au moins coûteux."""
    tours, res = [t for t in c["tours"] if t.get("temps")], []
    for a in _arrets(c):
        prevu = _temps_arret(c, a)
        if prevu is not None and a["duree_arret_s"] - prevu >= PERTE_ARRET_S:
            t = next((t for t in tours if t["num"] >= a["tour"]), tours[-1])
            res.append({"n": a["tour"], "s": round(a["duree_arret_s"] - prevu, 1), "titre": "Arrêt plus long que prévu",
                        "detail": f"{a['duree_arret_s']:.0f} s immobile au lieu de {prevu:.0f} s, d'après les arrêts de "
                                  "toute la classe.", "d": pilotes.index(t.get("pilote") or "Pilote"), "faute": True})
    # Un drapeau jaune ralentit tout le monde : ce n'est pas du temps perdu sur les autres, on ne le compte pas.
    titres = {"Invalidé": ("Sortie de piste ou tour invalidé", "Le jeu a annulé ce tour.", True),
              "Trafic": ("Bloqué dans le trafic", "Derrière une voiture d'une autre classe.", False),
              "Pluie": ("Tour lent sous la pluie", "Plus lent que les tours autour.", True),
              "": ("Tour lent", "Plus lent que les tours autour, sans drapeau ni trafic : une faute, ou une bagarre.", True)}
    suite = None
    for i, t in enumerate(tours):
        note, normal = etiquette(t), _rythme_normal(tours, i)
        perte = t["temps"] - normal if normal and t.get("complet") else 0
        if note in titres and normal and perte >= PERTE_TOUR * normal:
            titre, detail, faute = titres[note]
            if suite and suite["titre"] == titre and suite["fin"] == t["num"] - 1:
                suite["s"], suite["fin"] = round(suite["s"] + perte, 1), t["num"]
            else:
                suite = {"n": t["num"], "fin": t["num"], "s": round(perte, 1), "titre": titre, "detail": detail,
                         "d": pilotes.index(t.get("pilote") or "Pilote"), "faute": faute}
                res.append(suite)
        else:
            suite = None
    return sorted(res, key=lambda x: -x["s"])


def _cible(c):
    """La voiture avec laquelle on compare : celle classée juste devant à l'arrivée (derrière si on a gagné)."""
    p = c.get("position_classe") or 0
    for rang in (p - 1, p + 1):
        for cle, v in (c.get("voitures") or {}).items():
            if rang > 0 and v.get("position") == rang and cle != c.get("id"):
                return cle, rang
    return None, None


def revoir(c):
    """Tout l'écran Revoir pour une session enregistrée."""
    c = {**c, "tours": ranger(c["tours"])}
    tours = c["tours"]
    if not tours:
        return None
    pilotes = pilotes_de(tours)
    cle, rang = _cible(c) if c.get("est_course") else (None, None)
    ecart = [[t["num"], -t["ecarts"][cle]] for t in tours if cle and (t.get("ecarts") or {}).get(cle) is not None]
    par_tour = dict(ecart)
    relais = relais_faits(tours, pilotes)
    for r in relais:
        dans = [n for n in range(r["de"], r["a"] + 1) if n in par_tour]
        avant = par_tour.get(r["de"] - 1)
        r["g0"], r["g1"] = avant if avant is not None else par_tour[dans[0]] if dans else None, par_tour[dans[-1]] if dans else None
    perdu = pertes(c, pilotes) if c.get("est_course") else []
    arrets = []
    for a in _arrets(c):
        prevu = _temps_arret(c, a)
        apres = next((t for t in tours if t["num"] > a["tour"] + 1), None)
        arrets.append({"tour": a["tour"], "d": pilotes.index(apres.get("pilote") or "Pilote") if apres else None,
                       "neufs": a.get("pneus"), "immobile": a["duree_arret_s"], "voie": a["duree_voie_s"],
                       "plein": a.get("plein_ajoute_pct"), "prevu": _r(prevu, 1)})
    propres = _bons(tours)
    energie = _a_energie(tours)
    par_pilote, virages = [], []
    longueur, zones = c.get("longueur_m") or 1, c.get("virages") or []
    noms = [v["nom"] for v in zones]
    mesures = [(t.get("pilote") or "Pilote", [temps_entre(t["passages"], v["debut"] / longueur, v["fin"] / longueur)
                                              for v in zones]) for t in propres if t.get("passages")]
    ref = []
    for i in range(len(noms)):   # référence : la moyenne du meilleur quart des passages, tous pilotes confondus
        v = sorted(t[i] for _, t in mesures if t[i] is not None)
        ref.append(_moy(v[:max(1, len(v) // 4)]))
    for d, nom in enumerate(pilotes):
        les = [t for t in propres if (t.get("pilote") or "Pilote") == nom]
        sec = [t["secteurs"] for t in les if t.get("secteurs") and all(t["secteurs"])]
        temps = [t["temps"] for t in les]
        par_pilote.append({"n": sum((t.get("pilote") or "Pilote") == nom for t in tours), "m": _r(_moy(temps), 3),
                           "b": min(temps) if temps else None, "r": _regularite(temps),
                           "s": [_r(_moy(x), 3) for x in zip(*sec)] if sec else None, "c": _consommation(les, energie),
                           "v": temps})
        ses = [v for n, v in mesures if n == nom]
        virages.append([None if ref[i] is None or not ses else
                        max(0.0, _r((_moy([v[i] for v in ses]) or ref[i]) - ref[i])) for i in range(len(noms))])
    final = ecart[-1][1] if ecart else None
    fautes = sum(p["s"] for p in perdu if p["faute"])
    # Place possible sans ces erreurs : les voitures devant, à moins de ce temps, à l'arrivée
    derniers = tours[-1].get("ecarts") or {}
    gagnees = sum(1 for s in derniers.values() if -fautes < s < 0) if c.get("est_course") else 0
    return {
        "circuit": nom_court(c.get("circuit"), c.get("longueur_m")), "type": c.get("type"), "date": c.get("debut"), "course": c.get("est_course"),
        "simulation": c.get("simulation"), "classe": c.get("classe"), "voiture": c.get("voiture"),
        "terminee": c.get("terminee"), "entiere": (c.get("vu_depuis_s") or 0) < 60,
        "h0": _heure_depart(c.get("heure_du_jour"), c.get("ecoule_s")), "position": c.get("position_classe"),
        "depart": c.get("position_depart"), "cible": rang and {"rang": rang, "num": numero(c["voitures"][cle]["nom"]),
                                                               "devant": rang < c["position_classe"]},
        "ecart": ecart, "pertes": perdu, "sans_erreur": c["position_classe"] - gagnees if gagnees else None,
        "pil": pilotes, "tours": tours_page(tours, pilotes), "tops": tops(tours), "meilleurs": _records(tours, pilotes), "relais": relais,
        "arrets": arrets, "pilotes": par_pilote, "noms_virages": noms, "virages": virages, "energie": energie,
        "moyen": _r(_moy([t["temps"] for t in propres]), 3), "trace": c.get("trace"),
        "final": final, "perdu": _r(sum(p["s"] for p in perdu), 1),
    }


# ====================================================================== préparer
def en_qualif(type_):
    """Une qualification : réservoir presque vide et tour à fond, rien d'un relais de course."""
    return (type_ or "").startswith("qualif")


def essais(archives, circuit, voiture=None, eau=False):
    """Les relais déjà roulés sur ce circuit (au moins 3 tours normaux), du plus récent au plus ancien. Sec et pluie à part :
    eau dit lesquels. Pneus froids, entrées, sorties, fautes et trafic n'y sont pas."""
    res = []
    for nom, c in archives:
        if cle_session(c) != circuit or (voiture and modele(c.get("voiture")) != voiture):
            continue
        tours = ranger(c["tours"])
        pilotes = pilotes_de(tours)
        for r in relais_faits(tours, pilotes):
            tous = [t for t in tours if r["de"] <= t["num"] <= r["a"] and t.get("complet") and tour_mouille(t) == eau
                    and t["genre"] in ("normal", "erreur", "trafic")]
            les = [t for t in _bons(tous) if t["genre"] == "normal"]
            if len(les) < 3:
                continue
            temps, secteurs = [t["temps"] for t in les], [t["secteurs"] for t in les if t.get("secteurs") and all(t["secteurs"])]
            courbe = (c.get("vitesses") or {}).get(str(r["num"])) or {}
            res.append({
                "id": f"{nom}/{r['num']}", "date": c.get("debut"), "type": c.get("type"), "qualif": en_qualif(c.get("type")), "simulation": c.get("simulation"),
                "voiture": modele(c.get("voiture")), "pilote": pilotes[r["d"]], "relais": r["num"], "ecartes": len(tous) - len(les), "piste": _r(_moy([t.get("temp_piste_c") for t in les]), 0),
                # Âge des pneus, temps, temps sans le poids de l'essence (sinon la voiture qui s'allège cache l'usure)
                "l": [[t.get("age_pneus") or i + 1, round(t["temps"], 3),
                       round(t["temps"] - EFFET_CARBURANT_DEFAUT * (t.get("carbu_fin_l") or 0), 3)] for i, t in enumerate(les)],
                "nums": [t["num"] for t in les],
                "moyen": _r(_moy(temps), 3), "meilleur": _r(min(temps), 3), "secteurs": [_r(_moy(x), 3) for x in zip(*secteurs)] if secteurs else None,
                "conso": _consommation(les, _a_energie(les)), "ratio": tri.ratio_consomme(les), "litres": _r(_moy([t.get("carbu_fin_l") for t in les]), 1),
                "chauffe": sum(t["genre"] == "chauffe" for t in tours if r["de"] <= t["num"] <= r["a"]), "eau": eau, "capacite": c.get("capacite_l"),
                "energie": _a_energie(les), "plein": 100 if _a_energie(les) else c.get("capacite_l"),
                "usure": r["usure"], "v": courbe.get("v"), "temps_v": courbe.get("temps"),
                "compose": les[0].get("compose"), "longueur": c.get("longueur_m")})
    return res


def meilleurs_tours(memes, voiture=None, n=10):
    """Mes meilleurs tours ici, un par un, toutes sessions confondues : [ceux au sec, ceux sous la pluie], n au plus de chaque.
    La voiture est celle de la dernière session, jamais mêlée à une autre ni à la fausse course."""
    memes = [c for c in memes if c["tours"] and (not voiture or modele(c.get("voiture")) == voiture)]
    ref = next((c for c in memes if not c.get("simulation")), memes[0] if memes else None)
    vus = [{**x, "date": c.get("debut")} for c in memes for eau in tops(c["tours"], n) for x in eau
           if modele(c.get("voiture")) == modele(ref.get("voiture")) and bool(c.get("simulation")) == bool(ref.get("simulation"))]
    return [sorted((x for x in vus if x["eau"] == eau), key=lambda x: x["s"])[:n] for eau in (False, True)]


def record(t, note):
    """Ce tour peut-il compter parmi mes meilleurs ? Un drapeau jaune ailleurs sur le circuit n'empêche pas un record : un
    tour vraiment ralenti sort tout seul de la liste."""
    return bool(t.get("complet") and not t.get("invalide") and note not in ("Stand", "Sortie"))


def _eau(t):
    return tour_mouille(t) or (t.get("pluie_pct") or 0) > 0


def tours_a_voir(memes, a_courbe, voiture=None):
    """Tous mes tours dont la courbe de vitesse existe, session par session, la plus récente d'abord, même voiture partout :
    [{date, type, tours: [[numéro, temps, sous la pluie, peut être un record, étiquette, pilote]]}].
    a_courbe(c) : les numéros de tour de cette session qu'on sait dessiner."""
    memes = [c for c in memes if c["tours"] and (not voiture or modele(c.get("voiture")) == voiture)]
    ref, res = next((c for c in memes if not c.get("simulation")), memes[0] if memes else None), []
    for c in memes:
        if modele(c.get("voiture")) != modele(ref.get("voiture")) or bool(c.get("simulation")) != bool(ref.get("simulation")):
            continue
        la, L = a_courbe(c), []
        for x, t in zip(tours_page(c["tours"], pilotes_de(c["tours"])), (t for t in c["tours"] if t.get("temps"))):
            if t["num"] in la and t.get("complet") and not t.get("sortie_stands") and not t.get("entree_stands"):
                L.append([t["num"], x["s"], _eau(t), record(t, x["note"]), x["note"], t.get("pilote") or "Pilote"])
        if L:
            res.append({"date": c.get("debut"), "type": c.get("type"), "tours": L})
    return res


def tops(tours, n=10):
    """Les n meilleurs tours complets d'une session : [au sec, sous la pluie]."""
    res = [[], []]
    for x, t in zip(tours_page(tours, pilotes_de(tours)), (t for t in tours if t.get("temps"))):
        if record(t, x["note"]):
            eau = _eau(t)
            res[eau].append({**{k: x[k] for k in ("n", "s", "sec", "age", "l", "e")}, "qui": t.get("pilote") or "Pilote", "eau": eau})
    return [sorted(x, key=lambda t: t["s"])[:n] for x in res]


def cout_par_defaut(voie_s=None):
    """Un arrêt type tant qu'aucun n'a été mesuré sur ce circuit : arrets_mesures = 0, la page écrit « estimée »."""
    fixe, plein, pneus = plan_course.ARRET_DEFAUT
    return {"voie_s": float(voie_s or plan_course.VOIE_STANDS_DEFAUT_S), "fixe_s": float(fixe), "plein_s": float(plein),
            "pneus_s": float(pneus), "arrets_mesures": 0, "voie_connue": voie_s is not None}


def preparer(archives, circuit, voiture=None, a_courbe=None):
    """Ce que les sessions enregistrées apprennent sur un circuit. a_courbe : voir tours_a_voir."""
    memes = [(n, c) for n, c in archives if cle_session(c) == circuit]
    _, nom, connue = next((x for x in liste_circuits(memes) if x[0] == circuit), (None, circuit, None))
    dernier = next((c for _, c in memes if c.get("trace")), {})
    cout = next((c["cout_arret"] for _, c in memes if (c.get("cout_arret") or {}).get("arrets_mesures")), None)
    bornes = dernier.get("bornes_secteurs") or [None, None]
    longueur = dernier.get("longueur_m") or 1
    vus, mouilles = (essais(memes, circuit, voiture, eau)[:30] for eau in (False, True))
    classe = next((c.get("classe") for _, c in memes if c.get("classe")), None)
    vraies = [c["tours"] for _, c in memes if not c.get("simulation")] or [c["tours"] for _, c in memes]
    return {
        "circuit": circuit, "nom": nom, "longueur": connue or dernier.get("longueur_m"),
        "essais": vus, "usure": usure_essais(vus), "essais_pluie": mouilles, "usure_pluie": usure_essais(mouilles), "chauffe": tri.par_piste(vraies),
        "pneus_jeu": next((c["pneus_total"] for _, c in memes if c.get("pneus_total") and not c.get("simulation")), None),
        "froid_defaut": plan_course.PNEUS_FROIDS_S, "durees": arret_precis.DUREES,
        "tops": meilleurs_tours([c for _, c in memes], voiture), "trace": dernier.get("trace"),
        "bornes": [_r(b / longueur, 4) if b else None for b in bornes],
        "virages": [[v["nom"], _r(v["d"] / longueur, 4)] for v in dernier.get("virages") or []],
        "numeros": _numeros(dernier),
        "comparaison": comparer([c for _, c in memes]),
        "a_voir": tours_a_voir([c for _, c in memes], a_courbe, voiture) if a_courbe else [],
        "cout": {k: _r(v, 1) if isinstance(v, float) else v for k, v in (cout or cout_par_defaut(CarteCircuit(dernier.get("circuit") or nom, dernier.get("longueur_m") or connue).voie_s() if dernier or connue else None)).items()} | {"pneus_surs": pneus_surs(classe)},
        "voitures": sorted({modele(c.get("voiture")) for _, c in memes if c.get("voiture")}),
    }


def _numeros(c):
    """[[numéro du virage, part du tour]]. Les sessions d'avant la 0.12.3 ne les ont pas : ceux du circuit."""
    if not c:
        return []
    longueur = c.get("longueur_m") or 1
    return [[n, _r(d / longueur, 4)] for n, d in c.get("numeros") or CarteCircuit(c.get("circuit"), c.get("longueur_m")).numeros()]


def _mouille(c, tour):
    """Ce tour de la session c était-il sous la pluie ? Avant la 0.13.4, sa courbe ne le dit pas : on relit le tour."""
    if "mouille" in tour:
        return tour["mouille"]
    return next((tour_mouille(t) for t in c["tours"] if t["num"] == tour["tour"]), False)


def comparer(memes):
    """Mon dernier tour face à mon meilleur ici (toutes sessions, même voiture) et à chaque voiture de la classe, sur la même
    piste : un tour sous la pluie ne se compare jamais à un tour au sec.
    memes : les sessions du circuit, la plus récente d'abord ; celle en cours y est, réécrite à chaque tour."""
    c = next((x for x in memes if x.get("comparaison")), None)
    if c is None:
        return None
    x, longueur = c["comparaison"], c.get("longueur_m") or 1
    eau = _mouille(c, x["dernier"])
    meilleur = x["meilleur"] and _mouille(c, x["meilleur"]) == eau and {**x["meilleur"], "date": None} or None
    for autre in memes:
        if autre.get("debut") == c.get("debut") or modele(autre.get("voiture")) != modele(c.get("voiture")) or bool(autre.get("simulation")) != bool(c.get("simulation")):
            continue
        for v in (autre.get("vitesses") or {}).values():
            if v.get("v") and _mouille(autre, v) == eau and (meilleur is None or v["temps"] < meilleur["temps"]):
                meilleur = {**v, "date": autre.get("debut")}
    # avant la 0.13.4 : une seule voiture, dont le tour ne disait pas la piste ; on ne la garde que si la session n'en a connu qu'une
    une = len({tour_mouille(t) for t in c["tours"]}) < 2
    rivaux = [{**p, "cle": p["nom"], "num": numero(p["nom"]), "nom": modele(p["nom"])}
              for p in x.get("rivaux", [x.get("premier")]) if p and (p["mouille"] == eau if "mouille" in p else une)]
    bornes = c.get("bornes_secteurs") or [None, None]
    return {"date": c.get("debut"), "course": bool(c.get("est_course")), "longueur": longueur, "trace": c.get("trace"),
            "bornes": [_r(b / longueur, 4) if b else None for b in bornes],
            "numeros": _numeros(c), "mouille": eau,
            "dernier": x["dernier"], "meilleur": meilleur, "rivaux": rivaux}


def liste_sessions(archives):
    """Le menu de l'écran Revoir."""
    return [{"id": n, "circuit": nom_court(c.get("circuit"), c.get("longueur_m")), "type": c.get("type"), "date": c.get("debut"),
             "tours": len(c["tours"]), "course": c.get("est_course"), "simulation": c.get("simulation"),
             "position": c.get("position_classe")} for n, c in archives if c["tours"]]
