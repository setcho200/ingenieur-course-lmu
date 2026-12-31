"""
Le STRATÈGE en chiffres (V0.9) : tout ce qu'un stratège calcule sur son écran, en Python, sans IA.

  - perte réelle d'un arrêt (mesurée sur mes arrêts et ceux des rivaux, avec et sans pneus) ;
  - où je ressors si je m'arrête maintenant : position en classe ET trafic sur la piste à la sortie ;
  - undercut / overcut chiffrés face aux voitures juste devant et juste derrière ;
  - rythme corrigé du carburant et courbe de dégradation des pneus (s par tour d'âge) ;
  - doubler les pneus : ce que ça fait gagner à l'arrêt et perdre en piste ;
  - opportunité de full course yellow (un arrêt coûte beaucoup moins) ;
  - projection des écarts jusqu'à l'arrivée (rythme + arrêts restants de chacun) ;
  - temps perdu dans le trafic, prochain dépassement de voiture lente (où, en virage) ;
    voiture plus rapide qui va me prendre un tour (drapeau bleu, où) ;
  - usure des freins projetée, coût d'un dégât (perte par tour contre temps de réparation) ;
  - un simulateur « et si » : et_si(suivi, arret_au_tour=N, pneus=True).

Idées reprises de Simulator Controller (stratégie qui simule la fin de course à partir des données),
LMU Engineer (undercut), des murets réels. Formules simples, documentées, et prudentes :
quand une donnée manque, on ne devine pas, on laisse vide.
"""

import math
import statistics

from . import plan_course
from .arrets import ENERGIE_S, PNEUS_S
from .ecarts import ecart as ecart_entre
from .memoire_longue import EFFET_CARBURANT_DEFAUT, _estimer_effets, tour_mouille

PENALITE_TOUR_SORTIE_S = 1.5   # HYPOTHÈSE : pneus froids au tour de sortie (LMU, pneus neufs non chauffés)
FCY_FACTEUR_PERTE = 0.45       # HYPOTHÈSE : sous FCY, un arrêt coûte ~45 % de sa perte normale (tout le monde roule à 80 km/h)
GENE_DISTANCE_S = 1.0          # « gêné » : à moins d'une seconde derrière une voiture d'une autre classe
TEMPS_PNEUS_DEFAUT_S = PNEUS_S # changement des 4 pneus tant qu'on ne l'a pas mesuré en course


def _med(x):
    x = [v for v in x if v is not None]
    return statistics.median(x) if x else None


def _r(x, n=1):
    return round(x, n) if isinstance(x, (int, float)) else None


def _moi(etat):
    return next((l for l in etat.get("classement", []) if l.get("est_joueur")), None)


# ====================================================================== trafic (appelé à 10 Hz)
def gene_trafic(etat, longueur):
    """Nom de la voiture d'une autre classe qui me gêne (juste devant, à moins d'une seconde), sinon None."""
    moi = _moi(etat)
    if not moi or not longueur:
        return None
    v = max(10.0, (moi.get("vitesse_kmh") or 0) / 3.6)
    for l in etat.get("classement", []):
        if l is moi or l["classe"] == moi["classe"] or l.get("aux_stands"):
            continue
        d = (l["distance_tour_m"] - moi["distance_tour_m"]) % longueur
        if 0 < d < v * GENE_DISTANCE_S:
            return l["voiture"]
    return None


# ====================================================================== briques
def tours_relais(suivi):
    """Mes tours propres du relais de pneus en cours, avec l'âge des pneus et l'essence à bord."""
    tours = [t for t in suivi.tours_joueur if t.get("propre") and t.get("temps")]
    if not tours:
        return []
    eau = tour_mouille(tours[-1])     # sous la pluie, les tours d'avant ne disent plus son rythme
    tours = [t for t in tours if tour_mouille(t) == eau]
    ref = min(t["temps"] for t in tours)
    tours = [t for t in tours if t["temps"] <= ref * 1.07 and not (t.get("trafic_s") or 0) > 4]
    return tours


