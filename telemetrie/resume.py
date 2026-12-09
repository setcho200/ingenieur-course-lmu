"""Résumé texte, en français, de l'état de la course (pour l'affichage et pour Claude)."""

from .lecteur_lmu import ROUES, format_tour, format_duree


def _s(x, suffixe="s"):
    return f"{x:+.1f} {suffixe}" if isinstance(x, (int, float)) else "-"


def resume_texte(e: dict) -> str:
    if not e.get("connecte"):
        return "Jeu non détecté. " + e.get("message", "")
    if "session" not in e:
        return e.get("message", "En attente de données...")
    s, m, dr = e["session"], e["meteo"], e["drapeaux"]
    lignes = [
        f"{s['circuit']} | {s['type']} | {s['phase']}",
        f"Temps écoulé {format_duree(s['temps_ecoule_s'])}"
        + (f" | restant {format_duree(s['temps_restant_s'])}" if s["temps_restant_s"] else ""),
        f"Météo : air {m['temp_air_c']}°C, piste {m['temp_piste_c']}°C, pluie {m['pluie_pct']}%, "
        f"piste mouillée {m['humidite_piste_moy_pct']}%, {m['nuages']}, grip {m['grip_piste']}",
    ]
    jaunes = [k for k, v in dr["jaunes_par_secteur"].items() if v]
    flag = "ROUGE" if dr["drapeau_rouge"] else "FULL COURSE YELLOW" if dr["full_course_yellow"] else \
        ("JAUNE " + ", ".join(jaunes)) if jaunes else "vert"
    if dr.get("drapeau_bleu"):
        flag += " + BLEU pour toi"
    lignes.append(f"Drapeaux : {flag}" + (f" | pénalités : {dr['penalites_en_attente']}" if dr.get("penalites_en_attente") else ""))

    j = e.get("joueur")
    if j:
        lignes += [
            "",
            f"P{j['position']} (P{j['position_classe']} en {j['classe']}) | tour {j['tours_completes'] + 1} | secteur {j['secteur_actuel']}",
            f"Dernier tour {format_tour(j['dernier_tour_s']) or '-'} | meilleur {format_tour(j['meilleur_tour_s']) or '-'}"
            + (f" | delta {j['delta_meilleur_tour_s']:+.2f}" if "delta_meilleur_tour_s" in j else "")
            + (" | TOUR INVALIDE" if j.get("tour_invalide") else ""),
            f"Écart devant {j['ecart_voiture_devant_s'] if j['ecart_voiture_devant_s'] is not None else '-'} s | "
            f"derrière {j['ecart_voiture_derriere_s'] if j['ecart_voiture_derriere_s'] is not None else '-'} s | "
            f"leader {j['ecart_leader_s']} s",
        ]
    c = e.get("carburant")
    if c:
        txt = f"Carburant {c.get('litres')} L / {c.get('capacite_l') or '-'} L"
        if c.get("energie_virtuelle_pct") is not None:
            txt += f" | énergie virtuelle {c['energie_virtuelle_pct']}%"
        lignes.append(txt)
    dg = e.get("degats") or {}
    if dg.get("carrosserie") or dg.get("aero_degats_pct"):
        lignes.append(f"Dégâts : {dg.get('carrosserie') or ''} aéro {dg.get('aero_degats_pct', '-')} %")
    p = e.get("pneus")
    if p:
        lignes.append("Pneus     temp G/C/D (°C)      press.   usure rest.  frein")
        for r in ROUES:
            x = p[r]
            g, cc, d = x["temp_surface_c"]
            lignes.append(f"  {r}   {g:5.1f} {cc:5.1f} {d:5.1f}     {x['pression_kpa']:5.1f} kPa  {x['usure_restante_pct']:5.1f} %   {x['temp_frein_c']:.0f}°C"
                          + ("  CREVÉ" if x["creve"] else ""))
    cl = e.get("classement")
    if cl:
        lignes += ["", "Classement :"]
        for l in cl[:15]:
            lignes.append(
                f"  {'>' if l['est_joueur'] else ' '}P{l['position']:<3}{l['classe'][:9]:<10}{l['pilote'][:18]:<19}"
                f"{format_tour(l['dernier_tour_s']) or '-':>10}  {('+' + str(l['tours_derriere_leader']) + ' t') if l['tours_derriere_leader'] else _s(l['ecart_leader_s']):>9}"
                + ("  STANDS" if l["aux_stands"] else ""))
    return "\n".join(lignes)
