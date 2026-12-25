"""Fabrique des exemples à écouter (wav) : chaque voix du menu.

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

from ingenieur import voix as V  # noqa: E402

PHRASE = ("Bien reçu. Tes pneus avant sont à 92 degrés, c'est bon. Il te reste 14 tours d'essence, "
          "on rentre dans 12 tours. Attention, drapeau jaune au secteur deux.")
# Phrase « à chaud » pour entendre l'émotion
PHRASE_EMOTION = ("Allez, allez ! Il est à quatre dixièmes derrière, tu tiens bon ! Super relance, "
                  "c'est exactement ce qu'il fallait faire.")
# Phrase pleine de chiffres : ils sont écrits en lettres avant la voix.
PHRASE_CHIFFRES = "Tu es P3, meilleur tour 1:32.4, à +1.2s devant. Pneus à 92°C, 26,5 psi. Essence : 6,9 tours, 35 %."
SR = 44100


def reecouter(sources_chiffres):
    """La reconnaissance vocale réécoute chaque voix : on lit ce qu'elle a compris."""
    try:
        from faster_whisper import WhisperModel
        modele = WhisperModel("small", device="cpu", compute_type="int8")
    except Exception as err:
        print("réécoute impossible :", err)
        return
    print("Phrase :", PHRASE_CHIFFRES)
    for nom, (x, sr) in sources_chiffres.items():
        x16 = np.interp(np.arange(0, len(x) / sr, 1 / 16000), np.arange(len(x)) / sr, x).astype(np.float32)
        segments, _ = modele.transcribe(x16, language="fr", beam_size=5)
        print(f"  {nom:32s} -> {' '.join(s.text.strip() for s in segments)}")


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


def main(sortie):
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    import pygame
    pygame.mixer.init(SR, -16, 2)
    sources = {}
    for nom, code in V.VOIX_EN_LIGNE.items():
        try:
            mp3 = asyncio.run(V.synthese_edge(PHRASE, code, "+20%"))
            x = pygame.sndarray.array(pygame.mixer.Sound(file=mp3)).astype(np.float32).mean(axis=1) / 32768
            sources[f"en_ligne_{code.split('-')[2].replace('MultilingualNeural', '')}"] = x
        except Exception as err:
            print("échec", code, err)
    # Voix du PC : chaque timbre sur la phrase courante, la phrase vive et la phrase pleine de chiffres.
    chiffres = {}
    for code in V.kitten.VOIX.values():
        try:
            sources[f"kitten_{code}"] = vers_44k(*V.synthese_kitten(PHRASE, code))
            sources[f"kitten_{code}_vif"] = vers_44k(*V.synthese_kitten(PHRASE_EMOTION, code))
            chiffres[code] = V.synthese_kitten(PHRASE_CHIFFRES, code)
            sources[f"kitten_{code}_chiffres"] = vers_44k(*chiffres[code])
        except Exception as err:
            print("échec kitten", code, err)
    reecouter(chiffres)
    try:
        sources["windows"] = vers_44k(*V.lire_wav(V.synthese_windows(PHRASE)))
    except Exception as err:
        print("échec windows", err)
    for nom, x in sources.items():
        ecrire(sortie / f"{nom}_propre.wav", x / (np.max(np.abs(x)) or 1) * 0.9)
    print(len(sources), "voix ->", sortie)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "exemples_voix")
