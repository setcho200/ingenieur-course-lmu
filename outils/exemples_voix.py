"""Fabrique des exemples à écouter (wav) : chaque voix du menu, avec et sans effet radio.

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
# Phrase pleine de chiffres : Kyutai bafouillait dessus avant qu'on les écrive en lettres.
PHRASE_CHIFFRES = "Tu es P3, meilleur tour 1:32.4, à +1.2s devant. Pneus à 92°C, 26,5 psi. Essence : 6,9 tours, 35 %."
SR = 44100


def reecouter(sources_chiffres):
    """La reconnaissance vocale réécoute chaque voix : on lit ce qu'elle a compris (avant / après les lettres)."""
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


def avec_radio(x, pourcentage):
    corps = radio_fx.appliquer_effet(x, SR, pourcentage) if pourcentage else x / (np.max(np.abs(x)) or 1) * 0.9
    blanc = np.zeros(int(SR * 0.05), np.float32)
    return np.concatenate([radio_fx.son_ouverture(SR), blanc, corps, blanc, radio_fx.son_fermeture(SR)])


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
    # Kyutai : voix de l'appli (atelier), puis chaque timbre du catalogue, et Marius / Estelle en calme / vivant.
    try:
        V.telecharger_kyutai(("marius", "estelle"))
        for nom in V.voix_livrees().values():
            try:
                sources[f"appli_{nom}"] = vers_44k(*V.synthese_kyutai(PHRASE, V.fichier_voix_livree(nom), "normal"))
            except Exception as err:
                print("échec voix de l'appli", nom, err)
        for nom, code in V.VOIX_KYUTAI.items():
            try:
                sources[f"kyutai_{code}"] = vers_44k(*V.synthese_kyutai(PHRASE, code, "normal"))
            except Exception as err:
                print("échec kyutai", code, err)
        chiffres = {}
        for nom in list(V.voix_livrees().values()) + ["marius", "estelle"]:
            voix_k = V.fichier_voix_livree(nom) or nom
            for lettres in (False, True):
                try:
                    x, sr = V.synthese_kyutai(PHRASE_CHIFFRES, voix_k, "normal", lettres=lettres)
                    etiquette = f"{nom}_chiffres_{'en_lettres' if lettres else 'bruts'}"
                    chiffres[etiquette] = (x, sr)
                    sources[etiquette] = vers_44k(x, sr)
                except Exception as err:
                    print("échec chiffres", nom, err)
        reecouter(chiffres)
        for code in ("marius", "estelle"):
            for niveau in ("calme", "vivant"):
                sources[f"kyutai_{code}_{niveau}"] = vers_44k(*V.synthese_kyutai(PHRASE_EMOTION, code, niveau))
    except Exception as err:
        print("échec kyutai", err)
    try:
        sources["windows"] = vers_44k(*V.lire_wav(V.synthese_windows(PHRASE)))
    except Exception as err:
        print("échec windows", err)
    for nom, x in sources.items():
        ecrire(sortie / f"{nom}_propre.wav", x / (np.max(np.abs(x)) or 1) * 0.9)
        ecrire(sortie / f"{nom}_radio35.wav", avec_radio(x, 35))
        ecrire(sortie / f"{nom}_radio80.wav", avec_radio(x, 80))
    ecrire(sortie / "bruit_ouverture_micro.wav", radio_fx.son_ouverture(SR))
    ecrire(sortie / "bruit_fermeture_micro.wav", radio_fx.son_fermeture(SR))
    print(len(sources), "voix ->", sortie)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "exemples_voix")
