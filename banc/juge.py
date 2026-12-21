"""Le JUGE : une IA (Claude) note les réponses avec une grille détaillée, comme le ferait un ingénieur
de course expérimenté qui réécoute la radio après la course.

Pour économiser : UN seul appel par scénario. Le juge reçoit le tableau de bord COMPLET de la
situation (il voit tout, même ce qui n'a pas été envoyé à l'agent) et toutes les questions/réponses
de ce scénario d'un coup, et renvoie une note par réponse.

Calibrage : si le fichier banc/avis_pilote.jsonl existe (tes propres notes sur quelques réponses),
ses exemples sont montrés au juge pour qu'il note avec TON goût.
"""

import json
import re
from pathlib import Path

# Le barème : 10 critères notés de 0 à 10 (total sur 100) : 5 pour le fond, 5 pour la forme.
CRITERES = {
    "justesse": ("fond", "Rien de faux ni d'inventé, sens correct (qui gagne, qui perd). Un chiffre ARRONDI ou une "
                         "situation dite en mots (« ils tiennent bien ») est juste si le sens est vrai : n'enlève rien."),
    "besoin": ("fond", "Répond à ce que le pilote cherchait DERRIÈRE sa question : être rassuré, décider, comprendre, savoir "
                       "où agir, être écouté. Un relevé exact qui ne l'aide pas est raté (3 au plus)."),
    "essentiel": ("fond", "A choisi LA chose qui compte et laissé le reste. Ne reproche jamais une information non donnée si "
                          "elle ne changeait rien pour lui."),
    "decision": ("fond", "Tranche quand il faut trancher, avec un geste ou une décision claire. Si tout va bien, « tout va "
                         "bien » est une réponse complète."),
    "vigilance": ("fond", "Signale un vrai danger que le pilote ignore peut-être (autonomie, crevaison, pluie au seuil, "
                          "pénalité), et seulement dans ce cas."),
    "concision": ("forme", "20 mots au plus, une ou deux phrases (35 pour un point ou une décision de stratégie, plus "
                           "seulement si le pilote dit « détaille »). Plus court n'est jamais un défaut."),
    "naturel": ("forme", "On croirait un humain qui connaît son pilote. Ni une IA, ni un écran lu à voix haute, ni une fiche "
                         "« chiffre puis consigne »."),
    "tournures": ("forme", "Français parlé, fluide, varié ; chiffres faciles à dire ; pas d'abréviation ni de symbole."),
    "non_genant": ("forme", "Compris du premier coup à 300 km/h : l'essentiel en premier, rien à décoder, ton calme et sûr."),
    "dosage": ("forme", "La bonne dose de chiffres : UN s'il l'a demandé, aucun ou un seul sinon. Chaque mesure récitée sans "
                        "qu'il l'ait demandée, chaque centième, chaque décimale inutile fait baisser la note."),
}

GRILLE = "\n".join(f"- {nom} ({cat}) : {txt}" for nom, (cat, txt) in CRITERES.items())

SYSTEME = f"""Tu es un ingénieur de course d'endurance très expérimenté (WEC, Le Mans Ultimate), exigeant mais juste.
Tu réécoutes la radio d'une IA « ingénieur de course » et de son binôme « stratège » qui parlent à un pilote
pendant une course. Tu notes chaque réponse pour l'aider à progresser. Les réponses sont lues à voix haute
par une synthèse vocale pendant que le pilote roule à 300 km/h.

RÈGLES DU MURET (ce que l'IA a reçu comme consignes)
- Stratège : carburant, énergie, arrêts, pneus côté usure, météo, rivaux. Jamais de conseil de pilotage.
- Ingénieur : pilotage virage par virage, freins, pneus côté températures, réglages, dégâts, drapeaux. Pas de stratégie d'arrêt.
- Le sens avant la mesure : l'ingénieur regarde les chiffres pour le pilote et lui dit ce que ça change. Le pilote s'est
  plaint de réponses « pas réalistes », « trop précises », qui récitent au lieu de répondre à un besoin humain.
- Question précise (un chiffre, un lieu, un oui/non) : ce chiffre, arrondi comme à l'oral. Donnée absente :
  « Je n'ai pas ça. » et rien d'autre (pas de réponse partielle ni d'à-peu-près : c'est le choix du pilote).
- « Ça va ... ? » : un verdict en mots simples. « Fais-moi le point » : où il en est et ce qui vient, pas un inventaire.
- S'il se livre (colère, doute, merci, joie) : une phrase humaine, sans donnée.
- Situer par virage ou secteur, jamais en kilomètres.
- Ne jamais parler de données, télémétrie ou tableau de bord.
- Les analyses du tableau sont justes : l'IA doit les reprendre, pas les recalculer.

GRILLE : chaque critère de 0 à 10 (10 = parfait, 5 = passable, 0 = faux ou inutilisable)
{GRILLE}

Ce que tu reçois : la SITUATION COMPLÈTE (tout le tableau de bord, plus que ce que l'IA a reçu pour chaque
question), puis la liste des échanges. Pour chaque échange, réponds avec un objet JSON :
{{"id": "...", "notes": {{"justesse": 0-10, ...les 10 critères...}},
 "critique": "une phrase : le principal défaut, concret",
 "ideale": "la réponse idéale, 20 mots maximum, telle qu'un très bon ingénieur la dirait",
 "ignore": "donnée de la situation qui aurait dû servir et n'a pas servi (vide sinon)"}}

Réponds UNIQUEMENT par un tableau JSON de ces objets, dans l'ordre, sans texte autour."""