def degradation(suivi):
    """Courbe de dégradation : s perdues par tour d'âge des pneus, corrigée du poids de l'essence."""
    tours = tours_relais(suivi)
    lignes = [{"temps": t["temps"], "age": t.get("age_pneus"), "carbu": t.get("carbu_fin_l"),
               "session": 0} for t in tours if t.get("age_pneus") is not None]
    if len(lignes) < 4:
        connu = suivi.acquis
        if connu.get("degradation") is None or connu["tours"] < 6:
            return {}
        return {"s_par_tour": round(max(0.0, connu["degradation"]), 3), "methode": "essais", "tours": connu["tours"],
                "effet_essence_s_par_l": round(connu.get("effet_essence") or EFFET_CARBURANT_DEFAUT, 3)}
    e = _estimer_effets(lignes)
    if e.get("degradation") is None:
        return {}
    k = e.get("effet_carburant") or EFFET_CARBURANT_DEFAUT
    # la même pente que le plan de course et que l'écran
    res = {"s_par_tour": round(plan_course.pneus(suivi)[0], 3), "effet_essence_s_par_l": round(k, 3),
           "methode": e.get("methode"), "tours": len(lignes)}
    # Rythme « réservoir vide » (corrigé du carburant), pneus de l'âge actuel
    derniers = [t for t in tours[-3:] if t.get("carbu_fin_l") is not None]
    if derniers:
        res["rythme_corrige_carburant_s"] = round(_med([t["temps"] - k * t["carbu_fin_l"] for t in derniers]), 3)
    return res


def temps_pneus(suivi):
    """Temps passé à changer les 4 pneus : différence entre arrêts avec et sans pneus (moi + rivaux)."""
    avec, sans = [], []
    for v in suivi.voitures.values():
        for a in v.arrets_mesures:
            if a.get("plein_ajoute_pct") is None or a.get("garage") or a.get("reparation"):
                continue
            if a["pneus"] is None:
                continue    # on ne sait pas s'il les a changés
            (avec if a["pneus"] else sans).append(a["duree_arret_s"] - ENERGIE_S / 100 * a["plein_ajoute_pct"])
    if avec and sans:
        d = _med(avec) - _med(sans)
        if 0 < d < 40:
            return round(d, 1), True
    return TEMPS_PNEUS_DEFAUT_S, False


def perte_arret(suivi):
    """Perte d'un arrêt : la mienne si mesurée, sinon la médiane des rivaux de ma classe, sinon le jeu."""
    perte, mesuree = suivi.perte_arret()
    if mesuree:
        return perte, "mesurée sur mes arrêts"
    if suivi.acquis.get("perte_arret"):
        return perte, "mesurée sur mes arrêts en essais"
    moi = _moi(suivi.dernier)
    if moi:
        from .muret import perte_stands_voiture
        pertes = [perte_stands_voiture(v) for v in suivi.voitures.values()
                  if v.classe == moi["classe"] and v.id != moi["_id"]]
        p = _med(pertes)
        if p:
            return p, "mesurée sur les arrêts des rivaux"
    return (perte, "estimation du jeu") if perte else (None, None)


def _ecart_piste_s(l, moi, longueur, tour_s):
    """Temps (s) qui sépare `l` de moi SUR LA PISTE : > 0 = il est devant moi sur la piste."""
    d = (l["distance_tour_m"] - moi["distance_tour_m"]) % longueur
    if d > longueur / 2:
        d -= longueur
    return d / longueur * tour_s


def sortie_stands(suivi, perte):
    """Si je m'arrête maintenant : qui sera autour de moi sur la PISTE à la sortie (toutes classes)."""
    e = suivi.dernier
    moi = _moi(e)
    tour_s = suivi.analyse_rythme().get("moyenne_3") or (e.get("joueur") or {}).get("tour_estime_s")
    if not moi or not perte or not tour_s or not suivi.longueur:
        return {}
    autour = []
    for l in e.get("classement", []):
        if l is moi or l.get("aux_stands"):
            continue
        ecart = _ecart_piste_s(l, moi, suivi.longueur, tour_s) + perte  # sa place relative après mon arrêt
        ecart = (ecart + tour_s / 2) % tour_s - tour_s / 2
        if abs(ecart) <= 6:
            autour.append({"voiture": l["voiture"], "classe": l["classe"], "ecart_s": round(ecart, 1),
                           "meme_classe": l["classe"] == moi["classe"]})
    autour.sort(key=lambda x: x["ecart_s"])
    devant = [a for a in autour if a["ecart_s"] > 0]
    res = {"autour": autour}
    if devant:
        res["juste_devant"] = devant[0]
    if any(abs(a["ecart_s"]) < 1.5 for a in autour):
        res["dans_le_trafic"] = True
    return res


