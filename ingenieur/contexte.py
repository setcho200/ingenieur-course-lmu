"""Le "tableau de bord" donné à l'IA à chaque question.

Un texte court et dense, en français, avec les chiffres DÉJÀ ANALYSÉS par le suivi de course
(conso moyenne, tours restants, arrêts nécessaires, économie à faire, comparaisons de secteurs
et de virages, rythme des rivaux...). Pourquoi du texte et pas du JSON : deux à trois fois moins
de mots pour l'IA, donc des réponses plus rapides, et des calculs justes (faits ici en Python,
pas par l'IA).
"""

from telemetrie import archive, arret_precis, plan_course, stock_pneus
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


CATEGORIES = {"course": "Course", "qualification": "Qualification", "essais": "Essais", "warm-up": "Warm-up"}


def dans(secondes):
    """« dans 1 h 40 », « dans 25 min », « il y a 10 min »."""
    if secondes is None:
        return "-"
    if abs(secondes) < 90:
        return "maintenant"
    txt = duree_courte(abs(secondes)).replace("h", " h ")
    return f"dans {txt}" if secondes > 0 else f"il y a {txt}"


def ligne_session(suivi):
    """Première ligne du tableau de bord : « SESSION : Course » (Essais, Qualification, Warm-up)."""
    se = suivi.analyse().get("session", {})
    return f"SESSION : {CATEGORIES.get(se.get('categorie'), 'Essais')}."


def _ligne_secteurs(nom, sect):
    if not sect or not any(sect):
        return None
    return f"  {nom:<32} " + "  ".join(f"{ts(x):>6}" for x in sect[:3])


class _Rubriques:
    """Chaque texte ajouté est rangé dans la rubrique en cours (carburant, pneus, rivaux...)."""

    def __init__(self):
        self.rubrique = ""
        outer = self

        class _Liste(list):
            def append(self, texte):
                super().append((outer.rubrique, texte))

        self.textes, self.manques = _Liste(), _Liste()


