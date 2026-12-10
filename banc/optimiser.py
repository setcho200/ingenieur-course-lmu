"""L'OPTIMISEUR : lit les plus mauvaises notes, propose des retouches des consignes, et ne garde une retouche
que si elle fait vraiment mieux sur des questions qu'il n'a jamais vues (questions de validation).

C'est la boucle « évaluer → corriger les consignes → réévaluer » (optimisation de prompts). Aucun modèle
n'est réentraîné : on améliore ce qu'on DIT à l'IA, comme un chef d'équipe qui affine son briefing.
"""

import json
import re
from pathlib import Path

from ingenieur import agents

BLOCS = ("STYLE_RADIO", "ROLE_STRATEGE", "ROLE_INGENIEUR")
GAIN_MINI = 1.0  # points de validation à gagner pour garder une retouche
AGENTS_PY = Path(agents.__file__)

SYSTEME = """Tu améliores les consignes (prompts) de deux IA qui parlent à la radio à un pilote d'endurance sur
Le Mans Ultimate : le STRATÈGE et l'INGÉNIEUR. Leurs réponses sont lues par une synthèse vocale en pleine course.

On te donne les consignes actuelles (trois blocs : STYLE_RADIO commun, ROLE_STRATEGE, ROLE_INGENIEUR), les
réponses les moins bien notées avec la critique d'un juge expert, la réponse idéale qu'il propose et les fautes
détectées automatiquement, puis quelques réponses très bien notées (à ne pas casser).

Propose de 1 à 4 retouches PRÉCISES des consignes qui corrigent les défauts les plus fréquents ou les plus graves.
- Une règle GÉNÉRALE (qui servira pour des questions jamais vues), jamais une règle pour une seule question.
- Court : les consignes ne doivent pas grossir de plus de 10 %. Remplacer ou resserrer vaut mieux qu'ajouter.
- Un exemple bien choisi (Pilote : ... / Toi : ...) vaut souvent mieux qu'une règle de plus.
- Ne contredis pas une règle qui marche. Garde le français simple et le tutoiement.

Réponds UNIQUEMENT par un tableau JSON :
[{"bloc": "STYLE_RADIO" | "ROLE_STRATEGE" | "ROLE_INGENIEUR",
  "ancien": "texte EXACT copié du bloc, à remplacer (une phrase ou une ligne, assez long pour être unique)",
  "nouveau": "le texte de remplacement",
  "raison": "le défaut corrigé, en une phrase simple"}]"""


def blocs_actuels(candidat=None):
    c = candidat or {}
    return {"STYLE_RADIO": c.get("STYLE_RADIO") or agents.STYLE_RADIO,
            "ROLE_STRATEGE": c.get("ROLE_STRATEGE") or agents.ROLE_STRATEGE,
            "ROLE_INGENIEUR": c.get("ROLE_INGENIEUR") or agents.ROLE_INGENIEUR}


def message(resultats, candidat=None, n_pires=12, n_meilleures=4):
    """Le message pour l'optimiseur : consignes + pires et meilleures réponses d'ENTRAÎNEMENT seulement."""
    vus = [r for r in resultats if not r["validation"] and r.get("note") is not None and r.get("source") == "ia"]
    vus.sort(key=lambda r: r["note"])
    blocs = blocs_actuels(candidat)

    def fiche(r):
        j = r.get("juge") or {}
        lignes = [f"[{r['id']}] note {r['note']}/100 ({'stratège' if r['agent'] == 'S' else 'ingénieur'})",
                  f"Pilote : {r['question']}", f"Réponse : {r['reponse']}"]
        if j.get("critique"):
            lignes.append(f"Critique du juge : {j['critique']}")
        if j.get("ideale"):
            lignes.append(f"Réponse idéale : {j['ideale']}")
        if j.get("ignore"):
            lignes.append(f"Information ignorée : {j['ignore']}")
        if r.get("fautes"):
            lignes.append("Fautes automatiques : " + " ; ".join(f[2] for f in r["fautes"]))
        if r.get("faits_manques"):
            lignes.append("Faits attendus absents : " + " ; ".join(r["faits_manques"]))
        if r.get("agent_attendu") and r["agent_attendu"] != r["agent"]:
            lignes.append("Mauvais agent (routage) : ne peut pas se corriger par les consignes, ignore ce point.")
        return "\n".join(lignes)

    return ("<consignes>\n" + "\n\n".join(f"### {k}\n{v}" for k, v in blocs.items()) + "\n</consignes>\n\n"
            "<pires_reponses>\n" + "\n\n".join(fiche(r) for r in vus[:n_pires]) + "\n</pires_reponses>\n\n"
            "<meilleures_reponses>\n" + "\n\n".join(fiche(r) for r in vus[-n_meilleures:]) + "\n</meilleures_reponses>")


