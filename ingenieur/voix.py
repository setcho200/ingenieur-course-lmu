"""Synthèse vocale GRATUITE : la réponse de l'ingénieur lue à voix haute dans le casque.

Un seul choix par agent (ingénieur, stratège), dans un seul menu des réglages :
- les voix Kyutai (sur ton PC, hors ligne, les plus réalistes) : celles « de l'appli », préparées avec l'atelier
  des voix (voix_sources/ -> voix_livrees/), puis celles du catalogue Kyutai (Marius, Estelle...).
  Le modèle (≈ 500 Mo) se télécharge tout seul au premier lancement ;
- la voix naturelle en ligne (Rémy ou Vivienne, gratuite, besoin d'Internet) ;
- la voix Windows (homme), robotique mais toujours là.

Si la voix choisie ne répond pas : Kyutai, puis la voix en ligne, puis Windows en dernier secours.
L'effet « radio d'équipe » (ingenieur/radio_fx.py) et ses bruits de micro sont coupés pour l'instant
(EFFET_RADIO_ACTIF) : le pilote ne le trouvait pas réussi. La voix sort propre.

Pour répondre plus vite, la réponse est lue phrase par phrase : la première phrase part
dans le casque pendant que l'IA écrit encore la suite.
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
import wave
from pathlib import Path

import numpy as np

from ingenieur import config

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

FREQUENCE_SORTIE = 44100
# Effet radio et bruits d'ouverture / fermeture du micro : retirés pour l'instant (pas assez réussis).
# Le code reste dans radio_fx.py pour plus tard ; les anciens réglages (effet_radio, son_radio) sont ignorés.
EFFET_RADIO_ACTIF = False
TAMPON_SORTIE = 2048  # ≈ 46 ms : plus de marge quand le PC est chargé (sinon : craquements dans le casque)

# Voix naturelles en ligne (Microsoft Edge, gratuites) : les deux plus naturelles.
VOIX_EN_LIGNE = {
    "Rémy (en ligne, homme)": "fr-FR-RemyMultilingualNeural",
    "Vivienne (en ligne, femme)": "fr-FR-VivienneMultilingualNeural",
}
DELAI_EDGE_S = 6
PAUSE_EDGE_S = 120  # après deux échecs de suite, on laisse la voix en ligne de côté pendant 2 min
ATTENTE_KYUTAI_S = 4  # en radio, Kyutai occupée (chargement, autre agent) plus longtemps : voix de secours
PAUSE_KYUTAI_S = 300  # Kyutai en panne ou trop lente : mise de côté 5 min
LENTEUR_KYUTAI = 1.5  # calcul plus de 1,5 fois plus long que la phrase = trop lente pour ce PC
DELAI_WINDOWS_S = 15

# Voix Kyutai Pocket TTS du catalogue (gratuites, sur le PC). Estelle est une vraie voix française ; les autres
# timbres parlent français avec le modèle français (voix d'origine anglophone : léger accent possible).
VOIX_KYUTAI = {
    "Marius (homme)": "marius",
    "Jean (homme)": "jean",
    "Paul (homme)": "paul",
    "Charles (homme)": "charles",
    "Javert (homme)": "javert",
    "Michael (homme)": "michael",
    "Estelle (femme, française)": "estelle",
    "Fantine (femme)": "fantine",
    "Alba (femme)": "alba",
}
# Expressivité = « température » du modèle : plus elle est haute, plus l'intonation varie, mais plus la voix
# risque de bafouiller. 0,3 (réglage d'origine de Kyutai) est le plus sûr.
EXPRESSIVITES = {"calme": 0.2, "normal": 0.3, "vivant": 0.45}
LANGUE_KYUTAI = "french"
DEFAUT_KYUTAI = {"ingenieur": "marius", "strategie": "estelle"}
DEFAUT_EN_LIGNE = {"ingenieur": "fr-FR-RemyMultilingualNeural", "strategie": "fr-FR-VivienneMultilingualNeural"}

PAR_DEFAUT = "Par défaut (conseillé)"
WINDOWS = "Windows (homme, robotique)"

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


# ---------------------------------------------------------------------- voix de l'appli (atelier des voix)
def dossier_voix_livrees():
    """Voix préparées avec l'atelier et livrées avec l'appli (fichiers .safetensors, aucun compte nécessaire)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "voix_livrees"


