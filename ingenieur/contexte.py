"""Le "tableau de bord" donné à l'IA à chaque question.

Un texte court et dense, en français, avec les chiffres DÉJÀ ANALYSÉS par le suivi de course
(conso moyenne, tours restants, arrêts nécessaires, économie à faire, comparaisons de secteurs
et de virages, rythme des rivaux...). Pourquoi du texte et pas du JSON : deux à trois fois moins
de mots pour l'IA, donc des réponses plus rapides, et des calculs justes (faits ici en Python,
pas par l'IA).
"""

from telemetrie.lecteur_lmu import format_duree

NOMS_ROUES = {"AVG": "AVG", "AVD": "AVD", "ARG": "ARG", "ARD": "ARD"}


def t(secondes):
    """Temps au tour lisible : 3:31.2"""
    if not secondes:
        return "-"
    m, s = divmod(secondes, 60)
    return f"{int(m)}:{s:04.1f}" if m else f"{s:.1f}"


def ts(secondes):
    """Temps de secteur : 38.42"""
    return f"{secondes:.2f}" if secondes else "-"


def signe(x, n=1, unite=" s"):
    return f"{x:+.{n}f}{unite}" if isinstance(x, (int, float)) else "-"


def duree_courte(secondes):
    if secondes is None:
        return "-"
    h, reste = divmod(int(secondes), 3600)
    m = reste // 60
    return f"{h}h{m:02d}" if h else f"{m} min"


def _ligne_secteurs(nom, sect):
    if not sect:
        return None
    return f"  {nom:<32} " + "  ".join(f"{ts(x):>6}" for x in sect[:3])


