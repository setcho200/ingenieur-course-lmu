"""Scénarios « et si… ? » du stratège, calculés en local (zéro jeton).

Comme le Race Strategist de Simulator Controller ou l'onglet stratégie de LMU Engineer, le stratège
doit pouvoir répondre tout de suite à « et si je rentre maintenant ? », « et sous FCY ? », « on
double les pneus ? », « un tour de plus ? ». Ces calculs sont faits ici, à partir des analyses du
suivi de course, et envoyés au stratège dans un bloc SCÉNARIOS déjà chiffré : l'IA ne calcule rien,
elle choisit et formule.
"""

# Sous Full Course Yellow, tout le monde roule à 80 km/h : un arrêt coûte beaucoup moins par rapport
# aux autres. Ordre de grandeur WEC : environ la moitié de la perte habituelle (estimation).
FACTEUR_FCY = 0.5
USURE_MINI_DOUBLE = 45  # % restant au pire en fin de double relais pour conseiller de doubler


def _ecarts_classe(etat):
    """Écart en secondes (positif = derrière moi) des voitures de ma classe, au même tour."""
    j = etat.get("joueur", {})
    moi = next((l for l in etat.get("classement", []) if l.get("est_joueur") or l.get("_id") == j.get("_id")), None)
    if not moi or moi.get("ecart_leader_s") is None:
        return []
    res = []
    for l in etat.get("classement", []):
        if l is moi or l.get("classe") != moi.get("classe") or l.get("statut", "en course") != "en course":
            continue
        if l.get("ecart_leader_s") is None or (l.get("tours_derriere_leader") or 0) != (moi.get("tours_derriere_leader") or 0):
            continue
        res.append((l.get("voiture"), round(l["ecart_leader_s"] - moi["ecart_leader_s"], 1), l.get("aux_stands")))
    return res


def places_perdues(etat, perte_s):
    """Combien de voitures de ma classe passeraient devant si je perdais perte_s secondes, et lesquelles."""
    derriere = sorted((e, v) for v, e, stands in _ecarts_classe(etat) if 0 < e < perte_s and not stands)
    return len(derriere), [v for _, v in derriere]


def _nom(voiture):
    import re
    return re.sub(r"\s*#\s*(\d+)", r" numéro \1", voiture or "").strip()


