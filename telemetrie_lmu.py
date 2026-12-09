"""
Lecteur de télémétrie LMU : point d'entrée.

  python telemetrie_lmu.py affichage   -> affiche l'état de la course dans la console
  python telemetrie_lmu.py serveur     -> démarre le serveur local (http://localhost:8765)
  python telemetrie_lmu.py demo        -> imite le jeu avec de fausses données (pour tester sans LMU)
  python telemetrie_lmu.py json        -> affiche une seule fois l'état complet en JSON
"""

import argparse
import json
import os
import time

from telemetrie.lecteur_lmu import SourceLMU
from telemetrie.resume import resume_texte


def affichage():
    source = SourceLMU()
    try:
        while True:
            texte = resume_texte(source.lire())
            os.system("cls" if os.name == "nt" else "clear")
            print(texte)
            print("\n(Ctrl+C pour quitter)")
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass


def main():
    parser = argparse.ArgumentParser(description="Lecteur de télémétrie Le Mans Ultimate")
    parser.add_argument("mode", choices=["affichage", "serveur", "demo", "json"], nargs="?", default="affichage")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if args.mode == "affichage":
        affichage()
    elif args.mode == "serveur":
        from telemetrie.serveur import lancer_serveur
        lancer_serveur(args.port)
    elif args.mode == "demo":
        from telemetrie.demo import lancer_demo
        lancer_demo()
    else:
        print(json.dumps(SourceLMU().lire(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
