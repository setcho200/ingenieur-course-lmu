"""Reconnaissance vocale GRATUITE, sur ton PC : faster-whisper (modèle Whisper d'OpenAI, open source).

La première fois, le modèle est téléchargé automatiquement (small : environ 500 Mo).
Ensuite tout se passe sur ton PC, sans Internet et sans frais.
"""

from faster_whisper import WhisperModel

# Quelques mots de course pour aider Whisper à bien les reconnaître.
INDICE = ("Radio d'équipe en course d'endurance. Pneus, carburant, essence, stands, relais, tour, "
          "écart, drapeau jaune, pluie, température, pression, usure, position, Hypercar, LMP2, GT3.")

# Phrases que Whisper invente parfois quand il n'entend que du bruit.
HALLUCINATIONS = ("sous-titres", "amara.org", "merci d'avoir regardé", "abonnez-vous", "sous-titrage")


class Ecoute:
    def __init__(self, modele="small", materiel="cpu"):
        calcul = "int8" if materiel == "cpu" else "float16"
        self.modele = WhisperModel(modele, device=materiel, compute_type=calcul)

    def transcrire(self, son):
        """Transforme le son du micro (numpy, 16 kHz) en texte français."""
        segments, _ = self.modele.transcribe(
            son, language="fr", beam_size=1, vad_filter=True,
            initial_prompt=INDICE, condition_on_previous_text=False)
        texte = " ".join(s.text.strip() for s in segments).strip()
        if any(h in texte.lower() for h in HALLUCINATIONS):
            return ""
        return texte