def fichier_voix_livree(nom):
    """Chemin de la voix de l'appli « nom », ou "" si elle n'existe pas."""
    f = dossier_voix_livrees() / f"{nom}.safetensors"
    return str(f) if nom and f.exists() else ""


def voix_livrees():
    """{libellé: nom} des voix de l'appli, triées par nom (un enregistrement = une voix)."""
    voix = {}
    for f in sorted(dossier_voix_livrees().glob("*.safetensors"), key=lambda x: x.stem.lower()):
        nom = f.stem.replace("_", " ").strip()
        voix[f"{nom[:1].upper()}{nom[1:]} (voix de l'appli)"] = f.stem
    return voix


# ---------------------------------------------------------------------- le menu unique
def catalogue():
    """{libellé: code} du menu des voix, dans l'ordre affiché.
    Codes : "" (par défaut), "appli:<nom>", "kyutai:<nom>", "en_ligne:<voix>", "windows"."""
    choix = {PAR_DEFAUT: ""}
    choix.update({lib: f"appli:{nom}" for lib, nom in voix_livrees().items()})
    choix.update({lib: f"kyutai:{nom}" for lib, nom in VOIX_KYUTAI.items()})
    choix.update({lib: f"en_ligne:{nom}" for lib, nom in VOIX_EN_LIGNE.items()})
    choix[WINDOWS] = "windows"
    return choix


def kyutai_par_defaut(agent):
    """Voix Kyutai par défaut : la voix de l'appli « ingenieur » / « strategie » si elle existe, sinon Marius / Estelle."""
    return fichier_voix_livree(agent) or DEFAUT_KYUTAI.get(agent, "marius")


def resoudre(code, agent="ingenieur"):
    """Code du menu -> (moteur, voix) ; moteur = "kyutai", "edge" ou "windows"."""
    code = (code or "").strip()
    if code == "windows":
        return "windows", ""
    if code.startswith("en_ligne:"):
        return "edge", code.split(":", 1)[1] or DEFAUT_EN_LIGNE.get(agent, DEFAUT_EN_LIGNE["ingenieur"])
    if code.startswith("appli:"):
        return "kyutai", fichier_voix_livree(code.split(":", 1)[1]) or kyutai_par_defaut(agent)
    if code.startswith("kyutai:"):
        return "kyutai", code.split(":", 1)[1] or kyutai_par_defaut(agent)
    return "kyutai", kyutai_par_defaut(agent)


def libelle(code):
    """Libellé du menu pour un code (le choix par défaut si le code est inconnu)."""
    return next((lib for lib, c in catalogue().items() if c == (code or "")), PAR_DEFAUT)


def cle_choix(agent):
    return "choix_strategie" if agent == "strategie" else "choix_ingenieur"


# ---------------------------------------------------------------------- Kyutai
def dossier_kyutai():
    return config.dossier() / "kyutai"


def kyutai_presente():
    """Vrai quand le modèle Kyutai a déjà été téléchargé, a parlé une fois, et marche sur ce PC."""
    return (dossier_kyutai() / "pret.txt").exists() and not kyutai_incompatible()


def kyutai_incompatible():
    """Raison pour laquelle Kyutai ne marche pas sur ce PC (essai planté), ou ""."""
    f = dossier_kyutai() / "incompatible.txt"
    return f.read_text(encoding="utf-8").strip() or "essai raté" if f.exists() else ""


class KyutaiOccupee(RuntimeError):
    """Kyutai se charge ou parle déjà pour l'autre agent : on prend une voix de secours pour cette phrase."""


_kyutai = {}
_verrou_kyutai = threading.Lock()  # le modèle ne parle qu'une phrase à la fois (ingénieur et stratège le partagent)