def construire_contexte(suivi):
    """Texte complet pour l'IA (environ 600 à 900 mots)."""
    e = suivi.instantane()
    if not e.get("joueur"):
        return "PAS DE TÉLÉMÉTRIE : le pilote n'est pas en piste. " + e.get("message", "")
    a = suivi.analyse()
    s, j, m, dr = e["session"], e["joueur"], e.get("meteo", {}), e.get("drapeaux", {})
    L = []
    manque = []

    # ---------------------------------------------------------------- session
    drapeau = "ROUGE" if dr.get("drapeau_rouge") else "FULL COURSE YELLOW" if dr.get("full_course_yellow") else "vert"
    jaunes = [k for k, v in dr.get("jaunes_par_secteur", {}).items() if v]
    if jaunes and drapeau == "vert":
        drapeau = "jaune en " + ", ".join(jaunes)
    if dr.get("drapeau_bleu"):
        drapeau += " + DRAPEAU BLEU pour le pilote"
    restant = f", reste {duree_courte(s['temps_restant_s'])}" if s.get("temps_restant_s") else ""
    tours_max = f", course en {s['tours_max']} tours" if s.get("tours_max") else ""
    L.append(f"SESSION : {s['type']}{' (SIMULATION DE TEST)' if e.get('simulation') else ''}, {s['circuit']} "
             f"({s['longueur_circuit_m'] / 1000:.1f} km). Drapeau {drapeau}. Écoulé {duree_courte(s['temps_ecoule_s'])}"
             f"{restant}{tours_max}. Heure locale piste {s.get('heure_du_jour') or '-'}.")
    meteo = (f"MÉTÉO : air {m.get('temp_air_c')} °C, piste {m.get('temp_piste_c')} °C, {m.get('nuages')}, "
             f"pluie {m.get('pluie_pct')} %, piste mouillée {m.get('humidite_piste_moy_pct')} %, grip {m.get('grip_piste')}.")
    if m.get("previsions"):
        meteo += " Prévisions : " + " ; ".join(
            f"{p['moment']} {p['ciel']} {p['temp_c']} °C pluie {p['risque_pluie_pct']} %" for p in m["previsions"]) + "."
    else:
        manque.append("prévisions météo")
    L.append(meteo)

    # ---------------------------------------------------------------- moi
    v = e.get("voiture", {})
    statut = []
    if j.get("aux_stands"):
        statut.append(f"AUX STANDS ({j.get('etat_stands')})")
    if j.get("tour_invalide"):
        statut.append("tour en cours INVALIDÉ")
    if j.get("penalites"):
        statut.append(f"{j['penalites']} pénalité(s) à purger")
    if v.get("limites_piste_points"):
        par = s.get("limites_piste_points_par_penalite")
        statut.append(f"limites de piste {v['limites_piste_points']} point(s)" + (f" sur {par}" if par else ""))
    L.append(f"PILOTE : P{j['position']} au général, P{j['position_classe']} sur {a['rivaux'].get('voitures_classe', '?')} "
             f"en {j['classe']} ({j['voiture']}). Tour {j['tours_completes'] + 1}, secteur {j.get('secteur_actuel')}, "
             f"{(j.get('distance_tour_m') or 0) / 1000:.1f} km dans le tour. {j.get('arrets', 0)} arrêt(s). "
             + (" ; ".join(statut) + "." if statut else ""))

    # ---------------------------------------------------------------- rythme
    r = a["rythme"]
    rythme = (f"RYTHME : dernier tour {t(r['dernier'])}"
              + ("" if r.get("dernier_propre") in (True, None) else " (non représentatif : stands, jaune ou invalidé)")
              + f", meilleur {t(r['meilleur'])}")
    if r["moyenne_3"]:
        rythme += f", moyenne des 3 derniers tours propres {t(r['moyenne_3'])}"
    if r["regularite"] is not None:
        rythme += f", régularité ±{r['regularite']:.2f} s"
    if r["tendance_relais_s_par_tour"] is not None:
        rythme += f", tendance du relais {signe(r['tendance_relais_s_par_tour'], 2)}/tour"
    if r.get("delta_live") is not None and not j.get("aux_stands"):
        rythme += f". Delta en direct sur le meilleur tour : {signe(r['delta_live'], 2)}"
    tours = [f"T{n} {t(x)}{'' if p else '*'}" for n, x, p in r["derniers"]]
    if tours:
        rythme += ". Derniers tours : " + ", ".join(tours) + " (* = non représentatif)"
    L.append(rythme + ".")

    # ---------------------------------------------------------------- secteurs
    sc = a["secteurs"]
    lignes = [_ligne_secteurs("mon dernier tour", sc.get("dernier")),
              _ligne_secteurs("ma moyenne 3 tours", sc.get("moi_moyenne_3")),
              _ligne_secteurs("mes meilleurs secteurs", sc.get("meilleurs_perso")),
              _ligne_secteurs("meilleurs de la classe", sc.get("meilleurs_classe"))]
    for cle, nom in (("devant", "voiture devant"), ("derriere", "voiture derrière")):
        if sc.get(cle):
            lignes.append(_ligne_secteurs(f"{nom} (dernier tour)", sc[cle].get("secteurs")))
            if sc[cle].get("moyenne_3"):
                lignes.append(_ligne_secteurs(f"{nom} (moy. 3 tours)", sc[cle]["moyenne_3"]))
    lignes = [x for x in lignes if x]
    if lignes:
        entete = "SECTEURS (s)" + " " * 25 + "S1      S2      S3"
        ideal = f"  Tour idéal (somme de mes meilleurs secteurs) : {t(sc['tour_ideal'])}." if sc.get("tour_ideal") else ""
        L.append(entete + "\n" + "\n".join(lignes) + ("\n" + ideal if ideal else ""))
    else:
        manque.append("temps par secteur (pas encore de tour complet)")

    # ---------------------------------------------------------------- virages
    vg = a.get("virages", {})
    if vg.get("disponible") and vg.get("comparaisons"):
        bloc = [f"VIRAGES ({vg['nb_virages']} repérés automatiquement sur la courbe de vitesse ; repère = km depuis la ligne "
                "et vitesse mini). Comparaison de mon dernier tour mesuré :"]
        for c in vg["comparaisons"]:
            pertes = ", ".join(f"virage {x['virage']} (km {x['km']}, {x['ma_vitesse_mini']} contre {x['sa_vitesse_mini']} km/h mini) "
                               f"{x['perte_s']:+.2f} s" for x in c["plus_grosses_pertes"]) or "aucune notable"
            gains = ", ".join(f"virage {x['virage']} (km {x['km']}) {x['perte_s']:+.2f} s" for x in c["plus_gros_gains"]) or "aucun notable"
            bloc.append(f"  contre {c['contre']} ({c['voiture']}), bilan {c['total_mesure_s']:+.2f} s : "
                        f"je perds : {pertes} ; je gagne : {gains}.")
        L.append("\n".join(bloc))
    else:
        manque.append("comparaison virage par virage (" + vg.get("raison", "pas encore assez de tours") + ")")

    # ---------------------------------------------------------------- carburant et stratégie
    cb, st = a["carburant"], a["strategie"]
    if cb.get("litres") is not None:
        txt = f"CARBURANT : {cb['litres']:.1f} L" + (f" sur {cb['capacite_l']:.0f} L" if cb.get("capacite_l") else "")
        if cb["conso_moy"]:
            txt += (f", conso {'ESTIMÉE sur ce tour' if cb['estimation_provisoire'] else 'moyenne 3 derniers tours'} "
                    f"{cb['conso_moy']:.2f} L/tour")
            if len(cb["conso_derniers"]) > 1:
                txt += f" (derniers tours : {', '.join(f'{x:.2f}' for x in cb['conso_derniers'])})"
            txt += f", autonomie {cb['tours_restants_essence']} tours"
        else:
            manque.append("conso par tour (pas encore de tour complet mesuré)")
        if cb.get("tour_actuel_conso_l") is not None:
            txt += f". Ce tour-ci : {cb['tour_actuel_conso_l']:.2f} L consommés à {round(cb['fraction_tour'] * 100)} % du tour"
        L.append(txt + ".")
    if cb.get("ve_pct") is not None:
        txt = f"ÉNERGIE VIRTUELLE : {cb['ve_pct']:.1f} %"
        if cb["conso_ve_moy"]:
            txt += f", {cb['conso_ve_moy']:.2f} %/tour"
            if len(cb["conso_ve_derniers"]) > 1:
                txt += f" (derniers : {', '.join(f'{x:.2f}' for x in cb['conso_ve_derniers'])})"
            txt += f", autonomie {cb['tours_restants_ve']} tours"
        L.append(txt + ".")
    strat = []
    if cb.get("tours_restants") is not None:
        strat.append(f"autonomie réelle {cb['tours_restants']} tours (limitée par {cb['limitant']}) : "
                     f"encore {st.get('tours_complets_restants')} tour(s) complet(s) après celui-ci, "
                     f"dernier tour possible = tour {st.get('dernier_tour_possible')}")
    if st.get("tours_avant_arrivee") is not None:
        strat.append(f"arrivée estimée dans {st['tours_avant_arrivee']} tours (tour {st['tour_arrivee']}, "
                     f"{'selon le temps restant et mon rythme' if st.get('base_fin') == 'temps' else 'nombre de tours'})")
    if st.get("tours_par_relais_plein"):
        strat.append(f"relais complet = {st['tours_par_relais_plein']} tours")
    if st.get("arrets_necessaires") is not None:
        if st["arrets_necessaires"] == 0:
            strat.append(f"PAS D'ARRÊT NÉCESSAIRE jusqu'à l'arrivée (marge {st.get('marge_a_l_arrivee_tours')} tour"
                         + (f", {st['marge_a_l_arrivee_l']} L" if st.get("marge_a_l_arrivee_l") is not None else "") + ")")
        else:
            strat.append(f"{st['arrets_necessaires']} arrêt(s) encore nécessaire(s)")
            if st.get("un_arret_de_moins_economie_pct") is not None:
                strat.append(f"un arrêt de moins = économiser {st['un_arret_de_moins_economie_pct']} % sur toute la fin "
                             f"de course ({st['un_arret_de_moins_avis']})")
            if st.get("fenetre_dernier_arret_a_partir_du_tour"):
                strat.append(f"dernier arrêt possible à partir du tour {st['fenetre_dernier_arret_a_partir_du_tour']}")
            if st.get("essence_a_mettre_pour_finir_l"):
                strat.append(f"pour finir : mettre environ {st['essence_a_mettre_pour_finir_l']} L"
                             + (f" et {st['energie_a_mettre_pour_finir_pct']} % d'énergie" if st.get("energie_a_mettre_pour_finir_pct") else ""))
    plus = st.get("un_tour_de_plus")
    if plus:
        detail = []
        for res in ("énergie virtuelle", "essence"):
            if res in plus:
                x = plus[res]
                unite = "%" if res.startswith("é") else "L"
                if x["economie_pct"] <= 0:
                    detail.append(f"{res} : déjà suffisant")
                else:
                    detail.append(f"{res} : viser {x['cible_par_tour']} {unite}/tour, soit {x['economie_pct']} % d'économie")
        strat.append(f"pour UN TOUR DE PLUS sur ce relais ({plus['tours_vises']} tours au lieu de {plus['tours_vises'] - 1}) : "
                     + " ; ".join(detail))
    if cb.get("arret_estime_s"):
        strat.append(f"durée d'arrêt estimée par le jeu {cb['arret_estime_s']:.0f} s")
    if strat:
        L.append("STRATÉGIE (calculée) : " + " ; ".join(strat) + ".")

    # ---------------------------------------------------------------- pneus et freins
    pn = a.get("pneus", {})
    if pn.get("roues"):
        bloc = [f"PNEUS ({pn.get('compose') or '?'}, {pn['tours_sur_ces_pneus']} tours dessus) : "
                "usure restante, usure/tour, temp. int/centre/ext, pression, frein"]
        for nom, x in pn["roues"].items():
            ligne = (f"  {nom} : {x['usure_restante']:.0f} %, {x['usure_par_tour'] if x['usure_par_tour'] is not None else '-'} %/tour, "
                     f"{'/'.join(f'{y:.0f}' for y in x['temp_int_centre_ext'])} °C"
                     + (f" (optimum {x['temp_optimale']:.0f})" if x.get("temp_optimale") else "")
                     + f", {x['pression_kpa']:.0f} kPa, frein {x['temp_frein'] or '-'} °C")
            if x.get("frein_restant_pct") is not None:
                ligne += f" (usure frein : reste {x['frein_restant_pct']} %)"
            if x.get("usure_fin_relais") is not None:
                ligne += f" ; fin de relais ≈ {x['usure_fin_relais']:.0f} %"
            if x.get("usure_fin_double_relais") is not None:
                ligne += f", fin d'un double relais ≈ {x['usure_fin_double_relais']:.0f} %"
            if x.get("indice"):
                ligne += f" ; {x['indice']}"
            if x.get("creve"):
                ligne += " ; CREVÉ"
            bloc.append(ligne)
        L.append("\n".join(bloc))

    # ---------------------------------------------------------------- dégâts et voiture
    dg = e.get("degats", {})
    deg = []
    if dg.get("carrosserie"):
        deg.append("carrosserie " + ", ".join(f"{z} {'IMPORTANT' if n >= 2 else 'léger'}" for z, n in dg["carrosserie"].items()))
    if dg.get("aero_degats_pct"):
        deg.append(f"aéro {dg['aero_degats_pct']} %")
    if dg.get("suspension_degats_pct") and any(dg["suspension_degats_pct"]):
        deg.append("suspension " + ", ".join(f"{r} {x} %" for r, x in zip(NOMS_ROUES, dg["suspension_degats_pct"]) if x))
    for cle, nom in (("crevaisons", "crevaison"), ("roues_detachees", "roue détachée")):
        if dg.get(cle):
            deg.append(f"{nom} {', '.join(dg[cle])}")
    if dg.get("pieces_detachees"):
        deg.append("pièce détachée")
    if dg.get("surchauffe_moteur"):
        deg.append("MOTEUR EN SURCHAUFFE")
    if dg.get("dernier_choc_temps_s") and dg.get("dernier_choc_force", 0) >= 1000:
        il_y_a = s["temps_ecoule_s"] - dg["dernier_choc_temps_s"]
        deg.append(f"dernier choc il y a {duree_courte(il_y_a)} (force {dg['dernier_choc_force']})")
    if dg.get("reparation_estimee_s"):
        deg.append(f"réparation estimée {dg['reparation_estimee_s']:.0f} s")
    source = "" if e.get("api_rest_ok") else " (détail aéro/suspension indisponible : API du jeu muette)"
    L.append("DÉGÂTS : " + ("; ".join(deg) if deg else "aucun dégât détecté") + source + ".")
    if v:
        L.append(f"VOITURE : eau {v.get('temp_eau_c')} °C, huile {v.get('temp_huile_c')} °C, TC {v.get('tc')}/{v.get('tc_max')}, "
                 f"ABS {v.get('abs')}/{v.get('abs_max')}, carto moteur {v.get('carto_moteur')}, "
                 f"frein avant {v.get('repartition_frein_avant_pct')} %, batterie {e.get('carburant', {}).get('batterie_pct')} %.")

    # ---------------------------------------------------------------- rivaux
    rv = a.get("rivaux", {})
    bloc = []
    for f in rv.get("classe", []) + rv.get("general", []):
        if f.get("ecart_tours"):
            ecart = f"{abs(f['ecart_tours'])} tour(s) {'devant' if f['ecart_tours'] < 0 else 'derrière'}"
        elif f.get("ecart_s") is not None:
            ecart = f"{abs(f['ecart_s']):.1f} s {'devant' if f['ecart_s'] < 0 else 'derrière'}"
        else:
            ecart = "écart inconnu"
        ligne = (f"  {f['role']} : P{f['position_classe']} {f['classe']} {f['voiture']} ({f['pilote']}), {ecart}, "
                 f"dernier {t(f['dernier'])}, moy. 3 tours {t(f['moyenne_3'])}, meilleur {t(f['meilleur'])}, "
                 f"{f.get('arrets', 0)} arrêt(s)")
        if f.get("tours_depuis_arret") is not None:
            ligne += f", {f['tours_depuis_arret']} tours depuis {'son arrêt' if f.get('arrets') else 'le départ'}"
            if f.get("relais_typique_tours"):
                ligne += f" (relais habituel {f['relais_typique_tours']})"
        if f.get("aux_stands"):
            ligne += ", AUX STANDS"
        if f.get("je_suis_plus_rapide_de_s_par_tour") is not None:
            d = f["je_suis_plus_rapide_de_s_par_tour"]
            ligne += f" ; sur les derniers tours, moi {'plus rapide' if d > 0 else 'plus lent'} de {abs(d):.2f} s/tour"
        if f.get("rattrape_dans_tours"):
            ligne += f", je le rattrape dans ≈ {f['rattrape_dans_tours']} tours"
        if f.get("sur_moi_dans_tours"):
            ligne += f", il sera sur moi dans ≈ {f['sur_moi_dans_tours']} tours"
        bloc.append(ligne)
    if bloc:
        L.append("RIVAUX :\n" + "\n".join(bloc))

    # ---------------------------------------------------------------- événements / annonces
    if a.get("evenements"):
        L.append("ÉVÉNEMENTS RÉCENTS : " + " | ".join(
            f"{('T' + str(ev['tour']) + ' ') if ev.get('tour') else ''}{ev['texte']}" for ev in a["evenements"][-6:]))
    if a.get("annonces"):
        L.append("DÉJÀ ANNONCÉ À LA RADIO : " + " | ".join(txt for _, txt in a["annonces"]))
    if manque:
        L.append("NON DISPONIBLE POUR L'INSTANT : " + " ; ".join(manque) + ".")
    return "\n".join(L)


def resume_court(suivi):
    """Une ligne pour le journal de l'application."""
    e = suivi.instantane()
    j = e.get("joueur")
    if not j:
        return e.get("message", "pas en piste")
    cb = suivi.analyse().get("carburant", {})
    return (f"P{j['position_classe']} classe, tour {j['tours_completes'] + 1}, "
            f"autonomie {cb.get('tours_restants') or '-'} tours, {format_duree(e['session']['temps_ecoule_s'])}")