def _en_course(suivi):
    """Hors course, le jeu met tous les écarts à 0 : les comparer donnerait de faux undercuts."""
    return suivi.dernier.get("session", {}).get("est_course", True)


def undercut(suivi, perte, deg):
    """Undercut / overcut face aux voitures juste devant et derrière (ma classe).

    Gain de l'undercut si je m'arrête au tour N et lui au tour N+k : pendant k tours mes pneus neufs vont
    plus vite que ses pneus usés (dégradation × différence d'âge), moins la pénalité du tour de sortie.
    On compare ce gain à l'écart actuel."""
    if not deg.get("s_par_tour") or not perte or not _en_course(suivi):
        return []
    from .muret import fiche_rival
    e = suivi.dernier
    moi = _moi(e)
    if not moi:
        return []
    mon_age = suivi.tours_joueur[-1].get("age_pneus") if suivi.tours_joueur else None
    res = []
    for l in e.get("classement", []):
        if l is moi or l["classe"] != moi["classe"] or abs(l["position_classe"] - moi["position_classe"]) != 1:
            continue
        ecart, _ = ecart_entre(moi, l)      # > 0 : il est derrière moi
        if ecart is None:
            continue
        f = fiche_rival(suivi, l)
        k = f.get("arret_dans_tours")
        if k is None or k < 1:
            continue
        # Undercut réel : je m'arrête 1 ou 2 tours avant lui ; pendant ces tours, mes pneus neufs contre
        # ses pneus usés (dégradation × son âge de pneus), moins la pénalité de mon tour de sortie.
        avance = min(2, k)
        son_age = f["tours_sur_pneus"] if f.get("tours_sur_pneus") is not None else mon_age or 0
        gain = avance * deg["s_par_tour"] * son_age - PENALITE_TOUR_SORTIE_S
        devant = ecart < 0
        item = {"voiture": l["voiture"], "position": "devant" if devant else "derrière",
                "ecart_s": round(abs(ecart), 1), "il_s_arrete_dans_tours": f.get("arret_dans_tours"),
                "gain_undercut_s": round(gain, 1),
                "s_arreter_au_tour": (suivi.dernier.get("joueur", {}).get("tours_completes", 0) + 1 + k - avance)}
        if devant:
            item["undercut_passe"] = gain > abs(ecart)
            item["verdict"] = (f"undercut jouable : +{gain:.1f} s pour {abs(ecart):.1f} s d'écart" if gain > abs(ecart)
                               else f"undercut trop court : {gain:.1f} s pour {abs(ecart):.1f} s d'écart")
        else:
            # Lui peut me faire l'undercut : il me faut assez de marge, sinon je m'arrête le premier
            item["menace_undercut"] = gain > abs(ecart)
            item["verdict"] = ("il peut me faire l'undercut, s'arrêter avant lui" if gain > abs(ecart)
                               else "marge suffisante contre son undercut")
        res.append(item)
    return res


def doubler_pneus(suivi, deg, relais_plein):
    """Garder les pneus au prochain arrêt : temps gagné à l'arrêt contre temps perdu en piste."""
    if not deg.get("s_par_tour") or not relais_plein or not suivi.tours_joueur:
        return {}
    age = suivi.tours_joueur[-1].get("age_pneus") or 0
    gain_arret, mesure = temps_pneus(suivi)
    n = int(relais_plein)
    # Sur le relais suivant, mes pneus auront `age` tours de plus à chaque tour
    perte_piste = deg["s_par_tour"] * age * n
    usure = suivi.analyse_pneus().get("roues", {})
    fin = [r.get("usure_fin_double_relais") for r in usure.values() if r.get("usure_fin_double_relais") is not None]
    res = {"gain_a_l_arret_s": gain_arret, "temps_pneus_mesure": mesure, "perte_en_piste_s": round(perte_piste, 1),
           "bilan_s": round(gain_arret - perte_piste, 1)}
    if fin:
        res["usure_mini_fin_double_relais_pct"] = min(fin)
        res["pneus_tiennent"] = min(fin) > 15
    res["conseil"] = ("doubler les pneus rapporte" if res["bilan_s"] > 0 and res.get("pneus_tiennent", True)
                      else "changer les pneus")
    return res