def sections(suivi):
    """Toutes les rubriques du tableau de bord, calculées à partir du suivi de course."""
    e = suivi.instantane()
    a = suivi.analyse()
    s, j, m, dr = e["session"], e["joueur"], e.get("meteo", {}), e.get("drapeaux", {})
    R = _Rubriques()
    L, manque = R.textes, R.manques

    # ---------------------------------------------------------------- session
    drapeau = "ROUGE" if dr.get("drapeau_rouge") else "FULL COURSE YELLOW" if dr.get("full_course_yellow") else "vert"
    jaunes = [k for k, v in dr.get("jaunes_par_secteur", {}).items() if v]
    if jaunes and drapeau == "vert":
        drapeau = "jaune en " + ", ".join(jaunes)
    if dr.get("drapeau_bleu"):
        drapeau += " + DRAPEAU BLEU pour le pilote"
    restant = f", reste {duree_courte(s['temps_restant_s'])}" if s.get("temps_restant_s") else ""
    tours_max = f", course en {s['tours_max']} tours" if s.get("tours_max") else ""
    se = a.get("session", {})
    R.rubrique = "session"
    L.append(f"SESSION : {CATEGORIES.get(se.get('categorie'), 'Essais')} ({s['type']})"
             f"{' (SIMULATION DE TEST)' if e.get('simulation') else ''}, {s['circuit']} "
             f"({s['longueur_circuit_m'] / 1000:.1f} km). Drapeau {drapeau}. Écoulé {duree_courte(s['temps_ecoule_s'])}"
             f"{restant}{tours_max}. Heure locale piste {s.get('heure_du_jour') or '-'}.")
    if (e.get("fige_depuis_s") or 0) >= 5:
        L.append(f"ATTENTION : le jeu n'envoie plus rien depuis {duree_courte(e['fige_depuis_s'])} (pause ou jeu fermé). Tous "
                 "les chiffres ci-dessous datent de ce moment-là : ne les présente pas comme actuels.")
    enjeux = "ENJEUX : " + se.get("enjeux", "")
    if se.get("tours_encore_possibles") is not None:
        enjeux += f" Temps restant = environ {se['tours_encore_possibles']} tour(s) encore possible(s)."
    L.append(enjeux)
    if se.get("secteurs"):
        L.append("CIRCUIT : " + " ; ".join(se["secteurs"]) + ".")
    mt = a.get("meteo") or {}
    R.rubrique = "meteo"
    meteo = (f"PISTE ET MÉTÉO : air {m.get('temp_air_c')} °C, piste {m.get('temp_piste_c')} °C, {m.get('nuages')}, "
             f"force de la pluie qui tombe {m.get('pluie_pct')} % (pas une probabilité), humidité de la piste moyenne {m.get('humidite_piste_moy_pct')} % "
             f"(mini {m.get('humidite_piste_min_pct')}, maxi {m.get('humidite_piste_max_pct')}), grip {m.get('grip_piste')}, "
             f"pneus montés : {mt.get('compose_monte') or '?'}")
    tend = [f"{nom} {signe(mt[cle], 0, u)}" for cle, nom, u in (
        ("tendance_pluie_10min", "pluie", " pts"), ("tendance_humidite_10min", "humidité", " pts"),
        ("tendance_temp_piste_10min", "piste", " °C")) if mt.get(cle) and abs(mt[cle]) >= 1]
    if tend:
        meteo += ". Sur 10 min : " + ", ".join(tend)
    meteo += (f". Pneus pluie plus rapides dès {mt.get('seuil_pneus_pluie_pct', 5)} % d'humidité moyenne"
              + (f" : {mt['avis_pneus'].upper()}" if mt.get("avis_pneus") else ""))
    if mt.get("pluie_stable_min"):
        meteo += f". Pluie et eau sur la piste inchangées depuis {mt['pluie_stable_min']} min"
    if mt.get("prevision_dementie"):
        meteo += (f". PRÉVISION DU JEU DÉMENTIE : elle annonçait {mt['prevision_dementie']['risque_annonce_pct']} % de risque et il a plu. Ne "
                  "donne aucune heure ni aucun pourcentage de pluie à venir. S'il demande quand elle s'arrête ou arrive : dis que la prévision du "
                  "jeu n'est pas fiable ici, et ce que la mesure montre")
    elif mt.get("previsions"):
        meteo += ". Prévisions : " + " ; ".join(
            f"{'EN CE MOMENT' if p.get('en_cours') else dans(p['dans_s']) if p.get('dans_s') is not None else p['moment']} "
            f"({p['moment']} de la session) "
            f"{p['ciel']} {p['temp_c']} °C risque de pluie {p['risque_pluie_pct']} %"
            for p in mt["previsions"] if not p.get("fini"))
    else:
        manque.append("prévisions météo (API du jeu muette)")
    L.append(meteo + ".")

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
        statut.append(f"limites de piste {v['limites_piste_points']:g} point(s)" + (f" sur {par:g}" if par else ""))
    R.rubrique = "pilote"
    L.append(f"PILOTE : P{j['position']} au général, P{j['position_classe']} sur {a['rivaux'].get('voitures_classe', '?')} "
             f"en {j['classe']} ({j['voiture']}). Tour {j['tours_completes'] + 1}, secteur {j.get('secteur_actuel')}"
             + (f", {a['position_piste']['repere']}" if a.get("position_piste", {}).get("repere") else "")
             + f". {j.get('arrets', 0)} arrêt(s). "
             + (" ; ".join(statut) + "." if statut else ""))

    # ---------------------------------------------------------------- rythme
    r = a["rythme"]
    rythme = (f"RYTHME : dernier tour {t(r['dernier'])}"
              + ("" if r.get("dernier_propre") in (True, None) else " (non représentatif : stands, jaune ou invalidé)")
              + f", {_meilleur(r)}")
    if r["moyenne_3"]:
        rythme += f", moyenne des 3 derniers tours propres {t(r['moyenne_3'])}"
    for n in (5, 10):
        if r.get(f"moyenne_{n}"):
            rythme += f", sur {n} tours {t(r[f'moyenne_{n}'])}"
    if r["regularite"] is not None:
        rythme += f", régularité ±{r['regularite']:.2f} s"
    if r["tendance_relais_s_par_tour"] is not None:
        rythme += f", tendance du relais {signe(r['tendance_relais_s_par_tour'], 2)}/tour"
    if r.get("delta_live") is not None and not j.get("aux_stands"):
        rythme += f". Delta en direct sur le meilleur tour : {signe(r['delta_live'], 2)}"
    tours = [f"T{n} {t(x)}{'' if p else '*'}" for n, x, p in r["derniers"]]
    if tours:
        rythme += ". Derniers tours : " + ", ".join(tours) + " (* = non représentatif)"
    R.rubrique = "rythme"
    L.append(rythme + ".")

    # ---------------------------------------------------------------- moyennes sur N tours
    moy = a.get("moyennes") or {}
    bloc = []
    for n in sorted(moy, key=int):
        x = moy[n]
        if not x.get("nb"):
            continue
        txt = f"  {n} tours" + (f" ({x['nb']} disponibles)" if x["nb"] < int(n) else "") + f" : {t(x['temps'])}"
        if x.get("secteurs"):
            txt += " (S1 " + " S2 ".join(ts(y) for y in x["secteurs"][:2]) + f" S3 {ts(x['secteurs'][2])})"
        if x.get("conso_l"):
            txt += f", essence {x['conso_l']:.2f} L/tour"
        if x.get("conso_ve_pct"):
            txt += f", énergie {x['conso_ve_pct']:.2f} %/tour"
        if x.get("vmax"):
            txt += f", vitesse de pointe {x['vmax']:.0f} km/h"
        bloc.append(txt)
    if bloc:
        R.rubrique = "moyennes"
        L.append("MOYENNES SUR MES DERNIERS TOURS PROPRES (hors stands, jaune, invalidé) :\n" + "\n".join(bloc))

    # ---------------------------------------------------------------- vitesses de pointe
    vt = a.get("vitesses") or {}
    vm = vt.get("moi", {})
    if vm.get("dernier_tour") or vm.get("tour_en_cours"):
        def kmh(x):
            return f"{x:.0f}" if x else "-"
        txt = (f"VITESSE DE POINTE : moi {kmh(vm.get('dernier_tour') or vm.get('tour_en_cours'))} km/h au dernier tour, "
               f"meilleure {kmh(vm.get('meilleure'))}, moyenne 5 tours {kmh(vm.get('moyenne_5'))}")
        for x in vt.get("voisins", []):
            if x.get("vmax_moy_5"):
                txt += f" ; voiture {x['role']} ({x['voiture']}) {x['vmax_moy_5']:.0f}"
        c = vt.get("classe")
        if c:
            txt += f" ; classe : moyenne {c['moyenne']}, max {c['max']} ({c['plus_rapide']})"
            if c.get("rang_moi"):
                txt += f", je suis {c['rang_moi']}e sur {c['nb']}"
        R.rubrique = "vitesses"
        L.append(txt + ".")
    else:
        R.rubrique = "vitesses"
        manque.append("vitesse de pointe (pas encore de tour mesuré)")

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
        R.rubrique = "secteurs"
        L.append(entete + "\n" + "\n".join(lignes) + ("\n" + ideal if ideal else ""))
    if sc.get("ecarts"):
        bloc = ["ÉCART PAR SECTEUR, déjà calculé (moi moins lui, en s : négatif = je suis plus rapide) :"]
        for f in sc["ecarts"]:
            morceaux = []
            for cle, nom in (("dernier", "dernier tour"), ("moy_3", "moyenne 3 tours"), ("moy_5", "moyenne 5 tours")):
                if f.get(cle):
                    x = f[cle]
                    morceaux.append(f"{nom} S1 {x[0]:+.2f} S2 {x[1]:+.2f} S3 {x[2]:+.2f} (total {sum(x):+.2f})")
            role = "voiture devant" if f["role"] == "devant" else "voiture derrière"
            bloc.append(f"  contre {role} ({f['voiture']}) : " + " ; ".join(morceaux))
            if f.get("par_tour"):
                bloc.append("    tour par tour : " + " | ".join(
                    f"T{n} " + " ".join(f"{x:+.2f}" for x in e) for n, e in f["par_tour"]))
            if f.get("tendance") and all(x is not None for x in f["tendance"]):
                tend = f["tendance"]
                sens = ["stable" if abs(x) < 0.03 else ("je reprends" if x < 0 else "je perds") + f" {abs(x):.2f} s/tour"
                        for x in tend]
                bloc.append(f"    tendance : S1 {sens[0]}, S2 {sens[1]}, S3 {sens[2]}")
        R.rubrique = "secteurs"
        L.append("\n".join(bloc))
    else:
        R.rubrique = "secteurs"
        manque.append("temps par secteur (pas encore de tour complet)")

    # ---------------------------------------------------------------- virages
    vg = a.get("virages", {})
    if vg.get("disponible") and vg.get("comparaisons"):
        bloc = [f"VIRAGES ({vg['nb_virages']} repérés sur la courbe de vitesse, nommés d'après la carte du circuit ; "
                "vitesse mini en km/h ; freinage = début du freinage en mètres avant le point le plus lent, "
                "plus grand = freine plus tôt). "
                + (f"Ce que je fais d'habitude, sur mes {vg['tours_compares']} derniers tours mesurés :" if vg.get("tours_compares", 1) > 1
                   else "Comparaison de mon dernier tour mesuré :")]

        def perte(x):
            txt = (f"{x.get('nom') or 'virage ' + str(x['virage'])} {x['perte_s']:+.2f} s "
                   f"(vitesse mini {x['ma_vitesse_mini']} contre {x['sa_vitesse_mini']}")
            if x.get("mon_freinage_m") is not None and x.get("son_freinage_m") is not None:
                txt += f", freinage {x['mon_freinage_m']} m contre {x['son_freinage_m']} m"
            txt += ")"
            if x.get("diagnostic"):
                txt += f" → {x['diagnostic']}"
            return txt
        for c in vg["comparaisons"]:
            pertes = ", ".join(perte(x) for x in c["plus_grosses_pertes"]) or "aucune notable"
            gains = ", ".join(f"{x.get('nom') or 'virage ' + str(x['virage'])} {x['perte_s']:+.2f} s" for x in c["plus_gros_gains"]) or "aucun notable"
            bloc.append(f"  contre {c['contre']} ({c['voiture']}), bilan {c['total_mesure_s']:+.2f} s : "
                        f"je perds : {pertes} ; je gagne : {gains}.")
        R.rubrique = "virages"
        L.append("\n".join(bloc))
    else:
        R.rubrique = "virages"
        manque.append("comparaison virage par virage (" + vg.get("raison", "pas encore assez de tours") + ")")

    # ---------------------------------------------------------------- carburant et stratégie
    cb, st = a["carburant"], a["strategie"]
    if cb.get("litres") is not None:
        txt = f"CARBURANT : {cb['litres']:.1f} L" + (f" sur {cb['capacite_l']:.0f} L" if cb.get("capacite_l") else "")
        if cb["conso_moy"]:
            source = ("d'après ses essais" if cb.get("conso_des_essais") else "ESTIMÉE sur ce tour"
                      if cb["estimation_provisoire"] else "moyenne 3 derniers tours")
            txt += (f", conso {source} "
                    f"{cb['conso_moy']:.2f} L/tour")
            if len(cb["conso_derniers"]) > 1:
                txt += f" (derniers tours : {', '.join(f'{x:.2f}' for x in cb['conso_derniers'])})"
            txt += f", autonomie {cb['tours_restants_essence']} tours"
        else:
            R.rubrique = "carburant"
            manque.append("conso par tour (pas encore de tour complet mesuré)")
        if cb.get("tour_actuel_conso_l") is not None:
            txt += f". Ce tour-ci : {cb['tour_actuel_conso_l']:.2f} L consommés à {round(cb['fraction_tour'] * 100)} % du tour"
        R.rubrique = "carburant"
        L.append(txt + ".")
    if cb.get("ve_pct") is not None:
        txt = f"ÉNERGIE VIRTUELLE : {cb['ve_pct']:.1f} %"
        if cb["conso_ve_moy"]:
            txt += f", {cb['conso_ve_moy']:.2f} %/tour"
            if len(cb["conso_ve_derniers"]) > 1:
                txt += f" (derniers : {', '.join(f'{x:.2f}' for x in cb['conso_ve_derniers'])})"
            txt += f", autonomie {cb['tours_restants_ve']} tours"
        R.rubrique = "carburant"
        L.append(txt + ".")
    elif cb.get("energie_inconnue"):
        R.rubrique = "carburant"
        L.append("ÉNERGIE VIRTUELLE : NON TRANSMISE PAR LE JEU. Dans cette classe c'est elle qui décide de l'arrêt : "
                 "l'autonomie en essence ne suffit pas pour dire « tu as le temps ».")
    strat = []
    if cb.get("tours_restants") is not None:
        strat.append(f"autonomie réelle {cb['tours_restants']} tours (limitée par {cb['limitant']}) : "
                     f"encore {st.get('tours_complets_restants')} tour(s) complet(s) après celui-ci, "
                     f"dernier tour possible = tour {st.get('dernier_tour_possible')}")
    course = s.get("est_course", True)      # en essais, « l'arrivée » et les arrêts qui restent n'ont pas de sens
    if course and st.get("tours_avant_arrivee") is not None:
        strat.append(f"arrivée estimée dans {st['tours_avant_arrivee']} tours (tour {st['tour_arrivee']}, "
                     f"{'selon le temps restant, le leader et les arrêts à venir' if st.get('base_fin') == 'temps' else 'nombre de tours'})")
    if st.get("tours_par_relais_plein"):
        strat.append(f"relais complet = {st['tours_par_relais_plein']} tours")
    if course and st.get("arrets_necessaires") is not None:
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
            if st.get("essence_a_mettre_pour_finir_l") and not (a.get("strategie_avancee") or {}).get("plan"):
                strat.append(f"pour finir il manque environ {st['essence_a_mettre_pour_finir_l']} L"
                             + (f" et {st['energie_a_mettre_pour_finir_pct']} % d'énergie" if st.get("energie_a_mettre_pour_finir_pct") else "")
                             + ", à ajouter à ce qui restera à l'arrêt (le menu des stands demande le niveau TOTAL visé)")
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
    fen = st.get("fenetre_prochain_arret")
    if fen:
        strat.append(f"FENÊTRE DU PROCHAIN ARRÊT : du tour {fen['au_plus_tot']} (au plus tôt pour garder le même nombre "
                     f"d'arrêts) au tour {fen['au_plus_tard']} (au plus tard, autonomie)")
    pn_ = a.get("pneus", {}).get("roues", {})
    fins = {r: x["usure_fin_relais"] for r, x in pn_.items() if x.get("usure_fin_relais") is not None}
    if fins:
        pire = min(fins, key=fins.get)
        strat.append(f"pneus à la fin de ce relais ≈ {fins[pire]:.0f} % au pire ({pire})")
    if st.get("perte_arret_s"):
        txt = (f"UN ARRÊT COÛTE ≈ {st['perte_arret_s']} s "
               f"({'mesuré sur mes arrêts' if st.get('perte_arret_mesuree') else 'mesuré pendant ses essais' if (a.get('acquis') or {}).get('perte_arret') else 'estimé : durée du jeu + voie des stands'})")
        ca = st.get("cout_arret")
        if ca:
            txt += f" : si je m'arrête maintenant, je perds {ca['places_perdues']} place(s) en classe, ressortie P{ca['position_classe_apres']}"
            if ca.get("voitures_qui_passent"):
                txt += " (passent devant : " + ", ".join(ca["voitures_qui_passent"]) + ")"
            if ca.get("devant_apres"):
                txt += f", à {ca['devant_apres']['ecart_s']} s de {ca['devant_apres']['voiture']}"
            if ca.get("derriere_apres"):
                txt += f", {ca['derriere_apres']['ecart_s']} s devant {ca['derriere_apres']['voiture']}"
            if ca.get("doivent_encore_s_arreter"):
                txt += f" ; {ca['doivent_encore_s_arreter']} de ces voitures doivent bientôt s'arrêter aussi"
        strat.append(txt)
    if strat:
        R.rubrique = "strategie"
        L.append("STRATÉGIE (calculée) : " + " ; ".join(strat) + ".")

    # ---------------------------------------------------------------- pneus et freins
    pn = a.get("pneus", {})
    if pn.get("roues"):
        bloc = [f"PNEUS ({pn.get('compose') or '?'}, {'au moins ' if pn.get('age_connu') is False else ''}{pn['tours_sur_ces_pneus']} tours dessus) : "
                "usure restante, usure/tour, température du cœur de la gomme (celle à dire), surface int/centre/ext, pression, frein"]
        for nom, x in pn["roues"].items():
            ligne = (f"  {nom} : {x['usure_restante']:.0f} %, {x['usure_par_tour'] if x['usure_par_tour'] is not None else '-'} %/tour, "
                     + ("températures et pression inconnues au garage" if x["temp_int_centre_ext"] is None else
                        (f"cœur {x['temp_interne']:.0f} °C" if x.get("temp_interne") else "cœur inconnu")
                        + (f" (optimum {x['temp_optimale']:.0f})" if x.get("temp_optimale") else "")
                        + f", surface {'/'.join(f'{y:.0f}' for y in x['temp_int_centre_ext'])} °C, {x['pression_kpa']:.0f} kPa")
                     + f", frein {x['temp_frein'] or '-'} °C")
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
        bloc.append("  " + stock_pneus.lignes(a.get("stock_pneus")))
        R.rubrique = "pneus"
        L.append("\n".join(bloc))
    fr = a.get("freins") or {}
    if fr.get("dernier_av"):
        txt = (f"FREINS (température maxi par tour) : dernier tour avant {fr['dernier_av']:.0f} °C"
               + (f" ({fr['ou_av']})" if fr.get("ou_av") else "")
               + f", arrière {fr.get('dernier_ar') or 0:.0f} °C")
        if fr.get("moy5_av"):
            txt += f" ; moyenne des maxi sur 5 tours : avant {fr['moy5_av']:.0f}, arrière {fr['moy5_ar']:.0f} °C"
        usure = [f"{r} {x['frein_restant_pct']} %" for r, x in pn.get("roues", {}).items() if x.get("frein_restant_pct") is not None]
        if usure:
            txt += " ; épaisseur utile restante avant la casse " + ", ".join(usure)
        R.rubrique = "pneus"
        L.append(txt + ".")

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
        deg.append("AILERON ARRIÈRE ARRACHÉ")
    if dg.get("surchauffe_moteur"):
        deg.append("MOTEUR EN SURCHAUFFE")
    if dg.get("dernier_choc_temps_s") and dg.get("dernier_choc_force", 0) >= 1000:
        il_y_a = s["temps_ecoule_s"] - dg["dernier_choc_temps_s"]
        deg.append(f"dernier choc il y a {duree_courte(il_y_a)} (force {dg['dernier_choc_force']})")
    if dg.get("reparation_estimee_s"):
        deg.append(f"réparation estimée {dg['reparation_estimee_s']:.0f} s")
    source = "" if e.get("api_rest_ok") else " (détail aéro/suspension indisponible : API du jeu muette)"
    R.rubrique = "degats"
    L.append("DÉGÂTS : " + ("; ".join(deg) if deg else "aucun dégât détecté") + source + ".")
    fm = suivi.urgence.lignes() if hasattr(suivi, "urgence") else []
    if fm:
        L.append("FORCE MAJEURE (déjà chiffré, prime sur le PLAN DE COURSE) :\n" + "\n".join("  " + x for x in fm))
    if v:
        R.rubrique = "voiture"
        aides = [f"{nom} {v.get(cle)}/{v[cle + '_max']}" if v.get(cle + "_max") else f"pas de {nom} sur cette voiture"
                 for nom, cle in (("TC", "tc"), ("ABS", "abs"))]
        batterie = e.get("carburant", {}).get("batterie_pct")
        L.append(f"VOITURE : eau {v.get('temp_eau_c')} °C, huile {v.get('temp_huile_c')} °C, {', '.join(aides)}, "
                 + (f"carto moteur {v.get('carto_moteur')}, " if v.get("carto_moteur_max", 1) else "")
                 + f"frein avant {v.get('repartition_frein_avant_pct')} %"
                 + (f", batterie {batterie} %." if batterie is not None else ", pas de batterie hybride."))

    # ---------------------------------------------------------------- rivaux
    rv = a.get("rivaux", {})
    bloc = []
    for f in rv.get("classe", []) + rv.get("general", []):
        if f.get("ecart_tours"):
            ecart = f"{abs(f['ecart_tours'])} tour(s) {'devant' if f['ecart_tours'] < 0 else 'derrière'}"
        elif f.get("ecart_s") is not None:
            ecart = f"{abs(f['ecart_s']):.1f} s {'devant' if f['ecart_s'] < 0 else 'derrière'}"
        elif f.get("ecart_meilleur_tour_s") is not None:
            d = f["ecart_meilleur_tour_s"]
            ecart = f"meilleur tour {abs(d):.3f} s {'plus rapide' if d < 0 else 'plus lent'} que le mien"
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
        if f.get("je_suis_plus_rapide_de_s_par_tour_5") is not None:
            d5 = f["je_suis_plus_rapide_de_s_par_tour_5"]
            ligne += f" ; sur 5 tours, moi {'plus rapide' if d5 > 0 else 'plus lent'} de {abs(d5):.2f} s/tour"
            # Pas de délai tiré des 5 tours quand les derniers tours disent l'inverse : il serait faux.
            recent = f.get("je_suis_plus_rapide_de_s_par_tour")
            contredit = recent is not None and recent * d5 < 0
            if f.get("rattrape_dans_tours_5") and not contredit:
                ligne += f", rattrapé dans ≈ {f['rattrape_dans_tours_5']} tours"
            if f.get("sur_moi_dans_tours_5"):
                ligne += (", mais en ce moment il ne me rattrape plus"
                          + (" ; il reste juste derrière moi, à surveiller" if abs(f["ecart_s"]) <= 1.5 else "") if contredit else
                          f", sur moi dans ≈ {f['sur_moi_dans_tours_5']} tours")
        bloc.append(ligne)
    if bloc:
        R.rubrique = "rivaux"
        L.append("RIVAUX :\n" + "\n".join(bloc))

    _rubriques_v07_v10(R, a)

    # ---------------------------------------------------------------- événements / annonces
    if a.get("evenements"):
        R.rubrique = "evenements"
        L.append("ÉVÉNEMENTS RÉCENTS : " + " | ".join(
            f"{('T' + str(ev['tour']) + ' ') if ev.get('tour') else ''}{ev['texte']}" for ev in a["evenements"][-6:]))
    if a.get("annonces"):
        R.rubrique = "annonces"
        L.append("DÉJÀ ANNONCÉ À LA RADIO : " + " | ".join(txt for _, txt in a["annonces"]))
    if a.get("notes_veille"):
        R.rubrique = "analyse"
        L.append(ligne_analyse(a))
    return R


