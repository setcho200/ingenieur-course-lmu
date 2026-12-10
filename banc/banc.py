"""Le passage au banc : chaque question de chaque fausse course, la réponse, et sa note.

Trois façons de noter, de la moins chère à la plus complète :
  1. règles automatiques (gratuites) : forme radio, chiffres attendus, bon agent ;
  2. le juge IA (un appel par paquet de 10 réponses) : la grande grille fond + forme ;
  3. tes propres avis (banc/avis_pilote.jsonl), qui calibrent le juge.
"""

import statistics
import time

from ingenieur import agents, debrief, reponses_rapides
from banc import couverture, juge, questions, regles, scenarios
from banc.ia import interroger, tableau

AGENT_LETTRE = {agents.STRATEGIE: "S", agents.INGENIEUR: "I"}
PAQUET_JUGE = 10  # réponses notées par appel du juge


def note_finale(r):
    """La note retenue sur 100 : le juge (70 %) + la forme automatique (30 %), moins les fautes graves."""
    forme_auto = r["forme_auto"]
    base = (0.7 * r["juge_total"] + 0.3 * forme_auto) if r.get("juge_total") is not None else forme_auto
    base -= 12 * len(r["faits_manques"])
    if r.get("agent_attendu") and r["agent_attendu"] != r["agent"]:
        base -= 10
    return round(max(0.0, min(100.0, base)), 1)


def passer(cfg, rapide=False, sec=False, avec_juge=True, modele_juge="sonnet", candidat=None, appeler=None,
           journal=print, cerveaux=None, seulement=None, maxi=None, pretraitement_actif=None, repetitions_juge=1):
    """Fait passer le banc. sec = sans aucune IA (réponses rapides locales, annonces, débrief, routage).
    Renvoie un dict de résultats (voir rapport.py)."""
    from banc.ia import creer_agents, fermer_agents
    prenom = cfg.get("ingenieur", "prenom", fallback="").strip() if cfg.has_section("ingenieur") else ""
    cov = couverture.Couverture()
    resultats, annonces, debriefs = [], [], []
    liste = questions.toutes(rapide, maxi)
    if pretraitement_actif is None:  # comme l'appli : [cerveau] pretraitement
        from ingenieur import pretraitement
        pretraitement_actif = pretraitement.actif(cfg)
    a_moi = cerveaux is None and not sec
    if a_moi:
        cerveaux = creer_agents(cfg, candidat)
    debut = time.monotonic()
    try:
        for nom in scenarios.SCENARIOS:
            if seulement and nom not in seulement:
                continue
            journal(f"Scénario « {nom} » : {scenarios.SCENARIOS[nom]['titre']}")
            suivi, alertes = scenarios.construire(nom)
            textes = cov.scenario(nom, suivi)
            for prio, cat, texte in alertes:
                f = regles.verifier_forme(texte, {"type": "etat"})
                annonces.append({"scenario": nom, "priorite": prio, "categorie": cat, "texte": texte,
                                 "fautes": f, "forme_auto": regles.note_forme(f)})
            d = debrief.texte_radio(debrief.calculer(suivi))
            f = regles.verifier_forme(d, {"type": "libre", "long_ok": True})
            debriefs.append({"scenario": nom, "texte": d, "fautes": f, "forme_auto": regles.note_forme(f)})

            etat, analyse = suivi.instantane(), suivi.analyse()
            for scn, q in liste:
                if scn != nom:
                    continue
                agent = agents.choisir_agent(q["q"])
                lettre = AGENT_LETTRE[agent]
                question = agents.sans_appel(q["q"])
                envoye = tableau(suivi, question, agent, pretraitement_actif)
                r = {"id": q["id"], "scenario": nom, "question": q["q"], "type": q.get("type"),
                     "validation": q["validation"], "agent_attendu": q.get("agent"), "agent": lettre,
                     "jetons": round(len(envoye) / 3.2)}
                rapide_txt = reponses_rapides.repondre(question, suivi)
                if rapide_txt:
                    r.update(source="locale", reponse=rapide_txt, premier_mot_s=0.0, total_s=0.0)
                elif sec:
                    r.update(source="non_testee", reponse=None)
                else:
                    try:
                        rep, mot, total = interroger(cerveaux[agent], question, envoye)
                        r.update(source="ia", reponse=rep, premier_mot_s=mot, total_s=round(total, 1))
                    except Exception as err:
                        r.update(source="erreur", reponse="", erreur=str(err)[:300])
                        journal(f"  ! {q['id']} : {err}")
                cov.question(textes, envoye, r.get("reponse"))
                if r.get("reponse") is not None:
                    fautes = regles.verifier_forme(r["reponse"], q, lettre, prenom)
                    fautes += regles.faute_inventes(r["reponse"], envoye)
                    faits = q.get("faits")(analyse, etat) if q.get("faits") else []
                    trouves, total_faits, manques = regles.verifier_faits(faits, r["reponse"])
                    r.update(fautes=fautes, forme_auto=regles.note_forme(fautes), faits_trouves=trouves,
                             faits_total=total_faits, faits_manques=manques)
                resultats.append(r)
                if r.get("reponse"):
                    journal(f"  {r['id']} [{lettre}] {q['q'][:60]}\n      → {r['reponse']}")

            # --- le juge : toute la situation + les réponses IA de ce scénario, par paquets
            a_juger = [r for r in resultats if r["scenario"] == nom and r.get("source") in ("ia", "locale")]
            if avec_juge and appeler and a_juger:
                situation = tableau(suivi, None)  # tout le tableau, plus les scénarios chiffrés du stratège
                from ingenieur import scenarios as scenarios_strategie
                bloc = scenarios_strategie.bloc(suivi)
                if bloc:
                    situation += "\n\n" + bloc
                for i in range(0, len(a_juger), PAQUET_JUGE):
                    paquet = a_juger[i:i + PAQUET_JUGE]
                    echanges = [{"id": r["id"], "agent": r["agent"], "question": r["question"], "reponse": r["reponse"]}
                                for r in paquet]
                    passages = []
                    for _ in range(max(1, repetitions_juge)):  # plusieurs notes, moyennées : moins de hasard
                        try:
                            passages.append(juge.juger(appeler, situation, echanges, modele_juge))
                        except Exception as err:
                            journal(f"  ! juge : {err}")
                    notes = juge.moyenne(passages)
                    for r in paquet:
                        n = notes.get(r["id"])
                        if n:
                            total, fond, forme = juge.note_sur_100(n["notes"])
                            r.update(juge=n, juge_total=total, juge_fond=fond, juge_forme=forme)
        for r in resultats:
            if r.get("reponse") is not None:
                r["note"] = note_finale(r)
    finally:
        if a_moi and cerveaux:
            fermer_agents(cerveaux)
    return {"resultats": resultats, "annonces": annonces, "debriefs": debriefs,
            "couverture": cov.tableau(avec_reponses=not sec), "manques": {k: sorted(v) for k, v in cov.manques.items()},
            "mode": "sec" if sec else ("rapide" if rapide else "complet"), "juge": bool(avec_juge and appeler),
            "duree_s": round(time.monotonic() - debut), "resume": resumer(resultats)}


