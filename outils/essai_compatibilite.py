"""Fait rouler l'appli sur tous les circuits de LMU, dans toutes les classes, avec toutes les voitures (fausses courses).

    python outils/essai_compatibilite.py              tout (quelques minutes)
    python outils/essai_compatibilite.py spa GT3      un circuit, une classe

Pour chaque course : lecture complète, tableaux, textes donnés à l'IA, archive, Revoir et Préparer, puis on compare
ce que l'appli annonce à ce que la fausse course a vraiment fait. Ne remplace pas un essai dans le vrai jeu : les noms
exacts des circuits et des classes, et les valeurs envoyées, ne se vérifient que là.
"""

import json
import math
import re
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ingenieur import simulateur  # noqa: E402

# classe donnée par le jeu -> (temps au tour par rapport à l'Hypercar, L et % d'énergie par 13,6 km, réservoir, voitures)
CLASSES = {
    "Hyper": (1.0, 6.3, 7.15, 90, (
        "Alpine A424", "Aston Martin Valkyrie AMR-LMH", "BMW M Hybrid V8", "Cadillac V-Series.R", "Ferrari 499P",
        "Genesis GMR-001", "Glickenhaus SCG 007", "Isotta Fraschini Tipo 6-C", "Lamborghini SC63", "Peugeot 9X8",
        "Porsche 963", "Toyota GR010", "Vanwall Vandervell 680")),
    "LMP2": (1.04, 5.6, None, 75, ("Oreca 07", "Oreca 07 ELMS")),
    "LMP3": (1.11, 5.2, None, 75, ("Ligier JS P325", "Ginetta G61-LT-P3 Evo", "Duqueine D09", "ADESS AD25")),
    "GTE": (1.10, 5.6, None, 95, ("Aston Martin Vantage GTE", "Corvette C8.R GTE", "Ferrari 488 GTE Evo", "Porsche 911 RSR-19")),
    "GT3": (1.13, 5.0, 6.8, 100, (
        "Aston Martin Vantage GT3 Evo", "BMW M4 GT3 Evo", "Corvette Z06 GT3.R", "Ferrari 296 GT3", "Ford Mustang GT3",
        "Lamborghini Huracan GT3 Evo2", "Lexus RC F GT3", "McLaren 720S GT3 Evo", "Mercedes-AMG LMGT3", "Porsche 911 GT3 R")),
    "Garage 56": (1.09, 8.0, None, 120, ("Chevrolet Camaro ZL1",)),
}
DUREE_S, ARRET_S = 2 * 3600, 5000
VIRAGES_LE_MANS = simulateur.VIRAGES
FAMEUX = "Mulsanne|Arnage|Raidillon|Pouhon|Parabolica|Ascari|Tamburello|Rivazza|Copse|Stowe|Signes|100R|Senna"


def _regler(longueur, classe):
    """La fausse course roule sur un circuit de cette longueur, avec 8 voitures de la classe et deux autres classes."""
    s = simulateur
    s.LONGUEUR, s.DUREE_COURSE_S, s._PROFIL = float(longueur), DUREE_S, None
    s.FIN_S1, s.FIN_S2 = longueur * 0.33, longueur * 0.69
    s.VIRAGES = [(int(p * longueur / 13626), v) for p, v in VIRAGES_LE_MANS]
    s.ENTREE_STANDS, s.SORTIE_STANDS, s.ARRET_A = longueur - 250, 300.0, 100.0
    hyper = longueur / (64.7 if longueur > 10000 else 55)
    part = longueur / 13626 * (1 if longueur > 10000 else 1.2)
    s.TOUR_REF = {c: hyper * x[0] for c, x in CLASSES.items()} | {"Hypercar": hyper}
    s.CONSO = {c: (x[1] * part, x[2] and x[2] * part) for c, x in CLASSES.items()}
    s.RESERVOIR = {c: float(x[3]) for c, x in CLASSES.items()}
    autres = [c for c in ("Hyper", "GT3", "LMP2") if c != classe][:2]
    s.PILOTES, n = [], 0
    for c, combien in ((classe, max(8, len(CLASSES[classe][4]))), *((a, 5) for a in autres)):
        for i in range(combien):
            n += 1
            s.PILOTES.append((c, f"{CLASSES[c][4][i % len(CLASSES[c][4])]} #{n}", f"P. Nom{n}", ((i * 7) % 8 - 3) * 0.0012 * hyper))


