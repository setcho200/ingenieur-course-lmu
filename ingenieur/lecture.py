"""LA LECTURE DE L'INGÉNIEUR : ce que les chiffres VEULENT DIRE pour le pilote, en mots simples.

Un vrai ingénieur ne lit pas ses écrans à voix haute : il les regarde, se fait une idée (« les pneus tiennent »,
« il ne te menace pas »), et c'est cette idée qu'il dit. Ce module fait ce passage du chiffre au sens, en Python,
donc toujours juste et sans jeton. L'IA part de là ; les chiffres exacts restent dans le tableau pour quand il les
demande.

lire(suivi) -> [(thème, gravité, phrase)] ; gravité 0 = tout va bien, 1 = à savoir, 2 = à régler, 3 = tout de suite.
"""

ROUES = {"AVG": "avant gauche", "AVD": "avant droit", "ARG": "arrière gauche", "ARD": "arrière droit"}
# Comparé au maximum de chaque tour. Acier : 780 à 830 °C à tous les tours à Indianapolis (Huracán LMGT3, 30 déc. 2026), sans
# usure ni perte de freinage ; le seuil d'avant (600) criait au feu en permanence. Carbone : pas encore mesuré dans LMU.
FREINS_CHAUDS_C = {"acier": 900, "carbone": 800}


def marque(voiture):
    """« Porsche 963 #6 » -> « Porsche » : à la radio, on dit la marque, pas la référence."""
    mots = (voiture or "").split()
    if not mots:
        return "voiture"
    return "Aston Martin" if mots[0] == "Aston" else mots[0]


def nom_rival(voiture):
    """« la Porsche », « l'Alpine »."""
    m = marque(voiture)
    return f"l'{m}" if m[0] in "AEIOUÉ" else f"la {m}"


def _tours(n):
    n = int(n)
    return f"{n} tour{'s' if n > 1 else ''}"


def _autonomie(a, e):
    cb, st = a.get("carburant") or {}, a.get("strategie") or {}
    if (a.get("session") or {}).get("categorie") == "qualification":
        return None
    reste = cb.get("tours_restants")
    if reste is None:
        return ("autonomie", 0, "pas encore mesurable, il faut un tour complet") if cb.get("litres") is not None else None
    quoi = "l'énergie" if (cb.get("limitant") or "").startswith("énergie") else "l'essence"
    if (a.get("session") or {}).get("categorie") == "course" and st.get("arrets_necessaires") == 0:
        return "autonomie", 0, "il va au bout sans s'arrêter"
    if cb.get("energie_inconnue"):
        return ("autonomie", 1, "l'essence suffit, mais son énergie virtuelle n'est pas lisible : c'est elle qui décide de "
                "l'arrêt, il doit la surveiller sur son volant")
    if reste <= 1.2:
        return "autonomie", 3, f"{quoi} ne tient pas un tour de plus : il doit rentrer à la fin de ce tour"
    if reste <= 2.5:
        return "autonomie", 2, f"l'arrêt approche, {quoi} tient encore {_tours(reste)}, pas plus"
    return "autonomie", 0, f"tranquille, {quoi} tient encore {_tours(reste)} avant l'arrêt"


