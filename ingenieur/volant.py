"""Lecture d'un bouton du volant (ou de n'importe quelle manette) pour le push-to-talk.

On utilise pygame, qui voit le volant Moza comme une manette Windows.
La ligne SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS permet de lire le bouton même quand
c'est la fenêtre du jeu qui est au premier plan (sinon rien ne marcherait en course).
"""

import os
import time

os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402  (doit venir après les deux lignes ci-dessus)


def initialiser():
    if not pygame.get_init():
        pygame.init()
    pygame.joystick.init()


def manettes():
    """Liste des manettes branchées : [(numéro, nom), ...]."""
    initialiser()
    return [(i, pygame.joystick.Joystick(i).get_name()) for i in range(pygame.joystick.get_count())]


def attendre_un_bouton(delai_s=30):
    """Attend qu'on appuie sur n'importe quel bouton de n'importe quelle manette.

    Renvoie (nom_de_la_manette, numéro_du_bouton), ou None si rien après delai_s secondes.
    """
    initialiser()
    sticks = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
    pygame.event.pump()
    deja = {(j.get_instance_id(), b) for j in sticks for b in range(j.get_numbuttons()) if j.get_button(b)}
    fin = time.monotonic() + delai_s
    while time.monotonic() < fin:
        pygame.event.pump()
        for j in sticks:
            for b in range(j.get_numbuttons()):
                if j.get_button(b) and (j.get_instance_id(), b) not in deja:
                    return j.get_name(), b
        time.sleep(0.01)
    return None


class BoutonVolant:
    def __init__(self, nom_manette, bouton):
        initialiser()
        self.bouton = bouton
        self.manette = None
        for i in range(pygame.joystick.get_count()):
            j = pygame.joystick.Joystick(i)
            if nom_manette.lower() in j.get_name().lower() and bouton < j.get_numbuttons():
                self.manette = j
                break
        if self.manette is None:
            raise RuntimeError(f"Manette « {nom_manette} » introuvable. Volant branché ? Relance 2_reglages.bat.")
        self.nom = self.manette.get_name()

    def est_appuye(self):
        pygame.event.pump()
        return bool(self.manette.get_button(self.bouton))

    def attendre_appui(self):
        while not self.est_appuye():
            time.sleep(0.01)

    def attendre_relachement(self):
        while self.est_appuye():
            time.sleep(0.01)
