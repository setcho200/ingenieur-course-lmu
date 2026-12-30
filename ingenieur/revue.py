"""La revue d'une course : ce que l'appli avait prévu, comparé à ce qui s'est vraiment passé.

À partir du carnet (ingenieur/carnet.py) et des sessions gardées (telemetrie/archive.py). Aucune IA, aucun envoi.
Chaque comparaison est une ligne : ce qui était prévu, à quel tour, et ce qui est arrivé.

Ce qu'une comparaison ne dit pas : un pilote qui rentre plus tôt que prévu n'est pas une erreur de l'appli, et une
place à l'arrivée ne se prévoit pas. D'où le nom de chaque mesure, et pas de note globale.
"""

import csv
import io
import json
import statistics

from ingenieur import affichage, contre_jeu
from telemetrie.archive import DOSSIER, Archives

SUITE_CONSO = 3        # la conso prévue est comparée à la moyenne des 3 tours suivants
SUITE_USURE = 5        # l'usure prévue est comparée à l'état du pneu 5 tours plus tard
MESURES = {            # clé : (nom affiché, unité)
    "energie_par_tour": ("Énergie par tour", "%"),
    "essence_par_tour": ("Essence par tour", "l"),
    "pneu_le_plus_use": (f"Gomme restante {SUITE_USURE} tours plus tard, pneu le plus usé", "%"),
    "tour_arrivee": ("Dernier tour de la course", "tours"),
    "prochain_arret": ("Tour du prochain arrêt", "tours"),
    "perte_arret": ("Temps perdu par un arrêt", "s"),
    "place_apres_arret": ("Place dans la classe en ressortant", "places"),
}


def lire_carnet(fichiers):
    lignes = []
    for f in fichiers:
        try:
            for ligne in f.read_text(encoding="utf-8").splitlines():
                try:
                    x = json.loads(ligne)
                except ValueError:
                    continue       # dernière ligne coupée par un plantage
                if isinstance(x, dict) and x.get("genre"):
                    lignes.append(x)
        except OSError:
            pass
    return lignes


def _cle(s):
    return (s.get("debut"), s.get("circuit"), s.get("type")) if s else None


def _normal(t):
    return t.get("complet") and not (t.get("entree_stands") or t.get("sortie_stands") or t.get("jaune"))


