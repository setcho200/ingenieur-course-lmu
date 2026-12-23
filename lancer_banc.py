"""Banc d'essai de l'ingénieur IA : fausses courses → réponses → notes → améliorations, en boucle.

Exemples :
  python lancer_banc.py --sec            sans aucune IA (gratuit) : annonces, réponses locales, routage, couverture
  python lancer_banc.py --rapide         14 questions, notées par le juge (environ 15 appels à Claude)
  python lancer_banc.py                  les 53 questions, notées par le juge (environ 50 appels)
  python lancer_banc.py --boucle 3       + 3 essais d'amélioration des consignes (environ 50 appels par essai)
  python lancer_banc.py --appliquer FICHIER   met les meilleures consignes trouvées dans ingenieur/agents.py

Les agents répondent avec TES réglages (fournisseur, modèle, abonnement ou clé : comme dans l'appli).
Le juge et l'optimiseur sont Claude (abonnement via Claude Code, ou clé API si Claude est en mode « api »).
Rapports : dossier des réglages > banc (ou --sortie DOSSIER).
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ingenieur import config  # noqa: E402
from banc import banc, optimiser, questions, rapport  # noqa: E402
from banc.ia import ErreurBanc, appeleur  # noqa: E402


def appels_estimes(rapide, boucle, juge):
    n = len(questions.toutes(rapide))
    par_passage = n + (n // banc.PAQUET_JUGE + 7 if juge else 0)
    return par_passage * (1 + boucle) + boucle


def noter_moi_meme(fichier, combien=12):
    """Te montre des réponses une par une ; ta note et ton avis vont dans banc/avis_pilote.jsonl,
    que le juge lit ensuite pour noter avec ton goût."""
    from banc.juge import AVIS_PILOTE
    res = json.loads(fichier.read_text(encoding="utf-8"))
    reponses = [r for r in res["resultats"] if r.get("reponse") and r.get("source") == "ia"]
    reponses.sort(key=lambda r: r.get("note") or 0)  # les plus discutables d'abord
    print("Note chaque réponse de 0 à 10, puis dis en quelques mots ce qui va ou ne va pas. Entrée vide = passer, q = finir.\n")
    n = 0
    for r in reponses[:combien]:
        print(f"Pilote : {r['question']}\n{'Stratège' if r['agent'] == 'S' else 'Ingé'} : {r['reponse']}")
        note = input("Ta note /10 : ").strip()
        if note.lower() == "q":
            break
        if not note:
            continue
        avis = input("Ton avis : ").strip()
        with AVIS_PILOTE.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"question": r["question"], "reponse": r["reponse"], "note": note, "avis": avis},
                               ensure_ascii=False) + "\n")
        n += 1
        print()
    print(f"{n} avis enregistrés dans {AVIS_PILOTE}. Le juge s'en servira au prochain passage.")
    return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # la console Windows ne connaît pas « → »
    p = argparse.ArgumentParser(description="Banc d'essai de l'ingénieur IA")
    p.add_argument("--sec", action="store_true", help="sans IA (gratuit)")
    p.add_argument("--rapide", action="store_true", help="2 questions par situation seulement")
    p.add_argument("--sans-juge", action="store_true", help="règles automatiques seulement")
    p.add_argument("--boucle", type=int, default=0, help="nombre d'essais d'amélioration des consignes")
    p.add_argument("--juge", default="sonnet", help="modèle du juge (haiku, sonnet, opus)")
    p.add_argument("--optimiseur", default="opus", help="modèle qui propose les retouches")
    p.add_argument("--sortie", default=None, help="dossier des rapports")
    p.add_argument("--oui", action="store_true", help="ne pas demander de confirmation")
    p.add_argument("--appliquer", metavar="FICHIER", help="écrire ces consignes dans ingenieur/agents.py")
    p.add_argument("--pretraitement", action="store_true", help="essai : chiffres préparés + index en tête")
    p.add_argument("--mes-notes", metavar="RESULTATS", help="noter toi-même des réponses (calibre le juge)")
    p.add_argument("--strict", type=float, default=None,
                   help="(CI) échoue si la note globale est sous ce seuil")
    a = p.parse_args()

    if a.mes_notes:
        return noter_moi_meme(Path(a.mes_notes))

    if a.appliquer:
        candidat = json.loads(Path(a.appliquer).read_text(encoding="utf-8"))
        optimiser.ecrire_dans_agents(candidat)
        print("Consignes écrites dans ingenieur/agents.py. Relance le banc pour vérifier, puis ouvre une PR.")
        return 0

    cfg = config.charger()
    sortie = Path(a.sortie) if a.sortie else config.dossier() / "banc"
    appeler = None
    if not a.sec:
        avec_juge = not a.sans_juge
        if avec_juge or a.boucle:
            try:
                appeler = appeleur(cfg)
            except ErreurBanc as err:
                print(f"{err}\nJe continue sans juge (règles automatiques seulement).")
                avec_juge, a.boucle = False, 0
        n = appels_estimes(a.rapide, a.boucle, avec_juge)
        print(f"Ce passage va faire environ {n} appels à l'IA "
              f"({'abonnement' if cfg.get('cerveau', 'mode', fallback='abonnement') == 'abonnement' else 'clé API, facturée'}).")
        if not a.oui and input("Entrée pour lancer, « n » pour annuler : ").strip().lower().startswith("n"):
            return 1
    else:
        avec_juge = False

    debut = time.monotonic()

    def passer(candidat=None):
        return banc.passer(cfg, rapide=a.rapide, sec=a.sec, avec_juge=avec_juge, modele_juge=a.juge,
                           candidat=candidat, appeler=appeler, pretraitement_actif=True if a.pretraitement else None)

    res = passer()
    optimisation = None
    if a.boucle and appeler:
        meilleur, historique, _, meilleurs_res = optimiser.boucle(
            cfg, appeler, passer, tours=a.boucle, modele=a.optimiseur, depart=res)
        optimisation = {"historique": historique}
        if meilleur:
            sortie.mkdir(parents=True, exist_ok=True)
            fichier = sortie / f"consignes-{time.strftime('%Y%m%d-%H%M%S')}.json"
            fichier.write_text(json.dumps(meilleur, ensure_ascii=False, indent=1), encoding="utf-8")
            optimisation["fichier"] = str(fichier)
            optimisation["avant"], optimisation["apres"] = res["resume"], meilleurs_res["resume"]
    chemin = rapport.enregistrer(res, sortie, optimisation)
    s = res["resume"]
    print(f"\nNote globale : {s['note']}/100 (validation {s['note_validation']}) · faits {s['faits']} · "
          f"bon agent {s['routage']} · {round(time.monotonic() - debut)} s")
    print(f"Rapport : {chemin}")
    if a.strict is not None and (s["note"] or 0) < a.strict:
        print(f"Note sous le seuil {a.strict} : échec.")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