def essayer(cle, nom, longueur, classe):
    """Une course sur ce circuit. Renvoie (cle, classe, [problèmes], mesures)."""
    from ingenieur import contexte, lecture, reponses_rapides, tableau
    from telemetrie import archive
    from telemetrie.circuits import CIRCUITS, identifiant
    from telemetrie.memoire_longue import MemoireLongue
    from telemetrie.suivi import SuiviCourse
    try:
        from telemetrie.autodiagnostic import Controle
        controle = Controle()
    except ImportError:
        controle = None
    ko = []

    def verifier(vrai, texte):
        if not vrai:
            ko.append(texte)
    _regler(longueur, classe)
    dossier = Path(tempfile.mkdtemp())
    suivi = SuiviCourse(simulateur.SimulateurCourse(graine=7, debut_s=ARRET_S), dossier_historique=dossier / "historique",
                        memoire=MemoireLongue(dossier / "memoire.db"))
    ligne, arrets, dernier = [], [], {}

    def recevoir(e):
        e["session"]["circuit"], e["voiture"]["modele"] = nom, re.sub(r" #\d+$", "", e["joueur"]["voiture"])
        j = e["joueur"]
        if j["tours_completes"] != dernier.get("tours"):
            ligne.append((j["tours_completes"], e["session"]["temps_ecoule_s"], j["dernier_tour_s"]))
        if j["aux_stands"] and not dernier.get("stands"):
            arrets.append(j["tours_completes"])
        dernier.update(tours=j["tours_completes"], stands=j["aux_stands"], etat=e)
        suivi._ingerer_simulation(e)
        if controle:
            controle.noter(e)
    suivi.source.avance_rapide(recevoir, pas=0.25)
    e = dernier["etat"]
    verifier(identifiant(nom, longueur) == cle, f"circuit reconnu comme {identifiant(nom, longueur)}")
    verifier(suivi.carte.recale, "virages jamais repérés")
    verifier(not suivi.erreur, f"erreur : {suivi.erreur}")
    if not CIRCUITS.get(cle, {}).get("virages"):
        faux = re.findall(FAMEUX, " ".join(v["court"] for v in suivi.carte.virages))
        verifier(not faux, f"noms de virages d'un autre circuit : {faux}")
    # ce que lit la page et ce que lit l'IA
    a, direct = suivi.analyse(), tableau.direct(suivi)
    json.dumps(direct, allow_nan=False)
    textes = [contexte.construire_contexte(suivi), contexte.briefing(suivi), lecture.bloc(suivi), suivi.briefing_avant_course()]
    textes += [reponses_rapides.repondre(q, suivi) or "" for q in ("autonomie", "énergie", "écart devant", "quand box", "ma position")]
    verifier(all(textes[:4]), "un texte pour l'IA est vide")
    verifier(not re.search(r"\b(nan|inf|None)\b", " ".join(textes)), "« None » ou « nan » dans un texte")
    # les calculs, comparés à ce que la fausse course a fait
    conso_l, conso_ve = simulateur.CONSO[classe]
    c = direct["carburant"]
    vraie = conso_ve if conso_ve else conso_l
    verifier(c["conso"] and abs(c["conso"] / vraie - 1) < 0.06, f"conso {c['conso']} au lieu de {vraie:.2f}")
    j = e["joueur"]
    verifier(direct["position"] == j["position_classe"], "place")
    propres = [t for _, _, t in ligne[2:] if t]
    vrais, vu = {n: t for n, _, t in ligne if t}, direct["tours"] and direct["tours"][-1]     # le tour qui vient de finir s'affiche une lecture plus tard
    verifier(vu and vu["n"] >= j["tours_completes"] - 1 and abs(vu["s"] - vrais[vu["n"]]) < 0.5, f"temps au tour : {vu}")
    plein = 100 / conso_ve if conso_ve else CLASSES[classe][3] / conso_l
    prochain = next((b for b in direct["blocs"] if b["etat"] == "prévu"), None)
    restant = (DUREE_S - e["session"]["temps_ecoule_s"]) / (sorted(propres)[len(propres) // 2])
    arrivee = a["carburant"]["tours_restants"]
    verifier(arrivee is None or 0 <= arrivee <= plein * 1.05, f"autonomie {arrivee} tours pour un plein de {plein:.0f}")
    prevu = direct["tour_arrivee"] and direct["tour_arrivee"] - j["tours_completes"]
    verifier(prevu and abs(prevu - restant) <= max(3, 0.05 * restant), f"{prevu} tours prévus avant l'arrivée au lieu de {restant:.0f}")
    verifier(restant < plein * 0.6 or prochain is not None or arrivee and arrivee >= restant - 1, "aucun arrêt prévu")
    # après la course
    fichier = archive.contenu(suivi)
    json.dumps(fichier, allow_nan=False)
    revoir = tableau.revoir(fichier)
    json.dumps(revoir, allow_nan=False)
    verifier(len(revoir["arrets"]) == len(arrets) or suivi.dernier["joueur"]["aux_stands"], f"{len(revoir['arrets'])} arrêts au lieu de {len(arrets)}")
    prep = tableau.preparer([("s", fichier)], cle)
    json.dumps(prep, allow_nan=False)
    verifier(prep["essais"] and all(x["l"] for x in prep["essais"]), "aucun essai dans Préparer")
    verifier(cle in [x[0] for x in tableau.liste_circuits([("s", fichier)])], "circuit absent de la liste")
    if controle:
        ko += [f"autodiagnostic, {x['nom']} : {x['lu']}" for x in controle.bilan()["lignes"]
               if x["etat"] == "souci"]
        verifier(controle.complet(), "l'autodiagnostic n'a pas fini")
    return cle, classe, ko, (len(ligne) - 1, len(arrets), len(suivi.carte.virages), math.floor(plein))


def _essayer(x):
    try:
        return essayer(*x)
    except Exception as err:
        import traceback
        return x[0], x[3], [f"PANNE {type(err).__name__} : {err} {traceback.format_exc()[-500:]}"], ()


def main(circuit=None, classe=None):
    from telemetrie.circuits import CIRCUITS, longueur_circuit
    noms = {"le_mans": "Circuit de la Sarthe", "paul_ricard_1a_v2_short": "Paul Ricard 1A-V2-Short", "paul_ricard_3a": "Paul Ricard 3A",
            "paul_ricard_1a": "Paul Ricard 1A", "paul_ricard_1a_v2": "Paul Ricard 1A-V2"}
    # les tracés dont on n'a pas la longueur roulent sur 3800 m, et un circuit que l'appli n'a jamais vu ferme la liste
    pistes = [(c, noms.get(c) or CIRCUITS[c]["nom"].replace("sans les chicanes", "Mulsanne").replace("sans la chicane", "Classic"),
               longueur_circuit(c) or 3800) for c in CIRCUITS] + [("circuit_inconnu", "Circuit Inconnu", 3000), ("sebring_2736m", "Sebring", 2736)]
    travaux = [(*p, k) for p in pistes for k in CLASSES if circuit in (None, p[0]) and classe in (None, k)]
    rates = 0
    with ProcessPoolExecutor() as ex:
        for cle, k, ko, mesures in ex.map(_essayer, travaux):
            rates += bool(ko)
            print("KO" if ko else "ok", cle, k, *mesures, *(f"\n     {x}" for x in ko), flush=True)
    print(f"{len(travaux) - rates} courses sur {len(travaux)} sans problème")
    return 1 if rates else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