def lire_retouches(texte):
    m = re.search(r"\[.*\]", texte or "", flags=re.S)
    try:
        brut = json.loads(m.group(0)) if m else []
    except ValueError:
        return []
    return [x for x in brut if isinstance(x, dict) and x.get("bloc") in BLOCS and x.get("ancien") and "nouveau" in x]


def appliquer(retouches, candidat=None):
    """Nouveau candidat (dict des trois blocs) avec les retouches applicables ; et la liste des refusées."""
    blocs = blocs_actuels(candidat)
    gardees, refusees = [], []
    for r in retouches:
        texte = blocs[r["bloc"]]
        if texte.count(r["ancien"]) != 1:
            refusees.append({**r, "pourquoi": "texte « ancien » introuvable ou ambigu"})
            continue
        blocs[r["bloc"]] = texte.replace(r["ancien"], r["nouveau"])
        gardees.append(r)
    return blocs, gardees, refusees


def proposer(appeler, resultats, candidat=None, modele="opus"):
    return lire_retouches(appeler(SYSTEME, message(resultats, candidat), modele))


def taille(blocs):
    return sum(len(v) for v in blocs.values())


def boucle(cfg, appeler, passer, tours=3, modele="opus", journal=print, depart=None):
    """passer(candidat) -> résultats du banc. Garde la meilleure version des consignes.
    Renvoie (meilleur candidat ou None, historique des essais, résultats de départ, résultats du meilleur)."""
    base = depart or passer(None)
    meilleur, meilleurs_res = None, base
    historique = []
    taille_depart = taille(blocs_actuels())
    for n in range(1, tours + 1):
        journal(f"\n=== Amélioration, essai {n}/{tours} ===")
        try:
            retouches = proposer(appeler, meilleurs_res["resultats"], meilleur, modele)
        except Exception as err:
            journal(f"Optimiseur injoignable : {err}")
            break
        cand, gardees, refusees = appliquer(retouches, meilleur)
        if not gardees:
            historique.append({"essai": n, "retouches": retouches, "refusees": refusees, "garde": False,
                               "pourquoi": "aucune retouche applicable"})
            continue
        if taille(cand) > taille_depart * 1.25:
            historique.append({"essai": n, "retouches": gardees, "garde": False,
                               "pourquoi": "consignes trop allongées (+25 % au total)"})
            continue
        for r in gardees:
            journal(f"- {r['bloc']} : {r['raison']}")
        res = passer(cand)
        avant, apres = meilleurs_res["resume"], res["resume"]
        gain_val = (apres["note_validation"] or 0) - (avant["note_validation"] or 0)
        gain_ent = (apres["note_entrainement"] or 0) - (avant["note_entrainement"] or 0)
        garde = gain_val >= GAIN_MINI and gain_ent > -GAIN_MINI
        journal(f"Validation {avant['note_validation']} → {apres['note_validation']}, "
                f"entraînement {avant['note_entrainement']} → {apres['note_entrainement']} : "
                + ("GARDÉE" if garde else "abandonnée"))
        historique.append({"essai": n, "retouches": gardees, "refusees": refusees, "garde": garde,
                           "validation": [avant["note_validation"], apres["note_validation"]],
                           "entrainement": [avant["note_entrainement"], apres["note_entrainement"]]})
        if garde:
            meilleur, meilleurs_res = cand, res
    return meilleur, historique, base, meilleurs_res


def ecrire_dans_agents(candidat, fichier=AGENTS_PY):
    """Remplace les trois blocs de consignes dans ingenieur/agents.py par ceux du candidat.
    (Le fichier reste suivi par git : on peut toujours revenir en arrière.)"""
    texte = fichier.read_text(encoding="utf-8")
    actuels = blocs_actuels()
    for nom in BLOCS:
        if candidat.get(nom) and candidat[nom] != actuels[nom]:
            if texte.count(actuels[nom]) != 1:
                raise ValueError(f"{nom} introuvable tel quel dans {fichier.name} : modification à faire à la main.")
            if '"""' in candidat[nom] or "\\" in candidat[nom]:
                raise ValueError(f"{nom} contient des guillemets triples ou des barres obliques : à faire à la main.")
            texte = texte.replace(actuels[nom], candidat[nom])
    fichier.write_text(texte, encoding="utf-8")