def _rubriques_v07_v10(R, a):
    """Muret (rivaux en carburant, pneus, arrêts), flux d'incidents, stratège avancé, coach, mémoire."""
    L = R.textes
    # ---------------------------------------------------------------- muret (V0.7)
    mu = a.get("muret") or {}
    bloc = []
    for f in mu.get("proches") or []:
        morceaux = [f"P{f['position_classe']} {f['voiture']}"]
        if f.get("ecart_s") is not None:
            morceaux.append(f"{abs(f['ecart_s']):.1f} s {'devant' if f['ecart_s'] < 0 else 'derrière'}")
        if f.get("ve_pct") is not None:
            morceaux.append(f"énergie {f['ve_pct']:.0f} %")
        elif f.get("carburant_pct") and f.get("conso_pct"):      # une essence qui ne bouge jamais n'est pas transmise
            morceaux.append(f"essence {f['carburant_pct']:.0f} %")
        if f.get("conso_ve"):
            morceaux.append(f"conso {f['conso_ve']:.2f} %/tour")
        elif f.get("conso_l"):
            morceaux.append(f"conso {f['conso_l']:.2f} L/tour")
        if f.get("arret_dans_tours") is not None:
            morceaux.append(f"doit s'arrêter dans {f['arret_dans_tours']} tours au plus tard")
        if f.get("relais_plus_long_que_moi_tours") is not None and abs(f["relais_plus_long_que_moi_tours"]) >= 0.5:
            r = f["relais_plus_long_que_moi_tours"]
            morceaux.append(f"autonomie {abs(r):.1f} tour {'de plus' if r > 0 else 'de moins'} que moi")
        if f.get("economise"):
            morceaux.append(f"ÉCONOMISE ({f['conso_vs_classe_pct']:+.1f} % de conso)")
        elif f.get("pousse"):
            morceaux.append(f"consomme plus ({f['conso_vs_classe_pct']:+.1f} %)")
        if f.get("compose"):
            age = f.get("tours_sur_pneus")
            morceaux.append(f"pneus {f['compose']} " + (f"de {age} tours" if age is not None else "d'âge inconnu")
                            + (" (doublés)" if f.get("pneus_doubles") else "")
                            + (", probable d'après la durée de son arrêt" if f.get("pneus_probables") else ""))
        if f.get("usure_pneus_min_pct") is not None:
            morceaux.append(f"gomme mini {f['usure_pneus_min_pct']:.0f} %")
        if f.get("perte_stands_s"):
            morceaux.append(f"perd {f['perte_stands_s']:.0f} s par arrêt")
        if f.get("degats"):
            morceaux.append("DÉGÂTS carrosserie")
        if f.get("aux_stands"):
            morceaux.append("AUX STANDS")
        bloc.append("  " + ", ".join(morceaux))
    if bloc:
        R.rubrique = "muret"
        entete = ("MURET (énergie et pneus des rivaux ; l'essence des Hypercar et GT3 n'est jamais connue ; "
                  "ce qui n'est pas écrit n'est pas connu)")
        if mu.get("mon_autonomie_tours") is not None:
            entete += f", mon autonomie {mu['mon_autonomie_tours']} tours"
        L.append(entete + " :\n" + "\n".join(bloc))
        extra = []
        if mu.get("s_arretent_avant_moi"):
            extra.append("s'arrêtent avant moi : " + ", ".join(mu["s_arretent_avant_moi"]))
        if mu.get("s_arretent_apres_moi"):
            extra.append("après moi : " + ", ".join(mu["s_arretent_apres_moi"]))
        if mu.get("economisent"):
            extra.append("économisent dans ma classe : " + ", ".join(mu["economisent"]))
        if extra:
            L.append("  " + " ; ".join(extra) + ".")
    # ---------------------------------------------------------------- flux de résultats
    fx = a.get("flux") or {}
    if fx.get("recents"):
        R.rubrique = "incidents"
        txt = []
        for ev in fx["recents"][-5:]:
            if ev["type"] == "incident":
                txt.append(f"contact {ev.get('pilote')}" + (f" / {ev['autre_pilote']}" if ev.get("autre_pilote") else ""))
            elif ev["type"] == "limites":
                txt.append(f"limites {ev.get('pilote')} ({ev.get('points', '?'):g} pts)" if isinstance(ev.get("points"), (int, float))
                           else f"limites {ev.get('pilote')}")
            elif ev["type"] == "penalite":
                txt.append(f"pénalité {ev.get('pilote')} ({ev.get('penalite') or '?'})")
        bilan = [f"{v} : {b['points']:g} pts limites" + (f", {b['penalites']} pénalité(s)" if b["penalites"] else "")
                 for v, b in (fx.get("bilan_classe") or {}).items() if b.get("points") or b.get("penalites")]
        L.append("INCIDENTS DE TOUS (flux de la direction de course) : " + " | ".join(txt)
                 + (". Ma classe : " + " ; ".join(bilan[:5]) if bilan else "") + ".")
    # ---------------------------------------------------------------- stratège avancé (V0.9)
    sa = a.get("strategie_avancee") or {}
    plan = plan_course.lignes(sa.get("plan"))
    if plan:
        R.rubrique = "strategie_av"
        L.append("PLAN DE COURSE (le meilleur calculé jusqu'à l'arrivée ; en cas de désaccord, il prime sur le reste) :\n"
                 + "\n".join("  " + x for x in plan))
    fiche = arret_precis.lignes(a.get("prochain_arret"))
    if fiche:
        R.rubrique = "strategie_av"
        L.append("PROCHAIN ARRÊT (déjà calculé, à dire tel quel) :\n" + "\n".join("  " + x for x in fiche))
    lignes = []
    if sa.get("perte_arret_s"):
        lignes.append(f"un arrêt coûte {sa['perte_arret_s']:.0f} s ({sa.get('perte_arret_source')}), "
                      f"changer les pneus {sa.get('temps_changement_pneus_s')} s de plus")
    dg = sa.get("degradation") or {}
    if dg.get("s_par_tour") is not None:
        lignes.append(f"dégradation des pneus {dg['s_par_tour']:+.2f} s par tour d'âge (essence corrigée)"
                      + (f", rythme corrigé du carburant {t(dg['rythme_corrige_carburant_s'])}"
                         if dg.get("rythme_corrige_carburant_s") else ""))
    so = sa.get("sortie_stands") or {}
    if so.get("autour"):
        lignes.append("si je m'arrête maintenant, à la sortie sur la piste : " + ", ".join(
            f"{x['voiture']} {abs(x['ecart_s']):.1f} s {'devant' if x['ecart_s'] > 0 else 'derrière'}"
            for x in so["autour"][:4]) + (" (TRAFIC)" if so.get("dans_le_trafic") else ""))
    for u in sa.get("undercut") or []:
        lignes.append(f"{u['voiture']} ({u['position']}, {u['ecart_s']} s, s'arrête dans {u['il_s_arrete_dans_tours']} tours) : "
                      f"{u['verdict']}")
    dp = sa.get("doubler_pneus") or {}
    if dp and not plan:
        lignes.append(f"doubler les pneus : {dp['gain_a_l_arret_s']} s gagnés à l'arrêt, {dp['perte_en_piste_s']} s perdus "
                      f"en piste, bilan {dp['bilan_s']:+.1f} s → {dp['conseil']}")
    fc = sa.get("fcy") or {}
    if fc.get("actif"):
        lignes.append(f"FCY : un arrêt maintenant coûte {fc['perte_arret_sous_fcy_s']} s au lieu de "
                      f"{sa.get('perte_arret_s')} s" + ("" if plan else f" ({fc.get('conseil', '')})"))
    for p in sa.get("projection_arrivee") or []:
        lignes.append(f"à l'arrivée face à {p['voiture']} : {abs(p['ecart_arrivee_s']):.0f} s "
                      f"{'derrière moi' if p['ecart_arrivee_s'] > 0 else 'devant moi'} (aujourd'hui {abs(p['ecart_actuel_s']):.1f} s, "
                      f"arrêts restants lui {p['ses_arrets_restants']}, moi {p['mes_arrets_restants']})")
    tr = sa.get("trafic") or {}
    if tr.get("perte_trafic_s"):
        lignes.append(f"trafic : {tr['perte_trafic_s']} s perdus sur {tr['tours_genes_sur_10']} tours gênés (10 derniers)")
    if tr.get("rattrape"):
        x = tr["rattrape"]
        lignes.append(f"je rattrape la {x['voiture']} ({x['classe']}) dans {x['dans_s']} s, {x.get('ou') or ''}")
    if tr.get("bleu"):
        x = tr["bleu"]
        lignes.append(f"la {x['voiture']} ({x['classe']}, plus rapide) me rattrape dans {x['dans_s']} s, {x.get('ou') or ''}")
    fr = sa.get("freins") or {}
    if fr.get("pire_arrivee_pct") is not None:
        lignes.append(f"freins : il restera {fr['pire_arrivee_pct']} % au plus usé à l'arrivée")
    de = sa.get("degat") or {}
    if de.get("perte_par_tour_s") is not None:
        lignes.append(f"dégât aéro {de['aero_degats_pct']} % : {de['perte_par_tour_s']:+.2f} s/tour, réparation {de.get('reparation_s')} s"
                      + (", RÉPARER rapporte" if de.get("reparer") else ", ne pas réparer" if "reparer" in de else ""))
    if lignes:
        R.rubrique = "strategie_av"
        L.append("CALCULS DU STRATÈGE (déjà faits, ne pas recalculer) :\n" + "\n".join("  " + x for x in lignes))
    # ---------------------------------------------------------------- coach (V0.8)
    co = a.get("coach") or {}
    pr = co.get("priorite")
    if pr:
        R.rubrique = "coaching"
        L.append(f"COACHING : {pr['conseil']} (constat : {pr['constat']}, {pr['recurrence']}, "
                 f"{pr['perte_s']:.2f} s perdus à chaque fois, phase {pr['phase']})"
                 + (f" ; {pr['rappel']}" if pr.get("rappel") else ""))
    if co.get("par_virage"):
        R.rubrique = "pilotage"
        details = []
        for n, v in sorted(co["par_virage"].items(), key=lambda x: -(x[1].get("perte_moy_s") or 0))[:5]:
            if not v.get("perte_moy_s") or v["perte_moy_s"] < 0.05:
                continue
            ph = v.get("phases") or {}
            pire = max(ph, key=lambda k: ph[k] or 0) if ph else None
            txt = f"{v['nom']} : {v['perte_moy_s']:.2f} s/tour" + (f" (surtout {pire})" if pire else "")
            if v.get("recurrents"):
                txt += ", " + ", ".join(str(x.get("constat", x) if isinstance(x, dict) else x) for x in v["recurrents"][:2])
            details.append(txt)
        if details:
            L.append("PILOTAGE PAR VIRAGE (pertes contre mes meilleurs passages, 4 phases) : " + " | ".join(details) + ".")
        roues = [f"{r} {x['blocages']} blocage(s)" for r, x in (co.get("roues") or {}).items() if x.get("blocages")]
        roues += [f"{r} {x['patinage']} patinage(s)" for r, x in (co.get("roues") or {}).items() if x.get("patinage")]
        if roues:
            L.append("ROUES (5 derniers tours) : " + ", ".join(roues) + ".")
        if co.get("tour_theorique_s"):
            L.append(f"TOUR THÉORIQUE (mes meilleures phases) : {t(co['tour_theorique_s'])}.")
        if co.get("effets_chaine"):
            L.append("EFFETS EN CHAÎNE : " + " | ".join(x["texte"] for x in co["effets_chaine"][:2]) + ".")
        if co.get("symptomes"):
            L.append("SYMPTÔMES (pour un réglage) : " + ", ".join(
                f"{x['type']}{' ' + x['phase'] if x.get('phase') else ''}{' virages lents' if x.get('vitesse') == 'lente' else ' virages rapides' if x.get('vitesse') == 'rapide' else ''}"
                for x in co["symptomes"][:4]) + ".")
    # ---------------------------------------------------------------- mémoire longue (V1.0)
    me = a.get("memoire") or {}
    if me.get("tours_propres"):
        R.rubrique = "memoire"
        txt = [f"{me['sessions']} session(s), {me['tours_propres']} tours propres ici dans ces conditions"]
        if me.get("meilleur_tour_s"):
            txt.append(f"record perso {t(me['meilleur_tour_s'])}")
        if me.get("conso_l_tour"):
            txt.append(f"conso habituelle {me['conso_l_tour']} L/tour" + (f", {me['conso_ve_tour']} %/tour d'énergie"
                                                                            if me.get("conso_ve_tour") else ""))
        if me.get("degradation_s_par_tour") is not None:
            txt.append(f"dégradation habituelle {me['degradation_s_par_tour']:+.2f} s/tour")
        if me.get("perte_arret_s"):
            txt.append(f"perte aux stands habituelle {me['perte_arret_s']:.0f} s")
        if rp := co.get("rappels"):
            txt.append("habitudes : " + " ".join(rp))
        ac = a.get("acquis") or {}
        if ac.get("tours"):
            usure = max(ac["usure"].values(), default=None)
            if usure:
                txt.append(f"pneu le plus usé : {usure:.1f} % par tour" + (f" en {ac['compose']}" if ac.get("compose") else "")
                           + (f", soit {max(0, 100 - usure * ac['relais_max']):.0f} % restants après un relais plein de "
                              f"{ac['relais_max']} tours" if ac.get("relais_max") else ""))
            if a["carburant"].get("conso_des_essais") or (a.get("pneus") or {}).get("usure_des_essais"):
                txt.append("les calculs s'appuient sur ces mesures tant que trois tours n'ont pas été mesurés dans cette session")
        L.append("CE QUE SES ESSAIS ONT APPRIS (sessions passées, même circuit et même voiture) : " + " ; ".join(txt) + ".")