def fcy(suivi, perte):
    """Full course yellow : un arrêt maintenant coûte beaucoup moins cher."""
    dr = suivi.dernier.get("drapeaux", {})
    if not dr.get("full_course_yellow") or not perte:
        return {"actif": False}
    st = suivi.analyse_strategie()
    perte_fcy = perte * FCY_FACTEUR_PERTE
    res = {"actif": True, "perte_arret_sous_fcy_s": round(perte_fcy), "gain_s": round(perte - perte_fcy)}
    fen = st.get("fenetre_prochain_arret")
    j = suivi.dernier.get("joueur", {})
    tour = j.get("tours_completes", 0) + 1
    if st.get("arrets_necessaires") == 0:
        res["conseil"] = "aucun arrêt nécessaire, rester en piste"
    elif fen and tour >= fen["au_plus_tot"] - 3:
        res["conseil"] = "box sous FCY : dans la fenêtre, gros gain"
    elif fen:
        res["conseil"] = f"trop tôt pour finir sans arrêt de plus (fenêtre au tour {fen['au_plus_tot']})"
    return res


def projection_arrivee(suivi):
    """Écart projeté à l'arrivée face aux voitures proches de ma classe (rythme + arrêts restants)."""
    from .muret import fiche_rival
    e = suivi.dernier
    moi = _moi(e)
    st = suivi.analyse_strategie()
    restant = st.get("tours_avant_arrivee")
    if not moi or restant is None or not _en_course(suivi):
        return []
    perte, _ = perte_arret(suivi)
    mes_arrets = st.get("arrets_necessaires") or 0
    res = []
    for l in e.get("classement", []):
        if l is moi or l["classe"] != moi["classe"] or abs(l["position_classe"] - moi["position_classe"]) > 2:
            continue
        ecart, _ = ecart_entre(moi, l)      # > 0 : il est derrière moi
        if ecart is None:
            continue
        diff = suivi._difference_rythme(l["_id"], n=5)   # > 0 : je suis plus rapide
        if diff is None:
            continue
        f = fiche_rival(suivi, l)
        ses_arrets = None
        relais = f.get("relais_typique_tours")
        if f.get("autonomie_tours") is not None:
            manque = restant - f["autonomie_tours"]
            plein = relais or st.get("tours_par_relais_plein")
            ses_arrets = 0 if manque <= 0 else (math.ceil(manque / plein) if plein else None)
        proj = ecart + diff * restant
        if ses_arrets is not None and perte:
            proj += (ses_arrets - mes_arrets) * perte
        res.append({"voiture": l["voiture"], "ecart_actuel_s": round(ecart, 1), "ecart_arrivee_s": round(proj, 1),
                    "ses_arrets_restants": ses_arrets, "mes_arrets_restants": mes_arrets,
                    "devant_a_l_arrivee": "moi" if proj > 0 else "lui"})
    return res