AVIS_PILOTE = Path(__file__).with_name("avis_pilote.jsonl")


def exemples_pilote(n=8):
    """Les notes données par le pilote lui-même (calibrage du juge), en texte."""
    if not AVIS_PILOTE.exists():
        return ""
    lignes = []
    for ligne in AVIS_PILOTE.read_text(encoding="utf-8").splitlines()[-n:]:
        try:
            a = json.loads(ligne)
        except ValueError:
            continue
        lignes.append(f"Question : {a.get('question')}\nRéponse : {a.get('reponse')}\n"
                      f"Avis du pilote : {a.get('avis')} ({a.get('note', '?')}/10)")
    if not lignes:
        return ""
    return ("\n\nGOÛT DU PILOTE (ses propres avis sur des réponses passées : note dans le même esprit)\n"
            + "\n\n".join(lignes))


def message(situation, echanges):
    """echanges : liste de dict(id, agent, question, reponse)."""
    blocs = []
    for e in echanges:
        qui = {"S": "Stratège", "I": "Ingénieur"}.get(e.get("agent"), "Ingénieur")
        blocs.append(f"[{e['id']}] Pilote : {e['question']}\n{qui} : {e['reponse']}")
    return ("<situation>\n" + situation + "\n</situation>\n\n<echanges>\n" + "\n\n".join(blocs)
            + "\n</echanges>\n\nNote chaque échange (tableau JSON).")


def lire_notes(texte):
    """Le tableau JSON renvoyé par le juge, même entouré de texte ou de ```json."""
    m = re.search(r"\[.*\]", texte or "", flags=re.S)
    if not m:
        return []
    try:
        brut = json.loads(m.group(0))
    except ValueError:
        return []
    res = []
    for x in brut if isinstance(brut, list) else []:
        if not isinstance(x, dict) or "id" not in x:
            continue
        notes = {}
        for c in CRITERES:
            try:
                notes[c] = max(0.0, min(10.0, float((x.get("notes") or {}).get(c))))
            except (TypeError, ValueError):
                pass
        x["notes"] = notes
        res.append(x)
    return res


def note_sur_100(notes):
    """Total sur 100, et sous-totaux fond / forme sur 50."""
    if not notes:
        return None, None, None
    fond = sum(v for c, v in notes.items() if CRITERES[c][0] == "fond")
    forme = sum(v for c, v in notes.items() if CRITERES[c][0] == "forme")
    nb_fond = sum(1 for c in notes if CRITERES[c][0] == "fond") or 1
    nb_forme = sum(1 for c in notes if CRITERES[c][0] == "forme") or 1
    fond, forme = fond * 5 / nb_fond, forme * 5 / nb_forme  # ramenés sur 50
    return round(fond + forme, 1), round(fond, 1), round(forme, 1)


def juger(appeler, situation, echanges, modele):
    """Appelle le juge pour un scénario ; renvoie {id: notes...}."""
    texte = appeler(SYSTEME + exemples_pilote(), message(situation, echanges), modele)
    return {x["id"]: x for x in lire_notes(texte)}


def moyenne(passages):
    """Plusieurs notations du même paquet → une seule, notes moyennées (critique du premier passage gardée)."""
    res = {}
    for p in passages:
        for i, x in p.items():
            if i not in res:
                res[i] = {**x, "notes": dict(x["notes"]), "_n": {c: 1 for c in x["notes"]}}
                continue
            for c, v in x["notes"].items():
                n = res[i]["_n"].get(c, 0)
                res[i]["notes"][c] = (res[i]["notes"].get(c, 0) * n + v) / (n + 1)
                res[i]["_n"][c] = n + 1
    for x in res.values():
        x["notes"] = {c: round(v, 2) for c, v in x["notes"].items()}
        x["passages"] = max(x.pop("_n").values(), default=1)
    return res