def _pneus(a, e):
    pn = a.get("pneus") or {}
    roues = pn.get("roues") or {}
    if not roues:
        return None
    creves = [r for r, x in roues.items() if x.get("creve")] or (e.get("degats") or {}).get("crevaisons") or []
    if creves:
        return "pneus", 3, f"crevaison {ROUES.get(creves[0], creves[0])} : rentrer doucement, tout de suite"
    fin = {r: x["usure_fin_relais"] for r, x in roues.items() if x.get("usure_fin_relais") is not None}
    pire = min(fin or roues, key=lambda r: fin[r] if fin else roues[r]["usure_restante"])
    niveau = fin[pire] if fin else roues[pire]["usure_restante"]
    if niveau >= 60:
        gravite, phrase = 0, "ils tiennent le relais sans souci"
    elif niveau >= 40:
        gravite, phrase = 1, f"ils tiendront le relais, mais l'{ROUES[pire]} sera bien entamé : pas de glissades inutiles"
    else:
        gravite, phrase = 2, f"l'{ROUES[pire]} finira le relais très usé : à ménager dès maintenant"
    chauds = [r for r, x in roues.items() if (x.get("ecart_optimum") or 0) >= 8]
    froids = [r for r, x in roues.items() if (x.get("ecart_optimum") or 0) <= -15]
    if chauds:
        phrase += f" ; l'{ROUES[chauds[0]]} chauffe trop"
        gravite = max(gravite, 1)
    elif len(froids) >= 3:
        phrase += " ; ils sont encore froids, prudence quelques virages"
        gravite = max(gravite, 1)
    else:
        tiedes = [r for r, x in roues.items() if (x.get("ecart_optimum") or 0) <= -5]
        if tiedes:
            essieux = {r[:2] for r in tiedes}  # AV ou AR
            phrase += (" ; l'arrière est encore un peu froid" if essieux == {"AR"} else
                       " ; l'avant est encore un peu froid" if essieux == {"AV"} else " ; ils sont encore un peu froids")
    return "pneus", gravite, phrase


def _freins(a, e):
    fr = a.get("freins") or {}
    if not fr.get("dernier_av"):
        return None
    limite = FREINS_CHAUDS_C["acier" if any(x in ((e.get("joueur") or {}).get("classe") or "") for x in ("GT", "LMP3")) else "carbone"]
    exces = fr["dernier_av"] - limite
    if exces > 100:
        return "freins", 2, "beaucoup trop chauds à l'avant : lever un peu avant de freiner pendant quelques tours"
    if exces > 0:
        ou = f" (surtout {fr['ou_av']})" if fr.get("ou_av") else ""
        return "freins", 1, f"un peu chauds à l'avant{ou}, rien de grave"
    return "freins", 0, "dans la bonne plage, rien à changer"


def _rival(a, role):
    return next((r for r in (a.get("rivaux") or {}).get("classe") or [] if r.get("role", "").startswith(role)), None)


def _arret_avant_moi(a, r):
    """Le rival doit s'arrêter avant le pilote (calcul du muret) : souvent la vraie raison d'attendre ou de laisser passer."""
    return bool(r.get("voiture")) and r["voiture"] in ((a.get("muret") or {}).get("s_arretent_avant_moi") or [])


def _devant(a, e):
    r = _rival(a, "devant")
    if not r or (r.get("ecart_s") is None and not r.get("ecart_tours")):
        return None
    if r.get("aux_stands"):
        return "devant", 1, "devant, ça s'arrête aux stands"
    if r.get("ecart_tours"):
        return "devant", 0, f"la voiture devant a {_tours(abs(r['ecart_tours']))} d'avance, pas la peine de la regarder"
    ecart, v, tours = abs(r["ecart_s"]), r.get("je_suis_plus_rapide_de_s_par_tour"), r.get("rattrape_dans_tours")
    arret = " ; elle s'arrête avant lui" if _arret_avant_moi(a, r) else ""
    if ecart < 0.7:
        return "devant", 1, f"le pilote est dans les roues de la voiture devant, à portée d'attaque{arret}"
    if v is not None and v >= 0.1 and tours and tours <= 15:
        return "devant", 0, f"le pilote revient sur la voiture devant, au contact dans {_tours(max(1, round(tours)))} environ : trop loin pour attaquer maintenant{arret}"
    if v is not None and v <= -0.1:
        return "devant", 0, f"la voiture devant s'éloigne doucement, inutile que le pilote s'épuise{arret}"
    return "devant", 0, f"même rythme, écart stable{arret}"