def trafic(suivi):
    """Temps perdu dans le trafic et prochain dépassement d'une voiture lente / drapeau bleu."""
    e = suivi.dernier
    moi = _moi(e)
    res = {}
    tours = [t for t in suivi.tours_joueur[-10:] if t.get("temps")]
    propres = [t["temps"] for t in tours if t.get("propre") and not (t.get("trafic_s") or 0) > 1]
    ref = _med(propres[-5:])
    genes = [t for t in tours if (t.get("trafic_s") or 0) > 3 and not t["entree_stands"] and not t["sortie_stands"]]
    if ref and genes:
        pertes = [max(0.0, t["temps"] - ref) for t in genes]
        res["tours_genes_sur_10"] = len(genes)
        res["perte_trafic_s"] = round(sum(pertes), 1)
    tour_s = suivi.analyse_rythme().get("moyenne_3")
    if not moi or not tour_s or not suivi.longueur:
        return res
    # Prochaine voiture lente rattrapée (autre classe) et voiture plus rapide qui me rattrape
    for l in e.get("classement", []):
        if l is moi or l["classe"] == moi["classe"] or l.get("aux_stands"):
            continue
        son_tour = _med([t["temps"] for t in list(getattr(suivi.voitures.get(l["_id"]), "tours", []))[-3:]
                         if not t["stands"] and t.get("temps")])
        if not son_tour:
            continue
        d_devant = (l["distance_tour_m"] - moi["distance_tour_m"]) % suivi.longueur
        if son_tour > tour_s + 1:   # plus lente : je la rattrape
            vitesse_rel = suivi.longueur / tour_s - suivi.longueur / son_tour   # m/s gagnés
            t = d_devant / vitesse_rel
            if t < 120 and ("rattrape" not in res or t < res["rattrape"]["dans_s"]):
                lieu = (moi["distance_tour_m"] + t * suivi.longueur / tour_s) % suivi.longueur
                res["rattrape"] = {"voiture": l["voiture"], "classe": l["classe"], "dans_s": round(t),
                                   "ou": suivi.carte.situer(lieu) if suivi.carte else None}
        elif son_tour < tour_s - 1:  # plus rapide : elle me rattrape (drapeau bleu)
            d_derriere = suivi.longueur - d_devant
            vitesse_rel = suivi.longueur / son_tour - suivi.longueur / tour_s
            t = d_derriere / vitesse_rel
            if t < 120 and ("bleu" not in res or t < res["bleu"]["dans_s"]):
                lieu = (moi["distance_tour_m"] + t * suivi.longueur / tour_s) % suivi.longueur
                res["bleu"] = {"voiture": l["voiture"], "classe": l["classe"], "dans_s": round(t),
                               "ou": suivi.carte.situer(lieu) if suivi.carte else None}
    return res


# Épaisseur (mm) où le frein lâche, mesurée par la communauté (valeurs de TinyPedal) : bien avant zéro.
RUPTURE_FREIN_MM = {"gt3": 30.0, "gte": 30.0}
RUPTURE_FREIN_DEFAUT_MM = 25.0


def _rupture_frein(classe):
    c = (classe or "").lower()
    return next((mm for k, mm in RUPTURE_FREIN_MM.items() if k in c), RUPTURE_FREIN_DEFAUT_MM)


def frein_restant_pct(mm, neuf, classe):
    """Part UTILE du frein encore disponible : 0 % = il lâche. Compter depuis 0 mm affichait 70 % à un frein mort."""
    rupture = _rupture_frein(classe)
    if not neuf or neuf <= rupture + 1:
        return None
    return max(0.0, min(100.0, (mm - rupture) / (neuf - rupture) * 100))


def freins_projetes(suivi):
    """Usure des freins : % perdu par tour et ce qui restera à l'arrivée."""
    st = suivi.analyse_strategie()
    pneus = suivi.dernier.get("pneus", {})
    if not suivi.freins_mm_neufs or not suivi.freins_neufs_connus or not pneus:
        return {}
    hist = suivi.__dict__.setdefault("_hist_freins", [])
    j = suivi.dernier.get("joueur", {})
    ep = [pneus.get(r, {}).get("frein_epaisseur_mm") for r in ("AVG", "AVD", "ARG", "ARD")]
    if None in ep:
        return {}
    if not hist or hist[-1][0] != j.get("tours_completes"):
        hist.append((j.get("tours_completes"), ep))
        del hist[:-12]
    if len(hist) < 3:
        return {}
    (t0, e0), (t1, e1) = hist[0], hist[-1]
    if t1 <= t0:
        return {}
    res = {}
    restant = st.get("tours_avant_arrivee")
    for i, r in enumerate(("AVG", "AVD", "ARG", "ARD")):
        neuf = suivi.freins_mm_neufs[i]
        reste = frein_restant_pct(e1[i], neuf, j.get("classe"))
        if reste is None or e0[i] <= e1[i]:
            continue
        par_tour = (e0[i] - e1[i]) / (t1 - t0) / (neuf - _rupture_frein(j.get("classe"))) * 100
        item = {"restant_pct": round(reste), "pct_par_tour": round(par_tour, 2)}
        if restant is not None:
            item["arrivee_pct"] = max(0, round(reste - par_tour * restant))
        res[r] = item
    if res:
        pire = min(res.values(), key=lambda x: x.get("arrivee_pct", x["restant_pct"]))
        res["pire_arrivee_pct"] = pire.get("arrivee_pct")
    return res


