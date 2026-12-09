"""Ingénieur de course IA, version VOCALE.

Garde le bouton du volant appuyé, parle, relâche : l'ingénieur te répond dans le casque.
Lancement : double-clic sur 3_lancer_vocal.bat (ou : python vocal.py)
"""

import time

import anthropic

from ingenieur import config
from ingenieur.cerveau import IngenieurCourse, message_erreur
from ingenieur.micro import FREQUENCE, Enregistreur, trouver_micro
from ingenieur.sources import ouvrir_source


def preparer():
    cfg = config.charger()
    source_nom = cfg.get("telemetrie", "source", fallback="simulation")
    print("=== Ingénieur de course IA (vocal) ===")
    print(f"Télémétrie : {'LMU en direct' if source_nom == 'lmu' else 'fausse course (simulation)'}")
    print(f"Cerveau : {cfg['cerveau']['modele']} (API Claude, payant à l'usage)")

    print("Chargement de la reconnaissance vocale... (la 1re fois : téléchargement, patiente)")
    from ingenieur.ecoute import Ecoute
    ecoute = Ecoute(cfg.get("ecoute", "modele", fallback="small"), cfg.get("ecoute", "materiel", fallback="cpu"))

    from ingenieur.voix import Voix
    v = cfg["voix"]
    voix = Voix(v.get("moteur", "edge"), v.get("voix_edge", "fr-FR-HenriNeural"), v.get("vitesse", "+10%"), v.get("sortie", ""))

    bouton = None
    if cfg.getint("volant", "bouton", fallback=-1) >= 0:
        from ingenieur.volant import BoutonVolant
        try:
            bouton = BoutonVolant(cfg["volant"]["manette"], cfg.getint("volant", "bouton"))
            print(f"Bouton radio : {bouton.nom}, bouton {bouton.bouton}")
        except RuntimeError as err:
            print(err)
    if bouton is None:
        print("Pas de bouton volant : mode CLAVIER (touche Entrée dans cette fenêtre).")

    micro = Enregistreur(trouver_micro(cfg.get("micro", "appareil", fallback="")))
    ingenieur = IngenieurCourse(cfg["cerveau"]["modele"], cfg.get("cerveau", "effort", fallback="low"))
    return ouvrir_source(source_nom), ecoute, voix, bouton, micro, ingenieur


def boucle(source, ecoute, voix, bouton, micro, ingenieur):
    deja_appuye = False  # vrai si le pilote a coupé la parole de l'ingénieur avec le bouton
    while True:
        # 1. Attendre que le pilote appuie
        if bouton:
            if not deja_appuye:
                print("\n[Garde le bouton appuyé pour parler]")
                bouton.attendre_appui()
        else:
            input("\n[Entrée pour parler]")
        deja_appuye = False

        # 2. Enregistrer tant que le bouton est appuyé
        voix.bip(aigu=True)
        micro.demarrer()
        if bouton:
            bouton.attendre_relachement()
        else:
            input("  ... je t'écoute. [Entrée pour envoyer]")
        son = micro.arreter()
        voix.bip(aigu=False)
        if len(son) < 0.4 * FREQUENCE:
            continue  # appui trop court

        # 3. Son -> texte (gratuit, sur le PC)
        debut = time.monotonic()
        question = ecoute.transcrire(son)
        if not question:
            print("(Rien compris.)")
            voix.dire("Pas compris, répète.")
            continue
        print(f"Toi  > {question}   ({time.monotonic() - debut:.1f} s pour comprendre)")

        # 4. Télémétrie du moment
        try:
            etat = source.lire_etat()
        except Exception as err:
            print(f"Impossible de lire la télémétrie : {err}")
            voix.dire("Je n'arrive pas à lire la télémétrie.")
            continue
        if "tour_actuel" not in etat:  # pas en piste : inutile de payer un appel à Claude
            print(etat.get("message", "Pas encore en piste."))
            voix.dire("Je n'ai pas encore de télémétrie, tu n'es pas en piste.")
            continue

        # 5. Question -> Claude (payant) -> réponse
        debut = time.monotonic()
        print("Ingé > ", end="", flush=True)
        try:
            reponse = ingenieur.repondre(question, etat)
        except anthropic.APIError as err:
            reponse = message_erreur(err)
            print(reponse)
        print(f"       ({time.monotonic() - debut:.1f} s pour répondre)")

        # 6. Réponse -> voix (gratuit). Un appui sur le bouton coupe la parole.
        deja_appuye = voix.dire(reponse, interrompre=bouton.est_appuye if bouton else None)


def main():
    try:
        elements = preparer()
        elements[2].dire("Radio OK, je t'écoute.")
        boucle(*elements)
    except KeyboardInterrupt:
        print("\nFin de session.")


if __name__ == "__main__":
    main()
