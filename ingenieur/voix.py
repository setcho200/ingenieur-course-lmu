"""Synthèse vocale GRATUITE : la réponse de l'ingénieur lue à voix haute dans le casque.

- "edge" : voix Microsoft Edge en ligne (edge-tts). Gratuite, très naturelle, besoin d'Internet.
  Ce n'est pas un service officiel : il peut ne pas répondre.
- "voxtral" : voix Mistral Voxtral 3, en ligne (clé Mistral, formule gratuite possible). La plus humaine :
  voix françaises natives et ÉMOTION commandée phrase par phrase (urgent sur un drapeau, enthousiaste
  sur un bon tour, calme sur un plan de course). Réglage « expressivité » : calme, normal ou vivant.
- "kyutai" : voix Kyutai Pocket TTS, sur ton PC, hors ligne (laboratoire français, environ 500 Mo une fois).
  La plus réaliste et la plus vivante : intonation humaine, respirations, vraie voix française
  (Estelle). Réglage « expressivité » : calme, normal ou vivant.
- "supertonic" : voix Supertonic 3, sur ton PC, hors ligne (environ 400 Mo une fois). La plus
  naturelle des voix hors ligne (10 voix, 5 hommes et 5 femmes).
- "piper" : voix Piper, sur ton PC, hors ligne (environ 60 Mo à télécharger une fois). Correcte.
- "windows" : voix intégrée à Windows (SAPI), hors ligne, plus robotique. Toujours là.
- "auto" (conseillé) : Kyutai (ta propre voix, ou la voix livrée avec l'appli), sinon Supertonic, Piper, et
  Windows en tout dernier secours. Voxtral et Microsoft (edge) ne servent que si on les choisit exprès.

Toutes les voix passent ensuite par l'effet « radio d'équipe » réglable (ingenieur/radio_fx.py).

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
import urllib.request
import wave
from pathlib import Path

import numpy as np

from ingenieur import config

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

# Les voix « Multilingual » de Microsoft sont les plus naturelles (intonation plus vivante).
VOIX_FR = {
    "Rémy (homme, la plus naturelle)": "fr-FR-RemyMultilingualNeural",
    "Vivienne (femme, la plus naturelle)": "fr-FR-VivienneMultilingualNeural",
    "Henri (homme)": "fr-FR-HenriNeural",
    "Denise (femme)": "fr-FR-DeniseNeural",
    "Eloise (femme)": "fr-FR-EloiseNeural",
    "Fabrice (homme, Suisse)": "fr-CH-FabriceNeural",
    "Gérard (homme, Belgique)": "fr-BE-GerardNeural",
    "Antoine (homme, Québec)": "fr-CA-AntoineNeural",
    "Jean (homme, Québec)": "fr-CA-JeanNeural",
}

VOIX_SUPERTONIC = {**{f"Homme {i}": f"M{i}" for i in range(1, 6)}, **{f"Femme {i}": f"F{i}" for i in range(1, 6)}}
ETAPES_SUPERTONIC = 6       # qualité / vitesse (5 = rapide, 12 = meilleur)
FREQUENCE_SORTIE = 44100

# Voix Mistral Voxtral 3 (en ligne). Les voix françaises préréglées de Voxtral 3 sont féminines ; on peut
# coller l'identifiant de n'importe quelle autre voix (préréglée ou clonée) dans les réglages.
URL_VOXTRAL = "https://api.mistral.ai/v1/audio/speech"
MODELE_VOXTRAL = "voxtral-mini-tts-3-0"
VOIX_VOXTRAL = {
    "Marie (femme, française)": "voice_592",
    "Manon (femme, française)": "voice_3137",
    "Léa (femme, française)": "voice_589",
    "Camille (femme, française)": "voice_3141",
}
DELAI_VOXTRAL_S = 8
PAUSE_VOXTRAL_S = 60  # après deux échecs de suite (quota, Internet), on la laisse de côté 1 min

# Mots qui déclenchent l'émotion de la voix Voxtral (balises [emotion=...] de Mistral, non prononcées)
_URGENT = re.compile(r"\b(attention|drapeau|box|danger|accident|crash|crevaison|d[ée]g[âa]ts?|carambolage|"
                     r"safety|voiture de s[ée]curit[ée]|full course|fcy|code 60|ralentis|freine|immobilis[ée]e?|"
                     r"pluie arrive|il pleut|aquaplaning|p[ée]nalit[ée]|stop and go|drive.through|urgent)\b", re.I)
_JOIE = re.compile(r"\b(bravo|super|excellent|g[ée]nial|parfait|magnifique|record|meilleur tour|chapeau|"
                   r"top|incroyable|victoire|podium|tu gagnes|en t[êe]te|p1)\b", re.I)
_ATTAQUE = re.compile(r"\b(push|attaque|pousse|donne tout|vas.y|allez|il faut y aller|d[ée]passe|go go)\b", re.I)


def balises_voxtral(texte, niveau="normal", vitesse="+0%"):
    """Balises d'émotion et de rythme à mettre devant la phrase (elles ne sont pas prononcées)."""
    if niveau == "calme":
        emotion = "calm"
    elif _URGENT.search(texte):
        emotion = "urgent"
    elif niveau == "vivant" and _JOIE.search(texte):
        emotion = "excited"
    elif niveau == "vivant" and _ATTAQUE.search(texte):
        emotion = "determined"
    elif niveau == "vivant":
        emotion = "confident"
    else:
        emotion = ""  # normal : Voxtral devine lui-même le ton à partir du texte
    facteur = vitesse_en_facteur(vitesse)
    rythme = "fast" if facteur >= 1.15 else "slow" if facteur <= 0.95 else ""
    return (f"[emotion={emotion}]" if emotion else "") + (f"[pace={rythme}]" if rythme else "")


