"""Atelier des voix : transforme chaque enregistrement de voix_sources/ en voix Kyutai prête (voix_livrees/).

Lancé par GitHub Actions (workflow « Préparer les voix ») avec le jeton Hugging Face du propriétaire (secret HF_TOKEN),
nécessaire pour le modèle Kyutai qui sait cloner. Les fichiers produits (.safetensors) se lisent ensuite SANS
jeton : tous les utilisateurs de l'appli peuvent s'en servir.

Usage : python outils/preparer_voix.py [voix_sources] [voix_livrees]
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

FORMATS = {".wav", ".mp3", ".m4a", ".ogg", ".opus", ".flac", ".aac", ".wma", ".webm", ".mp4"}
DUREE_MAX_S = 30


def nom_de_voix(fichier):
    """« Marc.m4a » -> « Marc » (caractères interdits dans un nom de fichier retirés)."""
    return "".join(c for c in Path(fichier).stem if c not in '<>:"/\\|?*').strip()


def a_preparer(sources, sortie):
    """Enregistrements dont la voix n'existe pas encore (pour refaire une voix : supprime son .safetensors)."""
    liste = []
    for f in sorted(Path(sources).iterdir()):
        if f.suffix.lower() not in FORMATS:
            continue
        cible = Path(sortie) / f"{nom_de_voix(f)}.safetensors"
        if not cible.exists():
            liste.append((f, cible))
    return liste


def en_wav(source, dossier):
    """Convertit en wav mono 24 kHz, 30 s au plus (ffmpeg), pour tous les formats."""
    cible = Path(dossier) / (nom_de_voix(source) + ".wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-ac", "1", "-ar", "24000",
                    "-t", str(DUREE_MAX_S), str(cible)], check=True)
    return cible


FICHIER_CLONAGE = ("kyutai/pocket-tts", "languages/french/model.safetensors")


def verifier_acces(jeton):
    """Dit clairement pourquoi Hugging Face refuse le modèle qui clone (le message de pocket-tts est muet)."""
    from huggingface_hub import HfApi, hf_hub_download
    try:
        compte = HfApi().whoami(token=jeton)
        print(f"Jeton accepté : compte Hugging Face « {compte.get('name', '?')} ».")
    except Exception as err:
        return (f"Hugging Face refuse le jeton ({type(err).__name__}). Recrée un jeton « Read » sur "
                "https://huggingface.co/settings/tokens et colle-le dans le secret HF_TOKEN, sans espace.")
    try:
        hf_hub_download(*FICHIER_CLONAGE, token=jeton)
    except Exception as err:
        texte = str(err).splitlines()[0][:300]
        return ("Le jeton marche, mais ce compte n'a pas accès au modèle qui clone les voix. Ouvre "
                "https://huggingface.co/kyutai/pocket-tts connecté à ce compte et accepte les conditions "
                f"(bouton « Agree and access repository »). Détail : {type(err).__name__} : {texte}")
    return ""


def main(sources="voix_sources", sortie="voix_livrees"):
    jeton = os.environ.get("HF_TOKEN", "").strip()  # un espace ou un retour à la ligne collé avec le jeton le casse
    if not jeton:
        sys.exit("Il manque le jeton Hugging Face : ajoute le secret HF_TOKEN au dépôt (voir voix_sources/LISEZMOI.md).")
    os.environ["HF_TOKEN"] = jeton
    travail = a_preparer(sources, sortie)
    if not travail:
        print("Rien à préparer : toutes les voix sont à jour.")
        return 0
    diagnostic = verifier_acces(jeton)
    if diagnostic:
        sys.exit(diagnostic)
    from pocket_tts import TTSModel, export_model_state
    modele = TTSModel.load_model(language="french")
    if not getattr(modele, "has_voice_cloning", False):
        sys.exit("Le modèle qui clone les voix est refusé : accepte les conditions sur "
                 "https://huggingface.co/kyutai/pocket-tts avec le compte du jeton HF_TOKEN.")
    Path(sortie).mkdir(parents=True, exist_ok=True)
    echecs = 0
    with tempfile.TemporaryDirectory() as tmp:
        for source, cible in travail:
            try:
                etat = modele.get_state_for_audio_prompt(en_wav(source, tmp), truncate=True)
                export_model_state(etat, str(cible))
                essai = modele.generate_audio(modele.get_state_for_audio_prompt(str(cible)),
                                              "Radio check, tu m'entends bien ?")
                print(f"OK  {source.name} -> {cible.name} ({cible.stat().st_size / 1e6:.1f} Mo, "
                      f"essai {len(essai) / modele.sample_rate:.1f} s)")
            except Exception as err:
                echecs += 1
                print(f"ÉCHEC {source.name} : {err}")
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