def _nombre(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


# ====================================================================== prévu / réel
def comparer(photos, session):
    """[{mesure, au_tour, prevu, reel}] pour une session. photos : les lignes « calculs » du carnet."""
    tours = {t["num"]: t for t in session["tours"]}
    entrees = sorted(n for n, t in tours.items() if t.get("entree_stands"))
    course = bool(session.get("est_course"))
    res = []

    def ajouter(mesure, au_tour, prevu, reel):
        if _nombre(prevu) and _nombre(reel):
            res.append({"mesure": mesure, "au_tour": au_tour, "prevu": round(prevu, 2), "reel": round(reel, 2)})

    def section(p, nom):
        return p[nom] if isinstance(p.get(nom), dict) else {}

    for i, p in enumerate(photos):
        n = p.get("tour")
        if not _nombre(n):
            continue
        carbu, strat = section(p, "carburant"), section(p, "strategie")
        if p.get("quand") == "tour":
            suite = [tours[k] for k in range(n + 1, n + 1 + SUITE_CONSO) if k in tours and _normal(tours[k])]
            if len(suite) == SUITE_CONSO and not carbu.get("estimation_provisoire"):
                for mesure, prevu, cle in (("essence_par_tour", carbu.get("conso_moy"), "conso_l"),
                                           ("energie_par_tour", carbu.get("conso_ve_moy"), "conso_ve_pct")):
                    if all(_nombre(t.get(cle)) for t in suite):
                        ajouter(mesure, n, prevu, statistics.mean(t[cle] for t in suite))
            _usure(p, n, tours, entrees, ajouter)
            if course and session.get("terminee") and tours:
                ajouter("tour_arrivee", n, strat.get("tour_arrivee"), max(tours))
            arrets = (section(p, "stratege").get("plan") or {}).get("arrets") or []
            suivante = next((k for k in entrees if k > n), None)
            if arrets and suivante:
                ajouter("prochain_arret", n, arrets[0].get("tour"), suivante)
        elif p.get("quand") == "entree_stands" and course:
            entree = n + 1
            avant, apres = tours.get(entree), tours.get(entree + 1)
            ref = [t["temps"] for k, t in sorted(tours.items()) if k < entree and t.get("propre") and _nombre(t.get("temps"))][-3:]
            if avant and apres and ref and _nombre(avant.get("temps")) and _nombre(apres.get("temps")):
                ajouter("perte_arret", n, strat.get("perte_arret_s"), avant["temps"] + apres["temps"] - 2 * statistics.mean(ref))
            sortie = next((q for q in photos[i + 1:] if q.get("quand") == "sortie_stands"), None)
            if sortie:
                ajouter("place_apres_arret", n, (strat.get("cout_arret") or {}).get("position_classe_apres"),
                        sortie.get("position_classe"))
    return res


def _usure(p, n, tours, entrees, ajouter):
    fin = n + SUITE_USURE
    if fin not in tours or any(n < k <= fin for k in entrees):
        return
    pneus = p.get("pneus") if isinstance(p.get("pneus"), dict) else {}
    prevues = {r: x["usure_restante"] - SUITE_USURE * x["usure_par_tour"] for r, x in (pneus.get("roues") or {}).items()
               if _nombre(x.get("usure_restante")) and _nombre(x.get("usure_par_tour"))}
    if prevues:
        r = min(prevues, key=prevues.get)
        ajouter("pneu_le_plus_use", n, prevues[r], (tours[fin].get("usure_restante") or {}).get(r))


def bilans(lignes, dossier):
    """[(session, comparaisons)] pour chaque session du carnet retrouvée dans le dossier « courses »."""
    photos = {}
    for x in lignes:
        if x["genre"] == "calculs" and x.get("session"):
            photos.setdefault(_cle(x["session"]), []).append(x)
    sessions = {(c.get("debut"), c.get("circuit"), c.get("type")): c for _, c in Archives(dossier / DOSSIER).toutes()}
    return [(sessions[k], comparer(ps, sessions[k])) for k, ps in photos.items() if k in sessions]


def resumer(comparaisons):
    """{mesure: (nombre, écart typique, tendance)} : tendance > 0 = la réalité est plus haute que la prévision."""
    res = {}
    for m in MESURES:
        e = [c["reel"] - c["prevu"] for c in comparaisons if c["mesure"] == m]
        if e:
            res[m] = (len(e), statistics.median(abs(x) for x in e), statistics.median(e))
    return res


def en_csv(bilans_):
    sortie = io.StringIO()
    w = csv.writer(sortie, delimiter=";")
    w.writerow(["session", "mesure", "au tour", "prévu", "réel", "écart", "unité"])
    for s, comparaisons in bilans_:
        for c in comparaisons:
            nom, unite = MESURES[c["mesure"]]
            w.writerow([f"{s['debut']} {s['circuit']} {s['type']}", nom, c["au_tour"],
                        *(str(x).replace(".", ",") for x in (c["prevu"], c["reel"], round(c["reel"] - c["prevu"], 2))), unite])
    return "\ufeff" + sortie.getvalue()      # Excel reconnaît les accents


# ====================================================================== en français
def _fr(x):
    return f"{x:.1f}".replace(".", ",")


def _mediane(x):
    x = [v for v in x if _nombre(v)]
    return statistics.median(x) if x else None


def nom_ia(ia):
    ia = ia or {}
    nom = {"claude": "Claude", "openai": "ChatGPT", "gemini": "Gemini"}.get(ia.get("fournisseur"), ia.get("fournisseur") or "IA inconnue")
    mode = {"abonnement": "abonnement", "api": "clé"}.get(ia.get("mode"))
    return f"{nom} ({', '.join(x for x in (ia.get('modele'), mode) if x)})" if ia.get("modele") or mode else nom


def rapport(lignes, bilans_, resultats=(), face_a_lmu=()):
    """bilan.md : ce qui a été bien lu, bien prévu, bien répondu."""
    l = ["# Bilan de l'appli", "", "Calculé par l'appli elle-même, sans IA. Les chiffres complets sont dans previsions.csv."]
    l += ["", "## La télémétrie"]
    controles = {}
    for x in lignes:
        if x["genre"] == "controle" and x.get("session"):
            controles[_cle(x["session"])] = x
    for (debut, circuit, type_), x in controles.items():
        l.append(f"- {debut}, {circuit}, {type_} : {x.get('phrase')}")
        l += [f"  - {f['nom']} : {f['lu']}" for f in x.get("lignes") or [] if f.get("etat") == "souci"]
    if not controles:
        l.append("Aucune session suivie.")
    for x in lignes:
        if x["genre"] == "session" and not x.get("circuit_reconnu"):
            l.append(f"- Circuit non reconnu : {(x.get('session') or {}).get('circuit')} ({x.get('longueur_m')} m)")
    coupures = [x for x in lignes if x["genre"] == "lecture" and x.get("etat") != "ok"]
    if coupures:
        l.append(f"- Moments sans lecture du jeu : {len(coupures)}, le dernier à {coupures[-1]['quand']} ({coupures[-1]['etat']})")

    l += [""] + affichage.en_francais(lignes)
    l += [""] + contre_jeu.en_francais(lignes, [s for s, _ in bilans_], resultats)
    l += ["", *face_a_lmu] if face_a_lmu else []

    l += ["", "## Prévu et réel"]
    for s, comparaisons in bilans_:
        fausse = ", fausse course" if s.get("simulation") else ""
        l += ["", f"### {s['circuit']}, {s['type']}, {s['debut']} ({len(s['tours'])} tours{fausse})"]
        r = resumer(comparaisons)
        if not r:
            l.append("Pas assez de tours pour comparer.")
            continue
        l += ["", "| Mesure | Comparaisons | Écart habituel | Tendance |", "|---|---|---|---|"]
        for m, (n, ecart, biais) in r.items():
            nom, unite = MESURES[m]
            sens = "juste" if abs(biais) < 0.05 else f"réel {'plus haut' if biais > 0 else 'plus bas'} de {_fr(abs(biais))} {unite}"
            l.append(f"| {nom} | {n} | {_fr(ecart)} {unite} | {sens} |")
    if not bilans_:
        l.append("Aucune session à comparer.")

    echanges = [x for x in lignes if x["genre"] == "echange"]
    immediates = sum(1 for x in lignes if x["genre"] == "calculs" and x.get("quand") == "reponse_immediate")
    l += ["", "## Les réponses", f"- Réponses immédiates, sans IA : {immediates}", f"- Réponses de l'IA : {len(echanges)}"]
    for nom in sorted({nom_ia(x.get("ia")) for x in echanges}):
        siens = [x for x in echanges if nom_ia(x.get("ia")) == nom]
        rates = [x for x in siens if x.get("erreur")]
        delai, voix = _mediane(x.get("premier_mot_s") for x in siens), _mediane(x.get("voix_s") for x in siens)
        l.append(f"  - {nom} : {len(siens)}" + (f", premier mot en {_fr(delai)} s" if delai is not None else "")
                 + (f", voix entendue après {_fr(voix)} s" if voix is not None else "") + (f", {len(rates)} en échec" if rates else ""))
    alertes = [x for x in lignes if x["genre"] == "alerte"]
    if alertes:
        l.append(f"- Alertes produites : {len(alertes)}, dont {sum(1 for x in alertes if not x.get('permise'))} "
                 "écartées par le réglage de la radio")
    erreurs = [x for x in lignes if x["genre"] == "erreur" or (x["genre"] == "journal" and x.get("type") == "erreur")]
    l += ["", "## Les erreurs"] + ([f"- {x['quand']} : {x.get('texte')}" for x in erreurs[-40:]] or ["Aucune."])
    return "\n".join(l) + "\n"


def conversation(lignes):
    """echanges.md : chaque question, ce que l'IA a répondu, et ce qui a été dit. Lisible sans outil."""
    l = ["# Tout ce qui s'est dit", ""]
    for x in lignes:
        if x["genre"] == "journal" and x.get("type") != "info":
            qui = {"pilote": "Pilote", "inge": "Ingénieur", "annonce": "Ingénieur, de lui-même", "strategie": "Stratège",
                   "annonce_strategie": "Stratège, de lui-même", "erreur": "Problème"}.get(x.get("type"), x.get("type"))
            l.append(f"- {x['quand'][11:]} **{qui}** : {x.get('texte')}")
        elif x["genre"] == "echange" and x.get("ou"):
            l.append(f"- {x['quand'][11:]} **Question écrite ({x['ou']})** : {x.get('question')}")
            l.append(f"  - {nom_ia(x.get('ia'))} : {x.get('dit') or x.get('erreur')}")
        elif x["genre"] == "echange" and x.get("brut") and x.get("dit") and x["brut"].strip() != x["dit"].strip():
            l.append(f"  - Réponse complète de l'IA, raccourcie à la radio : {x['brut'].strip()}")
        elif x["genre"] == "session":
            s = x.get("session") or {}
            l += ["", f"## {s.get('circuit')}, {s.get('type')}, {s.get('debut')}", ""]
    return "\n".join(l) + "\n"
