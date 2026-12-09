"""Synthèse vocale GRATUITE : la réponse de l'ingénieur lue à voix haute.

- moteur "edge" : voix Microsoft Edge en ligne (edge-tts). Gratuite, très naturelle, besoin d'Internet.
  Ce n'est pas un service officiel : s'il ne répond pas, on bascule sur la voix Windows.
- moteur "windows" : voix intégrée à Windows (pyttsx3). Hors ligne, plus robotique.
"""

import asyncio
import io
import time

import numpy as np

from ingenieur.volant import pygame  # même pygame que le volant (réglages d'arrière-plan compris)


def sorties_audio():
    """Noms des sorties audio (casque, haut-parleurs...)."""
    from pygame._sdl2 import audio as sdl2_audio
    if not pygame.mixer.get_init():
        pygame.mixer.init()
    return list(sdl2_audio.get_audio_device_names(False))


class Voix:
    def __init__(self, moteur="edge", voix_edge="fr-FR-HenriNeural", vitesse="+10%", sortie=""):
        self.moteur = moteur
        self.voix_edge = voix_edge
        self.vitesse = vitesse
        self._windows = None
        pygame.mixer.quit()
        appareil = None
        if sortie:
            appareil = next((n for n in sorties_audio() if sortie.lower() in n.lower()), None)
            pygame.mixer.quit()
            if appareil is None:
                print(f"(Sortie audio « {sortie} » introuvable, j'utilise la sortie par défaut.)")
        pygame.mixer.init(frequency=44100, size=-16, channels=2, devicename=appareil)

    # ------------------------------------------------------------------ bips radio
    def bip(self, aigu=True):
        freq, _, canaux = pygame.mixer.get_init()
        t = np.arange(int(freq * 0.08)) / freq
        onde = (np.sin(2 * np.pi * (1200 if aigu else 700) * t) * 0.25 * 32767).astype(np.int16)
        son = pygame.sndarray.make_sound(np.repeat(onde[:, None], canaux, axis=1).copy())
        son.play()
        time.sleep(0.09)

    # ------------------------------------------------------------------ parole
    def dire(self, texte, interrompre=None):
        """Lit le texte à voix haute. Si interrompre() devient vrai (bouton appuyé),
        on coupe la parole et on renvoie True."""
        if not texte:
            return False
        if self.moteur == "edge":
            try:
                mp3 = asyncio.run(self._edge(texte))
                return self._jouer(mp3, interrompre)
            except Exception as err:  # pas d'Internet, service indisponible...
                print(f"(Voix en ligne indisponible : {err}. Je passe sur la voix Windows.)")
        self._dire_windows(texte)
        return False

    async def _edge(self, texte):
        import edge_tts
        tampon = io.BytesIO()
        async for morceau in edge_tts.Communicate(texte, self.voix_edge, rate=self.vitesse).stream():
            if morceau["type"] == "audio":
                tampon.write(morceau["data"])
        if tampon.tell() == 0:
            raise RuntimeError("aucun son reçu")
        tampon.seek(0)
        return tampon

    def _jouer(self, mp3, interrompre):
        pygame.mixer.music.load(mp3, "mp3")
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            if interrompre and interrompre():
                pygame.mixer.music.stop()
                return True
            time.sleep(0.02)
        return False

    def _dire_windows(self, texte):
        try:
            import pyttsx3
        except ImportError:
            print("(Aucune voix disponible : pyttsx3 n'est pas installé.)")
            return
        if self._windows is None:
            self._windows = pyttsx3.init()
            for v in self._windows.getProperty("voices"):
                if "fr" in str(v.languages).lower() or "french" in v.name.lower() or "fran" in v.name.lower():
                    self._windows.setProperty("voice", v.id)
                    break
        self._windows.say(texte)
        self._windows.runAndWait()
