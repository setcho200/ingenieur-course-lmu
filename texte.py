"""Ingénieur de course IA, version TEXTE (au clavier, sans micro ni voix).

Pratique pour tester le cerveau. Lancement : lancer_texte.bat (ou : python texte.py)
"""

from ingenieur import config
from ingenieur.cerveau import message_erreur
from ingenieur import besoin, preparation
from ingenieur.contexte import construire_contexte
from ingenieur.discipline import Discipline
from ingenieur.memoire_pilote import FiltreRetenir, MemoirePilote, lire_retenir
from ingenieur.moteur import creer_ingenieur
from ingenieur.sources import ouvrir_suivi

AIDE = """Commandes :
  /etat     afficher le tableau de bord envoyé à l'IA
  /oublier  effacer la mémoire de la conversation
  /aide     afficher cette aide
  /quitter  arrêter
Sinon, tape ta question (ex : « combien de tours avec l'essence ? »)."""


def main():
    cfg = config.charger()
    memoire = MemoirePilote(config.dossier() / "pilote.json")
    source_nom = cfg.get("telemetrie", "source", fallback="simulation")
    print("Démarrage du suivi de course...")
    suivi = ouvrir_suivi(source_nom)
    try:
        ingenieur = creer_ingenieur(cfg)
    except Exception as err:
        print(message_erreur(err))
        return
    mode = "abonnement" if getattr(ingenieur, "abonnement", False) else "clé API"
    print(f"Ingénieur de course IA ({'LMU en direct' if source_nom == 'lmu' else 'données SIMULÉES'}, "
          f"{ingenieur.modele}, {mode})")
    print(AIDE)

    while True:
        try:
            question = input("\nToi > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nFin de session.")
            break
        if not question:
            continue
        if question == "/quitter":
            break
        if question == "/aide":
            print(AIDE)
            continue
        if question == "/oublier":
            ingenieur.oublier()
            print("Mémoire effacée.")
            continue
        reaction = memoire.entendre(question)
        if reaction and reaction.reponse:
            print("Ingé > " + reaction.reponse)
        if reaction and not reaction.continuer:
            continue
        if not suivi.pret():
            print(suivi.erreur or suivi.instantane().get("message", "Pas encore en piste."))
            continue
        if question == "/etat":
            print(construire_contexte(suivi))
            continue
        tableau = preparation.tableau(suivi, question, memoire=memoire, cfg=cfg)
        print("Ingé > ", end="", flush=True)
        try:
            discipline = Discipline(lambda x: print(x, end="", flush=True),
                                    besoin.comprendre(question, suivi, memoire.volume).mots_max)
            reponse = ingenieur.repondre(question, tableau, au_fil=FiltreRetenir(discipline))
            discipline.terminer()
            print()
            for portee, muets, consigne in lire_retenir(reponse):
                if memoire.ajouter(consigne, muets=muets, portee=portee):
                    print(f"(consigne retenue : {consigne})")
        except Exception as err:  # erreurs de l API, clé absente...
            print("\n" + message_erreur(err))
    if hasattr(ingenieur, "fermer"):
        ingenieur.fermer()
    suivi.arreter()


if __name__ == "__main__":
    main()
