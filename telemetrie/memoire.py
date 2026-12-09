"""
Ouverture de la zone de mémoire partagée.

- Sur Windows (cas normal) : on ouvre la mémoire nommée "LMU_Data" créée par le jeu.
- Sur Linux : on utilise le fichier /dev/shm/LMU_Data (sert uniquement aux tests,
  ou si le jeu tourne sous Proton avec un pont de mémoire partagée).
"""

import mmap
import os
import sys


def ouvrir_memoire(nom: str, taille: int) -> mmap.mmap:
    if sys.platform == "win32":
        # Si le jeu n'est pas lancé, Windows crée une zone vide (remplie de zéros).
        # Le lecteur s'en rend compte et affiche "en attente du jeu".
        return mmap.mmap(-1, taille, nom)

    chemin = f"/dev/shm/{nom}"
    fd = os.open(chemin, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        if os.fstat(fd).st_size < taille:
            os.ftruncate(fd, taille)
        return mmap.mmap(fd, taille)
    finally:
        os.close(fd)
