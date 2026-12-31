"""Nos lectures face à ce que LMU a écrit lui-même.

- Le fichier de résultats de LMU (UserData/Log/Results) ne passe pas par notre lecture : une mauvaise unité ou un mauvais
  champ chez nous s'y voit, ce que la comparaison de l'écran (ingenieur/affichage.py) ne peut pas montrer.
- Il ne contient ni température de pneus ni météo. Celles-ci sont donc seulement listées, tour par tour, pour être comparées
  à l'œil avec le jeu ou avec sa télémétrie enregistrée, et les prévisions sont mises à côté de la pluie reçue ensuite.
"""

import re
from datetime import datetime

from ingenieur.tableau import numero
from telemetrie.resultats_xml import lire_fichier

ROUES = ("AVG", "AVD", "ARG", "ARD")
LIGNES = 40                 # une course de 8 h fait plus de 300 tours : on en montre un sur n
SECTEURS = ("s1", "s2", "s3")
# LMU arrondit l'énergie, l'essence et la gomme à 0,4 point dans ce fichier.
MARGES = {"Temps au tour": (0.002, "s"), "Secteurs": (0.002, "s"), "Vitesse maximale": (1.0, "km/h"),
          "Énergie en fin de tour": (0.5, "%"), "Essence en fin de tour": (0.5, "%"), "Gomme restante": (0.5, "%"),
          "Écarts avec les rivaux": (1.5, "s")}


def _date(texte, forme):
    try:
        return datetime.strptime(texte or "", forme)
    except ValueError:
        return None


def lire_resultats(fichiers):
    """[(écrit le, résultats)] : les fichiers illisibles sont passés."""
    res = []
    for f in fichiers:
        try:
            m = re.match(r"\d{4}(_\d\d){5}", f.name)
            ecrit = _date(m[0], "%Y_%m_%d_%H_%M_%S") if m else datetime.fromtimestamp(f.stat().st_mtime)
            res.append((ecrit, lire_fichier(f)))
        except (ValueError, OSError):
            pass
    return res


def _fichier_de(session, resultats):
    """Le fichier de résultats de cette session : même circuit, commencé avant notre premier relevé et écrit après."""
    debut, longueur = _date(session.get("debut"), "%Y-%m-%d %H:%M:%S"), session.get("longueur_m")
    bons = []
    for ecrit, r in resultats:
        d = _date(r.get("date_texte"), "%Y/%m/%d %H:%M:%S")
        if (debut and d and ecrit and longueur and r.get("longueur_m") and abs(r["longueur_m"] / longueur - 1) < 0.01
                and (r.get("type_session") == "course") == bool(session.get("est_course"))
                and (d - debut).total_seconds() < 120 and ecrit > debut):
            bons.append((d, r))
    return max(bons, key=lambda x: x[0])[1] if bons else None


def _rivaux(session, resultat):
    """{id de la voiture chez nous: {tour: début du tour, selon LMU}}, reconnue à son numéro s'il est unique."""
    numeros = [v["numero"] for v in resultat["voitures"]]
    par_numero = {v["numero"]: {t["num"]: t["debut_s"] for t in v["tours"]} for v in resultat["voitures"]
                  if v["numero"] and numeros.count(v["numero"]) == 1}
    return {i: par_numero.get(numero(v.get("nom")), {}) for i, v in (session.get("voitures") or {}).items()}


def _moi(session, resultat):
    """Ma voiture dans le fichier de LMU. En ligne, isPlayer vaut 1 pour TOUS les humains : on me reconnaît à mon nom, sinon au
    numéro de la voiture (un coéquipier peut avoir fini la session). Dans le doute, personne."""
    joueurs = [v for v in resultat["voitures"] if v["joueur"]]
    if len(joueurs) < 2:
        return next(iter(joueurs), None)
    noms = {t.get("pilote") for t in session["tours"]} - {None}
    n = numero(((session.get("voitures") or {}).get(str(session.get("id"))) or {}).get("nom"))
    for choix in ([v for v in joueurs if v.get("pilote") in noms], [v for v in joueurs if n and v.get("numero") == n]):
        if len(choix) == 1:
            return choix[0]
    return None


def _paires(session, resultat):
    """[(mesure, tour, la nôtre, celle de LMU)]"""
    moi = _moi(session, resultat)
    officiels = {t["num"]: t for t in moi["tours"]} if moi else {}
    capacite, res = session.get("capacite_l"), []
    rivaux = _rivaux(session, resultat) if session.get("est_course") else {}
    for t in session["tours"]:
        x = officiels.get(t["num"])
        if x is None:
            continue
        essence = t["carbu_fin_l"] / capacite * 100 if capacite and t.get("carbu_fin_l") is not None else None
        res += [("Temps au tour", t["num"], t.get("temps"), x["temps_s"]), ("Vitesse maximale", t["num"], t.get("vmax"), x["vitesse_max"]),
                ("Énergie en fin de tour", t["num"], t.get("ve_fin_pct"), x["energie_pct"]),
                ("Essence en fin de tour", t["num"], essence, x["carburant_pct"])]
        res += [("Secteurs", t["num"], a, x[s]) for a, s in zip(t.get("secteurs") or (), SECTEURS)]
        usure = t.get("usure_restante") or {}
        res += [("Gomme restante", t["num"], usure.get(r), b) for r, b in zip(ROUES, x["usure_pneus"] or ())]
        # Le même nombre de tours pour les deux : LMU écrit quand chacun a commencé le suivant.
        ligne = (officiels.get(t["num"] + 1) or {}).get("debut_s")
        for i, s in (t.get("ecarts") or {}).items():
            lui = rivaux.get(i, {}).get(t["num"] + 1)
            if ligne and lui and abs(lui - ligne) < 60:
                res.append(("Écarts avec les rivaux", t["num"], s, lui - ligne))
    return [p for p in res if p[2] is not None and p[3] is not None]


