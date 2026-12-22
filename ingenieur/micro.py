"""Enregistrement du micro (casque HyperX ou autre) tant que le bouton est appuyé."""

import numpy as np
import sounddevice as sd

FREQUENCE = 16000  # la reconnaissance vocale travaille en 16 kHz, mono


def micros():
    """Liste des micros : [(numéro, nom), ...] (sans les doublons des autres pilotes audio)."""
    try:
        hote = sd.query_devices(kind="input")["hostapi"]
    except Exception:  # aucun micro par défaut
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]
    return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
            if d["max_input_channels"] > 0 and d["hostapi"] == hote]


def trouver_micro(nom):
    """Numéro du micro dont le nom contient `nom`. None = micro par défaut de Windows."""
    if not nom:
        return None
    for i, d in micros():
        if nom.lower() in d.lower():
            return i
    print(f"(Micro « {nom} » introuvable, j'utilise le micro par défaut de Windows.)")
    return None


class Enregistreur:
    def __init__(self, appareil=None, niveau=None, nom=""):
        self.appareil = appareil
        self.nom = nom        # nom choisi dans les réglages, pour le retrouver s'il est rebranché
        self.niveau = niveau  # niveau(volume entre 0 et 1), pour l'indicateur de l'application
        self.flux = None
        self.morceaux = []
        self.frequence = FREQUENCE

    def _recevoir(self, donnees, nb, temps, statut):
        self.morceaux.append(donnees[:, 0].copy())
        if self.niveau:
            self.niveau(float(abs(donnees[:, 0]).max()))

    def demarrer(self):
        try:
            self._ouvrir()
        except Exception:
            # Casque débranché ou rebranché : la liste des appareils a changé, on la relit et on réessaie une fois.
            self._fermer()
            sd._terminate()
            sd._initialize()
            self.appareil = trouver_micro(self.nom)
            self._ouvrir()

    def _ouvrir(self):
        self.morceaux = []
        try:
            self.frequence = FREQUENCE
            self.flux = sd.InputStream(samplerate=FREQUENCE, channels=1, dtype="float32",
                                       device=self.appareil, callback=self._recevoir)
        except sd.PortAudioError:
            # Certains micros refusent le 16 kHz : on enregistre à leur fréquence et on convertit après.
            self.frequence = int(sd.query_devices(self.appareil, "input")["default_samplerate"])
            self.flux = sd.InputStream(samplerate=self.frequence, channels=1, dtype="float32",
                                       device=self.appareil, callback=self._recevoir)
        self.flux.start()

    def _fermer(self):
        flux, self.flux = self.flux, None
        if flux is not None:
            try:
                flux.stop()
                flux.close()
            except Exception:
                pass  # micro débranché pendant la phrase : on garde ce qui a été entendu

    def arreter(self):
        """Arrête l'enregistrement et renvoie le son (tableau numpy, 16 kHz)."""
        self._fermer()
        if self.niveau:
            self.niveau(0.0)
        if not self.morceaux:
            return np.zeros(0, dtype=np.float32)
        son = np.concatenate(self.morceaux)
        if self.frequence != FREQUENCE:
            duree = len(son) / self.frequence
            temps_cible = np.arange(0, duree, 1 / FREQUENCE)
            son = np.interp(temps_cible, np.arange(len(son)) / self.frequence, son).astype(np.float32)
        return son
