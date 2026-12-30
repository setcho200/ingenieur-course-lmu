"""Ce que les tableaux montrent est-il réel ? L'écran, tel qu'il est écrit, comparé à ce que le jeu envoyait à cet instant.

- La page (fenetre/page.js) envoie le TEXTE de chaque tuile, tel que l'utilisateur le lit, pas les données qui ont servi à
  le dessiner : une erreur d'arrondi, d'unité ou de case se voit donc aussi.
- lectures() garde à côté les valeurs du jeu lues au même moment, sans passer par nos calculs.
- verifier() relit le texte et compare. Il ne juge que ce que le jeu donne directement : les prévisions sont comparées à
  la réalité dans ingenieur/revue.py, et les autres tuiles restent dans le carnet pour une relecture.
"""

import re

from ingenieur.tableau import numero

PAGES = ("direct", "preparer", "revoir")
MAXI = 60_000               # un écran fait 5 à 10 000 caractères : au-delà, ce n'est pas un écran
ROUES = ("AVG", "AVD", "ARG", "ARD")
ND = "n.c."
ECART_S = 1.5               # le jeu ne rafraîchit ses écarts que par endroits : en dessous, on ne conclut rien
_NOMBRE = re.compile(r"[-+−]?\d+(?:[.,]\d+)?")


def lectures(e):
    """Les valeurs du jeu à comparer à l'écran, prises telles quelles dans la lecture du moment."""
    j, c, m = e["joueur"], e.get("carburant") or {}, e.get("meteo") or {}
    moi = next((v for v in e.get("classement") or [] if v.get("est_joueur")), {})

    def ecart(v):
        if v.get("ecart_joueur_s") is not None:
            return round(v["ecart_joueur_s"], 2)
        if v.get("tours") != moi.get("tours") or None in (v.get("ecart_leader_s"), moi.get("ecart_leader_s")):
            return None         # un tour d'écart, ou l'un des deux vient de passer la ligne
        return round(v["ecart_leader_s"] - moi["ecart_leader_s"], 2)
    return {
        "et": e["session"].get("temps_ecoule_s"), "position": j.get("position_classe"), "tour": (j.get("tours_completes") or 0) + 1,
        "dernier": j.get("dernier_tour_s"), "meilleur": j.get("meilleur_tour_s"), "essence_l": c.get("litres"),
        "energie_pct": c.get("energie_virtuelle_pct"), "piste_c": m.get("temp_piste_c"), "pluie_pct": m.get("pluie_pct"),
        "gomme_pct": [((e.get("pneus") or {}).get(r) or {}).get("usure_restante_pct") for r in ROUES],
        "coeur_c": [((e.get("pneus") or {}).get(r) or {}).get("temp_interne_c") for r in ROUES],
        "course": bool(e["session"].get("est_course")),
        "voitures": [{"num": numero(v.get("voiture")), "position": v.get("position_classe"), "dernier": v.get("dernier_tour_s"),
                      "arrets": v.get("arrets"), "ecart": ecart(v), "moi": bool(v.get("est_joueur"))}
                     for v in e.get("classement") or [] if v.get("classe") == j.get("classe")]}


# ====================================================================== relire l'écran
def nombre(texte):
    """« 3:31,0 » -> 211.0 ; « P5 » -> 5 ; « −2,0 » -> -2 ; « n.c. » ou vide -> None"""
    t = (texte or "").strip().replace("\u202f", "").replace("\xa0", " ")
    if m := re.search(r"(\d+):(\d+(?:[.,]\d+)?)", t):
        return int(m[1]) * 60 + float(m[2].replace(",", "."))
    m = _NOMBRE.search(t)
    return float(m[0].replace("−", "-").replace(",", ".")) if m else None


def _bandeau(texte):
    """Les cases du haut : un titre, puis sa valeur sur la ligne suivante."""
    l = [x.strip() for x in texte.split("\n") if x.strip()]
    return list(zip(l, l[1:]))


