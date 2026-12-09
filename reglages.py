"""Assistant de réglage : bouton du volant, micro, sortie audio, source, test de Claude.

Lancement : double-clic sur 2_reglages.bat (ou : python reglages.py)
Tout est enregistré dans config.ini. Tu peux le relancer quand tu veux.
"""

import os
import time

from ingenieur import config


def question(texte, defaut=""):
    rep = input(f"{texte} ").strip()
    return rep or defaut


def oui(texte):
    return question(f"{texte} (o/n)", "n").lower().startswith("o")


def choisir(titre, elements):
    """Affiche une liste numérotée et renvoie l'élément choisi (ou None = par défaut)."""
    print(titre)
    for n, nom in enumerate(elements, 1):
        print(f"  {n}. {nom}")
    rep = question("Numéro (Entrée = par défaut de Windows) :")
    if rep.isdigit() and 1 <= int(rep) <= len(elements):
        return elements[int(rep) - 1]
    return None


def etape_bouton():
    print("\n--- 1. Bouton du volant pour parler (push-to-talk) ---")
    from ingenieur import volant
    liste = volant.manettes()
    if not liste:
        print("Aucune manette détectée. Branche le volant puis relance. (Sinon : mode clavier.)")
        return
    print("Manettes vues :", ", ".join(nom for _, nom in liste))
    print("Appuie sur le bouton du volant que tu veux utiliser pour parler (30 s)...")
    trouve = volant.attendre_un_bouton(30)
    if trouve is None:
        print("Rien reçu : on garde le mode clavier (touche Entrée).")
        return
    nom, bouton = trouve
    print(f"OK : « {nom} », bouton {bouton}.")
    config.modifier("volant", "manette", nom)
    config.modifier("volant", "bouton", bouton)


def etape_micro():
    print("\n--- 2. Micro ---")
    from ingenieur.micro import micros
    nom = choisir("Micros trouvés :", [n for _, n in micros()])
    config.modifier("micro", "appareil", nom or "")
    print(f"Micro : {nom or 'par défaut'}")
    if oui("Tester la reconnaissance vocale maintenant ? (la 1re fois : téléchargement d'environ 500 Mo)"):
        from ingenieur.ecoute import Ecoute
        from ingenieur.micro import Enregistreur, trouver_micro
        cfg = config.charger()
        print("Chargement du modèle...")
        ecoute = Ecoute(cfg["ecoute"]["modele"], cfg["ecoute"]["materiel"])
        micro = Enregistreur(trouver_micro(nom or ""))
        input("Appuie sur Entrée, puis dis une phrase pendant 4 secondes...")
        micro.demarrer()
        time.sleep(4)
        son = micro.arreter()
        niveau = float(abs(son).max()) if len(son) else 0.0
        print(f"Niveau du micro : {niveau:.2f} (en dessous de 0.05, le micro est trop faible ou coupé)")
        debut = time.monotonic()
        print(f"J'ai compris : « {ecoute.transcrire(son)} » ({time.monotonic() - debut:.1f} s)")


def etape_sortie():
    print("\n--- 3. Sortie audio (où l'ingénieur parle) ---")
    from ingenieur.voix import Voix, sorties_audio
    nom = choisir("Sorties trouvées :", sorties_audio())
    config.modifier("voix", "sortie", nom or "")
    cfg = config.charger()["voix"]
    voix = Voix(cfg["moteur"], cfg["voix_edge"], cfg["vitesse"], cfg["sortie"])
    print("Test de la voix...")
    voix.bip()
    voix.dire("Radio check. Tu m'entends bien ?")


def etape_source():
    print("\n--- 4. Télémétrie ---")
    print("  1. Fausse course (pour tester sans le jeu)")
    print("  2. Le Mans Ultimate en direct")
    config.modifier("telemetrie", "source", "lmu" if question("Numéro :", "1") == "2" else "simulation")


def etape_claude():
    print("\n--- 5. Accès à Claude (la partie payante) ---")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("Pas de clé ANTHROPIC_API_KEY trouvée dans cette fenêtre.")
        print("Si tu viens de faire « setx », ferme cette fenêtre et relance. Sinon, voir le LISEZMOI, étape 4.")
        if not oui("Tester quand même (marche si tu t'es connecté avec « ant auth login ») ?"):
            return
    elif not oui("Faire un petit test avec Claude ? (coûte moins d'un centime)"):
        return
    import anthropic
    from ingenieur.cerveau import IngenieurCourse, message_erreur
    from ingenieur.simulateur import SimulateurCourse
    cfg = config.charger()["cerveau"]
    try:
        print("Ingé > ", end="", flush=True)
        IngenieurCourse(cfg["modele"], cfg["effort"]).repondre("Radio check, tu me reçois ?", SimulateurCourse().lire_etat())
        print("Claude fonctionne.")
    except anthropic.APIError as err:
        print("\n" + message_erreur(err))


def main():
    print("=== Réglages de l'ingénieur de course IA ===")
    print("Réponds aux questions. Entrée = garder la valeur par défaut.")
    config.charger()
    for etape in (etape_bouton, etape_micro, etape_sortie, etape_source, etape_claude):
        try:
            etape()
        except KeyboardInterrupt:
            print("\nArrêt.")
            return
        except Exception as err:
            print(f"Problème pendant cette étape : {err}")
    print(f"\nTerminé. Réglages enregistrés dans {config.FICHIER}")
    print("Lance maintenant 3_lancer_vocal.bat")


if __name__ == "__main__":
    main()