def _limiter_processeur():
    """Kyutai prend au plus la moitié du processeur (4 cœurs max) : le jeu et le son gardent de la marge.
    Un processeur saturé provoque des coupures et des grésillements dans le casque."""
    try:
        import torch
        coeurs = os.cpu_count() or 4
        if coeurs >= 6:
            torch.set_num_threads(min(4, coeurs // 2))
    except Exception:
        pass


def charger_kyutai():
    if _kyutai.get("modele") is None:
        from pocket_tts import TTSModel
        _limiter_processeur()
        _kyutai["modele"] = TTSModel.load_model(language=LANGUE_KYUTAI)
        _kyutai["voix"] = {}
    return _kyutai["modele"]


def etat_voix_kyutai(nom):
    """Empreinte de la voix (calculée une fois, gardée en mémoire). nom = voix du catalogue ou fichier .safetensors."""
    modele = charger_kyutai()
    if nom not in _kyutai["voix"]:
        if str(nom).endswith(".safetensors") and not os.path.exists(nom):
            raise RuntimeError(f"voix introuvable : {nom}")
        _kyutai["voix"][nom] = modele.get_state_for_audio_prompt(nom)
    return _kyutai["voix"][nom]


def synthese_kyutai(texte, voix="estelle", expressivite="normal", lettres=True, attente=None):
    """Phrase -> (échantillons float mono, fréquence) avec Kyutai Pocket TTS.
    Les nombres sont d'abord écrits en lettres : Kyutai bafouille sur les chiffres."""
    if lettres:
        from ingenieur.nombres import en_toutes_lettres
        texte = en_toutes_lettres(texte)
    # attente : en radio, on n'attend pas le modèle plus de quelques secondes (il se charge, ou parle pour
    # l'autre agent) : mieux vaut une voix de secours tout de suite qu'un silence.
    if not _verrou_kyutai.acquire(timeout=-1 if attente is None else attente):
        raise KyutaiOccupee("Kyutai est occupée")
    try:
        etat = etat_voix_kyutai(voix)
        modele = _kyutai["modele"]
        temperature = EXPRESSIVITES.get(expressivite, EXPRESSIVITES["normal"])
        for essai in range(2):
            # 2e essai, plus calme : un nouveau tirage suffit presque toujours à remettre la voix d'aplomb.
            modele.temp = temperature if essai == 0 else min(temperature, TEMPERATURE_SECOURS)
            audio = modele.generate_audio(etat, texte)
            x = audio.detach().cpu().numpy().astype(np.float32).reshape(-1)
            probleme = son_incoherent(x, modele.sample_rate, texte)
            if not probleme:
                return x, modele.sample_rate
    finally:
        _verrou_kyutai.release()
    raise KyutaiIncoherente(f"Kyutai a déraillé ({probleme})")


class KyutaiIncoherente(RuntimeError):
    """Kyutai a produit un son qui n'est pas de la parole (bruit de moteur, grésillement sans fin)."""


TEMPERATURE_SECOURS = 0.2
CARACTERES_PAR_SECONDE = 14  # débit moyen d'une phrase française lue


def son_incoherent(x, sr, texte):
    """Pourquoi le son n'est pas une parole normale, ou "" s'il l'est.
    Quand Kyutai rate la fin de phrase, elle continue jusqu'à sa limite et produit un ronflement ou un
    grésillement (« bruit de moteur ou de rails ») : le son devient alors bien plus long que le texte."""
    if not len(x) or not np.isfinite(x).all():
        return "son vide ou abîmé"
    duree = len(x) / sr
    attendue = len(texte.strip()) / CARACTERES_PAR_SECONDE
    if duree > 2.2 * attendue + 1.5:
        return f"{duree:.1f} s de son pour {attendue:.1f} s de texte"
    if float(np.max(np.abs(x))) < 1e-3:
        return "silence"
    voisees, variation = mesures_parole(x, sr)
    if voisees < SEUIL_VOISEMENT:
        return f"bruit au lieu de paroles (voix {voisees:.0%})"
    if variation < SEUIL_VARIATION_DB:
        return f"ronflement continu (variation {variation:.1f} dB)"
    return ""


SEUIL_VOISEMENT = 0.12   # part des moments « voisés » (cordes vocales) : 25 à 80 % dans une vraie phrase
DUREE_MIN_JUGEE_S = 1.5  # en dessous, une seule syllabe soufflée pourrait tromper la mesure
SEUIL_VARIATION_DB = 3.0  # une phrase monte et descend (syllabes, pauses) : 6 à 9 dB ; un moteur, moins de 1


def mesures_parole(x, sr):
    """(part des moments voisés, variation du volume en dB) : deux signes simples qu'un son est une parole.
    Un grésillement ou un bruit de rails n'a pas de voisement ; un ronflement de moteur ne varie pas.
    Calcul en quelques millisecondes : la phrase n'est pas retardée."""
    if sr != 16000:
        x = np.interp(np.arange(0, len(x) / sr, 1 / 16000), np.arange(len(x)) / sr, x).astype(np.float32)
    n, pas = 640, 320  # trames de 40 ms
    if len(x) < 16000 * DUREE_MIN_JUGEE_S:
        return 1.0, 99.0  # trop court pour juger (« Box. ») : on fait confiance
    trames = np.lib.stride_tricks.sliding_window_view(x, n)[::pas]
    trames = trames - trames.mean(axis=1, keepdims=True)
    db = 10 * np.log10((trames ** 2).mean(axis=1) + 1e-10)
    actives = db > db.max() - 30
    spectre = np.fft.rfft(trames[actives], 2 * n, axis=1)
    auto = np.fft.irfft(np.abs(spectre) ** 2, axis=1)[:, :n]
    auto = auto / (auto[:, :1] + 1e-10)
    voisees = float((auto[:, 40:224].max(axis=1) > 0.5).mean())  # hauteur de voix entre 70 et 400 Hz
    return voisees, float(db[actives].std())


def prechauffer_kyutai(voix):
    try:
        with _verrou_kyutai:
            etat_voix_kyutai(voix)
    except Exception:
        pass  # la vraie erreur sera signalée à la première phrase (et une autre voix prendra le relais)


def telecharger_kyutai(voix=("marius", "estelle")):
    """Télécharge le modèle français et les voix demandées (≈ 500 Mo, une seule fois), puis fait un essai."""
    for nom in dict.fromkeys(voix):
        synthese_kyutai("Radio check.", nom)
    dossier_kyutai().mkdir(parents=True, exist_ok=True)
    (dossier_kyutai() / "pret.txt").write_text("ok", encoding="utf-8")


DELAI_PREPARATION_S = 1800  # 500 Mo sur une connexion lente


def commande_appli(*arguments):
    """Commande qui relance l'appli elle-même (l'exe une fois installée, sinon python app.py)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *arguments]
    return [sys.executable, str(Path(__file__).resolve().parent.parent / "app.py"), *arguments]


def preparer_kyutai_isole(voix=("marius", "estelle"), delai=DELAI_PREPARATION_S, commande=None):
    """Premier lancement : téléchargement et premier essai de Kyutai dans un processus À PART.
    Si Kyutai plante sur ce PC (processeur trop ancien, mémoire, fichier abîmé), seul ce processus tombe :
    l'appli continue avec la voix en ligne, et ne réessaie plus Kyutai (fichier incompatible.txt)."""
    dossier_kyutai().mkdir(parents=True, exist_ok=True)
    commande = commande or commande_appli("--essai-kyutai", ",".join(dict.fromkeys(voix)))
    try:
        r = subprocess.run(commande, timeout=delai, capture_output=True, text=True, errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise RuntimeError("téléchargement trop long : vérifie Internet, on réessaiera au prochain lancement")
    if r.returncode == 0 and (dossier_kyutai() / "pret.txt").exists():
        return
    fin = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
    if r.returncode == 2:  # erreur propre (souvent Internet) : on réessaiera au prochain lancement
        raise RuntimeError(fin[0][:200] or "échec du téléchargement")
    raison = f"Kyutai a planté sur ce PC (code {r.returncode}) {fin[0][:200]}".strip()
    (dossier_kyutai() / "incompatible.txt").write_text(raison, encoding="utf-8")
    raise RuntimeError(raison)


def essai_kyutai(arguments):
    """Mode « --essai-kyutai marius,estelle » : appelé par preparer_kyutai_isole, dans son propre processus.
    Code 0 = prête ; 2 = erreur propre (Internet...) ; tout autre code = plantage."""
    voix = [v for v in (arguments or "marius,estelle").split(",") if v]
    try:
        telecharger_kyutai(voix)
    except Exception as err:
        print(f"{type(err).__name__} : {err}")
        return 2
    return 0


# ---------------------------------------------------------------------- utilitaires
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
    """Effet radio du stratège : 60 % de celui de l'ingénieur (il parle depuis le muret, radio plus propre)."""
    try:
        return int(round(float(effet_ingenieur or 0) * 0.6))
    except ValueError:
        return 0


async def synthese_edge(texte, voix, vitesse):
    """Fabrique le son (mp3 en mémoire) avec la voix naturelle en ligne."""
    import edge_tts
    tampon = io.BytesIO()
    async for morceau in edge_tts.Communicate(texte, voix, rate=vitesse).stream():
        if morceau["type"] == "audio":
            tampon.write(morceau["data"])
    if tampon.tell() == 0:
        raise RuntimeError("aucun son reçu")
    tampon.seek(0)
    return tampon


# Voix Windows : d'abord les voix récentes de Windows 10/11 (Paul, homme), sinon l'ancienne synthèse (SAPI).
# Dans les deux cas, on prend une voix française d'homme s'il y en a une.
_PS_WINDOWS_RECENT = (
    "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
    "$null=[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime];"
    "$s=New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer;"
    "$v=[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices|?{$_.Language -like 'fr*'}|"
    "sort-object {[int]($_.Gender -ne 'Male')}|select -First 1;"
    "if($v){$s.Voice=$v};"
    "$m=[System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and "
    "$_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'}|select -First 1;"
    "$t=$m.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null,"
    "@($s.SynthesizeTextToStreamAsync([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')))));"
    "$t.Wait();"
    "$r=[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($t.Result);"
    "$f=[IO.File]::Create('{chemin}');$r.CopyTo($f);$f.Close()"
)
_PS_WINDOWS_SAPI = (
    "Add-Type -AssemblyName System.Speech;"
    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "$v=$s.GetInstalledVoices()|?{$_.VoiceInfo.Culture.Name -like 'fr*'}|"
    "sort-object {[int]($_.VoiceInfo.Gender -ne 'Male')}|select -First 1;"
    "if($v){$s.SelectVoice($v.VoiceInfo.Name)};"
    "$s.SetOutputToWaveFile('{chemin}');"
    "$s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}')));"
    "$s.Dispose()"
)


def synthese_windows(texte):
    """Phrase -> fichier wav en mémoire, avec la voix française d'homme de Windows."""
    if sys.platform != "win32":
        raise RuntimeError("voix Windows indisponible sur ce système")
    chemin = os.path.join(tempfile.gettempdir(), f"ingenieur_voix_{threading.get_ident()}.wav")
    b64 = base64.b64encode(texte.encode("utf-8")).decode()
    derniere = None
    for modele in (_PS_WINDOWS_RECENT, _PS_WINDOWS_SAPI):
        script = modele.replace("{chemin}", chemin).replace("{b64}", b64)
        try:
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           check=True, timeout=DELAI_WINDOWS_S, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            with open(chemin, "rb") as f:
                donnees = f.read()
            os.remove(chemin)
            lire_wav(io.BytesIO(donnees))  # vérifie que le son est lisible
            return io.BytesIO(donnees)
        except Exception as err:
            derniere = err
    raise RuntimeError(f"voix Windows : {derniere}")


def ouvrir_sortie(appareil=None):
    """Ouvre la sortie audio (casque choisi, sinon celle par défaut). Renvoie (fréquence, canaux).
    Un casque débranché ne doit pas empêcher la radio de démarrer : on retombe sur la sortie par défaut."""
    derniere = None
    for nom in ([appareil] if appareil else []) + [None]:
        try:
            with _verrou_son:
                pygame.mixer.quit()
                pygame.mixer.init(frequency=FREQUENCE_SORTIE, size=-16, channels=2, buffer=TAMPON_SORTIE,
                                  devicename=nom)
                frequence, _, canaux = pygame.mixer.get_init()
            return frequence, canaux
        except Exception as err:
            derniere = err
    raise RuntimeError(f"aucune sortie audio utilisable ({derniere}) : branche un casque ou des haut-parleurs")


class Voix:
    def __init__(self, choix="", agent="ingenieur", vitesse="+20%", sortie="", effet_radio=0, son_radio="f1",
                 volume=100, expressivite="normal"):
        self.choix = choix
        self.moteur, voix = resoudre(choix, agent)
        # Voix de secours : la voix Kyutai par défaut et la voix en ligne par défaut de l'agent.
        self.voix_kyutai = voix if self.moteur == "kyutai" else kyutai_par_defaut(agent)
        self.voix_edge = voix if self.moteur == "edge" else DEFAUT_EN_LIGNE.get(agent, DEFAUT_EN_LIGNE["ingenieur"])
        self.expressivite = expressivite
        self.vitesse = vitesse
        self.effet_radio = float(effet_radio or 0)
        self.son_radio = son_radio
        self.volume = max(0.2, min(2.0, float(volume or 100) / 100))
        self.echecs_edge = 0
        self.edge_en_pause_jusqua = 0.0
        self.echecs_kyutai = 0
        self.lenteurs_kyutai = 0
        self.kyutai_en_pause_jusqua = 0.0
        self.dernier_moteur = ""
        appareil = None
        if sortie:
            try:
                appareil = next((n for n in sorties_audio() if sortie.lower() in n.lower()), None)
            except Exception:
                appareil = None
        self.frequence, self.canaux = ouvrir_sortie(appareil)
        self.sortie_trouvee = appareil is not None or not sortie
        if "kyutai" in self.moteurs() and kyutai_presente():
            # Le modèle met quelques secondes à se charger : on le prépare tout de suite, en arrière-plan,
            # pour que la première radio parte sans attendre.
            threading.Thread(target=prechauffer_kyutai, args=(self.voix_kyutai,), daemon=True).start()
        self.canal = None
        self._bruits = {}

    @classmethod
    def depuis_config(cls, v, agent="ingenieur"):
        """Crée la voix à partir de la section [voix] des réglages.
        agent : « ingenieur » ou « strategie » (le stratège a sa propre voix, et une radio un peu plus propre)."""
        effet, son_radio = "0", "aucun"
        if EFFET_RADIO_ACTIF:
            effet, son_radio = v.get("effet_radio", "0"), v.get("son_radio", "f1")
            if agent == "strategie":
                effet = v.get("effet_strategie", "") or str(effet_strategie_auto(effet))
        return cls(v.get(cle_choix(agent), ""), agent, v.get("vitesse", "+20%"), v.get("sortie", ""), effet,
                   son_radio, v.get("volume", "100"), v.get("expressivite", "normal"))

    def moteurs(self):
        """Ordre des voix à essayer : la voix choisie, puis les secours. Une voix qui vient d'échouer
        deux fois de suite (ou qui est trop lente pour ce PC) est mise de côté quelques minutes."""
        if self.moteur == "windows":
            return ["windows"]
        maintenant = time.monotonic()
        en_ligne = [] if maintenant < getattr(self, "edge_en_pause_jusqua", 0) else ["edge"]
        kyutai = [] if maintenant < getattr(self, "kyutai_en_pause_jusqua", 0) else ["kyutai"]
        if self.moteur == "edge":
            return en_ligne + kyutai + ["windows"]
        return kyutai + en_ligne + ["windows"]

    # ------------------------------------------------------------------ fabrication du son
    def synthetiser(self, texte):
        """Fabrique la phrase, applique l'effet radio, et renvoie un son prêt à jouer."""
        echantillons, sr = self.synthetiser_brut(texte)
        return self.preparer(echantillons, sr, effet=True)

    def synthetiser_brut(self, texte):
        """Renvoie (échantillons float mono, fréquence) avec la voix choisie (ou un secours)."""
        derniere_erreur = None
        for moteur in self.moteurs():
            try:
                if moteur == "edge":
                    mp3 = asyncio.run(asyncio.wait_for(synthese_edge(texte, self.voix_edge, self.vitesse),
                                                       DELAI_EDGE_S))
                    son = self._decoder(mp3)
                    self.echecs_edge = 0
                elif moteur == "kyutai":
                    if not kyutai_presente():
                        continue  # pas encore téléchargée (elle se télécharge toute seule au lancement)
                    debut = time.monotonic()
                    son = synthese_kyutai(texte, self.voix_kyutai, self.expressivite, attente=ATTENTE_KYUTAI_S)
                    self.echecs_kyutai = 0
                    self._noter_vitesse_kyutai(time.monotonic() - debut, len(son[0]) / son[1])
                else:
                    son = lire_wav(synthese_windows(texte))
                self.dernier_moteur = moteur
                return son
            except Exception as err:
                derniere_erreur = err
                if moteur == "edge":
                    self.echecs_edge += 1
                    if self.echecs_edge >= 2:
                        self.edge_en_pause_jusqua = time.monotonic() + PAUSE_EDGE_S
                if moteur == "kyutai" and not isinstance(err, KyutaiOccupee):
                    self.echecs_kyutai += 1
                    if self.echecs_kyutai >= 2:
                        self.kyutai_en_pause_jusqua = time.monotonic() + PAUSE_KYUTAI_S
        raise RuntimeError(f"aucune voix disponible ({derniere_erreur})")

    def _noter_vitesse_kyutai(self, duree_calcul, duree_son):
        """Kyutai plus lente que la parole (PC chargé par le jeu) : trois fois de suite, on la met de côté."""
        if duree_calcul > max(LENTEUR_KYUTAI * duree_son, 2.0):
            self.lenteurs_kyutai += 1
            if self.lenteurs_kyutai >= 3:
                self.lenteurs_kyutai = 0
                self.kyutai_en_pause_jusqua = time.monotonic() + PAUSE_KYUTAI_S
        else:
            self.lenteurs_kyutai = 0

    def _decoder(self, fichier):
        """mp3 (ou autre) -> échantillons, en passant par le lecteur de pygame."""
        with _verrou_son:
            tableau = pygame.sndarray.array(pygame.mixer.Sound(file=fichier))
        tableau = tableau.astype(np.float32) / 32768
        if tableau.ndim == 2:
            tableau = tableau.mean(axis=1)
        return tableau, self.frequence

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
        """Dit un texte déjà écrit, phrase par phrase : la première part sans attendre la fabrication des
        suivantes, et le bouton coupe la parole à tout moment. Renvoie True si le pilote a coupé."""
        if not texte.strip():
            return False
        parole = self.parole()
        parole.tout_dire(texte)
        coupe = parole.attendre(interrompre)
        if parole.erreur and parole.debut_lecture_s is None and not coupe:
            raise parole.erreur  # rien n'est sorti : aucune voix ne marche
        return coupe

    def bip(self, aigu=True):
        """Son d'ouverture (aigu=True) ou de fermeture du micro : style radio F1, ou simple bip (aucun : rien)."""
        if getattr(self, "son_radio", "aucun") == "aucun":
            return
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
        self.erreur = None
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

    def tout_dire(self, texte):
        """Un texte complet, connu d'avance : coupé seulement entre les phrases."""
        finies, reste = decouper_phrases(texte)
        for p in finies:
            self.phrases.put(p)
        self.terminer(reste)

    def _fabriquer(self):
        while True:
            phrase = self.phrases.get()
            if phrase is None or self.annule:
                self.sons.put(None)
                return
            try:
                self.sons.put(self.voix.synthetiser(phrase))
            except Exception as err:
                self.erreur = err
                self.sons.put(("erreur", err))

    def attendre(self, interrompre=None):
        """Joue les phrases au fur et à mesure. Renvoie True si le pilote a coupé la parole."""
        while True:
            try:
                element = self.sons.get(timeout=0.02)
            except queue.Empty:  # rien à jouer pour l'instant : le pilote peut quand même reprendre la parole
                if interrompre and interrompre():
                    self.annule = True
                    return True
                continue
            if element is None:
                return False
            if isinstance(element, tuple) and element[0] == "erreur":
                continue
            if self.debut_lecture_s is None:
                self.debut_lecture_s = time.monotonic() - self.debut
            if self.voix.jouer(element, interrompre):
                self.annule = True
                return True
