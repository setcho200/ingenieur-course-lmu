"""Reconnaissance vocale GRATUITE, sur ton PC : faster-whisper (modèle Whisper d'OpenAI, open source).

La première fois, le modèle est téléchargé automatiquement (small : environ 500 Mo).
Ensuite tout se passe sur ton PC, sans Internet et sans frais.

Les pilotes mélangent français et anglais (« lift and coast », « box box », « push »...).
En mode français, Whisper a tendance à « franciser » ces mots. On l'aide de trois façons :
1. un texte d'amorce qui ressemble à une vraie radio de course franglaise ;
2. des mots favoris (hotwords) que Whisper privilégie ;
3. une correction après coup des erreurs fréquentes (« faire du livre » devient « faire du lift »).
"""

import re

from faster_whisper import WhisperModel

INDICE = (
    "Radio d'équipe en course d'endurance sur Le Mans Ultimate, en français avec des mots anglais. "
    "Je fais du lift and coast ? Box box, on rentre au stand. Push, push ! Undercut ou overcut ? "
    "Combien de tours sur ce stint ? Slicks, inters ou wet ? Safety car, full course yellow, slow zone, "
    "blue flag, traffic. Quel est mon temps de référence ? Dans quel virage je perds du temps ? Je dois réparer ? Le gap avec la voiture devant, mon delta, mon pace, le fuel, la virtual energy, "
    "le brake bias, le TC, l'ABS. Pneus, carburant, essence, relais, tour, écart, drapeau jaune, pluie, "
    "température, pression, usure, position, secteur, virage, practice, qualif, course, Hypercar, LMP2, LMP3, LMGT3."
)
MOTS_FAVORIS = ("lift, lift and coast, box, push, undercut, overcut, stint, slick, inter, wet, safety car, "
                "gap, pace, fuel, delta, temps de référence, virage, réparer")

# Phrases que Whisper invente parfois quand il n'entend que du bruit.
HALLUCINATIONS = ("sous-titres", "amara.org", "merci d'avoir regardé", "abonnez-vous", "sous-titrage")

# Erreurs fréquentes quand Whisper francise un mot anglais : (motif, remplacement).
# Les motifs visent des tournures typiques de la radio, pour ne pas abîmer le français normal.
CORRECTIONS = (
    (r"\b(livre|lifte|lyft|lifting|lift) (and|en|end|et) (coast|coste|côte|cost|coaste)\b", "lift and coast"),
    (r"\b(faire|fais|fait|faut|faudrait|je fais|on fait) (du |de )?(livre|lifte|lyft|lyfte)s?\b", r"\1 du lift"),
    (r"\b(ton|tant|tend|temps|tan) (de )?r[ée]f[ée]rences?\b", "temps de référence"),
    (r"\b(boxe|bocks) (boxe|box|bocks)\b", "box box"),
    (r"\bbox (boxe|bocks)\b", "box box"),
    (r"\b(pouche|pouch|poush|pousch)\b", "push"),
    (r"\b(under cut|undeur ?cut|ender cut|hunter cut|an der cut)\b", "undercut"),
    (r"\b(over cut|hover ?cut|ovaire cut)\b", "overcut"),
    (r"\b(stinte|stinnt|steint)\b", "stint"),
    (r"\b(slique|slicke|sliques|slik)\b", "slick"),
    (r"\b(safeti ?car|séfti ?car|sefty ?car|safety-car)\b", "safety car"),
    (r"\bfull course (yelo|yélo|yéllo|jello)\b", "full course yellow"),
    (r"\b(guèpe|guappe|gappe)\b", "gap"),
    (r"\b(fuelle|fiouel|fiul)\b", "fuel"),
    (r"\b(blou flag|blue flague|blou flague)\b", "blue flag"),
    (r"\b(braque bias|brèque bias|brake biasse|braque baïasse)\b", "brake bias"),
)
_CORRECTIONS = tuple((re.compile(m, re.IGNORECASE), r) for m, r in CORRECTIONS)


def corriger(texte):
    """Remet en anglais les mots du sim racing que Whisper a francisés."""
    for motif, remplacement in _CORRECTIONS:
        texte = motif.sub(remplacement, texte)
    return texte


class Ecoute:
    def __init__(self, modele="small", materiel="cpu"):
        calcul = "int8" if materiel == "cpu" else "float16"
        self.modele = WhisperModel(modele, device=materiel, compute_type=calcul)

    def transcrire(self, son):
        """Transforme le son du micro (numpy, 16 kHz) en texte français (avec les mots anglais de course)."""
        options = dict(language="fr", beam_size=1, vad_filter=True, initial_prompt=INDICE,
                       condition_on_previous_text=False)
        try:
            segments, _ = self.modele.transcribe(son, hotwords=MOTS_FAVORIS, **options)
        except TypeError:  # ancienne version de faster-whisper, sans « hotwords »
            segments, _ = self.modele.transcribe(son, **options)
        texte = " ".join(s.text.strip() for s in segments).strip()
        if any(h in texte.lower() for h in HALLUCINATIONS):
            return ""
        return corriger(texte)
