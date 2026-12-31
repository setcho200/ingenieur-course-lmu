"""Voix Kitten TTS 2 Mini : gratuite, sur le PC, sans carte graphique, sans compte ni clé.

Un seul petit modèle (83 Mo, licence Apache 2.0) lu par ONNX Runtime. Il calcule toute la phrase d'un coup : il ne
peut pas « continuer à parler » dans le vide, contrairement à Kyutai (bruits de moteur, mots mangés).

Le texte passe d'abord en phonétique avec eSpeak NG. eSpeak NG est sous licence GPL v3 : il reste un programme
SÉPARÉ, livré avec sa licence, lancé en ligne de commande, jamais chargé dans l'appli. S'il plante, l'appli continue.
La préparation du texte suit celle du modèle (kittenml 0.9.9 et misaki 0.9.4, Apache 2.0).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np

FREQUENCE = 24000
FICHIERS = ("kitten_tts_2_mini.onnx", "voices_fr.npz", "vocab.json")
MAX_PHONEMES = 350
PAUSE_S = 0.15
DELAI_ESPEAK_S = 5
FIN = 10  # jeton de fin de phrase du modèle

# Une voix = 256 nombres : les 128 premiers font le timbre, les 128 derniers la façon de parler (hauteur, relief).
# « Énergique » = le timbre de Julien, avec une partie de l'intonation d'Étienne, plus vive.
TIMBRE = 128
ENERGIQUE = "julien_energique"
PART_VIVE = 0.72
VITESSE_ENERGIQUE = 1.15


def melanger(voix, autre, part):
    """Le timbre de « voix », avec une part (0 à 1) de la façon de parler de « autre »."""
    melange = voix.copy()
    melange[:, TIMBRE:] += part * (autre[:, TIMBRE:] - voix[:, TIMBRE:])
    return melange

_PONCTUATION = re.compile(r'(\s*[;:,.!?¡¿—…"“”«»(){}\[\]]+\s*)+')
_AFFRIQUEES = (("a^ɪ", "I"), ("a^ʊ", "W"), ("d^z", "ʣ"), ("d^ʒ", "ʤ"), ("e^ɪ", "A"), ("o^ʊ", "O"), ("s^s", "S"),
               ("t^s", "ʦ"), ("t^ʃ", "ʧ"), ("ɔ^ɪ", "Y"), ("ə^ʊ", "Q"))
_REMPLACE = {"^": "", "-": "", "\u032a": "", "\u0329": "", "\u030d": "", "\u032f": "", "ɭ": "l", "ɫ": "l", "ɵ": "ø",
             "ε": "ɛ", "¿": "", "¡": "", "\u202f": " ", "\u2009": " ", "\t": " ", "«": "", "»": "", "‘": "",
             "’": "", "'": "", "~": "", "·": "", "#": "", "g": "ɡ"}

# Mots de la course que la prononciation française abîme : écrits comme ils se disent.
MOTS_COURSE = {
    "undercut": "eundeurkeutt", "overcut": "oveurkeutt", "stint": "stinnt", "stints": "stinnt",
    "lift and coast": "lift ènd kôst", "full course yellow": "foul korss yélo", "track limits": "trak limitss",
    "pit stop": "pitt stop", "pit lane": "pitt lène", "pit": "pitt", "drive-through": "draïv srou",
    "drive through": "draïv srou", "stop and go": "stop ènd go", "stop-and-go": "stop ènd go", "out lap": "aoutt lap",
    "in lap": "inn lap", "flat spot": "flatt spott", "débrief": "débrif", "fcy": "F C Y", "abs": "A B S",
    "kpa": "kilopascals", "n°": "numéro", "indianapolis": "Indianapoliss", "interlagos": "Interlagoss",
    "lexus": "Lexuss", "mclaren": "Maclarenn", "aston martin": "Astonn Martin", "ford": "Forde",
    "mustang": "Meustangue",
}
_MOTS = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, sorted(MOTS_COURSE, key=len, reverse=True))) + r")(?:(?<=°)|(?!\w))",
                   re.IGNORECASE)

# « Allons-y » : eSpeak lit le y comme la lettre (« allons i grec »). « Allons y », sans tiret, est écrit avec d'abord.
_IMPERATIF_Y = re.compile(r"(?<!\w)(allons|allez|vas)\s*[-\u2010\u2011 ]\s*y(?!\w|['’])", re.IGNORECASE)
_I_GREC = re.compile(r"(\S*)ziɡʁˈɛk")


def dossier_livre(nom):
    """Dossier livré avec l'appli (« voix_kitten » ou « espeak-ng »), dans l'exe ou à côté du code."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / nom


def disponible():
    """Vrai si le modèle est livré avec l'appli et si eSpeak NG est là."""
    return all((dossier_livre("voix_kitten") / f).exists() for f in FICHIERS) and bool(commande_espeak())


def commande_espeak():
    """[programme, options...] d'eSpeak NG : celui livré avec l'appli, sinon celui du système ; [] s'il manque."""
    livre = dossier_livre("espeak-ng")
    exe = livre / ("espeak-ng.exe" if sys.platform == "win32" else "espeak-ng")
    if exe.exists():
        return [str(exe), f"--path={livre}"]
    systeme = shutil.which("espeak-ng")
    return [systeme] if systeme else []