def scenarios(suivi):
    """Les scénarios chiffrés, en lignes de texte (liste vide si pas encore assez de données)."""
    a, e = suivi.analyse(), suivi.instantane()
    st, cb, pn = a.get("strategie") or {}, a.get("carburant") or {}, a.get("pneus") or {}
    # Ce que le stratège avancé du suivi calcule déjà (CALCULS DU STRATÈGE) n'est pas répété ici.
    sa = a.get("strategie_avancee") or {}
    j = e.get("joueur", {})
    lignes = []
    perte = st.get("perte_arret_s")
    fenetre = st.get("fenetre_prochain_arret") or {}
    pos = j.get("position_classe")

    # 1) Box maintenant
    if perte:
        n, qui = places_perdues(e, perte)
        cout = st.get("cout_arret") or {}
        n = cout.get("places_perdues", n)
        qui = cout.get("voitures_qui_passent", qui)
        txt = f"BOX CE TOUR : perte ≈ {perte:.0f} s, {n} place(s) perdue(s)"
        if pos:
            txt += f", ressortie P{cout.get('position_classe_apres', pos + n)} en classe"
        if qui:
            txt += " (passent devant : " + ", ".join(_nom(v) for v in qui[:3]) + ")"
        lignes.append(txt + ".")

    # 2) Rester dehors jusqu'au bout de la fenêtre
    if fenetre.get("au_plus_tard"):
        txt = f"RESTER DEHORS : au plus tard fin du tour {fenetre['au_plus_tard']}"
        if fenetre.get("au_plus_tot"):
            txt += f" (fenêtre ouverte depuis le tour {fenetre['au_plus_tot']})"
        if cb.get("tours_restants") is not None:
            txt += f", autonomie {cb['tours_restants']:.1f} tours ({cb.get('limitant', 'carburant')})"
        lignes.append(txt + ".")

    # 3) Box sous Full Course Yellow (le suivi ne le chiffre que pendant une FCY ; ici, d'avance)
    if perte and not (sa.get("fcy") or {}).get("actif"):
        perte_fcy = perte * FACTEUR_FCY
        n_fcy, qui_fcy = places_perdues(e, perte_fcy)
        txt = (f"SI FULL COURSE YELLOW : un arrêt ne coûterait qu'environ {perte_fcy:.0f} s (estimation), "
               f"{n_fcy} place(s) perdue(s), soit {perte - perte_fcy:.0f} s gagnées par rapport à un arrêt normal")
        if fenetre.get("au_plus_tot") and j.get("tours_completes") is not None \
                and j["tours_completes"] + 1 < fenetre["au_plus_tot"]:
            txt += f" ; mais avant le tour {fenetre['au_plus_tot']}, rentrer coûterait un arrêt de plus d'ici l'arrivée"
        if (e.get("drapeaux") or {}).get("full_course_yellow"):
            txt = "FULL COURSE YELLOW EN COURS. " + txt
        lignes.append(txt + ".")

    # 4) Doubler les pneus
    roues = pn.get("roues") or {}
    if roues and not sa.get("doubler_pneus"):
        pire = min(roues, key=lambda r: roues[r].get("usure_fin_double_relais", 100))
        fin = roues[pire].get("usure_fin_double_relais")
        if fin is not None:
            avis = "possible" if fin >= USURE_MINI_DOUBLE else "déconseillé, pneus trop usés"
            lignes.append(f"DOUBLER LES PNEUS : {pire} à ≈ {fin:.0f} % à la fin du prochain relais : {avis}"
                          f" (seuil {USURE_MINI_DOUBLE} %), sur {pn.get('tours_sur_ces_pneus', '?')} tours de pneus "
                          f"aujourd'hui.")

    # 5) Un tour de plus / un arrêt de moins
    plus = st.get("un_tour_de_plus") or {}
    if plus.get("tours_vises"):
        cibles = [f"{k} : {v['cible_par_tour']} {'L' if k == 'essence' else '%'} par tour "
                  f"(économiser {v['economie_pct']:.1f} %)"
                  for k, v in plus.items() if isinstance(v, dict) and v.get("cible_par_tour") is not None]
        if cibles:
            lignes.append(f"UN TOUR DE PLUS ({plus['tours_vises']} tours sur ce relais) : " + " ; ".join(cibles) + ".")
    if st.get("un_arret_de_moins_economie_pct") is not None:
        lignes.append(f"UN ARRÊT DE MOINS : économiser {st['un_arret_de_moins_economie_pct']:.1f} % jusqu'à "
                      f"l'arrivée ({st.get('un_arret_de_moins_avis', '?')}).")

    # 6) Arrêts des rivaux directs (si le suivi connaît leur autonomie)
    for r in ([] if sa.get("undercut") else (a.get("rivaux") or {}).get("classe", [])[:2]):
        dans = r.get("arret_dans_tours", r.get("tours_avant_arret"))
        estime = ""
        if dans is None and r.get("tours_depuis_arret") is not None and st.get("tours_par_relais_plein"):
            # Sans sa conso, on suppose un relais aussi long que le nôtre (même classe, même règlement).
            dans = max(0.0, st["tours_par_relais_plein"] - r["tours_depuis_arret"])
            estime = " (estimation : relais aussi long que le tien)"
        if dans is None or r.get("aux_stands"):
            continue
        moi = cb.get("tours_restants")
        txt = f"{r.get('role', 'rival')} {_nom(r.get('voiture'))} : s'arrête dans ≈ {dans:.0f} tour(s){estime}"
        if moi is not None:
            if dans < moi - 0.5:
                txt += " AVANT toi : overcut possible (reste dehors, attaque pendant son arrêt) ou undercut en rentrant juste avant lui"
            elif dans > moi + 0.5:
                txt += " APRÈS toi : il pourra tenter l'overcut, attaque dès ta sortie des stands"
        lignes.append(txt + ".")
    return lignes


def bloc(suivi):
    """Le bloc SCÉNARIOS du tableau du stratège (texte vide si rien à dire)."""
    try:
        lignes = scenarios(suivi)
    except Exception:
        return ""
    return ("SCÉNARIOS (déjà calculés, et si…) :\n  " + "\n  ".join(lignes)) if lignes else ""
