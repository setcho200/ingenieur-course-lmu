"""Synthèse vocale GRATUITE : la réponse de l'ingénieur lue à voix haute dans le casque.

- "edge" : voix Microsoft Edge en ligne (edge-tts). Gratuite, naturelle, besoin d'Internet.
  Ce n'est pas un service officiel : s'il ne répond pas, on bascule tout seul sur la voix Windows.
- "windows" : voix intégrée à Windows (SAPI), hors ligne, plus robotique.

Pour répondre plus vite, la réponse est lue phrase par phrase : la première phrase part
dans le casque pendant que Claude écrit encore la suite.
"""

import asyncio
import base64
import io
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

VOIX_FR = {
    "Henri (homme)": "fr-FR-HenriNeural",
    "Denise (femme)": "fr-FR-DeniseNeural",
    "Rémy (homme)": "fr-FR-RemyMultilingualNeural",
    "Vivienne (femme)": "fr-FR-VivienneMultilingualNeural",
    "Antoine (Québec)": "fr-CA-AntoineNeural",
}

FIN_DE_PHRASE = re.compile(r"(?<=[.!?…])\s+")
_verrou_son = threading.Lock()


def sorties_audio():
    """Noms des sorties audio (casque, haut-parleurs...)."""
    from pygame._sdl2 import audio as sdl2_audio
    with _verrou_son:
        deja = pygame.mixer.get_init()
        if not deja:
            pygame.mixer.init()
        noms = list(sdl2_audio.get_audio_device_names(False))
    return noms


def decouper_phrases(texte):
    """Sépare les phrases terminées du morceau encore en cours d'écriture."""
    morceaux = FIN_DE_PHRASE.split(texte)
    return [m for m in morceaux[:-1] if m.strip()], morceaux[-1]


async def synthese_edge(texte, voix, vitesse):
    """Fabrique le son (mp3 en mémoire) avec la voix en ligne de Microsoft Edge."""
    import edge_tts
    tampon = io.BytesIO()
    async for morceau in edge_tts.Communicate(texte, voix, rate=vitesse).stream():
        if morceau["type"] == "audio":
            tampon.write(morceau["data"])
    if tampon.tell() == 0:
        raise RuntimeError("aucun son reçu")
    tampon.seek(0)
    return tampon


class Voix:
    def __init__(self, moteur="edge", voix_edge="fr-FR-HenriNeural", vitesse="+10%", sortie=""):
        self.moteur = moteur
        self.voix_edge = voix_edge
        self.vitesse = vitesse
        self.edge_ok = None  # None = pas encore essayé
        appareil = None
        if sortie:
            appareil = next((n for n in sorties_audio() if sortie.lower() in n.lower()), None)
        with _verrou_son:
            pygame.mixer.quit()
            pygame.mixer.init(frequency=44100, size=-16, channels=2, devicename=appareil)
        self.sortie_trouvee = appareil is not None or not sortie

    # ------------------------------------------------------------------ fabrication du son
    def synthetiser(self, texte):
        """Renvoie le son (fichier en mémoire) et son type : ("mp3" ou "wav")."""
        if self.moteur == "edge":
            try:
                son = asyncio.run(self._edge(texte))
                self.edge_ok = True
                return son, "mp3"
            except Exception:
                self.edge_ok = False
        return self._windows(texte), "wav"

    async def _edge(self, texte):
        return await synthese_edge(texte, self.voix_edge, self.vitesse)

    def _windows(self, texte):
        if sys.platform != "win32":
            raise RuntimeError("voix Windows indisponible sur ce système")
        chemin = os.path.join(tempfile.gettempdir(), f"ingenieur_voix_{threading.get_ident()}.wav")
        b64 = base64.b64encode(texte.encode("utf-8")).decode()
        script = (
            "Add-Type -AssemblyName System.Speech;"
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            "$v=$s.GetInstalledVoices()|?{$_.VoiceInfo.Culture.Name -like 'fr*'}|select -First 1;"
            "if($v){$s.SelectVoice($v.VoiceInfo.Name)};"
            f"$s.SetOutputToWaveFile('{chemin}');"
            f"$s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')));"
            "$s.Dispose()"
        )
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       check=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        with open(chemin, "rb") as f:
            donnees = f.read()
        os.remove(chemin)
        return io.BytesIO(donnees)

    # ------------------------------------------------------------------ lecture
    def jouer(self, son, type_son, interrompre=None):
        """Joue un son. Renvoie True si interrompre() est devenu vrai pendant la lecture."""
        with _verrou_son:
            pygame.mixer.music.load(son, type_son)
            pygame.mixer.music.play()
        while True:
            with _verrou_son:
                occupe = pygame.mixer.music.get_busy()
            if not occupe:
                return False
            if interrompre and interrompre():
                with _verrou_son:
                    pygame.mixer.music.stop()
                return True
            time.sleep(0.02)

    def dire(self, texte, interrompre=None):
        if not texte.strip():
            return False
        return self.jouer(*self.synthetiser(texte), interrompre)

    def bip(self, aigu=True):
        with _verrou_son:
            freq, _, canaux = pygame.mixer.get_init()
            t = np.arange(int(freq * 0.08)) / freq
            onde = (np.sin(2 * np.pi * (1200 if aigu else 700) * t) * 0.25 * 32767).astype(np.int16)
            pygame.sndarray.make_sound(np.repeat(onde[:, None], canaux, axis=1).copy()).play()
        time.sleep(0.09)

    def parole(self):
        return Parole(self)


class Parole:
    """Lecture d'une réponse phrase par phrase, pendant qu'elle s'écrit.

    ajouter() reçoit les morceaux de texte de Claude ; terminer() signale la fin ;
    attendre() joue tout dans l'ordre (la fabrication de la phrase suivante se fait
    pendant la lecture de la précédente).
    """

    def __init__(self, voix):
        self.voix = voix
        self.texte_en_cours = ""
        self.phrases = queue.Queue()
        self.sons = queue.Queue()
        self.annule = False
        threading.Thread(target=self._fabriquer, daemon=True).start()

    def ajouter(self, morceau):
        finies, self.texte_en_cours = decouper_phrases(self.texte_en_cours + morceau)
        for p in finies:
            self.phrases.put(p)

    def terminer(self, texte_remplacement=None):
        if texte_remplacement is not None:  # ex : message d'erreur à dire à la place
            self.texte_en_cours = texte_remplacement
        if self.texte_en_cours.strip():
            self.phrases.put(self.texte_en_cours)
        self.texte_en_cours = ""
        self.phrases.put(None)

    def _fabriquer(self):
        while True:
            phrase = self.phrases.get()
            if phrase is None or self.annule:
                self.sons.put(None)
                return
            try:
                self.sons.put(self.voix.synthetiser(phrase))
            except Exception as err:
                self.sons.put(("erreur", err))

    def attendre(self, interrompre=None):
        """Joue les phrases au fur et à mesure. Renvoie True si le pilote a coupé la parole."""
        while True:
            element = self.sons.get()
            if element is None:
                return False
            if element[0] == "erreur":
                continue
            if self.voix.jouer(*element, interrompre):
                self.annule = True
                return True
