"""Prétraitement local de la question (zéro jeton) : l'appli prépare la réponse AVANT l'IA.

1. Elle classe la question : PRÉCISE (le pilote attend un chiffre ou une décision), GÉNÉRALE (un point,
   un bilan) ou HORS COURSE (blague, merci, encouragement).
2. Pour une question précise, elle reconnaît ce qui est demandé (autonomie, pneus, pluie, écart devant...)
   et met en tête du tableau les CHIFFRES PRÉPARÉS, déjà justes et dits comme à la radio (« 3 minutes 31
   et 3 », « 4,0 tours »). L'IA n'a plus à chercher ni à calculer : elle formule.
3. Si la donnée demandée n'existe pas encore, elle le dit clairement (DONNÉE ABSENTE) : l'IA répond
   « Je n'ai pas ça. », sans partir sur autre chose.
4. Un INDEX dit où se trouve chaque sujet dans le tableau (pneus → PNEUS, pluie → PISTE ET MÉTÉO...).

Utilisé par la radio (moteur.Radio.tableau) et par le banc d'essai.
"""

import re
import unicodedata

ROUES = {"AVG": "avant gauche", "AVD": "avant droit", "ARG": "arrière gauche", "ARD": "arrière droit"}


def actif(cfg):
    """[cerveau] pretraitement = oui pour l'activer. Coupé par défaut : le banc d'essai (10 déc. 2026)
    n'a pas montré de gain net face à la v0.8.0."""
    try:
        return cfg.get("cerveau", "pretraitement", fallback="non").strip().lower() in ("oui", "1", "true", "on")
    except Exception:
        return False


def _sa(texte):
    return "".join(c for c in unicodedata.normalize("NFD", (texte or "").lower()) if unicodedata.category(c) != "Mn")


def _m(q, *motifs):
    return any(re.search(r"(?<![a-z0-9])" + m, q) for m in motifs)


# ---------------------------------------------------------------------- chiffres dits à la radio
def nombre(x, d=1):
    if x is None:
        return "?"
    t = f"{x:.{d}f}" if d else f"{round(x)}"
    if d:
        t = t.rstrip("0").rstrip(".")
    return t.replace(".", ",")


def temps_tour(s):
    if not s:
        return None
    m, reste = divmod(round(s, 1), 60)
    sec, dix = int(reste), int(round((reste - int(reste)) * 10)) % 10
    return f"{int(m)} minutes {sec} et {dix}" if m else f"{sec} secondes {dix}"


def ecart(s):
    s = abs(s or 0)
    if s < 1:
        n = max(1, round(s * 10))
        return f"{n} dixième{'s' if n > 1 else ''}"
    sec, dix = int(s), int(round((s - int(s)) * 10)) % 10
    return f"{sec} seconde{'s' if sec > 1 else ''}" + (f" {dix}" if dix else "")