def _moy(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 1) if xs else None


def resumer(resultats):
    notes = [r for r in resultats if r.get("note") is not None]
    ia = [r for r in notes if r.get("source") == "ia"]
    routage = [r for r in resultats if r.get("agent_attendu")]
    return {
        "note": _moy(r["note"] for r in notes),
        "note_entrainement": _moy(r["note"] for r in notes if not r["validation"]),
        "note_validation": _moy(r["note"] for r in notes if r["validation"]),
        "fond_juge": _moy(r.get("juge_fond") for r in notes),
        "forme_juge": _moy(r.get("juge_forme") for r in notes),
        "forme_auto": _moy(r["forme_auto"] for r in notes),
        "stratege": _moy(r["note"] for r in notes if r["agent"] == "S"),
        "ingenieur": _moy(r["note"] for r in notes if r["agent"] == "I"),
        "faits": f"{sum(r['faits_trouves'] for r in notes)}/{sum(r['faits_total'] for r in notes)}",
        "routage": f"{sum(r['agent'] == r['agent_attendu'] for r in routage)}/{len(routage)}",
        "mots_moyen": _moy(len(regles.mots(r["reponse"])) for r in notes),
        "premier_mot_median_s": round(statistics.median([r["premier_mot_s"] for r in ia if r.get("premier_mot_s")]), 1)
        if any(r.get("premier_mot_s") for r in ia) else None,
        "reponses_ia": len(ia), "reponses_locales": sum(1 for r in notes if r.get("source") == "locale"),
        "erreurs": sum(1 for r in resultats if r.get("source") == "erreur"),
        "par_scenario": {s: _moy(r["note"] for r in notes if r["scenario"] == s) for s in scenarios.SCENARIOS},
    }
