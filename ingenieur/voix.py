"""Synthèse vocale GRATUITE : la réponse de l'ingénieur lue à voix haute dans le casque.

Deux choix, les mêmes pour l'ingénieur et le stratège :
- Julien (Kitten, ingenieur/kitten.py) : réaliste, sur ton PC, sans Internet, livré avec l'appli ;
- Rémy, la voix de secours en ligne (gratuite, besoin d'Internet).

Si la voix choisie ne répond pas, l'autre prend le relais, puis la voix Windows (robotique) : jamais de silence.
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

import numpy as np

from ingenieur import kitten
from ingenieur.nombres import en_toutes_lettres

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

FREQUENCE_SORTIE = 44100
# Effet radio et bruits d'ouverture / fermeture du micro : retirés pour l'instant (pas assez réussis).
# Le code reste dans radio_fx.py pour plus tard ; les anciens réglages (effet_radio, son_radio) sont ignorés.
EFFET_RADIO_ACTIF = False
TAMPON_SORTIE = 2048  # ≈ 46 ms : plus de marge quand le PC est chargé (sinon : craquements dans le casque)

DELAI_EDGE_S = 6
PAUSE_EDGE_S = 120  # après deux échecs de suite, on laisse la voix en ligne de côté pendant 2 min
CHARGEMENT_KITTEN_S = 12  # au démarrage de la radio, on attend que Julien soit chargé plutôt que de changer de voix
ATTENTE_KITTEN_S = 4  # en radio, Kitten occupée (chargement, autre agent) plus longtemps : voix de secours
PAUSE_KITTEN_S = 300  # Kitten en panne ou trop lente : mise de côté 5 min
LENTEUR_KITTEN = 1.5  # calcul plus de 1,5 fois plus long que la phrase = trop lente pour ce PC
DELAI_WINDOWS_S = 15

# Les voix laissent environ 0,3 s de silence avant chaque morceau et 0,5 s après : presque une seconde de trou entre
# deux morceaux. On le retire, et la pause est celle qu'un humain ferait selon la ponctuation.
PAUSE_PHRASE_S = 0.22  # après un point
PAUSE_VIRGULE_S = 0.10  # après une virgule ou un deux-points, quand la phrase est dite en deux morceaux
PAUSE_MAX_S = 0.16     # silence le plus long laissé à l'intérieur d'un morceau
SEUIL_SILENCE = 0.02   # part du volume maximal sous laquelle on considère qu'il n'y a pas de parole
SEUIL_BORD = 0.003     # le même au début et à la fin, bien plus bas : le « t » de « quarante » est très faible
MARGE_S = 0.03         # gardée autour de la parole : ne jamais rogner une consonne douce
LONGUE_PHRASE = 60     # au-delà, la phrase est calculée en deux morceaux pour ne pas faire attendre la suite

INACTIVITE_S = 3       # sans parler depuis ce temps, la sortie audio est rouverte avant la réponse suivante
SOUFFLE_S = 60         # durée du souffle inaudible qui garde le casque éveillé pendant une réponse
NIVEAU_VOIX = 0.17     # puissance moyenne visée pendant la parole (≈ -15 dB) : la voix passe au-dessus du jeu
GENOU = 0.6            # au-delà, les pointes sont arrondies au lieu d'être coupées net

JULIEN = "julien"
REMY = "fr-FR-RemyMultilingualNeural"
SECOURS = "secours"
MENU = {"Julien (conseillé)": "", "Rémy (secours, avec Internet)": SECOURS}     # libellé -> [voix] choix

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


MOTS_AVANT_COUPE = 4


def couper_debut(texte):
    """Coupe le texte à la première virgule ou au premier deux-points précédé d'au moins 4 mots.

    Renvoie (morceau à dire tout de suite, reste) ; ("", texte) si pas encore de coupe possible.
    Les nombres comme « 6,9 » ne sont pas coupés (virgule suivie d'un chiffre ou fin du texte reçu).
    """
    for m in re.finditer(r"[,:;](?=\s)", texte):
        avant = texte[:m.start() + 1]
        if len(avant.split()) >= MOTS_AVANT_COUPE:
            return avant.strip(), texte[m.end():].lstrip()
    return "", texte


def couper_longue(phrase):
    """Une longue phrase en deux morceaux, à la virgule ou au deux-points le plus proche du milieu."""
    if len(phrase) <= LONGUE_PHRASE:
        return [phrase]
    coupes = [m.end() for m in re.finditer(r"[,:;](?=\s)", phrase)
              if min(len(phrase[:m.end()].split()), len(phrase[m.end():].split())) >= MOTS_AVANT_COUPE]
    if not coupes:
        return [phrase]
    c = min(coupes, key=lambda i: abs(i - len(phrase) / 2))
    return [phrase[:c], phrase[c:].strip()]


def resserrer(x, sr, texte):
    """Retire les silences du début et de la fin, raccourcit les trous, puis ajoute la pause voulue par la ponctuation."""
    n = max(1, int(0.01 * sr))
    if len(x) < 10 * n:
        return x
    trames = np.sqrt((x[:len(x) // n * n].reshape(-1, n) ** 2).mean(axis=1))
    parle = np.where(trames > trames.max() * SEUIL_SILENCE)[0]
    bords = np.where(trames > trames.max() * SEUIL_BORD)[0]
    if trames.max() < 1e-3 or not len(parle):
        return x
    marge = int(round(MARGE_S / 0.01))
    garder = np.zeros(len(trames), dtype=bool)
    garder[max(0, bords[0] - marge):bords[-1] + 1 + marge] = True
    maxi = int(round(PAUSE_MAX_S / 0.01))
    for a, b in zip(parle, parle[1:]):
        trou = b - a - 1
        if trou > maxi:  # on enlève le milieu du trou : ses bords gardent la fin et le début des mots
            garder[a + 1 + maxi // 2:b - (maxi - maxi // 2)] = False
    y = x[:len(trames) * n][np.repeat(garder, n)]
    pause = PAUSE_VIRGULE_S if texte.rstrip().endswith((",", ":", ";")) else PAUSE_PHRASE_S
    return np.concatenate([y, np.zeros(int(pause * sr), dtype=y.dtype)])


# ---------------------------------------------------------------------- le menu
def moteur_choisi(choix):
    """"edge" (Rémy), "windows" (jamais dans le menu : PC de test sans son) ou "kitten" (Julien, dans tous les autres cas)."""
    return {SECOURS: "edge", "windows": "windows"}.get((choix or "").strip(), "kitten")


def libelle(choix):
    return next((lib for lib, c in MENU.items() if c == (choix or "")), next(iter(MENU)))


# ---------------------------------------------------------------------- Kitten
class KittenOccupee(RuntimeError):
    """Kitten se charge ou parle déjà pour l'autre agent : on prend une voix de secours pour cette phrase."""


class SonIncoherent(RuntimeError):
    """Le son fabriqué n'est pas de la parole (bruit, silence, durée absurde)."""


_kitten = {}
_verrou_kitten = threading.Lock()  # le modèle ne parle qu'une phrase à la fois (ingénieur et stratège le partagent)


def charger_kitten():
    if _kitten.get("modele") is None:
        _kitten["modele"] = kitten.Kitten()
    return _kitten["modele"]


def synthese_kitten(texte, voix=JULIEN, attente=None):
    """Phrase -> (échantillons float mono, fréquence) avec Kitten. Les nombres sont d'abord écrits en lettres."""
    texte = en_toutes_lettres(texte)
    # attente : en radio, on n'attend pas le modèle plus de quelques secondes (il se charge, ou parle pour
    # l'autre agent) : mieux vaut une voix de secours tout de suite qu'un silence.
    if not _verrou_kitten.acquire(timeout=-1 if attente is None else attente):
        raise KittenOccupee("Kitten est occupée")
    try:
        x = charger_kitten().dire(texte, voix)
    finally:
        _verrou_kitten.release()
    probleme = son_incoherent(x, kitten.FREQUENCE, texte)
    if probleme:
        raise SonIncoherent(f"Kitten a déraillé ({probleme})")
    return x, kitten.FREQUENCE


def prechauffer_kitten():
    try:
        synthese_kitten("Radio check.")
    except Exception:
        pass  # la vraie erreur sera signalée à la première phrase (et une autre voix prendra le relais)


CARACTERES_PAR_SECONDE = 14  # débit moyen d'une phrase française lue


def son_incoherent(x, sr, texte):
    """Pourquoi le son n'est pas une parole normale, ou "" s'il l'est.
    Garde-fou né avec Kyutai, qui produisait parfois un bruit de moteur ou de rails à la place des mots."""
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


def sortie_par_defaut():
    """Nom de la sortie que Windows utilise par défaut, ou "" si on ne sait pas."""
    try:
        import sounddevice
        return str(sounddevice.query_devices(kind="output")["name"])
    except Exception:
        return ""


def egaliser(x, sr):
    """Met la parole toujours au même niveau. Avant, seule la pointe la plus forte était réglée : une phrase avec
    une pointe isolée sortait trop bas pour être entendue avec le bruit du moteur."""
    n = max(1, int(0.03 * sr))
    if len(x) < n:
        return x
    puissances = (x[:len(x) // n * n].reshape(-1, n) ** 2).mean(axis=1)
    parole = puissances[puissances > puissances.max() / 1000]  # sans les silences entre les mots
    if not len(parole) or puissances.max() < 1e-8:
        return x
    return x * (NIVEAU_VOIX / float(np.sqrt(parole.mean())))


def arrondir(x):
    """Limiteur doux : rien ne change sous GENOU, les pointes au-dessus se tassent sans dépasser 1."""
    fort = np.abs(x)
    return np.where(fort <= GENOU, x, np.sign(x) * (GENOU + (1 - GENOU) * np.tanh((fort - GENOU) / (1 - GENOU))))


_activite = 0.0  # dernier moment où un son a été préparé ou joué (l'ingénieur et le stratège partagent la sortie)


def noter_activite():
    global _activite
    _activite = time.monotonic()


class Voix:
    def __init__(self, choix="", vitesse="+20%", sortie="", effet_radio=0, son_radio="f1",
                 volume=100, ton="energique"):
        self.moteur = moteur_choisi(choix)
        self.style = JULIEN if ton == "calme" else kitten.ENERGIQUE
        self.vitesse = vitesse
        self.effet_radio = float(effet_radio or 0)
        self.son_radio = son_radio
        self.volume = max(0.2, min(2.0, float(volume or 100) / 100))
        self.echecs_edge = 0
        self.edge_en_pause_jusqua = 0.0
        self.echecs_kitten = 0
        self.lenteurs_kitten = 0
        self.kitten_en_pause_jusqua = 0.0
        self.dernier_moteur = ""
        self.sortie = sortie
        self._ouvrir()
        if "kitten" in self.moteurs() and kitten.disponible():
            # Le modèle met quelques secondes à se charger : on le prépare tout de suite, en arrière-plan,
            # pour que la première radio parte sans attendre.
            threading.Thread(target=prechauffer_kitten, daemon=True).start()
        self.canal = None
        self._bruits = {}

    def _ouvrir(self):
        appareil = None
        if self.sortie:
            try:
                appareil = next((n for n in sorties_audio() if self.sortie.lower() in n.lower()), None)
            except Exception:
                appareil = None
        self.frequence, self.canaux = ouvrir_sortie(appareil)
        self.sortie_trouvee = appareil is not None or not self.sortie
        self.appareil = appareil or ""

    def nom_sortie(self):
        """Où part le son, à montrer au pilote : une voix qu'il n'entend pas sort souvent d'un autre appareil."""
        return self.appareil or sortie_par_defaut() or "la sortie par défaut de Windows"

    def reveiller(self):
        """Avant une réponse, après un silence : rouvre la sortie et réveille le casque.
        - Un casque rebranché, endormi ou remplacé laisse l'ancienne sortie « jouer » dans le vide, sans erreur.
        - Un casque sans fil avale le début du son quand il sort de veille : un souffle inaudible part tout de
          suite, pendant que la première phrase se calcule. Aucun délai ajouté."""
        if time.monotonic() - _activite < INACTIVITE_S:
            return
        noter_activite()
        try:
            self._ouvrir()
            bruit = np.random.default_rng(0).integers(-12, 13, (self.frequence, 1), dtype=np.int16)
            with _verrou_son:
                pygame.sndarray.make_sound(np.repeat(bruit, self.canaux, axis=1).copy()).play(
                    loops=-1, maxtime=SOUFFLE_S * 1000)
        except Exception:
            pass  # la vraie erreur, s'il y en a une, sortira en jouant la phrase

    @classmethod
    def depuis_config(cls, v, agent="ingenieur", ton="energique"):
        """Crée la voix à partir de la section [voix] des réglages.
        ton : [ingenieur] ton ; « calme » garde Julien posé, les autres le rendent plus vif.
        agent : « ingenieur » ou « strategie » (la même voix, avec une radio un peu plus propre)."""
        effet, son_radio = "0", "aucun"
        if EFFET_RADIO_ACTIF:
            effet, son_radio = v.get("effet_radio", "0"), v.get("son_radio", "f1")
            if agent == "strategie":
                effet = v.get("effet_strategie", "") or str(effet_strategie_auto(effet))
        return cls(v.get("choix", ""), v.get("vitesse", "+20%"), v.get("sortie", ""), effet,
                   son_radio, v.get("volume", "100"), ton)

    def moteurs(self):
        """Ordre des voix à essayer : la voix choisie, puis les secours. Une voix qui vient d'échouer
        deux fois de suite (ou qui est trop lente pour ce PC) est mise de côté quelques minutes."""
        if self.moteur == "windows":
            return ["windows"]
        maintenant = time.monotonic()
        en_ligne = [] if maintenant < getattr(self, "edge_en_pause_jusqua", 0) else ["edge"]
        kitten = [] if maintenant < getattr(self, "kitten_en_pause_jusqua", 0) else ["kitten"]
        if self.moteur == "edge":
            return en_ligne + kitten + ["windows"]
        return kitten + en_ligne + ["windows"]

    # ------------------------------------------------------------------ fabrication du son
    def synthetiser(self, texte):
        """Fabrique la phrase, applique l'effet radio, et renvoie un son prêt à jouer."""
        echantillons, sr = self.synthetiser_brut(texte)
        echantillons = resserrer(np.asarray(echantillons, dtype=np.float32), sr, texte)
        return self.preparer(echantillons, sr, effet=True)

    def synthetiser_brut(self, texte):
        """Renvoie (échantillons float mono, fréquence) avec la voix choisie (ou un secours)."""
        derniere_erreur = None
        for moteur in self.moteurs():
            try:
                if moteur == "edge":
                    mp3 = asyncio.run(asyncio.wait_for(synthese_edge(texte, REMY, self.vitesse),
                                                       DELAI_EDGE_S))
                    son = self._decoder(mp3)
                    self.echecs_edge = 0
                elif moteur == "kitten":
                    if not kitten.disponible():
                        raise RuntimeError("fichiers de la voix Kitten absents")
                    debut = time.monotonic()
                    son = synthese_kitten(texte, getattr(self, "style", JULIEN), attente=ATTENTE_KITTEN_S if _kitten.get("modele") else CHARGEMENT_KITTEN_S)
                    self.echecs_kitten = 0
                    self._noter_vitesse_kitten(time.monotonic() - debut, len(son[0]) / son[1])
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
                if moteur == "kitten" and not isinstance(err, KittenOccupee):
                    self.echecs_kitten += 1
                    if self.echecs_kitten >= 2:
                        self.kitten_en_pause_jusqua = time.monotonic() + PAUSE_KITTEN_S
        raise RuntimeError(f"aucune voix disponible ({derniere_erreur})")

    def _noter_vitesse_kitten(self, duree_calcul, duree_son):
        """Kitten plus lente que la parole (PC chargé par le jeu) : trois fois de suite, on la met de côté."""
        if duree_calcul > max(LENTEUR_KITTEN * duree_son, 2.0):
            self.lenteurs_kitten += 1
            if self.lenteurs_kitten >= 3:
                self.lenteurs_kitten = 0
                self.kitten_en_pause_jusqua = time.monotonic() + PAUSE_KITTEN_S
        else:
            self.lenteurs_kitten = 0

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
            x = egaliser(x, self.frequence)
        donnees = (arrondir(x * self.volume) * 32767).astype(np.int16)
        noter_activite()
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
            noter_activite()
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
        reveiller = getattr(self.voix, "reveiller", None)
        if reveiller:
            reveiller()
        while True:
            phrase = self.phrases.get()
            if phrase is None or self.annule:
                self.sons.put(None)
                return
            for morceau in couper_longue(phrase):
                if self.annule:
                    break
                try:
                    self.sons.put(self.voix.synthetiser(morceau))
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