def cout_degat(suivi):
    """Un dégât aéro : combien il coûte par tour, contre le temps de réparation au prochain arrêt."""
    dg = suivi.dernier.get("degats", {})
    aero = dg.get("aero_degats_pct") or 0
    if aero <= 0:
        return {}
    tours = [t for t in suivi.tours_joueur if t.get("propre") and t.get("temps")]
    avant = [t["temps"] for t in tours if not (t.get("aero_degats_pct") or 0)][-4:]
    apres = [t["temps"] for t in tours if (t.get("aero_degats_pct") or 0) > 0][-4:]
    res = {"aero_degats_pct": aero, "reparation_s": dg.get("reparation_estimee_s")}
    if avant and apres:
        res["perte_par_tour_s"] = round(_med(apres) - _med(avant), 2)
        restant = suivi.analyse_strategie().get("tours_avant_arrivee")
        if restant and res["perte_par_tour_s"] > 0 and res["reparation_s"]:
            total = res["perte_par_tour_s"] * restant
            res["perte_jusqu_arrivee_s"] = round(total)
            res["reparer"] = total > res["reparation_s"]
    return res


# ====================================================================== simulateur « et si »
def _simuler(tour0, fin, rythme, age0, arrets, perte, deg, pneus=True, t_pneus=0.0):
    """Temps total de tour0 à fin (exclu) : rythme actuel + dégradation relative à l'âge actuel des pneus
    + pertes aux arrêts (pneus neufs à chaque arrêt sauf si pneus=False)."""
    age, total = age0, 0.0
    for n in range(tour0, fin):
        total += rythme + deg * (age - age0)   # le rythme actuel contient déjà l'usure d'aujourd'hui
        age += 1
        if n in arrets:
            total += perte - (0 if pneus else t_pneus)
            if pneus:
                age = 0
                total += PENALITE_TOUR_SORTIE_S
    return total


def _plan_arrets(premier, fin, plein):
    arrets = [premier] if premier else []
    if arrets and plein:
        while arrets[-1] + plein < fin:
            arrets.append(int(arrets[-1] + math.floor(plein)))
    return arrets