def _comparer(x):
    """[(mesure, affiché, jeu, marge)] pour un écran En direct. affiché None = « n.c. » à l'écran."""
    lu, t = x["lu"], x.get("tuiles") or {}
    res, cases = [], _bandeau(t.get("bandeau", ""))

    def case(mesure, debut, jeu, marge):
        v = next((v for n, v in cases if re.match(debut, n)), None)
        if v is not None:
            res.append((mesure, nombre(v), jeu, marge))
    case("Position", r"Position$", lu["position"], 0)
    case("Tour", r"Tour(,|$)", lu["tour"], 0)
    case("Dernier tour", r"Dernier tour$", lu["dernier"], 0.06)
    case("Meilleur tour", r"Meilleur$", lu["meilleur"], 0.06)
    case("Énergie", r"Énergie$", lu["energie_pct"], 0.6)
    case("Essence", r"Essence$", lu["essence_l"], 0.6)
    case("Température de piste", r"(Piste$|Pluie,)", lu["piste_c"], 0.6)
    if "Pneus" in t:
        gomme = [nombre(v) or 0.0 for v in re.findall(r"^(\d+ %|Crevé)", t["Pneus"], re.M)][:4]
        if len(gomme) == 4:
            res += [("Gomme restante", a, b, 0.6) for a, b in zip(gomme, lu["gomme_pct"])]
        coeur = [nombre(v) for v in re.findall(r"^(-?\d+ °C|n\.c\.), frein", t["Pneus"], re.M)]
        if len(coeur) == 4 and lu.get("coeur_c"):       # 0 : les capteurs ne sont pas branchés, l'écran dit « n.c. »
            res += [("Température des pneus", a, b or None, 0.6) for a, b in zip(coeur, lu["coeur_c"])]
    rangs = {}
    for ligne in t.get("Classement", "").split("\n"):
        c = ligne.split("\t")
        if len(c) >= 8 and c[0].strip().isdigit():
            rangs[c[1].strip()] = c
    essais = "\tMeilleur\t" in t.get("Classement", "")      # hors course : « Meilleur » en plus, « Arrêts » en moins
    numeros = [v["num"] for v in lu["voitures"]]
    for v in lu["voitures"] if rangs else []:
        if not v["num"] or numeros.count(v["num"]) > 1:
            continue            # deux voitures au même numéro : on ne sait pas laquelle est laquelle
        c = rangs.get(v["num"])
        if c is None:
            res.append(("Voiture au classement", None, v["position"], 0))
            continue
        res += [("Classement : position", nombre(c[0]), v["position"], 0), ("Classement : dernier tour", nombre(c[5 if essais else 4]), v["dernier"], 0.06)]
        if not essais:
            res.append(("Classement : arrêts", nombre(c[8]), v["arrets"], 0))
        if lu["course"] and not v["moi"] and v["ecart"] is not None and "tour" not in c[3]:
            res.append(("Classement : écart", nombre(c[3]), v["ecart"], ECART_S))
    return res


def verifier(lignes):
    """{mesure: {"n": comparaisons, "faux": [{quand, affiche, jeu}]}} pour tous les écrans En direct du carnet."""
    res = {}
    for x in lignes:
        if x.get("genre") != "affiche" or not x.get("lu"):
            continue
        for mesure, affiche, jeu, marge in _comparer(x):
            r = res.setdefault(mesure, {"n": 0, "faux": []})
            r["n"] += 1
            if (affiche is None) != (jeu is None) or (jeu is not None and abs(affiche - jeu) > marge + 1e-6):
                r["faux"].append({"quand": x.get("quand"), "affiche": affiche, "jeu": jeu})
    return res


def en_francais(lignes):
    """La partie « Les tableaux affichés » de bilan.md."""
    ecrans = [x for x in lignes if x.get("genre") == "affiche"]
    l = ["## Les tableaux affichés"]
    if not ecrans:
        return l + ["Aucun écran enregistré : la page En direct n'a pas été ouverte."]
    l.append(f"Écrans enregistrés : {len(ecrans)}. Ci-dessous, le texte affiché comparé à ce que le jeu envoyait au même moment.")
    r = verifier(ecrans)
    if r:
        l += ["", "| Chiffre | Comparaisons | Différents |", "|---|---|---|"]
        l += [f"| {m} | {x['n']} | {len(x['faux'])} |" for m, x in r.items()]
    for m, x in r.items():
        for f in x["faux"][:5]:
            a, b = (ND if v is None else str(round(v, 3)).replace(".", ",") for v in (f["affiche"], f["jeu"]))
            l.append(f"- {f['quand']}, {m} : affiché {a}, jeu {b}")
    return l
