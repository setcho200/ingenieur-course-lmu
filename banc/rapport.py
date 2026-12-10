"""Le rapport du banc d'essai : une page Markdown lisible (et un fichier JSON pour comparer les versions)."""

import json
import time
from collections import Counter
from pathlib import Path

from banc import scenarios
from banc.juge import CRITERES

RACINE = Path(__file__).resolve().parents[1]


def version():
    try:
        return (RACINE / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "?"


def precedent(dossier, mode):
    """Le dernier résultat enregistré du même mode, pour comparer."""
    fichiers = sorted(Path(dossier).glob(f"banc-*-{mode}.json"))
    if not fichiers:
        return None
    try:
        return json.loads(fichiers[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _fleche(avant, apres):
    if avant is None or apres is None:
        return ""
    d = apres - avant
    return f" ({'+' if d >= 0 else ''}{d:.1f})"


def _cel(x):
    return "-" if x is None else str(x)


def markdown(res, avant=None, optimisation=None):
    s, sa = res["resume"], (avant or {}).get("resume", {})
    L = [f"# Banc d'essai de l'ingénieur IA, version {version()}",
         f"{time.strftime('%d/%m/%Y %H:%M')} · mode {res['mode']} · juge IA {'oui' if res['juge'] else 'non'} · "
         f"{res['duree_s']} s", ""]
    L += ["## En bref", "", "| | Note | Évolution |", "|---|---|---|"]
    for cle, nom in (("note", "**Note globale /100**"), ("note_validation", "Questions de validation"),
                     ("fond_juge", "Fond (juge) /50"), ("forme_juge", "Forme (juge) /50"),
                     ("forme_auto", "Forme (règles auto) /100"), ("stratege", "Stratège"), ("ingenieur", "Ingénieur")):
        L.append(f"| {nom} | {_cel(s.get(cle))} | {_fleche(sa.get(cle), s.get(cle)).strip(' ()') or '-'} |")
    L += ["", f"Faits attendus trouvés : **{s['faits']}** · bon agent : **{s['routage']}** · "
          f"mots par réponse : **{_cel(s['mots_moyen'])}** · premier mot (médiane) : **{_cel(s['premier_mot_median_s'])} s** · "
          f"réponses IA {s['reponses_ia']}, locales {s['reponses_locales']}, erreurs {s['erreurs']}", ""]

    notes = [r for r in res["resultats"] if r.get("note") is not None]
    if notes:
        L += ["## Par situation", "", "| Situation | Note |", "|---|---|"]
        for nom, n in s["par_scenario"].items():
            L.append(f"| {scenarios.SCENARIOS[nom]['titre']} | {_cel(n)} |")
        L.append("")

    juges = [r for r in notes if r.get("juge")]
    if juges:
        L += ["## Grille du juge (moyenne sur 10)", "", "| Critère | Type | Moyenne |", "|---|---|---|"]
        for c, (cat, txt) in CRITERES.items():
            vals = [r["juge"]["notes"][c] for r in juges if c in r["juge"]["notes"]]
            if vals:
                L.append(f"| {c} | {cat} | {sum(vals) / len(vals):.1f} |")
        L.append("")

    fautes = Counter(f[0] for r in notes for f in r.get("fautes", []))
    if fautes:
        L += ["## Défauts les plus fréquents (règles automatiques)", ""]
        exemples = {}
        for r in notes:
            for f in r.get("fautes", []):
                exemples.setdefault(f[0], f[2])
        for code, n in fautes.most_common(10):
            L.append(f"- **{code}** × {n} : {exemples[code]}")
        L.append("")

    if notes:
        L += ["## Les 8 réponses les plus faibles", ""]
        for r in sorted(notes, key=lambda r: r["note"])[:8]:
            j = r.get("juge") or {}
            L.append(f"**{r['note']}/100** · {r['id']} · {'Stratège' if r['agent'] == 'S' else 'Ingé'}"
                     f"{' (attendu : ' + ('Stratège' if r['agent_attendu'] == 'S' else 'Ingé') + ')' if r.get('agent_attendu') and r['agent_attendu'] != r['agent'] else ''}")
            L.append(f"> Pilote : {r['question']}  ")
            L.append(f"> Réponse : {r['reponse']}")
            if j.get("critique"):
                L.append(f"- Critique : {j['critique']}")
            if j.get("ideale"):
                L.append(f"- Idéale : *{j['ideale']}*")
            if j.get("ignore"):
                L.append(f"- Information ignorée : {j['ignore']}")
            for f in r.get("fautes", []):
                L.append(f"- Faute : {f[2]}")
            if r.get("faits_manques"):
                L.append("- Fait attendu absent : " + " ; ".join(r["faits_manques"]))
            L.append("")

    mal_routees = [r for r in res["resultats"] if r.get("agent_attendu") and r["agent"] != r["agent_attendu"]]
    if mal_routees:
        L += ["## Questions envoyées au mauvais agent", ""]
        for r in mal_routees:
            L.append(f"- « {r['question']} » → {'stratège' if r['agent'] == 'S' else 'ingénieur'}, "
                     f"attendu {'stratège' if r['agent_attendu'] == 'S' else 'ingénieur'}")
        L.append("")

    L += ["## Couverture de la télémétrie", "", "| Rubrique | Scénarios où elle existe | Envoyée (questions) | Reprise dans une réponse | Verdict |",
          "|---|---|---|---|---|"]
    for rub, act, env, exp, verdict in res["couverture"]:
        L.append(f"| {rub} | {act}/{len(scenarios.SCENARIOS)} | {env} | {_cel(exp)} | {verdict} |")
    if res.get("manques"):
        L += ["", "Données signalées « non disponible » : " + " ; ".join(f"{k} ({', '.join(v)})" for k, v in res["manques"].items())]
    L.append("")

    mauvaises = [a for a in res["annonces"] if a["fautes"]]
    L += ["## Annonces automatiques (phrases fixes)", "",
          f"{len(res['annonces'])} annonces produites dans les fausses courses, {len(mauvaises)} avec un défaut."]
    vues = set()
    for a in mauvaises:
        if a["texte"] in vues:
            continue
        vues.add(a["texte"])
        L.append(f"- « {a['texte']} » : " + " ; ".join(f[2] for f in a["fautes"]))
    L.append("")
    L += ["## Débrief de fin de session", ""]
    for d in res["debriefs"]:
        L.append(f"- {d['scenario']} : « {d['texte']} »" + (" · " + " ; ".join(f[2] for f in d["fautes"]) if d["fautes"] else ""))
    L.append("")

    if optimisation:
        L += ["## Boucle d'amélioration des consignes", ""]
        for h in optimisation["historique"]:
            etat = "✅ gardée" if h.get("garde") else "❌ abandonnée"
            val = h.get("validation")
            L.append(f"**Essai {h['essai']}** : {etat}" + (f" (validation {val[0]} → {val[1]})" if val else "")
                     + (f" · {h['pourquoi']}" if h.get("pourquoi") else ""))
            for r in h.get("retouches", []):
                L.append(f"- {r['bloc']} : {r.get('raison', '')}  \n  avant : « {r['ancien']} »  \n  après : « {r['nouveau']} »")
            L.append("")
        if optimisation.get("fichier"):
            L.append(f"Meilleures consignes enregistrées dans `{optimisation['fichier']}`. "
                     "Pour les mettre dans l'application : `python lancer_banc.py --appliquer <ce fichier>`, puis vérifier avec un nouveau passage.")
        L.append("")

    if not res["juge"] and res["mode"] != "sec":
        L += ["_Sans juge IA : seules les règles automatiques ont noté les réponses._", ""]
    if res["mode"] == "sec":
        L += ["_Mode sans IA : seules les réponses locales (sans IA), les annonces, le débrief, le routage et la "
              "couverture sont testés. Pour noter les réponses de l'IA : `banc.bat` (ou `python lancer_banc.py`)._", ""]
    return "\n".join(L)


def _propre(o):
    """Résultats sans les fonctions (faits) pour le JSON."""
    if isinstance(o, dict):
        return {k: _propre(v) for k, v in o.items() if not callable(v)}
    if isinstance(o, (list, tuple)):
        return [_propre(x) for x in o]
    if isinstance(o, set):
        return sorted(o)
    return o


def enregistrer(res, dossier, optimisation=None):
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    avant = precedent(dossier, res["mode"])
    nom = f"banc-{time.strftime('%Y%m%d-%H%M%S')}-v{version()}-{res['mode']}"
    md = markdown(res, avant, optimisation)
    (dossier / f"{nom}.md").write_text(md, encoding="utf-8")
    (dossier / f"{nom}.json").write_text(json.dumps(_propre({**res, "version": version(), "optimisation": optimisation}),
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    (dossier / "dernier-rapport.md").write_text(md, encoding="utf-8")
    return dossier / f"{nom}.md"