def _derriere(a, e):
    r = _rival(a, "derri")
    if not r or (r.get("ecart_s") is None and not r.get("ecart_tours")):
        return None
    if r.get("aux_stands"):
        return "derrière", 0, "la voiture derrière s'arrête aux stands, le pilote est tranquille"
    if r.get("ecart_tours"):
        return "derrière", 0, "personne ne le menace derrière"
    ecart, v, tours = abs(r["ecart_s"]), r.get("je_suis_plus_rapide_de_s_par_tour"), r.get("sur_moi_dans_tours")
    if ecart < 0.7:
        # Sans le rythme, l'IA en inventait un (« laisse-le passer, il va plus vite » alors qu'il est plus lent).
        plus = ("" if v is None else ", et elle a plus de rythme que lui" if v <= -0.1 else
                ", mais elle est plus lente que lui sur les derniers tours" if v >= 0.1 else ", au même rythme que lui")
        arret = " ; elle s'arrête avant lui" if _arret_avant_moi(a, r) else ""
        # La décision est prise ici : laissée à l'IA, elle changeait d'une réponse à l'autre.
        avis = ("" if v is None else " : à garder derrière, sans s'user" if v > -0.1 else
                " : la laisser passer coûte peu" if arret else "")
        return "derrière", 2, f"la voiture derrière colle le pilote{plus}{arret}{avis}"
    if ecart <= 1.5:  # à portée d'une erreur ou d'un arrêt anticipé : jamais « tranquille derrière »
        if v is not None and v <= -0.1:
            return "derrière", 1, "une voiture juste derrière le pilote, et elle revient"
        return "derrière", 1, "une voiture juste derrière, le pilote la tient mais elle est à portée"
    if v is not None and v <= -0.1 and tours and tours <= 15:
        return "derrière", 1, f"la voiture derrière revient, sur le pilote dans {_tours(max(1, round(tours)))} environ"
    if v is not None and v >= 0.1:
        return "derrière", 0, "le pilote creuse, pas une menace"
    return "derrière", 0, "ça reste à distance"


def _meteo(a, e):
    mt = a.get("meteo") or {}
    if not mt:
        return None
    h, seuil, pluie = mt.get("humidite_piste_moy_pct") or 0, mt.get("seuil_pneus_pluie_pct") or 5, mt.get("pluie_pct") or 0
    if mt.get("avis_pneus"):
        if h >= seuil:
            return "météo", 3, "la piste est assez mouillée pour les pneus pluie : il perd du temps en slicks"
        return "météo", 2, "la piste sèche : les slicks redeviennent plus rapides"
    if mt.get("compose_monte") == "pluie":      # avis_pneus vide : les pneus pluie sont montés et ils sont les bons
        if h >= seuil:
            return "météo", 0, f"piste mouillée{', il pleut' if pluie >= 3 else ', il ne pleut plus'} : les pneus pluie montés sont les bons"
        return "météo", 1, "il pleut mais la piste n'est presque pas mouillée : ses pneus pluie peuvent chauffer"
    if pluie >= 5:
        if h >= seuil - 2:
            return "météo", 2, f"il pleut, les slicks tiennent encore mais plus pour longtemps : pneus pluie dès {seuil:g} pour cent d'humidité"
        return "météo", 1, "il commence à pleuvoir, la piste tient encore en slicks"
    if mt.get("prevision_dementie"):
        return "météo", 0, "sec pour l'instant, et la prévision du jeu s'est déjà trompée dans cette session"
    # la prochaine pluie sérieuse, si elle est dans l'heure
    if any(p.get("en_cours") and (p.get("risque_pluie_pct") or 0) >= 50 for p in mt.get("previsions") or []):
        return "météo", 1, "sec pour l'instant, mais la pluie peut arriver d'un moment à l'autre"
    pluies = [p["dans_s"] for p in mt.get("previsions") or [] if (p.get("risque_pluie_pct") or 0) >= 50
              and p.get("dans_s") is not None and 0 < p["dans_s"] < 3600]
    if pluies:
        return "météo", 1, f"sec pour l'instant, pluie probable dans {round(min(pluies) / 300) * 5 or 5} minutes environ"
    return "météo", 0, "sec, rien à l'horizon"