# Ce que chaque agent reçoit (V0.7+). L'ingénieur : pilotage et voiture. Le stratège : course et arrêts.
# Les pneus vont aux deux (usure au stratège, températures et blocages à l'ingénieur), le FCY aussi.
RUBRIQUES_AGENT = {
    "strategie": ("session", "meteo", "carburant", "strategie", "strategie_av", "muret", "rivaux", "moyennes",
                  "pneus", "incidents", "evenements", "annonces", "analyse", "memoire"),
    "ingenieur": ("session", "pilote", "meteo", "rythme", "moyennes", "vitesses", "secteurs", "virages", "coaching",
                  "pilotage", "pneus", "degats", "voiture", "incidents", "evenements", "annonces", "analyse", "memoire"),
}


def _agent(agent=None, role=None):
    a = (agent or role or "").strip().lower()
    a = {"s": "strategie", "stratege": "strategie", "stratège": "strategie", "stratégie": "strategie",
         "i": "ingenieur", "ingénieur": "ingenieur", "coach": "ingenieur"}.get(a, a)
    return a if a in RUBRIQUES_AGENT else None


def ligne_analyse(a):
    """Les dernières remarques de l'analyse continue (Claude qui surveille la télémétrie en fond)."""
    return "ANALYSE CONTINUE (tes dernières remarques) : " + " | ".join(txt for _, txt in a["notes_veille"][-3:])