def duree(s):
    h, m = divmod(int((s or 0) // 60), 60)
    return f"{h} heure{'s' if h > 1 else ''} {m:02d}" if h else f"{m} minutes"


def _signe_temps(x):
    """Écart « moi moins lui » → « tu gagnes 2 dixièmes » / « tu perds 2 dixièmes » / « égal »."""
    if x is None:
        return "?"
    if abs(x) < 0.05:
        return "égal"
    return f"tu {'perds' if x > 0 else 'gagnes'} {ecart(x)}"


# ---------------------------------------------------------------------- nature de la question
HORS_COURSE = (r"blague", r"merci", r"bien joue", r"bravo", r"c.etait bien", r"motive", r"encourage", r"chante",
               r"t.es la", r"tu m.entends", r"radio check", r"salut", r"bonjour")
GENERALE = (r"point\b", r"bilan", r"resume", r"situation", r"comment ca se passe", r"comment ca va\b", r"quoi de neuf",
            r"qu.est.ce qui se passe", r"tout va bien", r"des nouvelles", r"\btout\b")


def nature(question):
    """« precise », « generale » ou « hors_course »."""
    q = _sa(question)
    if _m(q, *HORS_COURSE) and not intentions(question):
        return "hors_course"
    if _m(q, *GENERALE) and len(intentions(question)) != 1:
        return "generale"
    return "precise" if intentions(question) else "generale"


# ---------------------------------------------------------------------- intentions reconnues
# (nom, motifs : un seul suffit). L'ordre compte : la première trouvée est la principale.
INTENTIONS = [
    ("donnee_rival", (r"(pression|temperature|usure|pneus?|freins?|carto|reglage)s? (de|des) (la |sa )?(voiture|porsche|toyota|ferrari|bmw|cadillac|alpine|peugeot|rival|adversaire)",)),
    ("reglage", (r"sous.?vir", r"sur.?vir", r"reglage", r"setup", r"glisse", r"instable", r"pas de grip")),
    ("arret_rival", (r"(devant|derriere|il|elle|lui|rival|leader).{0,25}s.arret", r"s.arrete.{0,10}quand")),
    ("position_piste", (r"\bou\b.{0,10}sur la piste", r"sur la piste.{0,20}par rapport")),
    ("pluie", (r"pluie", r"meteo", r"pleu", r"pneus? plus", r"slick", r"humid", r"mouill", r"intermediaire")),
    ("lift", (r"lift", r"livre", r"coast", r"economi", r"tour de plus", r"arret de moins")),
    ("cout_arret", (r"perds? combien de places?", r"places?.{0,20}(rentre|stand|box|arret)", r"(rentre|box|stand|arret).{0,30}places?",
                    r"ressor")),
    ("arret_quand", (r"quand.{0,25}(rentre|box|stand|arret)", r"(rentre|box|stand|arret).{0,25}quand", r"fenetre",
                     r"je rentre\b", r"on rentre\b", r"\bbox\b")),
    ("autonomie", (r"energie", r"essence", r"carbu", r"autonomie", r"conso", r"fuel", r"tours? .{0,15}reste")),
    ("double_pneus", (r"doubl.{0,12}(pneu|train|gomme|relais)", r"on double\b")),
    ("pneus", (r"pneu", r"gomme", r"usure", r"pression")),
    ("freins", (r"frein(?!age)", r"freins")),
    ("temp_piste", (r"temp(erature)? de (la )?piste", r"piste.{0,15}(chaud|froid|temperature)")),
    ("degats", (r"degat", r"repar", r"touche", r"crev", r"abime", r"casse", r"\bgrave\b", r"continuer")),
    ("drapeau", (r"drapeau", r"je peux doubler", r"depass", r"full course", r"\bfcy\b", r"jaune", r"safety", r"voiture de securite")),
    ("secteurs_devant", (r"secteur par secteur", r"par secteur", r"dans quel secteur")),
    ("ou_perds", (r"\bou\b.{0,20}(perds|perd|gagne|freine|rattrap|reprend)", r"(rattrap|reprend).{0,10}\bou\b", r"(perds|perd).{0,25}\bou\b",
                  r"trop tot", r"trop tard", r"quel virage", r"virages?")),
    ("ecart_derriere", (r"derriere", r"celui qui me suit", r"me rattrape", r"defend", r"laisse.{0,4}passer")),
    ("ecart_devant", (r"devant", r"ecart", r"rattrap")),
    ("position", (r"combientieme", r"position", r"classement", r"quelle place", r"je suis ou\b", r"ma place")),
    ("moyenne", (r"moyenne", r"derniers tours")),
    ("dernier_tour", (r"dernier tour", r"mon tour", r"meilleur tour", r"temps au tour", r"temps autour", r"chrono")),
    ("vitesse_pointe", (r"vitesse de pointe", r"vitesse max", r"top speed", r"vmax", r"pointe")),
    ("temps_restant", (r"temps de course", r"reste combien de temps", r"temps restant", r"il reste combien", r"fin de course")),
]


EXCLUSIVES = ("donnee_rival", "reglage", "arret_rival", "position_piste")  # quand elles sont là, rien d'autre


def intentions(question):
    q = _sa(question)
    return [nom for nom, motifs in INTENTIONS if _m(q, *motifs)]


# ---------------------------------------------------------------------- chiffres préparés par intention
def _rival(a, role):
    return next((r for r in (a.get("rivaux") or {}).get("classe", []) if r.get("role", "").startswith(role)), None)


def _tour_en_cours(e):
    return (e.get("joueur") or {}).get("tours_completes", 0) + 1


def f_autonomie(a, e, q):
    cb, st = a.get("carburant") or {}, a.get("strategie") or {}
    if cb.get("tours_restants") is None:
        if cb.get("ve_pct") is not None or cb.get("litres") is not None:
            return None, (f"énergie {nombre(cb.get('ve_pct'), 0)} pour cent, essence {nombre(cb.get('litres'), 0)} litres, "
                          "mais conso par tour pas encore mesurée (il faut un tour complet)")
        return None, "rien sur le carburant"
    tour, dernier = _tour_en_cours(e), st.get("dernier_tour_possible")
    txt = (f"autonomie {nombre(cb['tours_restants'])} tours (limite : {cb.get('limitant')}) ; "
           f"énergie {nombre(cb.get('ve_pct'))} pour cent ; dernier tour possible : tour {dernier} ; tour en cours : {tour}")
    if cb["tours_restants"] < 1.2 or (dernier is not None and dernier <= tour):
        txt += " ; DÉCISION : BOX CE TOUR"
    return txt, None


def f_arret_quand(a, e, q):
    st = a.get("strategie") or {}
    f = st.get("fenetre_prochain_arret") or {}
    base, absent = f_autonomie(a, e, q)
    if not base:
        return None, absent
    if f:
        base += f" ; fenêtre du prochain arrêt : du tour {f.get('au_plus_tot')} au tour {f.get('au_plus_tard')}"
    return base, None


def _scenarios(suivi_ou_none, mot):
    """Les lignes du bloc SCÉNARIOS (ingenieur/scenarios.py) qui contiennent ce mot."""
    if suivi_ou_none is None:
        return []
    try:
        from ingenieur import scenarios as sc
        return [l.strip() for l in sc.bloc(suivi_ou_none).splitlines() if mot.lower() in l.lower()]
    except Exception:
        return []


_SUIVI = {"courant": None}


def f_cout_arret(a, e, q):
    c = (a.get("strategie") or {}).get("cout_arret") or {}
    if not c:
        return None, "coût d'un arrêt pas encore calculé"
    perte = (a.get("strategie") or {}).get("perte_arret_s")
    txt = (f"un arrêt maintenant coûte {nombre(perte, 0)} secondes : {c.get('places_perdues')} places perdues, "
           f"ressortie {c.get('position_classe_apres')}e en classe")
    if c.get("voitures_qui_passent"):
        txt += " ; passent devant : " + ", ".join(c["voitures_qui_passent"][:3])
    if (e.get("drapeaux") or {}).get("full_course_yellow"):
        fcy = _scenarios(_SUIVI["courant"], "SI FULL COURSE YELLOW")
        txt = ("FULL COURSE YELLOW EN COURS, c'est CE chiffre qui compte : " + (fcy[0].split(":", 1)[-1].strip() if fcy else
               "l'arrêt coûte environ moitié moins") + f" (en drapeau vert ce serait {nombre(perte, 0)} secondes)")
    return txt, None


def f_lift(a, e, q):
    st = a.get("strategie") or {}
    p = st.get("un_tour_de_plus") or {}
    morceaux = []
    for res in ("énergie virtuelle", "essence"):
        if p.get(res) and (p[res].get("economie_pct") or 0) > 0:
            morceaux.append(f"un tour de plus ({p.get('tours_vises')} tours) : {res} {nombre(p[res]['cible_par_tour'], 2)} "
                            f"par tour, soit {nombre(p[res]['economie_pct'])} pour cent d'économie")
    if st.get("un_arret_de_moins_economie_pct") is not None:
        morceaux.append(f"un arrêt de moins : {nombre(st['un_arret_de_moins_economie_pct'])} pour cent d'économie "
                        f"sur toute la fin ({st.get('un_arret_de_moins_avis')})")
    if not morceaux:
        return None, "économie pas encore calculée (conso pas mesurée)"
    return " ; ".join(morceaux) + " (réaliste : 2 pour cent facile, 5 pour cent en lift and coast, au-delà difficile)", None


def f_pneus(a, e, q):
    pn = a.get("pneus") or {}
    roues = pn.get("roues") or {}
    if not roues:
        return None, "rien sur les pneus"
    pire = min(roues, key=lambda k: roues[k]["usure_restante"])
    txt = (f"{pn.get('compose')}, {'au moins ' if pn.get('age_connu') is False else ''}{pn.get('tours_sur_ces_pneus')} tours dessus ; le plus usé : {ROUES[pire]} à "
           f"{nombre(roues[pire]['usure_restante'], 0)} pour cent, environ {nombre(roues[pire].get('usure_fin_relais'), 0)} "
           "en fin de relais")
    hors = []
    for k, r in roues.items():
        coeur = r.get("temp_interne") or r.get("temp_moy")
        ecart_t = coeur - r["temp_optimale"] if coeur and r.get("temp_optimale") else 0
        if abs(ecart_t) >= 4:
            hors.append(f"{ROUES[k]} {'chaud' if ecart_t > 0 else 'froid'} ({nombre(coeur, 0)} degrés pour "
                        f"{nombre(r['temp_optimale'], 0)})")
    txt += " ; températures : " + (", ".join(hors) if hors else "toutes dans la bonne fenêtre")
    return txt, None


def f_double(a, e, q):
    roues = (a.get("pneus") or {}).get("roues") or {}
    if not roues:
        return None, "rien sur les pneus"
    pire = min(roues, key=lambda k: roues[k].get("usure_fin_double_relais") or 100)
    return (f"en fin de double relais, le plus usé ({ROUES[pire]}) serait à "
            f"{nombre(roues[pire].get('usure_fin_double_relais'), 0)} pour cent (doubler si au moins 45)"), None


def f_freins(a, e, q):
    f = a.get("freins") or {}
    if not f.get("dernier_av"):
        return None, "rien sur les freins"
    return (f"maxi au dernier tour : avant {nombre(f['dernier_av'], 0)} degrés ({f.get('ou_av')}), arrière "
            f"{nombre(f.get('dernier_ar'), 0)}"), None


def f_pluie(a, e, q):
    m = a.get("meteo") or {}
    if m.get("humidite_piste_moy_pct") is None:
        return None, "rien sur la météo"
    txt = (f"humidité de la piste {nombre(m['humidite_piste_moy_pct'], 0)} pour cent (pneus pluie plus rapides dès "
           f"{nombre(m.get('seuil_pneus_pluie_pct', 5), 0)}) ; force de la pluie {nombre(m.get('pluie_pct'), 0)} pour cent")
    if m.get("tendance_humidite_10min"):
        txt += f" ; humidité {'+' if m['tendance_humidite_10min'] > 0 else ''}{nombre(m['tendance_humidite_10min'], 0)} points en 10 minutes"
    prev = [p for p in m.get("previsions") or [] if ((p.get("dans_s") or 0) > 0 or p.get("en_cours")) and p.get("risque_pluie_pct")]
    if m.get("pluie_stable_min"):
        txt += f" ; pluie et piste inchangées depuis {m['pluie_stable_min']} minutes"
    if m.get("prevision_dementie"):
        txt += " ; prévision du jeu DÉMENTIE par la pluie mesurée : ne donner aucune heure ni aucun risque à venir"
    elif prev:
        p = max(prev[:2], key=lambda p: p["risque_pluie_pct"])
        txt += f" ; prévision : {p['risque_pluie_pct']} pour cent de risque de pluie {'en ce moment' if p.get('en_cours') else 'dans ' + duree(p['dans_s'])}"
    seuil = m.get("seuil_pneus_pluie_pct", 5)
    h = m["humidite_piste_moy_pct"]
    if m.get("compose_monte") == "pluie":
        sec = h < seuil and (m.get("pluie_pct") or 0) < 3
        return txt + " ; pneus pluie DÉJÀ MONTÉS ; DÉCISION : " + ("BOX SLICKS" if sec else "GARDE LES PNEUS PLUIE"), None
    txt += " ; DÉCISION : " + ("BOX PNEUS PLUIE" if h >= seuil else "PAS ENCORE, reste en slicks"
                               + (" mais prépare le box, ça monte" if (m.get("tendance_humidite_10min") or 0) > 0 else ""))
    return txt, None


def f_temp_piste(a, e, q):
    m = a.get("meteo") or {}
    if m.get("temp_piste_c") is None:
        return None, "rien sur la piste"
    txt = f"piste {nombre(m['temp_piste_c'])} degrés"
    t = m.get("tendance_temp_piste_10min") or 0
    txt += (f", {'en hausse' if t > 0 else 'en baisse'} de {nombre(abs(t), 0)} degrés en 10 minutes" if abs(t) >= 1
            else ", stable sur 10 minutes")
    return txt, None


def f_degats(a, e, q):
    d = e.get("degats") or {}
    graves = [ROUES.get(r, r) for r in d.get("crevaisons", [])]
    txt = []
    if graves:
        txt.append("CREVAISON " + ", ".join(graves) + " : rentrer aux stands doucement")
    if d.get("carrosserie"):
        txt.append("carrosserie touchée : " + ", ".join(f"{z} ({'importants' if n >= 2 else 'légers'})" for z, n in d["carrosserie"].items()))
    if d.get("aero_degats_pct"):
        txt.append(f"aéro {nombre(d['aero_degats_pct'], 0)} pour cent")
    if d.get("reparation_estimee_s"):
        txt.append(f"réparation estimée {nombre(d['reparation_estimee_s'], 0)} secondes")
    return ("; ".join(txt) if txt else "aucun dégât"), None


def f_drapeau(a, e, q):
    dr = e.get("drapeaux") or {}
    if dr.get("drapeau_rouge"):
        return "DRAPEAU ROUGE", None
    if dr.get("full_course_yellow"):
        txt = "FULL COURSE YELLOW (dire « full course yellow » en entier) : tout le monde ralentit, pas de dépassement"
        fcy = _scenarios(_SUIVI["courant"], "SI FULL COURSE YELLOW")
        f = (a.get("strategie") or {}).get("fenetre_prochain_arret") or {}
        if fcy:
            txt += " ; arrêt sous full course yellow : " + fcy[0].split(":", 1)[-1].strip()
        if f.get("au_plus_tot") is not None and _tour_en_cours(e) >= f["au_plus_tot"]:
            txt += " ; fenêtre d'arrêt ouverte : DÉCISION STRATÉGIE : BOX MAINTENANT"
        return txt, None
    jaunes = [k for k, v in (dr.get("jaunes_par_secteur") or {}).items() if v]
    if jaunes:
        return "drapeau jaune en " + ", ".join(f"secteur {j[1:]}" for j in jaunes), None
    return "drapeau vert, rien à signaler", None


def _ecart_rival(a, role, mot=None):
    mot = mot or role
    r = _rival(a, role)
    if r and r.get("ecart_tours"):
        return f"{r['voiture']} à {abs(r['ecart_tours'])} tour(s) {mot}", None
    if r and r.get("ecart_s") is None:
        return None, f"écart avec la voiture {mot} pas mesuré (hors course, seuls les chronos comptent)"
    if not r:
        return None, f"pas de voiture {mot} dans ta classe"
    txt = f"{r['voiture']} à {ecart(r['ecart_s'])} {mot}"
    rec, cinq = r.get("je_suis_plus_rapide_de_s_par_tour"), r.get("je_suis_plus_rapide_de_s_par_tour_5")
    if rec is not None:
        txt += f" ; derniers tours : tu {'reprends' if rec > 0 else 'perds'} {ecart(rec)} par tour"
    if cinq is not None:
        txt += f" ; sur 5 tours : tu {'reprends' if cinq > 0 else 'perds'} {ecart(cinq)} par tour"
    if r.get("rattrape_dans_tours"):
        txt += f" ; tu le rattrapes dans environ {nombre(r['rattrape_dans_tours'], 0)} tours"
    if r.get("sur_moi_dans_tours_5"):
        txt += f" ; sur 5 tours, il serait sur toi dans environ {nombre(r['sur_moi_dans_tours_5'], 0)} tours"
    if rec is not None and cinq is not None and (rec > 0) != (cinq > 0):
        txt += (f" ; À RETENIR : la tendance actuelle (derniers tours) est que tu {'reprends' if rec > 0 else 'perds'} du "
                "temps ; la moyenne 5 tours contient un tour plus lent, ne la mets pas en avant")
    return txt, None


def f_devant(a, e, q):
    return _ecart_rival(a, "devant")


def f_derriere(a, e, q):
    return _ecart_rival(a, "derri", "derrière")


def f_position(a, e, q):
    j = e.get("joueur") or {}
    return (f"{j.get('position_classe')}e sur {(a.get('rivaux') or {}).get('voitures_classe', '?')} en {j.get('classe')}, "
            f"{j.get('position')}e au général"), None


def f_moyenne(a, e, q):
    m = re.search(r"(\d+|trois|cinq|dix) (derniers )?tours", _sa(q))
    n = 3 if not m else {"trois": 3, "cinq": 5, "dix": 10}.get(m.group(1)) or int(m.group(1))
    moy = (a.get("moyennes") or {}).get(str(n)) or (a.get("moyennes") or {}).get(n) or {}
    if not moy.get("temps"):
        return None, f"pas de moyenne sur {n} tours (pas assez de tours propres)"
    txt = f"moyenne sur {n} tours : {temps_tour(moy['temps'])}"
    if moy.get("nb") and moy["nb"] < n:
        txt += f" (calculée sur les {moy['nb']} tours propres disponibles : dis-le)"
    return txt, None


def f_dernier(a, e, q):
    r = a.get("rythme") or {}
    if not r.get("dernier"):
        return None, "pas encore de tour complet"
    return f"dernier tour {temps_tour(r['dernier'])}, meilleur {temps_tour(r.get('meilleur'))}", None


def f_pointe(a, e, q):
    v = a.get("vitesses") or {}
    moi, cl = v.get("moi") or {}, v.get("classe") or {}
    if not moi.get("dernier_tour"):
        return None, "pas encore de vitesse de pointe mesurée"
    txt = f"toi {nombre(moi['dernier_tour'], 0)} kilomètres heure au dernier tour"
    if cl:
        txt += (f" ; classe : moyenne {cl.get('moyenne')}, maxi {cl.get('max')} ({cl.get('plus_rapide')}) ; "
                f"tu es {cl.get('rang_moi')}e sur {cl.get('nb')}")
    return txt, None


def f_secteurs(a, e, q):
    ec = next((x for x in (a.get("secteurs") or {}).get("ecarts", []) if x.get("role") == "devant"), None)
    if not ec:
        return None, "pas de comparaison par secteur (pas encore de tour complet)"
    d, cinq = ec.get("dernier") or [], ec.get("moy_5") or ec.get("moy_3") or []
    txt = f"contre {ec.get('voiture')} au dernier tour : " + ", ".join(
        f"secteur {i + 1} {_signe_temps(x)}" for i, x in enumerate(d[:3]))
    if cinq:
        txt += " ; sur 5 tours : " + ", ".join(f"secteur {i + 1} {_signe_temps(x)}" for i, x in enumerate(cinq[:3]))
    if ec.get("tendance"):
        txt += " ; tendance par tour : " + ", ".join(
            f"secteur {i + 1} " + ("stable" if abs(x) < 0.03 else f"tu {'reprends' if x < 0 else 'perds'} {ecart(x)}")
            for i, x in enumerate(ec["tendance"][:3]))  # négatif = je reprends (comme contexte.py)
    return txt, None


def f_ou_perds(a, e, q):
    v = a.get("virages") or {}
    if not v.get("disponible") or not v.get("comparaisons"):
        return None, "pas de comparaison virage par virage (il faut un tour propre complet)"
    qa = _sa(q)
    comps = v["comparaisons"]
    c = next((x for x in comps if "rapide" in x.get("contre", "")), None) if "rapide" in qa else None
    if "derri" in qa or "rattrap" in qa or "revient" in qa:
        ec = next((x for x in (a.get("secteurs") or {}).get("ecarts", []) if x.get("role") == "derriere"), None)
        if ec:
            cinq = ec.get("moy_5") or ec.get("moy_3") or []
            return (f"{ec.get('voiture')} derrière, sur 5 tours (moi moins lui) : " + ", ".join(
                f"secteur {i + 1} {_signe_temps(x)}" for i, x in enumerate(cinq[:3]))
                + " ; au dernier tour : " + ", ".join(
                f"secteur {i + 1} {_signe_temps(x)}" for i, x in enumerate((ec.get('dernier') or [])[:3]))), None
    c = c or comps[0]
    pertes = c.get("plus_grosses_pertes") or []
    if not pertes:
        return f"contre {c.get('voiture')} : tu ne perds nulle part", None
    txt = f"contre {c.get('contre')} ({c.get('voiture')}) : " + " ; ".join(
        f"{p.get('nom') or 'virage ' + str(p['virage'])} {ecart(p['perte_s'])} ({p.get('diagnostic')})" for p in pertes[:2])
    return txt, None


def f_temps_restant(a, e, q):
    s = e.get("session") or {}
    if s.get("temps_restant_s"):
        return f"reste {duree(s['temps_restant_s'])} de course", None
    return None, "temps restant inconnu"


def f_donnee_rival(a, e, q):
    return None, "ce détail n'est connu que pour ta voiture, pas pour les autres"


def f_reglage(a, e, q):
    return ("un symptôme, UN seul réglage à la fois, avec le sens et l'ampleur (voir RÉGLAGES dans le savoir) ; "
            "si un virage précis est concerné, nomme-le"), None


def f_arret_rival(a, e, q):
    role = "derri" if "derri" in _sa(q) else "devant"
    r = _rival(a, role)
    if not r:
        return None, "pas de voiture à cette place dans ta classe"
    txt = f"{r['voiture']} : {r.get('arrets', 0)} arrêt(s), {r.get('tours_depuis_arret')} tours depuis son dernier arrêt ou le départ"
    est = _scenarios(_SUIVI["courant"], "derrière (classe)" if role == "derri" else "devant (classe)")
    if est:
        txt += " ; ESTIMATION : " + est[0].split(":", 1)[-1].strip()
    for cle, nom in (("energie_pct", "énergie"), ("carburant_pct", "carburant"), ("arret_prevu_dans_tours", "arrêt prévu dans")):
        if r.get(cle) is not None:
            txt += f" ; {nom} {nombre(r[cle], 0)}"
    return txt, None


def f_position_piste(a, e, q):
    p = a.get("position_piste") or {}
    txt = f"secteur {p.get('secteur')}, {p.get('repere')}" if p.get("repere") else ""
    d, _ = f_devant(a, e, q)
    return "; ".join(x for x in (txt, d) if x) or None, None if (txt or d) else "position sur la piste inconnue"


FICHES = {"donnee_rival": f_donnee_rival, "reglage": f_reglage, "arret_rival": f_arret_rival,
          "position_piste": f_position_piste,"autonomie": f_autonomie, "arret_quand": f_arret_quand, "cout_arret": f_cout_arret, "lift": f_lift,
          "pneus": f_pneus, "double_pneus": f_double, "freins": f_freins, "pluie": f_pluie, "temp_piste": f_temp_piste,
          "degats": f_degats, "drapeau": f_drapeau, "ecart_devant": f_devant, "ecart_derriere": f_derriere,
          "position": f_position, "moyenne": f_moyenne, "dernier_tour": f_dernier, "vitesse_pointe": f_pointe,
          "secteurs_devant": f_secteurs, "ou_perds": f_ou_perds, "temps_restant": f_temps_restant}

NOMS = {"donnee_rival": "détail d'une autre voiture", "reglage": "réglage", "arret_rival": "arrêt du rival",
        "position_piste": "position sur la piste","autonomie": "autonomie", "arret_quand": "quand rentrer", "cout_arret": "coût d'un arrêt",
        "lift": "économie / tour de plus", "pneus": "pneus", "double_pneus": "doubler les pneus", "freins": "freins",
        "pluie": "pluie et pneus pluie", "temp_piste": "température de la piste", "degats": "dégâts",
        "drapeau": "drapeaux", "ecart_devant": "voiture devant", "ecart_derriere": "voiture derrière",
        "position": "position", "moyenne": "moyenne", "dernier_tour": "temps au tour", "vitesse_pointe": "vitesse de pointe",
        "secteurs_devant": "secteurs contre la voiture devant", "ou_perds": "où il perd du temps",
        "temps_restant": "temps restant"}

# ---------------------------------------------------------------------- index du tableau
INDEX = [("carburant, énergie, arrêts", ("CARBURANT", "ÉNERGIE VIRTUELLE", "STRATÉGIE", "SCÉNARIOS")),
         ("pneus et freins", ("PNEUS", "FREINS")), ("pluie, piste", ("PISTE ET MÉTÉO",)),
         ("temps au tour, moyennes", ("RYTHME", "MOYENNES")), ("secteurs", ("SECTEURS", "ÉCART PAR SECTEUR")),
         ("virages, pilotage", ("VIRAGES", "PILOTAGE")), ("vitesse de pointe", ("VITESSE DE POINTE",)),
         ("rivaux", ("RIVAUX",)), ("dégâts, voiture", ("DÉGÂTS", "VOITURE")),
         ("drapeaux, incidents", ("SESSION", "ÉVÉNEMENTS RÉCENTS", "RÉCENT"))]


def index(tableau):
    morceaux = []
    for sujet, titres in INDEX:
        presents = [t for t in titres if re.search(r"(^|\n)" + re.escape(t) + r"\b", tableau)]
        if presents:
            morceaux.append(f"{sujet} → {', '.join(presents)}")
    return "INDEX DU TABLEAU : " + " ; ".join(morceaux) + "." if morceaux else ""


# ---------------------------------------------------------------------- le bloc en tête
def bloc(question, suivi):
    """Texte à mettre EN TÊTE du tableau : nature de la question et chiffres préparés."""
    if not question:
        return ""
    nat = nature(question)
    if nat == "hors_course":
        return "QUESTION HORS COURSE : une phrase courte et humaine, puis rien d'autre."
    try:
        a, e = suivi.analyse(), suivi.instantane()
    except Exception:
        return ""
    _SUIVI["courant"] = suivi
    if nat == "generale":
        texte = ("DEMANDE GÉNÉRALE : bilan en deux phrases au plus : où il en est, puis la seule chose qui demande "
                 "son attention maintenant.")
        alertes = []
        for f in (f_drapeau, f_degats, f_autonomie):
            try:
                t, _ = f(a, e, question)
            except Exception:
                continue
            if t and any(m in t for m in ("FULL COURSE", "ROUGE", "jaune", "CREVAISON", "BOX CE TOUR")):
                alertes.append(t)
        if alertes:
            texte += "\nÀ SIGNALER EN PREMIER : " + " | ".join(alertes)
        return texte
    lignes, absents = [], []
    trouvees = intentions(question)
    if trouvees and trouvees[0] in EXCLUSIVES:
        trouvees = trouvees[:1]
    for nom in trouvees[:3]:
        try:
            txt, absent = FICHES[nom](a, e, question)
        except Exception:
            continue
        if txt:
            lignes.append(f"- {NOMS[nom]} : {txt}")
        elif absent:
            absents.append(f"{NOMS[nom]} : {absent}")
    tete = ("QUESTION PRÉCISE : réponds directement à ce qui est demandé, avec les chiffres préparés ci-dessous "
            "(déjà justes : reprends-les tels quels), sans parler d'autre chose sauf un vrai danger.")
    if lignes:
        texte = tete + "\nCHIFFRES PRÉPARÉS :\n" + "\n".join(lignes)
        if absents:
            texte += "\nDONNÉE ABSENTE : " + " ; ".join(absents)
        return texte
    if absents:
        return ("QUESTION PRÉCISE, DONNÉE ABSENTE (" + " ; ".join(absents) + ") : réponds « Je n'ai pas ça. » "
                "et rien d'autre (sauf un vrai danger).")
    return tete


def enrichir(tableau, question, suivi):
    """Le tableau avec, en tête, le bloc préparé et l'index."""
    morceaux = [x for x in (bloc(question, suivi), index(tableau)) if x]
    return "\n".join(morceaux + [tableau]) if morceaux else tableau