def synthese_voxtral(texte, voix, cle, niveau="normal", vitesse="+0%", transport=None):
    """Phrase -> (échantillons float mono, fréquence) avec Mistral Voxtral 3."""
    import httpx
    if not cle:
        raise RuntimeError("pas de clé Mistral")
    corps = {"model": MODELE_VOXTRAL, "input": balises_voxtral(texte, niveau, vitesse) + texte,
             "voice_id": voix, "response_format": "wav"}
    with httpx.Client(timeout=DELAI_VOXTRAL_S, transport=transport) as client:
        r = client.post(URL_VOXTRAL, headers={"Authorization": f"Bearer {cle}"}, json=corps)
    if r.status_code == 429:
        raise RuntimeError("quota Mistral atteint (formule gratuite ?)")
    if r.status_code in (401, 403):
        raise RuntimeError("clé Mistral refusée")
    r.raise_for_status()
    return lire_wav(io.BytesIO(base64.b64decode(r.json()["audio_data"])))


def lister_voix_voxtral(cle, langue="fr", transport=None):
    """Voix préréglées Voxtral pour une langue : {libellé: identifiant} (pour compléter le menu)."""
    import httpx
    r = httpx.get("https://api.mistral.ai/v2/audio/voices", params={"type": "preset", "language": langue,
                                                                   "page_size": 100},
                  headers={"Authorization": f"Bearer {cle}"}, timeout=15, transport=transport)
    r.raise_for_status()
    voix = {}
    for v in r.json().get("items", []):
        genre = {"female": "femme", "male": "homme"}.get(v.get("gender") or "", "")
        voix[f"{v['name']} ({genre})" if genre else v["name"]] = v["id"]
    return voix


# Voix Kyutai Pocket TTS (gratuite, sur le PC). Estelle est une vraie voix française ; les autres timbres
# parlent français avec le modèle français (leur voix d'origine est anglophone : léger accent possible).
VOIX_KYUTAI = {
    "Estelle (femme, française)": "estelle",
    "Marius (homme)": "marius",
    "Jean (homme)": "jean",
    "Javert (homme)": "javert",
    "Charles (homme)": "charles",
    "Paul (homme)": "paul",
    "Michael (homme)": "michael",
    "Fantine (femme)": "fantine",
    "Alba (femme)": "alba",
}
# Expressivité = « température » du modèle : plus elle est haute, plus l'intonation varie (émotion).
EXPRESSIVITES = {"calme": 0.3, "normal": 0.5, "vivant": 0.7}
LANGUE_KYUTAI = "french"

