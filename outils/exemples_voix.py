"""Fabrique des exemples à écouter (wav) : chaque voix gratuite, avec et sans effet radio.

Lancé par GitHub Actions ; les fichiers sont dans l'artifact « Exemples-voix ».
Usage : python outils/exemples_voix.py dossier_de_sortie
"""

import asyncio
import os
import sys
import wave
from pathlib import Path

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from ingenieur import radio_fx, voix as V  # noqa: E402

PHRASE = ("Bien reçu. Tes pneus avant sont à 92 degrés, c'est bon. Il te reste 14 tours d'essence, "
          "on rentre dans 12 tours. Attention, drapeau jaune au secteur deux.")
# Phrase « à chaud » pour entendre l'émotion
PHRASE_EMOTION = ("Allez, allez ! Il est à quatre dixièmes derrière, tu tiens bon ! Super relance, "
                  "c'est exactement ce qu'il fallait faire.")
SR = 44100


def ecrire(chemin, x, sr=SR):
    x = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(chemin), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())


def vers_44k(x, sr):
    if sr == SR:
        return x
    return np.interp(np.arange(0, len(x) / sr, 1 / SR), np.arange(len(x)) / sr, x).astype(np.float32)


def avec_radio(x, pourcentage):
    corps = radio_fx.appliquer_effet(x, SR, pourcentage) if pourcentage else x / (np.max(np.abs(x)) or 1) * 0.9
    blanc = np.zeros(int(SR * 0.05), np.float32)
    return np.concatenate([radio_fx.son_ouverture(SR), blanc, corps, blanc, radio_fx.son_fermeture(SR)])


def main(sortie):
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    import pygame
    pygame.mixer.init(SR, -16, 2)
    voix = V.Voix.__new__(V.Voix)
    voix.vitesse, voix.frequence = "+10%", SR
    sources = {}
    for nom, code in V.VOIX_FR.items():
        try:
            mp3 = asyncio.run(V.synthese_edge(PHRASE, code, "+10%"))
            x = pygame.sndarray.array(pygame.mixer.Sound(file=mp3)).astype(np.float32).mean(axis=1) / 32768
            sources[f"microsoft_{code.split('-')[2].replace('Neural', '')}"] = x
        except Exception as err:
            print("échec", code, err)
    # Kyutai : la plus réaliste. Chaque timbre, et Marius / Estelle aux trois niveaux d'émotion.
    try:
        V.telecharger_kyutai(("marius", "estelle"))
        for nom, code in V.VOIX_KYUTAI.items():
            try:
                sources[f"kyutai_{code}"] = vers_44k(*V.synthese_kyutai(PHRASE, code, "normal"))
            except Exception as err:
                print("échec kyutai", code, err)
        for code in ("marius", "estelle"):
            for niveau in ("calme", "vivant"):
                sources[f"kyutai_{code}_{niveau}"] = vers_44k(*V.synthese_kyutai(PHRASE_EMOTION, code, niveau))
    except Exception as err:
        print("échec kyutai", err)
    if V.supertonic_present():
        for code in V.VOIX_SUPERTONIC.values():
            voix.voix_super = code
            sources[f"supertonic_{code}"] = vers_44k(*voix._supertonic(PHRASE))
    for nom in V.VOIX_PIPER.values():
        if V.piper_presente(nom):
            voix.voix_piper = nom
            sources[f"piper_{nom.split('-')[1]}"] = vers_44k(*V.lire_wav(voix._piper(PHRASE)))
    for nom, x in sources.items():
        ecrire(sortie / f"{nom}_propre.wav", x / (np.max(np.abs(x)) or 1) * 0.9)
        ecrire(sortie / f"{nom}_radio35.wav", avec_radio(x, 35))
        ecrire(sortie / f"{nom}_radio80.wav", avec_radio(x, 80))
    ecrire(sortie / "bruit_ouverture_micro.wav", radio_fx.son_ouverture(SR))
    ecrire(sortie / "bruit_fermeture_micro.wav", radio_fx.son_fermeture(SR))
    print(len(sources), "voix ->", sortie)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "exemples_voix")