def _voiture(a, e):
    dg = e.get("degats") or {}
    if dg.get("surchauffe_moteur"):
        return "voiture", 3, "le moteur surchauffe : sortir de l'aspiration"
    if dg.get("roues_detachees"):
        return "voiture", 3, "roue perdue"
    aero = dg.get("aero_degats_pct") or 0
    if dg.get("pieces_detachees"):
        return "voiture", 3, "l'aileron arrière est arraché : plus d'appui à l'arrière, rouler doucement et rentrer réparer"
    if aero >= 10 or any(n >= 2 for n in (dg.get("carrosserie") or {}).values()):
        return "voiture", 1, "abîmée"      # ce que ça coûte vraiment : lire() l'ajoute d'après la mesure
    if aero or dg.get("carrosserie"):
        return "voiture", 1, "quelques marques, rien qui change la conduite"
    return "voiture", 0, "en bon état"


def _rythme(a, e):
    r = a.get("rythme") or {}
    if not r.get("moyenne_3"):
        return None
    reg, pente = r.get("regularite"), r.get("tendance_relais_s_par_tour")
    phrase = ("très régulier" if reg is not None and reg <= 0.3 else
              "en dents de scie" if reg is not None and reg > 0.8 else "correct")
    if pente is not None and pente <= -0.1:
        phrase += ", et il va de plus en plus vite"
    elif pente is not None and pente >= 0.15:
        phrase += f", {'et' if 'scie' in phrase else 'mais'} il ralentit au fil du relais"
    return "rythme", 1 if "scie" in phrase or "ralentit" in phrase else 0, phrase


def _piste(a, e):
    dr = e.get("drapeaux") or {}
    if dr.get("drapeau_rouge"):
        return "piste", 3, "drapeau rouge, course arrêtée"
    if dr.get("full_course_yellow"):
        return "piste", 2, "full course yellow : tout le monde roule au ralenti, un arrêt coûte bien moins cher maintenant"
    return None


def _cout_du_degat(urgence):
    """Un dégât ne dit pas s'il faut réparer : seul le temps perdu, mesuré contre ses tours d'avant, le dit."""
    perte = getattr(urgence, "perte_par_tour", None)
    if perte is None:
        return 1, "abîmée, mais le temps perdu n'est pas encore mesuré : ne pas dire qu'elle est plus lente"
    if perte < 0.3:
        return 0, "marquée, mais il ne perd pas de temps : pas besoin de réparer"
    return 2, f"abîmée : il perd {perte:.1f} s par tour par rapport à ses tours d'avant le choc".replace(".", ",")


LECTURES = (_piste, _autonomie, _pneus, _freins, _devant, _derriere, _meteo, _voiture, _rythme)


def lire(suivi):
    try:
        a, e = suivi.analyse() or {}, suivi.instantane() or {}
    except Exception:
        return []
    res = []
    fcy = (e.get("drapeaux") or {}).get("full_course_yellow")
    for f in LECTURES:
        if fcy and f in (_devant, _derriere):
            continue  # au ralenti, « il s'échappe » ou « il revient » n'a aucun sens
        try:
            x = f(a, e)
        except (KeyError, TypeError, ValueError):
            x = None  # une lecture impossible ne doit jamais empêcher la réponse
        if x and x[:3] == ("voiture", 1, "abîmée"):
            x = ("voiture", *_cout_du_degat(getattr(suivi, "urgence", None)))
        if x:
            res.append(x)
    return res


def bloc(suivi):
    """La lecture, pour l'IA : le plus important d'abord."""
    lu = lire(suivi)
    if not lu:
        return ""
    graves = sorted((x for x in lu if x[1] >= 2), key=lambda x: -x[1])
    t = "LECTURE DE L'INGÉNIEUR (ton avis déjà fait, en mots simples ; « il » = le pilote) :"
    if graves:
        t += f"\n  LE PLUS IMPORTANT MAINTENANT : {graves[0][0]}, {graves[0][2]}."
    return t + "\n" + "\n".join(f"  {theme} : {phrase}." for theme, _, phrase in lu)