def et_si(suivi, arret_au_tour=None, pneus=True, arrets=None):
    """Simule ma fin de course avec un arrêt au tour donné (les suivants tous les relais pleins) et la
    compare aux voitures de ma classe dans le même tour, simulées de la même façon (leur rythme, leurs
    pneus, leur autonomie, leur perte aux stands). Renvoie ma position projetée et les écarts."""
    e = suivi.dernier
    moi = _moi(e)
    st = suivi.analyse_strategie()
    rythme = suivi.analyse_rythme().get("moyenne_3")
    restant = st.get("tours_avant_arrivee")
    if not moi or not rythme or restant is None:
        return {}
    deg = degradation(suivi).get("s_par_tour") or 0.0
    perte, _ = perte_arret(suivi)
    perte = perte or 60
    t_pneus, _ = temps_pneus(suivi)
    j = e.get("joueur", {})
    tour0 = j.get("tours_completes", 0) + 1
    n = int(round(restant))                     # même nombre de tours pour tout le monde
    fin = tour0 + n
    plein = st.get("tours_par_relais_plein")
    arrets = sorted(arrets) if arrets else _plan_arrets(arret_au_tour, fin, plein)
    panne = bool(arrets and st.get("dernier_tour_possible") and arrets[0] > st["dernier_tour_possible"])
    age0 = (suivi.tours_joueur[-1].get("age_pneus") or 0) if suivi.tours_joueur else 0
    total = _simuler(tour0, fin, rythme, age0, set(arrets), perte, deg, pneus, t_pneus)
    mon_fin, un_tour_devant = total, 0
    from .muret import fiche_rival
    classement = [(mon_fin, "moi")]
    for l in e.get("classement", []):
        if l["classe"] != moi["classe"] or l is moi:
            continue
        ecart, tours = ecart_entre(moi, l)
        if ecart is None:
            un_tour_devant += tours < 0
            continue
        diff = suivi._difference_rythme(l["_id"], n=5)
        if diff is None:
            continue
        f = fiche_rival(suivi, l)
        ses_arrets = set(arrets)    # autonomie inconnue : autant d'arrêts que moi, pas zéro
        if f.get("autonomie_tours") is not None:
            ses_arrets = set(_plan_arrets(tour0 + int(f["autonomie_tours"]), fin,
                                          f.get("relais_typique_tours") or plein))
        son_total = _simuler(tour0, fin, rythme + diff, f["tours_sur_pneus"] if f.get("tours_sur_pneus") is not None else age0, ses_arrets,
                             f.get("perte_stands_s") or perte, deg)
        classement.append((ecart + son_total, l["voiture"]))
    classement.sort()
    pos = [x for _, x in classement].index("moi") + 1
    devant = classement[pos - 2] if pos >= 2 else None
    derriere = classement[pos] if pos < len(classement) else None
    return {"arrets": arrets, "pneus": pneus, "panne_seche": panne, "temps_restant_projete_s": round(total),
            "position_classe_projetee": pos + un_tour_devant,
            "devant": {"voiture": devant[1], "ecart_s": round(mon_fin - devant[0], 1)} if devant else None,
            "derriere": {"voiture": derriere[1], "ecart_s": round(derriere[0] - mon_fin, 1)} if derriere else None}


def comparer_options(suivi):
    """Compare trois options d'arrêt (au plus tôt, au plus tard, maintenant) avec et_si.

    N'est plus montré à l'IA : sur le banc de courses, suivre la « meilleure » de ces options faisait perdre
    du temps (plein à chaque arrêt, trois choix seulement). Le plan de course (plan_course.py) le remplace."""
    st = suivi.analyse_strategie()
    fen = st.get("fenetre_prochain_arret")
    if not fen or not st.get("arrets_necessaires"):
        return []
    options = []
    j = suivi.dernier.get("joueur", {})
    tour = j.get("tours_completes", 0) + 1
    vus = set()
    for nom, n in (("maintenant", tour), ("au plus tôt", fen["au_plus_tot"]), ("au plus tard", fen["au_plus_tard"])):
        if n in vus or n < tour:
            continue
        vus.add(n)
        r = et_si(suivi, arret_au_tour=n)
        if r:
            options.append({"option": nom, "tour": n, **r})
    return options


# ====================================================================== tout
def analyse(suivi):
    if "strat_av" in suivi._memo:
        return suivi._memo["strat_av"]
    e = suivi.dernier
    if not e.get("joueur"):
        return {}
    perte, source = perte_arret(suivi)
    deg = degradation(suivi)
    st = suivi.analyse_strategie()
    t_pneus, mesure = temps_pneus(suivi)
    res = {
        "perte_arret_s": _r(perte, 0), "perte_arret_source": source,
        "temps_changement_pneus_s": t_pneus, "temps_pneus_mesure": mesure,
        "degradation": deg,
        "sortie_stands": sortie_stands(suivi, perte),
        "undercut": undercut(suivi, perte, deg),
        "doubler_pneus": doubler_pneus(suivi, deg, st.get("tours_par_relais_plein")),
        "fcy": fcy(suivi, perte),
        "projection_arrivee": projection_arrivee(suivi),
        "trafic": trafic(suivi),
        "freins": freins_projetes(suivi),
        "degat": cout_degat(suivi),
        "plan": plan_course.analyse(suivi),
    }
    suivi._memo["strat_av"] = res
    return res