def temps_de_reference(suivi):
    """Les temps à viser : meilleur et milieu de sa classe, et le sien. Demandé au premier essai en jeu : seul le meilleur était
    dans le tableau, et une voiture à 1 s et demie du leader entendait un temps impossible à tenir."""
    e = suivi.instantane()
    j = e.get("joueur") or {}
    temps = sorted(v["meilleur_tour_s"] for v in e.get("classement") or []
                   if v.get("classe") == j.get("classe") and not v.get("est_joueur") and v.get("meilleur_tour_s"))
    if len(temps) < 3:
        return ""
    n = len(temps)
    milieu = temps[n // 2] if n % 2 else (temps[n // 2 - 1] + temps[n // 2]) / 2
    ligne = f"TEMPS DE RÉFÉRENCE DE SA CLASSE (meilleurs tours de {n} voitures) : le meilleur {t(temps[0])}, le milieu {t(milieu)}"
    if j.get("meilleur_tour_s"):
        ecart = j["meilleur_tour_s"] - milieu
        ligne += f" ; le sien {t(j['meilleur_tour_s'])}, " + (f"{abs(ecart):.1f} s {'plus lent' if ecart > 0 else 'plus rapide'} que le milieu"
                                                              if abs(ecart) >= 0.05 else "au milieu")
    if suivi.piste_mouillee() and any(x.get("temps") and not archive.tour_mouille(x) for x in suivi.tours_joueur):
        ligne += ". Ces meilleurs tours datent sans doute du sec : ne pas les viser tant que la piste est mouillée"
    return ligne + "."


def _meilleur(r):
    """« meilleur 1:25.069 », en disant quand il ne se compare pas au tour d'aujourd'hui (fait au sec, il pleut)."""
    x = r.get("meilleur_ailleurs")
    if not x:
        return f"meilleur {t(r['meilleur'])}"
    la, ici = ("mouillée", "sèche") if x["mouille"] else ("sèche", "mouillée")
    return f"meilleur {t(r['meilleur'])} mais sur piste {la}, à ne pas comparer ; meilleur sur piste {ici} {t(x['comparable'])}"


# ====================================================================== briefing + tri par sujet
# Le briefing (environ 120 mots) est TOUJOURS envoyé : l'essentiel de la course, comme le résumé
# qu'un ingénieur garde en tête. Le détail n'est ajouté que pour le ou les sujets de la question :
# 2 à 4 fois moins de texte pour Claude, donc moins de quota utilisé et un premier mot plus rapide.
SUJETS = {
    "carburant": ("essence", "carbu", "fuel", "conso", "litre", "energie", "autonomie", "lift", "coast",
                  "tour de plus", "box", "stand", "arret", "ravitail", "plein", "strateg", "finir", "jusqu'au bout",
                  "economis", "batterie", "relais"),
    "pneus": ("pneu", "gomme", "usure", "pression", "temperature", "chaud", "froid", "grip", "carross",
              "frein", "double relais", "glisse", "degrad", "surchauff"),
    "rythme": ("rythme", "chrono", "temps au tour", "temps autour", "pointe", "top speed", "vmax", "moyenne", "derniers tours", "mon tour", "dernier tour", "meilleur tour", "rapide", "lent",
               "perd", "gagne", "secteur", "virage", "ameliore", "freinage", "freine", "trop tot", "trop tard",
               "apex", "trajectoire", "corde", "sortie de virage", "vitesse", "progress", "regulier",
               "delta", "attaque", "pousse", "tour ideal", "optimal", "potentiel"),
    "rivaux": ("devant", "derriere", "ecart", "rival", "adversaire", "leader", "rattrap", "revient", "depass",
               "position", "place", "classement", "trafic", "bleu", "concurrent", "toyota", "porsche", "ferrari",
               "cadillac", "bmw", "alpine", "peugeot", "aston", "genesis", "lamborghini", "corvette", "mercedes", "mclaren",
               "lexus", "mustang", "ligier", "ginetta", "duqueine", "oreca", "lmp2", "lmp3", "gt3", "gte", "hypercar", "les autres", "aux autres",
               "autres voitures", "des autres", "les gens", "defend", "laisse passer", "laisser passer", "bataille", "attaquer"),
    "degats": ("degat", "dommage", "casse", "choc", "aero", "suspension", "repar", "crev", "touche", "contact",
               "abime", "carrosserie"),
    "meteo": ("meteo", "pluie", "pleuv", "ciel", "nuage", "temperature piste", "piste mouill", "prevision",
              "temps sec", "piste seche", "humid", "mouill", "de la piste", "temp piste", "vent"),
    "voiture": ("moteur", "huile", "eau", "tc", "traction", "abs", "carto", "repartition", "batterie", "reglage"),
}
RUBRIQUES_SUJET = {
    "carburant": ("carburant", "strategie", "strategie_av", "moyennes", "muret", "memoire"),
    "pneus": ("pneus", "strategie_av", "memoire"),
    "rythme": ("rythme", "moyennes", "vitesses", "secteurs", "virages", "coaching", "pilotage", "memoire"),
    "rivaux": ("rivaux", "secteurs", "vitesses", "muret", "incidents", "strategie_av"),
    "degats": ("degats", "strategie_av"),
    "meteo": ("meteo",),
    "voiture": ("voiture",),
}
TOUT = ("point", "bilan", "resume", "situation", "tout", "analyse", "debrief", "comment ca se passe", "comment ca va")


def _sans_accents(texte):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", texte.lower()) if unicodedata.category(c) != "Mn")


def _contient(q, mot):
    """Le mot (ou le début de mot) apparaît-il au début d'un mot de la question ?"""
    import re
    return re.search(r"(?<![a-z0-9])" + re.escape(mot.strip()), q) is not None


import re  # noqa: E402


def sujets_question(question):
    """Les sujets dont parle la question (vide = on ne sait pas : on enverra tout)."""
    q = _sans_accents(question or "")
    precis = re.search(r"\b(?:point|bilan|resume)\b\s+(.+)", q)  # « un point météo », « le bilan des pneus » : ce sujet-là
    if precis:
        nommes = {sujet for sujet, mots in SUJETS.items() if any(_contient(precis.group(1), m) for m in mots)}
        if nommes and not re.search(r"\b(complet|tout|general|global|course)\b", precis.group(1)):
            return nommes
    if any(_contient(q, m) and not re.search(re.escape(m) + r"e", q) for m in TOUT):  # « point » oui, « pointe » non
        return set()
    return {sujet for sujet, mots in SUJETS.items() if any(_contient(q, m) for m in mots)}


def briefing(suivi, agent=None, role=None):
    """Le résumé permanent de la course : position, rythme, autonomie, pneus, rivaux, dégâts, nouveautés."""
    e = suivi.instantane()
    a = suivi.analyse()
    s, j, dr = e["session"], e["joueur"], e.get("drapeaux", {})
    r, cb, st, pn, rv = a["rythme"], a["carburant"], a["strategie"], a.get("pneus", {}), a.get("rivaux", {})
    drapeau = "ROUGE" if dr.get("drapeau_rouge") else "FULL COURSE YELLOW" if dr.get("full_course_yellow") else "vert"
    jaunes = [k for k, v in dr.get("jaunes_par_secteur", {}).items() if v]
    if jaunes and drapeau == "vert":
        drapeau = "jaune " + ",".join(jaunes)
    morceaux = [f"{s['type']}{' (SIMULATION DE TEST)' if e.get('simulation') else ''} à {s['circuit']}, drapeau {drapeau}"
                + (f", reste {duree_courte(s['temps_restant_s'])}" if s.get("temps_restant_s") else "")]
    morceaux.append(f"P{j['position_classe']} en {j['classe']} (P{j['position']} au général), tour {j['tours_completes'] + 1}"
                    + (f" sur environ {st['tour_arrivee']}" if st.get("tour_arrivee") and s.get("est_course", True) else "")
                    + (", AUX STANDS" if j.get("aux_stands") else ""))
    rythme = f"dernier tour {t(r['dernier'])}"
    if r.get("moyenne_3"):
        rythme += f", moyenne 3 tours {t(r['moyenne_3'])}"
    rythme += f", {_meilleur(r)}"
    if r.get("tendance_relais_s_par_tour") is not None and abs(r["tendance_relais_s_par_tour"]) >= 0.05:
        rythme += f", tendance {signe(r['tendance_relais_s_par_tour'], 2)}/tour"
    morceaux.append(rythme)
    if cb.get("tours_restants") is not None:
        txt = (f"autonomie {cb['tours_restants']} tours ({cb['limitant']}), dernier tour possible {st.get('dernier_tour_possible')}")
        if st.get("arrets_necessaires") is not None and s.get("est_course", True):
            txt += f", {st['arrets_necessaires']} arrêt(s) d'ici l'arrivée"
        morceaux.append(txt)
    elif cb.get("litres") is not None:
        morceaux.append(f"carburant {cb['litres']:.1f} L" + (f", énergie {cb['ve_pct']:.0f} %" if cb.get("ve_pct") else "")
                        + ", conso pas encore mesurée")
    if pn.get("roues"):
        usures = {k: v["usure_restante"] for k, v in pn["roues"].items()}
        pire = min(usures, key=usures.get)
        morceaux.append(f"pneus {'au moins ' if pn.get('age_connu') is False else ''}{pn['tours_sur_ces_pneus']} tours, {min(usures.values()):.0f} à {max(usures.values()):.0f} % "
                        f"(le plus usé : {pire})")
    if (e.get("fige_depuis_s") or 0) >= 5:
        morceaux.append(f"DONNÉES FIGÉES depuis {duree_courte(e['fige_depuis_s'])} (pause ou jeu fermé), rien d'actuel ici")
    if cb.get("energie_inconnue"):
        morceaux.append("énergie virtuelle NON TRANSMISE, l'arrêt dépend d'elle")
    for f in rv.get("classe", [])[:2]:
        if f.get("ecart_s") is None:
            continue
        txt = f"{f['role'].split(' ')[0]} : {f['voiture']} à {abs(f['ecart_s']):.1f} s"
        d = f.get("je_suis_plus_rapide_de_s_par_tour")
        if d is not None and abs(d) >= 0.1:
            txt += f", je {'reprends' if d > 0 else 'perds'} {abs(d):.1f} s/tour"
        if f.get("aux_stands"):
            txt += ", aux stands"
        morceaux.append(txt)
    dg = e.get("degats", {})
    graves = [z for z, n in dg.get("carrosserie", {}).items() if n >= 2] + dg.get("crevaisons", [])
    if graves or dg.get("aero_degats_pct", 0) >= 10:
        morceaux.append("DÉGÂTS : " + ", ".join(graves) + (f" aéro {dg['aero_degats_pct']} %" if dg.get("aero_degats_pct") else ""))
    elif dg.get("carrosserie") or dg.get("aero_degats_pct"):
        morceaux.append("dégâts légers")
    fm = suivi.urgence.lignes() if hasattr(suivi, "urgence") else []
    if fm:
        morceaux.append("FORCE MAJEURE (prime sur le plan) : " + " / ".join(fm))
    texte = ligne_session(suivi) + "\nBRIEFING : " + " ; ".join(morceaux) + "."
    if a.get("evenements"):
        texte += "\nRÉCENT : " + " | ".join(
            f"{('T' + str(ev['tour']) + ' ') if ev.get('tour') else ''}{ev['texte']}" for ev in a["evenements"][-3:])
    if a.get("annonces"):
        texte += "\nDÉJÀ ANNONCÉ : " + " | ".join(txt for _, txt in a["annonces"][-2:])
    if a.get("notes_veille"):
        texte += "\n" + ligne_analyse(a)
    agent = _agent(agent, role)
    if agent == "ingenieur" and (a.get("coach") or {}).get("priorite"):
        texte += "\nCOACHING : " + a["coach"]["priorite"]["conseil"]
    elif agent == "strategie":
        mu, sa = a.get("muret") or {}, a.get("strategie_avancee") or {}
        extra = []
        if mu.get("s_arretent_avant_moi"):
            extra.append("s'arrêtent avant moi : " + ", ".join(mu["s_arretent_avant_moi"][:2]))
        if mu.get("economisent"):
            extra.append("économisent : " + ", ".join(mu["economisent"][:2]))
        plan = plan_course.lignes(sa.get("plan"))
        if plan:
            extra.append("PLAN : " + plan[0])
        elif (sa.get("fcy") or {}).get("actif"):
            extra.append("FCY : " + sa["fcy"].get("conseil", ""))
        fen = st.get("fenetre_prochain_arret")
        if fen:
            extra.append(f"fenêtre d'arrêt tours {fen['au_plus_tot']} à {fen['au_plus_tard']}")
        if extra:
            texte += "\nMURET : " + " ; ".join(extra) + "."
    return texte


# Ce que chaque besoin (ingenieur/besoin.py) fait partir : le sens d'abord, les chiffres seulement s'ils servent.
SANS_CHIFFRES = ("emotion",)                    # il se livre : la lecture suffit
SENS_ET_RESUME = ("point",)                     # il veut se resituer : la lecture + le briefing
RESUME_SANS_SUJET = ("reponse", "remarque")      # phrase hors des cases : le résumé, plus ce que montrent les tuiles
# Sujet pas reconnu : les tuiles du dashboard. Le résumé seul donnait « je n'ai pas ça » (essai du 31 déc. 2026) ; tout envoyer
# ajouterait deux secondes d'attente.
TUILES = ("moyennes", "vitesses", "carburant", "strategie", "pneus", "meteo", "degats")
SENS_ET_SUJET = ("avis",)                       # il veut un verdict : la lecture + le détail du seul sujet


def contexte_besoin(suivi, question, agent, besoin):
    """Le tableau réduit pour les besoins qui n'appellent pas un relevé complet, ou None (tableau habituel)."""
    from ingenieur import lecture
    lu = lecture.bloc(suivi)
    if lu and besoin.nature in RESUME_SANS_SUJET and not sujets_question(question):
        R = sections(suivi)
        manque = [txt for rub, txt in R.manques if rub in TUILES]
        return "\n".join([briefing(suivi, agent=agent), lu] + [txt for rub, txt in R.textes if rub in TUILES]
                         + (["NON DISPONIBLE POUR L'INSTANT : " + " ; ".join(manque) + "."] if manque else []))
    if not lu or besoin.nature not in SANS_CHIFFRES + SENS_ET_RESUME + SENS_ET_SUJET:
        return None
    if besoin.nature in SANS_CHIFFRES:
        return ligne_session(suivi) + "\n" + lu
    sujets = sujets_question(question)
    if besoin.nature in SENS_ET_SUJET and not sujets:
        return briefing(suivi, agent=agent) + "\n" + lu
    voulues = {rub for sujet in sujets for rub in RUBRIQUES_SUJET[sujet]}
    if agent:
        voulues &= set(RUBRIQUES_AGENT[agent])
    R = sections(suivi)
    textes = [briefing(suivi, agent=agent) if besoin.nature in SENS_ET_RESUME and not sujets else ligne_session(suivi), lu]
    detail = [txt for rub, txt in R.textes if rub in voulues]
    if detail:
        textes.append("MESURES (pour vérifier ton avis, pas pour les réciter) :\n" + "\n".join(detail))
    manque = [txt for rub, txt in R.manques if rub in voulues]
    if manque:
        textes.append("NON DISPONIBLE POUR L'INSTANT : " + " ; ".join(manque) + ".")
    return "\n".join(textes)


def construire_contexte(suivi, question=None, agent=None, role=None, besoin=None):
    """Tableau de bord pour l'IA. Sans question (ou question générale) : tout.
    Avec une question précise : le briefing + le détail des seuls sujets concernés.
    agent = "strategie" | "ingenieur" (role= accepté aussi) : seulement les rubriques de son métier.
    agent=None : comportement d'avant (tout).
    besoin (ingenieur/besoin.py) : ce que le pilote cherche ; ajoute la lecture de l'ingénieur et, pour un avis,
    un point ou une émotion, retire les chiffres qui ne serviraient qu'à être récités."""
    e = suivi.instantane()
    if not e.get("joueur"):
        return "PAS DE TÉLÉMÉTRIE : le pilote n'est pas en piste. " + e.get("message", "")
    agent = _agent(agent, role)
    from ingenieur import tableau_bord
    insiste = tableau_bord.conteste(question)     # « si, tu les as » : tout le tableau, pour que l'IA cherche vraiment
    if besoin is not None and not (insiste and besoin.nature not in SANS_CHIFFRES):
        reduit = contexte_besoin(suivi, question, agent, besoin)
        if reduit:
            return reduit
    R = sections(suivi)
    permises = set(RUBRIQUES_AGENT[agent]) if agent else None
    sujets = sujets_question(question) if question is not None and not insiste else set()
    if not sujets:
        textes = [txt for rub, txt in R.textes if permises is None or rub in permises]
        manque = [txt for rub, txt in R.manques if permises is None or rub in permises]
    else:
        voulues = {rub for sujet in sujets for rub in RUBRIQUES_SUJET[sujet]}
        if permises is not None:
            voulues = voulues & permises or voulues     # hors de son métier, mais demandé : mieux que « je n'ai pas ça »
        textes = [briefing(suivi, agent=agent)] + [txt for rub, txt in R.textes if rub in voulues]
        manque = [txt for rub, txt in R.manques if rub in voulues]
        textes.append("(Détail envoyé seulement pour : " + ", ".join(sorted(sujets)) + ". Le reste est dans le briefing.)")
    if manque:
        textes.append("NON DISPONIBLE POUR L'INSTANT : " + " ; ".join(manque) + ".")
    if besoin is not None:
        from ingenieur import lecture
        textes.insert(1, lecture.bloc(suivi))
    return "\n".join(t for t in textes if t)


def estimer_jetons(texte):
    """Estimation du nombre de jetons (unités de texte facturées / décomptées) : environ 3,2 caractères
    par jeton pour du français plein de chiffres."""
    return round(len(texte) / 3.2)


def resume_court(suivi):
    """Une ligne pour le journal de l'application."""
    e = suivi.instantane()
    j = e.get("joueur")
    if not j:
        return e.get("message", "pas en piste")
    cb = suivi.analyse().get("carburant", {})
    return (f"P{j['position_classe']} classe, tour {j['tours_completes'] + 1}, "
            f"autonomie {cb.get('tours_restants') or '-'} tours, {format_duree(e['session']['temps_ecoule_s'])}")