VOIX_PIPER = {
    "Siwis (femme)": "fr_FR-siwis-medium",
    "Tom (homme)": "fr_FR-tom-medium",
}
URL_PIPER = "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/{nom}/{qualite}/fr_FR-{nom}-{qualite}{ext}"
DELAI_EDGE_S = 6
PAUSE_EDGE_S = 120  # après deux échecs de suite, on laisse la voix Microsoft de côté pendant 2 min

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


MOTS_AVANT_COUPE = 3


def couper_debut(texte):
    """Coupe le texte à la première virgule ou au premier deux-points précédé d'au moins 3 mots.

    Renvoie (morceau à dire tout de suite, reste) ; ("", texte) si pas encore de coupe possible.
    Les nombres comme « 6,9 » ne sont pas coupés (virgule suivie d'un chiffre ou fin du texte reçu).
    """
    for m in re.finditer(r"[,:;](?=\s)", texte):
        avant = texte[:m.start() + 1]
        if len(avant.split()) >= MOTS_AVANT_COUPE:
            return avant.strip(), texte[m.end():].lstrip()
    return "", texte


def dossier_piper():
    return config.dossier() / "voix_piper"


def fichier_piper(nom):
    return dossier_piper() / f"{nom}.onnx"


def piper_presente(nom):
    f = fichier_piper(nom)
    return f.exists() and f.with_suffix(".onnx.json").exists()


