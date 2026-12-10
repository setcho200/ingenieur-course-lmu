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
    "justesse": ("fond", "Chiffres et faits conformes à la situation, rien d'inventé, signes et sens corrects (qui gagne, qui perd)."),
    "pertinence": ("fond", "Répond EXACTEMENT à la question et à sa portée (sur 5 tours, secteur par secteur, la voiture devant de sa classe...)."),
    "exploitation": ("fond", "Va chercher la meilleure information disponible et la croise intelligemment (ex. rattrapage + conso du rival), sans en oublier une qui change la réponse."),
    "decision": ("fond", "Tranche et donne une action concrète quand il le faut, comme un vrai ingénieur, plutôt qu'un exposé."),
    "vigilance": ("fond", "Signale un vrai danger que le pilote ignore peut-être (autonomie, crevaison, pluie au seuil, pénalité), et seulement dans ce cas."),
    "concision": ("forme", "20 mots maximum, une ou deux phrases (35 pour une décision, plus seulement si le pilote dit « détaille »)."),
    "naturel": ("forme", "Sonne comme un humain à la radio, pas comme une IA ni un robot : pas de formule, pas d'excuse, pas de reformulation."),
    "tournures": ("forme", "Français oral, fluide, varié ; chiffres faciles à dire (« 3 minutes 31 et 2 », « 6 dixièmes ») ; pas d'abréviation ni de symbole."),
    "non_genant": ("forme", "Utilisable en pleine attaque : l'info clé arrive en premier, rien à décoder, pas de question en retour, ton calme et sûr."),
    "retenue": ("forme", "N'en dit pas trop : aucune information non demandée ni inutile, pas de répétition de ce qui a déjà été annoncé."),
}

GRILLE = "\n".join(f"- {nom} ({cat}) : {txt}" for nom, (cat, txt) in CRITERES.items())

SYSTEME = f"""Tu es un ingénieur de course d'endurance très expérimenté (WEC, Le Mans Ultimate), exigeant mais juste.
Tu réécoutes la radio d'une IA « ingénieur de course » et de son binôme « stratège » qui parlent à un pilote
pendant une course. Tu notes chaque réponse pour l'aider à progresser. Les réponses sont lues à voix haute
par une synthèse vocale pendant que le pilote roule à 300 km/h.

RÈGLES DU MURET (ce que l'IA a reçu comme consignes)
- Stratège : carburant, énergie, arrêts, pneus côté usure, météo, rivaux. Jamais de conseil de pilotage.
- Ingénieur : pilotage virage par virage, freins, pneus côté températures, réglages, dégâts, drapeaux. Pas de stratégie d'arrêt.
- La réponse d'abord, 20 mots maximum, un chiffre clé puis l'action, situer par virage ou secteur, jamais en kilomètres.
- Question précise (un chiffre, un oui/non, un lieu) : réponse directe et précise, rien d'autre. Donnée absente :
  « Je n'ai pas ça. » et rien d'autre (pas de réponse partielle ni d'à-peu-près : c'est le choix du pilote).
- Demande générale ou encouragement (« comment ça va ? », « point course ») : courte synthèse, le plus important d'abord.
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
