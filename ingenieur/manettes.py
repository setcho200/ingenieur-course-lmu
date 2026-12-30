"""Surveillance des manettes (volants de toutes marques, boîtiers de boutons...) dans un fil à part.

pygame voit le volant comme une manette Windows. La variable SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS
permet de lire les boutons même quand c'est le jeu qui est au premier plan.
Tout ce qui touche à pygame (hors son) se passe dans ce fil : c'est plus sûr avec SDL.
Un volant branché ou débranché pendant que l'application tourne est pris en compte.
"""

import os
import sys
import threading
import time

os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402


# Touches du clavier : lues même quand le jeu est au premier plan (Windows seulement)
CLAVIER = "Clavier"


def touche_appuyee(code):
    if sys.platform != "win32":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000)


# Marques de volants et d'accessoires : (nom affiché, mots du nom de l'appareil, identifiants USB du fabricant,
# logiciel du fabricant à installer si Windows ne voit pas le volant, page de téléchargement).
MARQUES = (
    ("Moza", ("moza", "gudsen"), ("346e",), "Moza Pit House", "https://mozaracing.com/pages/download"),
    ("Fanatec", ("fanatec", "csl", "clubsport", "podium", "gran turismo dd"), ("0eb7",),
     "Fanatec Driver et Fanalab", "https://fanatec.com/eu-en/racing-wheels-wheel-bases/drivers-firmware"),
    ("Logitech", ("logitech", "g29", "g920", "g923", "g pro", "driving force", "g27", "g25"), ("046d",),
     "Logitech G HUB", "https://www.logitechg.com/innovation/g-hub.html"),
    ("Thrustmaster", ("thrustmaster", "t300", "t150", "tmx", "t248", "t-gt", "t818", "ts-pc", "ts-xw", "tx racing",
                      "t500", "t-lcm", "sf1000"), ("044f",),
     "Thrustmaster Drivers", "https://support.thrustmaster.com/en/product/"),
    ("Simucube", ("simucube",), ("16d0",), "Simucube Tuner", "https://simucube.com/downloads/"),
    ("Simagic", ("simagic", "alpha", "evo pro", "gt neo"), ("3670",), "SimPro Manager",
     "https://simagic.com/pages/download"),
    ("Asetek", ("asetek", "invicta", "forte", "la prima", "tony kanaan"), ("2433",), "Asetek RaceHub",
     "https://www.asetekgaming.com/racehub/"),
    ("Cammus", ("cammus",), ("3416",), "Cammus Software", "https://www.cammusracing.com/download"),
    ("Conspit", ("conspit",), (), "Conspit Link", "https://www.conspit.com/"),
    ("VRS", ("vrs", "directforce"), (), "Simucube Tuner (VRS)", "https://virtualracingschool.com/"),
    ("Cube Controls", ("cube controls", "cubecontrols"), (), "Cube Controls Hub", "https://www.cubecontrols.com/"),
    ("Heusinkveld", ("heusinkveld", "sim pedals"), ("30b7",), "SmartControl", "https://heusinkveld.com/"),
    ("Xbox / manette", ("xbox", "xinput", "controller", "gamepad", "dualsense", "dualshock", "wireless controller"),
     ("045e", "054c"), "aucun", ""),
)
AUTRE = ("Autre marque", (), (), "le logiciel du fabricant", "")


def vendeur_usb(guid):
    """Identifiant USB du fabricant (4 caractères hexa) lu dans le GUID SDL, ou ""."""
    if not guid or len(guid) < 12:
        return ""
    # GUID SDL : bus (2 octets), CRC (2), fabricant (2, petit-boutiste)...
    return (guid[10:12] + guid[8:10]).lower()


def marque(nom, guid=""):
    """La fiche MARQUES qui correspond à l'appareil (AUTRE si inconnue)."""
    n = (nom or "").lower()
    v = vendeur_usb(guid)
    for fiche in MARQUES:
        if any(m in n for m in fiche[1]) or (v and v in fiche[2]):
            return fiche
    return AUTRE


def genre(nom):
    """volant, pédalier, boîtier de boutons ou manette, d'après le nom de l'appareil."""
    n = (nom or "").lower()
    if any(m in n for m in ("pedal", "pédal", "pedale")):
        return "pédalier"
    if any(m in n for m in ("xbox", "controller", "gamepad", "dualsense", "dualshock")):
        return "manette"
    if any(m in n for m in ("button", "box", "bouton", "hub", "panel")):
        return "boîtier de boutons"
    if any(m in n for m in ("shifter", "handbrake", "sequential")):
        return "levier"
    return "volant"


class SurveillanceManettes(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True, name="manettes")
        self._verrou = threading.Lock()
        self._noms = {}        # id d'instance -> nom
        self._guids = {}       # nom -> GUID SDL (pour reconnaître la marque)
        self._appuyes = set()  # {(nom, bouton)}
        self._capture = None   # fonction appelée au prochain appui, pour lier un bouton
        self.erreur = None
        self.pret = threading.Event()

    # ------------------------------------------------------------------ côté appli
    def manettes(self):
        with self._verrou:
            return sorted(set(self._noms.values()))

    def appareils(self):
        """[{nom, marque, genre}] des appareils branchés, volants d'abord."""
        with self._verrou:
            noms = sorted(set(self._noms.values()))
            guids = dict(self._guids)
        liste = [{"nom": n, "marque": marque(n, guids.get(n, ""))[0], "genre": genre(n)} for n in noms]
        ordre = {"volant": 0, "boîtier de boutons": 1, "levier": 2, "pédalier": 3, "manette": 4}
        return sorted(liste, key=lambda a: (ordre.get(a["genre"], 5), a["nom"]))

    def capturer_sur(self, nom_appareil, rappel):
        """Comme capturer(), mais seulement pour un appareil donné (None = n'importe lequel)."""
        if not nom_appareil:
            return self.capturer(rappel)

        def filtre(nom, bouton):
            if nom == nom_appareil:
                rappel(nom, bouton)
            else:
                self.capturer(filtre)  # autre appareil : on attend encore
        self.capturer(filtre)

    def est_appuye(self, nom, bouton):
        if nom == CLAVIER:
            return touche_appuyee(bouton)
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
            try:
                evenements = pygame.event.get()
            except pygame.error as err:     # « video system not initialized » : l'appli se ferme, ou pygame a été coupé
                time.sleep(1)
                try:
                    pygame.display.init()
                    pygame.joystick.init()
                    self.erreur = None
                except Exception:
                    self.erreur = str(err)
                sticks = {}
                continue
            for ev in evenements:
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
                self._guids = {j.get_name(): j.get_guid() for j in sticks.values()}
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
