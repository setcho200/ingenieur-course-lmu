"""Surveillance des manettes (volant Moza, boutons...) dans un fil d'exécution à part.

pygame voit le volant comme une manette Windows. La variable SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS
permet de lire les boutons même quand c'est le jeu qui est au premier plan.
Tout ce qui touche à pygame (hors son) se passe dans ce fil : c'est plus sûr avec SDL.
Un volant branché ou débranché pendant que l'application tourne est pris en compte.
"""

import os
import threading
import time

os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402


class SurveillanceManettes(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="manettes")
        self._verrou = threading.Lock()
        self._noms = {}        # id d'instance -> nom
        self._appuyes = set()  # {(nom, bouton)}
        self._capture = None   # fonction appelée au prochain appui, pour lier un bouton
        self.erreur = None
        self.pret = threading.Event()

    # ------------------------------------------------------------------ côté appli
    def manettes(self):
        with self._verrou:
            return sorted(set(self._noms.values()))

    def est_appuye(self, nom, bouton):
        with self._verrou:
            return (nom, bouton) in self._appuyes

    def capturer(self, rappel):
        """rappel(nom, bouton) sera appelé au prochain appui sur un bouton (une seule fois)."""
        with self._verrou:
            self._capture = rappel

    def annuler_capture(self):
        with self._verrou:
            self._capture = None

    # ------------------------------------------------------------------ fil pygame
    def run(self):
        try:
            pygame.display.init()  # nécessaire pour recevoir les évènements (aucune fenêtre créée)
            pygame.joystick.init()
        except Exception as err:
            self.erreur = str(err)
            self.pret.set()
            return
        sticks = {}
        self.pret.set()
        while True:
            for ev in pygame.event.get():
                if ev.type == pygame.JOYDEVICEADDED:
                    j = pygame.joystick.Joystick(ev.device_index)
                    sticks[j.get_instance_id()] = j
                elif ev.type == pygame.JOYDEVICEREMOVED:
                    sticks.pop(ev.instance_id, None)
                elif ev.type in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP):
                    j = sticks.get(ev.instance_id)
                    if j is None:
                        continue
                    cle = (j.get_name(), ev.button)
                    rappel = None
                    with self._verrou:
                        if ev.type == pygame.JOYBUTTONDOWN:
                            self._appuyes.add(cle)
                            rappel, self._capture = self._capture, None
                        else:
                            self._appuyes.discard(cle)
                    if rappel:
                        rappel(*cle)
            with self._verrou:
                self._noms = {i: j.get_name() for i, j in sticks.items()}
                presents = set(self._noms.values())
                self._appuyes = {c for c in self._appuyes if c[0] in presents}
            time.sleep(0.01)


_surveillance = None


def surveillance():
    """La surveillance unique de l'application (démarrée au premier appel)."""
    global _surveillance
    if _surveillance is None:
        _surveillance = SurveillanceManettes()
        _surveillance.start()
        _surveillance.pret.wait(5)
    return _surveillance