def comparer(session, resultats):
    """{mesure: {"n", "ecart" (le plus grand), "faux": [(tour, la nôtre, celle de LMU)]}}, ou None sans fichier de LMU."""
    r = _fichier_de(session, resultats)
    if r is None:
        return None
    res = {}
    for mesure, tour, a, b in _paires(session, r):
        x = res.setdefault(mesure, {"n": 0, "ecart": 0.0, "faux": []})
        x["n"] += 1
        x["ecart"] = max(x["ecart"], abs(a - b))
        if abs(a - b) > MARGES[mesure][0]:
            x["faux"].append((tour, a, b))
    return res


def previsions_et_pluie(photos):
    """[{moment, prevu_debut, prevu_dernier, pluie, eau}] : pour chaque partie de la session commencée, le risque annoncé
    avant qu'elle commence, puis le plus fort de la pluie et de l'eau reçues pendant."""
    res = {}
    for p in photos:
        m = p.get("meteo") or {}
        for b in m.get("previsions") or []:
            x = res.setdefault(b["moment"], {"moment": b["moment"], "prevu_debut": None, "prevu_dernier": None,
                                             "pluie": None, "eau": None})
            if (b.get("dans_s") or 0) > 0:
                if x["prevu_debut"] is None:
                    x["prevu_debut"] = b.get("risque_pluie_pct")
                x["prevu_dernier"] = b.get("risque_pluie_pct")
            elif b.get("en_cours"):
                for cle, lu in (("pluie", "pluie_pct"), ("eau", "humidite_piste_max_pct")):
                    if m.get(lu) is not None:
                        x[cle] = max(x[cle] or 0, m[lu])
    return [x for x in res.values() if x["pluie"] is not None]


# ====================================================================== en français
def _fr(v, decimales=1):
    return "n.c." if v is None else f"{v:.{decimales}f}".replace(".", ",")


def _temperatures(pneus, cle):
    v = [((pneus.get("roues") or {}).get(r) or {}).get(cle) for r in ROUES]
    return " / ".join(_fr(x, 0) if x else "n.c." for x in v)        # 0 : le jeu n'envoie rien au garage


def _tours(photos):
    photos = [p for p in photos if p.get("quand") == "tour" and (p.get("meteo") or {}) and p.get("et")]
    if not photos:
        return []
    l = ["", "Reçu du jeu en fin de tour. Pneus dans l'ordre avant gauche, avant droit, arrière gauche, arrière droit.", "",
         "| Tour | Piste °C | Air °C | Pluie % | Eau sur la piste % | Cœur des pneus °C | Surface °C |", "|---|---|---|---|---|---|---|"]
    for p in photos[::-(-len(photos) // LIGNES)]:
        m, pn = p["meteo"], p.get("pneus") or {}
        l.append(f"| {p.get('tour')} | {_fr(m.get('temp_piste_c'))} | {_fr(m.get('temp_air_c'))} | {_fr(m.get('pluie_pct'), 0)} | "
                 f"{_fr(m.get('humidite_piste_moy_pct'), 0)} | {_temperatures(pn, 'temp_interne')} | {_temperatures(pn, 'temp_moy')} |")
    prev = previsions_et_pluie(photos)
    if prev:
        l += ["", "| Partie de la session | Risque annoncé au départ % | Dernier risque annoncé avant % | Pluie la plus forte % | Eau la plus haute % |",
              "|---|---|---|---|---|"]
        l += [f"| {x['moment']} | {_fr(x['prevu_debut'], 0)} | {_fr(x['prevu_dernier'], 0)} | {_fr(x['pluie'], 0)} | {_fr(x['eau'], 0)} |" for x in prev]
    return l


def en_francais(lignes, sessions, resultats):
    """La partie « Nos lectures face à LMU » de bilan.md."""
    l = ["## Nos lectures face à LMU", "Le fichier de résultats est écrit par LMU, sans passer par notre lecture. "
         "Il ne contient ni température de pneus ni météo : elles sont listées plus bas, sans être vérifiées."]
    for s in sessions:
        if s.get("simulation"):
            continue
        l += ["", f"### {s['circuit']}, {s['type']}, {s['debut']}"]
        r = comparer(s, resultats)
        if not r:
            l.append("Pas de fichier de résultats de LMU pour cette session." if r is None else "Aucun tour en commun avec le fichier de LMU.")
        else:
            l += ["", "| Chiffre | Comparaisons | Plus grand écart | Hors marge |", "|---|---|---|---|"]
            for m, x in r.items():
                d = 3 if MARGES[m][1] == "s" else 1
                l.append(f"| {m} | {x['n']} | {_fr(x['ecart'], d)} {MARGES[m][1]} | {len(x['faux'])} |")
            for m, x in r.items():
                d = 3 if MARGES[m][1] == "s" else 1
                l += [f"- Tour {t}, {m} : nous {_fr(a, d)}, LMU {_fr(b, d)}" for t, a, b in x["faux"][:5]]
        cle = (s.get("debut"), s.get("circuit"), s.get("type"))
        l += _tours([x for x in lignes if x.get("genre") == "calculs" and x.get("session")
                     and tuple(x["session"].get(k) for k in ("debut", "circuit", "type")) == cle])
    return l if len(l) > 2 else l + ["Aucune session à comparer."]