def telecharger_piper(nom, progression=None):
    """Télécharge une voix Piper (≈ 60 Mo). progression(fraction entre 0 et 1)."""
    _, nom_court, qualite = nom.split("-")
    dossier_piper().mkdir(parents=True, exist_ok=True)
    for ext in (".onnx.json", ".onnx"):
        cible = dossier_piper() / f"{nom}{ext}"
        partiel = cible.with_name(cible.name + ".partiel")
        url = URL_PIPER.format(nom=nom_court, qualite=qualite, ext=ext)
        with urllib.request.urlopen(url, timeout=30) as r, open(partiel, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            recu = 0
            while True:
                bloc = r.read(1 << 16)
                if not bloc:
                    break
                f.write(bloc)
                recu += len(bloc)
                if progression and total and ext == ".onnx":
                    progression(recu / total)
        os.replace(partiel, cible)


_voix_piper = {}


def charger_piper(nom):
    if nom not in _voix_piper:
        from piper_tts import PiperVoice
        _voix_piper[nom] = PiperVoice.load(str(fichier_piper(nom)))
    return _voix_piper[nom]


def dossier_supertonic():
    return config.dossier() / "supertonic3"


def supertonic_present():
    try:
        from supertonic.loader import has_all_onnx_modules
        return has_all_onnx_modules(dossier_supertonic())
    except Exception:
        return False


def telecharger_supertonic():
    """Télécharge le modèle Supertonic 3 (≈ 400 Mo, une seule fois)."""
    from supertonic.loader import download_model
    dossier_supertonic().parent.mkdir(parents=True, exist_ok=True)
    download_model(dossier_supertonic(), "supertonic-3")


_supertonic = []


def charger_supertonic():
    if not _supertonic:
        from supertonic import TTS
        _supertonic.append(TTS(model="supertonic-3", model_dir=dossier_supertonic(), auto_download=False))
    return _supertonic[0]


def dossier_kyutai():
    return config.dossier() / "kyutai"


def kyutai_presente():
    """Vrai quand le modèle Kyutai a déjà été téléchargé (et a parlé une fois)."""
    return (dossier_kyutai() / "pret.txt").exists()


_kyutai = {}
_verrou_kyutai = threading.Lock()  # le modèle ne parle qu'une phrase à la fois (ingénieur et stratège le partagent)


# « Ma voix » : la voix est clonée à partir d'un court enregistrement (10 à 30 s). Le modèle qui sait cloner
# est réservé aux comptes Hugging Face (gratuits) qui ont accepté les conditions de Kyutai : on lui passe le jeton.
PAGE_CONDITIONS_KYUTAI = "https://huggingface.co/kyutai/pocket-tts"
PAGE_JETON_HF = "https://huggingface.co/settings/tokens"
DUREE_ENREGISTREMENT_S = 15


def dossier_voix_livrees():
    """Voix déjà clonées et livrées avec l'appli (fichiers .safetensors, aucun jeton nécessaire)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "voix_livrees"


SUFFIXES_URGENT = (" urgent", "_urgent", "-urgent")


def version_urgente(chemin):
    """Pour une voix livrée « Nom.safetensors », chemin de « Nom urgent.safetensors » s'il existe, sinon ""."""
    if not chemin or not str(chemin).endswith(".safetensors"):
        return ""
    f = Path(chemin)
    for suffixe in SUFFIXES_URGENT:
        u = f.with_name(f.stem + suffixe + ".safetensors")
        if u.exists():
            return str(u)
    return ""


def voix_livree(agent, humeur="calme"):
    """Voix par défaut de l'agent (« ingenieur » ou « strategie ») : le fichier livré qui porte ce nom, ou ""."""
    base = dossier_voix_livrees()
    noms = [f"{agent}_{humeur}"] + ([agent] if humeur == "calme" else [f"{agent} {humeur}", f"{agent}-{humeur}"])
    for nom in noms:
        f = base / f"{nom}.safetensors"
        if f.exists():
            return str(f)
    return ""


def voix_livrees():
    """{libellé: chemin} des voix préparées avec l'atelier et livrées avec l'appli, pour les menus.
    Les versions « urgent » n'apparaissent pas : elles sont prises toutes seules pour les drapeaux, box..."""
    voix = {}
    for f in sorted(dossier_voix_livrees().glob("*.safetensors"), key=lambda x: x.stem.lower()):
        if f.stem.lower().endswith(SUFFIXES_URGENT):
            continue
        nom = f.stem.replace("_", " ").strip()
        voix[f"{nom[:1].upper()}{nom[1:]} (voix de l'appli)"] = str(f)
    return voix


def exporter_voix_kyutai(source, destination, jeton=""):
    """Clone la voix d'un enregistrement et l'enregistre en empreinte .safetensors (≈ 6 à 8 Mo), que tout
    le monde peut utiliser ensuite sans jeton Hugging Face. Renvoie le chemin."""
    from pocket_tts import export_model_state
    with _verrou_kyutai:
        etat = etat_voix_kyutai(str(source), jeton)
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        export_model_state(etat, str(destination))
    return Path(destination)


def est_enregistrement(voix):
    """Vrai si la voix Kyutai est un fichier audio (ma voix) plutôt qu'un nom du catalogue."""
    return bool(voix) and str(voix).lower().endswith((".wav", ".mp3", ".flac"))


def fichier_ma_voix(humeur="calme"):
    return dossier_kyutai() / f"ma_voix_{humeur}.wav"


def charger_kyutai(jeton=""):
    if jeton:
        os.environ["HF_TOKEN"] = jeton  # lu par le téléchargement du modèle qui sait cloner
    modele = _kyutai.get("modele")
    if modele is None or (jeton and not getattr(modele, "has_voice_cloning", True)):
        from pocket_tts import TTSModel
        _kyutai["modele"] = TTSModel.load_model(language=LANGUE_KYUTAI)
        _kyutai["voix"] = {}
    return _kyutai["modele"]


def etat_voix_kyutai(nom, jeton=""):
    """Empreinte de la voix (calculée une fois, gardée en mémoire)."""
    modele = charger_kyutai(jeton if est_enregistrement(nom) else "")
    if nom not in _kyutai["voix"]:
        if est_enregistrement(nom):
            if not os.path.exists(nom):
                raise RuntimeError(f"enregistrement introuvable : {nom}")
            if not getattr(modele, "has_voice_cloning", True):
                raise RuntimeError("pour utiliser ta propre voix, accepte les conditions de Kyutai sur Hugging Face "
                                   "et colle ton jeton dans les réglages")
            _kyutai["voix"][nom] = modele.get_state_for_audio_prompt(Path(nom), truncate=True)
        else:
            _kyutai["voix"][nom] = modele.get_state_for_audio_prompt(nom)
    return _kyutai["voix"][nom]


def synthese_kyutai(texte, voix="estelle", expressivite="normal", voix_urgente="", jeton=""):
    """Phrase -> (échantillons float mono, fréquence) avec Kyutai Pocket TTS.
    voix_urgente : 2e enregistrement (ton urgent), pris pour les drapeaux, les box, les dégâts..."""
    if voix_urgente and _URGENT.search(texte):
        voix = voix_urgente
    with _verrou_kyutai:
        etat = etat_voix_kyutai(voix, jeton)
        modele = _kyutai["modele"]
        modele.temp = EXPRESSIVITES.get(expressivite, EXPRESSIVITES["normal"])
        audio = modele.generate_audio(etat, texte)
    return audio.detach().cpu().numpy().astype(np.float32).reshape(-1), modele.sample_rate


def enregistrer_ma_voix(humeur="calme", duree=DUREE_ENREGISTREMENT_S, micro=None, progression=None):
    """Enregistre ta voix au micro (wav) pour que Kyutai parle avec ce timbre. Renvoie le chemin."""
    import sounddevice as sd
    sr = int(sd.query_devices(micro, "input")["default_samplerate"])  # le modèle rééchantillonne lui-même
    dossier_kyutai().mkdir(parents=True, exist_ok=True)
    son = sd.rec(int(duree * sr), samplerate=sr, channels=1, dtype="float32", device=micro or None)
    for restant in range(int(duree), 0, -1):
        if progression:
            progression(restant)
        time.sleep(1)
    sd.wait()
    x = son.reshape(-1)
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    if m < 0.02:
        raise RuntimeError("le micro n'a presque rien capté : vérifie qu'il est bien choisi et parle plus fort")
    x = x / m * 0.9
    chemin = fichier_ma_voix(humeur)
    with wave.open(str(chemin), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    _kyutai.get("voix", {}).pop(str(chemin), None)  # nouvel enregistrement : on recalcule l'empreinte
    return chemin


def prechauffer_kyutai(voix, jeton=""):
    try:
        with _verrou_kyutai:
            etat_voix_kyutai(voix, jeton)
    except Exception:
        pass  # la vraie erreur sera signalée à la première phrase (et une autre voix prendra le relais)


def telecharger_kyutai(voix=("estelle", "marius")):
    """Télécharge le modèle français et les voix demandées (≈ 500 Mo, une seule fois), puis fait un essai."""
    for nom in voix:
        synthese_kyutai("Radio check.", nom)
    dossier_kyutai().mkdir(parents=True, exist_ok=True)
    (dossier_kyutai() / "pret.txt").write_text("ok", encoding="utf-8")


def lire_wav(fichier):
    """Fichier wav (en mémoire) -> (échantillons float mono, fréquence)."""
    with wave.open(fichier, "rb") as w:
        sr, canaux, largeur = w.getframerate(), w.getnchannels(), w.getsampwidth()
        brut = w.readframes(w.getnframes())
    if largeur != 2:
        raise RuntimeError(f"format wav inattendu ({largeur * 8} bits)")
    x = np.frombuffer(brut, dtype=np.int16).astype(np.float32) / 32768
    if canaux > 1:
        x = x.reshape(-1, canaux).mean(axis=1)
    return x, sr


def effet_strategie_auto(effet_ingenieur):
    """Effet radio du stratège quand le pilote ne l'a pas choisi : 60 % de celui de l'ingénieur."""
    try:
        return int(round(float(effet_ingenieur or 0) * 0.6))
    except ValueError:
        return 0


def vitesse_en_facteur(vitesse):
    """« +10% » -> 1.10"""
    try:
        return max(0.5, 1 + float(vitesse.strip().rstrip("%")) / 100)
    except ValueError:
        return 1.0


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
    def __init__(self, moteur="auto", voix_edge="fr-FR-HenriNeural", vitesse="+10%", sortie="",
                 voix_piper="fr_FR-siwis-medium", voix_super="M1", effet_radio=0, son_radio="f1", volume=100,
                 voix_kyutai="marius", expressivite="normal", voix_voxtral="voice_592", cle_voxtral="",
                 voix_kyutai_urgente="", jeton_hf=""):
        self.moteur = moteur
        self.voix_kyutai_urgente = voix_kyutai_urgente
        self.jeton_hf = jeton_hf
        self.voix_voxtral = voix_voxtral
        self.cle_voxtral = cle_voxtral
        self.echecs_voxtral = 0
        self.voxtral_en_pause_jusqua = 0.0
        self.voix_kyutai = voix_kyutai
        self.expressivite = expressivite
        self.voix_edge = voix_edge
        self.voix_piper = voix_piper
        self.voix_super = voix_super
        self.vitesse = vitesse
        self.effet_radio = float(effet_radio or 0)
        self.son_radio = son_radio
        self.volume = max(0.2, min(2.0, float(volume or 100) / 100))
        self.echecs_edge = 0
        self.edge_en_pause_jusqua = 0.0
        self.dernier_moteur = ""
        appareil = None
        if sortie:
            appareil = next((n for n in sorties_audio() if sortie.lower() in n.lower()), None)
        with _verrou_son:
            pygame.mixer.quit()
            pygame.mixer.init(frequency=FREQUENCE_SORTIE, size=-16, channels=2, devicename=appareil)
            self.frequence, _, self.canaux = pygame.mixer.get_init()
        self.sortie_trouvee = appareil is not None or not sortie
        if "kyutai" in self.moteurs() and kyutai_presente():
            # Le modèle met quelques secondes à se charger : on le prépare tout de suite, en arrière-plan,
            # pour que la première radio parte sans attendre.
            threading.Thread(target=prechauffer_kyutai, args=(self.voix_kyutai, self.jeton_hf), daemon=True).start()
        self.canal = None
        self._bruits = {}

    @classmethod
    def depuis_config(cls, v, agent="ingenieur"):
        """Crée la voix à partir de la section [voix] des réglages.
        agent : « ingenieur » ou « strategie » (le stratège a sa propre voix, et une radio un peu plus propre
        par défaut, pour reconnaître tout de suite qui parle)."""
        voix_edge = v.get("voix_edge", "fr-FR-HenriNeural")
        voix_piper = v.get("voix_piper", "fr_FR-siwis-medium")
        voix_super = v.get("voix_super", "M1")
        effet = v.get("effet_radio", "0")
        voix_kyutai = v.get("voix_kyutai", "") or voix_livree("ingenieur", "calme") or "marius"
        voix_voxtral = v.get("voix_voxtral", "") or "voice_3141"
        cle = v.get("cle_voxtral", "")
        if not cle and hasattr(v, "parser"):  # section de config.ini : la clé Mistral est rangée avec les IA
            cle = v.parser.get("cerveau", "cle_mistral", fallback="")
        if voix_kyutai.endswith(".safetensors"):  # voix préparée avec l'atelier : sa version « urgent », si elle existe
            voix_urgente = version_urgente(voix_kyutai) or (voix_livree("ingenieur", "urgent")
                                                            if not v.get("voix_kyutai", "") else "")
        else:  # ma voix enregistrée dans l'appli (ou voix du catalogue)
            voix_urgente = v.get("voix_kyutai_urgente", "") if est_enregistrement(voix_kyutai) else ""
        if agent == "strategie":
            voix_voxtral = v.get("voix_voxtral_strategie", "") or "voice_592"
            voix_kyutai = v.get("voix_kyutai_strategie", "") or voix_livree("strategie", "calme") or "estelle"
            voix_urgente = version_urgente(voix_kyutai) or (voix_livree("strategie", "urgent")
                                                            if not v.get("voix_kyutai_strategie", "") else "")
            voix_edge = v.get("voix_strategie", "") or "fr-FR-VivienneMultilingualNeural"
            voix_piper = v.get("voix_piper_strategie", "") or "fr_FR-tom-medium"
            voix_super = v.get("voix_super_strategie", "") or "F1"
            effet = v.get("effet_strategie", "") or str(effet_strategie_auto(effet))
        return cls(v.get("moteur", "auto"), voix_edge, v.get("vitesse", "+20%"), v.get("sortie", ""), voix_piper,
                   voix_super, effet, v.get("son_radio", "f1"), v.get("volume", "100"), voix_kyutai,
                   v.get("expressivite", "normal"), voix_voxtral, cle.strip(), voix_urgente,
                   v.get("jeton_hf", "").strip())

    def moteurs(self):
        """Ordre des voix à essayer, de la meilleure à la plus sûre."""
        hors_ligne = ["kyutai", "supertonic", "piper", "windows"]
        if self.moteur == "windows":
            return ["windows"]
        if self.moteur in hors_ligne:
            return [self.moteur] + [m for m in hors_ligne if m != self.moteur]
        if self.moteur == "edge":  # Microsoft seulement si on la choisit exprès
            return ["edge"] + hors_ligne
        if self.moteur == "voxtral":  # en ligne, seulement si on la choisit exprès
            en_pause = time.monotonic() < getattr(self, "voxtral_en_pause_jusqua", 0)
            return ([] if en_pause else ["voxtral"]) + hors_ligne
        return hors_ligne

    # ------------------------------------------------------------------ fabrication du son
    def synthetiser(self, texte):
        """Fabrique la phrase, applique l'effet radio, et renvoie un son prêt à jouer."""
        echantillons, sr = self.synthetiser_brut(texte)
        return self.preparer(echantillons, sr, effet=True)

    def synthetiser_brut(self, texte):
        """Renvoie (échantillons float mono, fréquence) avec la meilleure voix disponible."""
        derniere_erreur = None
        for moteur in self.moteurs():
            try:
                if moteur == "edge":
                    mp3 = asyncio.run(asyncio.wait_for(self._edge(texte), DELAI_EDGE_S))
                    son = self._decoder(mp3)
                    self.echecs_edge = 0
                elif moteur == "voxtral":
                    son = synthese_voxtral(texte, self.voix_voxtral, self.cle_voxtral, self.expressivite,
                                           self.vitesse)
                    self.echecs_voxtral = 0
                elif moteur == "kyutai":
                    if not kyutai_presente():
                        continue
                    son = synthese_kyutai(texte, self.voix_kyutai, self.expressivite,
                                          getattr(self, "voix_kyutai_urgente", ""), getattr(self, "jeton_hf", ""))
                elif moteur == "supertonic":
                    if not supertonic_present():
                        continue
                    son = self._supertonic(texte)
                elif moteur == "piper":
                    if not piper_presente(self.voix_piper):
                        continue
                    son = lire_wav(self._piper(texte))
                else:
                    son = lire_wav(self._windows(texte))
                self.dernier_moteur = moteur
                return son
            except Exception as err:
                derniere_erreur = err
                if moteur == "voxtral":
                    self.echecs_voxtral += 1
                    if self.echecs_voxtral >= 2:
                        self.voxtral_en_pause_jusqua = time.monotonic() + PAUSE_VOXTRAL_S
                if moteur == "edge":
                    self.echecs_edge += 1
                    if self.echecs_edge >= 2:
                        self.edge_en_pause_jusqua = time.monotonic() + PAUSE_EDGE_S
        raise RuntimeError(f"aucune voix disponible ({derniere_erreur})")

    def _decoder(self, fichier):
        """mp3 (ou autre) -> échantillons, en passant par le lecteur de pygame."""
        with _verrou_son:
            tableau = pygame.sndarray.array(pygame.mixer.Sound(file=fichier))
        tableau = tableau.astype(np.float32) / 32768
        if tableau.ndim == 2:
            tableau = tableau.mean(axis=1)
        return tableau, self.frequence

    async def _edge(self, texte):
        return await synthese_edge(texte, self.voix_edge, self.vitesse)

    def _supertonic(self, texte):
        tts = charger_supertonic()
        style = tts.get_voice_style(voice_name=self.voix_super)
        wav, _ = tts.synthesize(texte, voice_style=style, total_steps=ETAPES_SUPERTONIC, lang="fr",
                                speed=1.05 * vitesse_en_facteur(self.vitesse), silence_duration=0.15)
        return np.asarray(wav, dtype=np.float32).reshape(-1), tts.sample_rate

    def _piper(self, texte):
        from piper_tts import SynthesisConfig
        voix = charger_piper(self.voix_piper)
        tampon = io.BytesIO()
        with wave.open(tampon, "wb") as w:
            voix.synthesize_wav(texte, w, SynthesisConfig(length_scale=1 / vitesse_en_facteur(self.vitesse)))
        tampon.seek(0)
        return tampon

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
    def preparer(self, echantillons, sr, effet=False):
        """Échantillons float mono -> son pygame à la fréquence de la sortie (avec l'effet radio)."""
        x = np.asarray(echantillons, dtype=np.float32)
        if sr != self.frequence and len(x):
            duree = len(x) / sr
            x = np.interp(np.arange(0, duree, 1 / self.frequence), np.arange(len(x)) / sr, x).astype(np.float32)
        if effet and self.effet_radio > 0:
            from ingenieur.radio_fx import appliquer_effet
            x = appliquer_effet(x, self.frequence, self.effet_radio)
        elif len(x):
            m = float(np.max(np.abs(x)))
            if m > 1e-6:
                x = x * (0.9 / m)
        donnees = (np.clip(x * self.volume, -1, 1) * 32767).astype(np.int16)
        with _verrou_son:
            return pygame.sndarray.make_sound(np.repeat(donnees[:, None], self.canaux, axis=1).copy())

    def jouer(self, son, interrompre=None):
        """Joue un son. Renvoie True si interrompre() est devenu vrai pendant la lecture."""
        with _verrou_son:
            self.canal = son.play()
        if self.canal is None:
            return False
        while True:
            with _verrou_son:
                occupe = self.canal.get_busy()
            if not occupe:
                return False
            if interrompre and interrompre():
                with _verrou_son:
                    self.canal.stop()
                return True
            time.sleep(0.02)

    def dire(self, texte, interrompre=None):
        if not texte.strip():
            return False
        return self.jouer(self.synthetiser(texte), interrompre)

    def bip(self, aigu=True):
        """Son d'ouverture (aigu=True) ou de fermeture du micro : style radio F1, ou simple bip."""
        cle = (self.son_radio, aigu)
        if cle not in self._bruits:
            from ingenieur import radio_fx
            if self.son_radio == "bip":
                x = radio_fx.bip(self.frequence, aigu)
            else:
                x = radio_fx.son_ouverture(self.frequence) if aigu else radio_fx.son_fermeture(self.frequence)
            donnees = (np.clip(x * self.volume, -1, 1) * 32767).astype(np.int16)
            with _verrou_son:
                self._bruits[cle] = pygame.sndarray.make_sound(np.repeat(donnees[:, None], self.canaux, axis=1).copy())
        son = self._bruits[cle]
        with _verrou_son:
            son.play()
        time.sleep(son.get_length() + 0.01)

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
        self.debut = time.monotonic()
        self.debut_lecture_s = None  # délai entre la création et le premier son joué
        self.premiere_phrase_prete = threading.Event()
        threading.Thread(target=self._fabriquer, daemon=True).start()

    def ajouter(self, morceau):
        finies, self.texte_en_cours = decouper_phrases(self.texte_en_cours + morceau)
        if not finies and not self.premiere_phrase_prete.is_set():
            # Tout début de la réponse : on n'attend pas le point, on part dès la première virgule
            # (ou deux-points) après quelques mots. Le pilote entend la réponse une à deux secondes plus tôt.
            debut, self.texte_en_cours = couper_debut(self.texte_en_cours)
            if debut:
                finies = [debut]
        for p in finies:
            self.phrases.put(p)
            self.premiere_phrase_prete.set()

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
            if isinstance(element, tuple) and element[0] == "erreur":
                continue
            if self.debut_lecture_s is None:
                self.debut_lecture_s = time.monotonic() - self.debut
            if self.voix.jouer(element, interrompre):
                self.annule = True
                return True