def _espeak(segments):
    """Segments sans ponctuation -> leur phonétique, un par un, dans un seul lancement du programme."""
    r = subprocess.run([*commande_espeak(), "-v", "fr-fr", "-q", "--ipa", "--tie=^", "-b", "1"],
                       input="\n\n".join(segments).encode("utf-8"), capture_output=True, timeout=DELAI_ESPEAK_S,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError(f"eSpeak NG : code {r.returncode} {r.stderr.decode('utf-8', 'replace')[:200]}")
    lignes = [ligne.strip() for ligne in r.stdout.decode("utf-8").splitlines() if ligne.strip()]
    if len(lignes) != len(segments):
        if len(segments) == 1:
            return [" ".join(lignes)]
        return [x for s in segments for x in _espeak([s])]
    return lignes


def phonetique(texte):
    """Phrase française -> phonétique attendue par le modèle (la ponctuation reste en place : elle fait les pauses)."""
    texte = _MOTS.sub(lambda m: MOTS_COURSE[m.group(1).lower()] + (" " if m.group(1).endswith("°") else ""), texte)
    texte = _IMPERATIF_Y.sub(r"\1-y", texte.replace("\u2011", "-"))
    texte = texte.replace("«", "“").replace("»", "”").replace("(", "«").replace(")", "»").strip()
    morceaux, debut = [], 0
    for m in _PONCTUATION.finditer(texte):
        morceaux += [(texte[debut:m.start()], False), (m.group(0), True)]
        debut = m.end()
    morceaux.append((texte[debut:], False))
    mots = [t for t, ponctuation in morceaux if not ponctuation and re.search(r"\w", t)]
    if not mots:
        return ""
    dits = iter(_espeak(mots))
    ps = "".join(t if p else (next(dits) if re.search(r"\w", t) else "") for t, p in morceaux)
    ps = _I_GREC.sub(lambda m: m.group(1).replace("ˈ", "") + "zˈi", ps)
    ps = re.sub(r"\([a-z^-]+\)", "", ps)  # eSpeak signale ainsi les mots lus à l'anglaise
    for ancien, nouveau in _AFFRIQUEES:
        ps = ps.replace(ancien, nouveau)
    ps = "".join(_REMPLACE.get(c, c) for c in ps.replace("«", "(").replace("»", ")"))
    return re.sub(r" {2,}", " ", ps).strip()


def couper(ps):
    """Coupe une phonétique trop longue pour le modèle, à une fin de phrase, sinon à une virgule ou un espace."""
    while len(ps) > MAX_PHONEMES:
        zone = ps[:MAX_PHONEMES]
        fin = max(zone.rfind(s) for s in (". ", "! ", "? ", "… "))
        fin = fin if fin > 0 else zone.rfind(", ")
        fin = fin if fin > 0 else zone.rfind(" ") if " " in zone else MAX_PHONEMES - 1
        yield ps[:fin + 1].strip()
        ps = ps[fin + 1:].strip()
    if ps:
        yield ps


class Kitten:
    """Le modèle chargé. Une phrase à la fois (l'ingénieur et le stratège le partagent)."""

    def __init__(self, dossier=None, fils=None):
        import onnxruntime as ort
        dossier = Path(dossier or dossier_livre("voix_kitten"))
        options = ort.SessionOptions()
        # Au plus la moitié du processeur, 4 cœurs maximum : le jeu garde de la marge.
        options.intra_op_num_threads = fils or max(1, min(4, (os.cpu_count() or 2) // 2))
        self.session = ort.InferenceSession(str(dossier / FICHIERS[0]), options, providers=["CPUExecutionProvider"])
        with np.load(dossier / FICHIERS[1]) as z:
            self.styles = {nom: z[nom].astype(np.float32) for nom in z.files}
        self.styles[ENERGIQUE] = melanger(self.styles["julien"], self.styles["etienne"], PART_VIVE)
        self.vocabulaire = json.loads((dossier / FICHIERS[2]).read_text(encoding="utf-8"))
        self.verrou = threading.Lock()

    def _morceau(self, ps, style, vitesse, garder_debut):
        v = self.vocabulaire
        jetons = [0] + [v["," if c in "()" else c] for c in ps if c in v or c in "()"] + [FIN, 0]
        onde, durees = self.session.run(None, {
            "input_ids": np.array([jetons], dtype=np.int64),
            "style": style[min(len(jetons) - 1, len(style) - 1)][None],
            "speed": np.array([vitesse], dtype=np.float32)})
        x = np.clip(np.asarray(onde, dtype=np.float32).reshape(-1), -1, 1)
        durees = np.asarray(durees).reshape(-1)
        par_trame = max(1, round(len(x) / max(int(durees.sum()), 1)))
        avant = 0 if garder_debut else max(0, int(durees[0]) - 1) * par_trame
        apres = max(0, int(durees[-1]) - 1) * par_trame
        if avant + apres + par_trame < len(x):
            x = x[avant:len(x) - apres].copy()
        n = min(120, len(x) // 8)  # 5 ms de fondu : pas de claquement
        if n:
            x[:n] *= np.linspace(0, 1, n, dtype=np.float32)
            x[-n:] *= np.linspace(1, 0, n, dtype=np.float32)
        return x

    def dire(self, texte, voix="julien", vitesse=None):
        """Phrase -> échantillons float mono à 24 kHz."""
        vitesse = vitesse or (VITESSE_ENERGIQUE if voix == ENERGIQUE else 1.0)
        style = self.styles[voix]
        sons = []
        for i, ps in enumerate(couper(phonetique(texte))):
            if i:
                sons.append(np.zeros(int(PAUSE_S * FREQUENCE), dtype=np.float32))
            sons.append(self._morceau(ps, style, vitesse, garder_debut=(i == 0)))
        if not sons:
            raise ValueError("rien à dire")
        return np.concatenate(sons)
