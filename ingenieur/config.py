"""Réglages de l'application, enregistrés dans un fichier config.ini propre à ton compte Windows.

Emplacement : %APPDATA%\\IngenieurCourseIA\\config.ini (jamais dans le dossier du projet,
pour que ta clé API ne finisse pas sur GitHub par erreur).
"""

import configparser
import os
import sys
from pathlib import Path

DEFAUTS = {
    # appareil : vide = n'importe quel volant ou boîtier (détection automatique) ; marque : pour l'aide aux pilotes
    "volant": {"manette": "", "bouton": "-1", "appareil": "", "marque": ""},
    "micro": {"appareil": ""},
    "ecoute": {"modele": "small", "materiel": "cpu"},
    # moteur : auto (Kyutai, puis Supertonic, Piper hors ligne, sinon Windows ; voix_kyutai vide = voix livrée avec
    # l'appli, sinon Marius), voxtral (en ligne, au choix seulement),
    # voxtral, kyutai, supertonic, piper, windows (edge = ancienne voix Microsoft, seulement si choisie exprès). expressivite (voix Kyutai) : calme, normal ou vivant
    "voix": {"moteur": "auto", "voix_edge": "fr-FR-RemyMultilingualNeural", "voix_piper": "fr_FR-siwis-medium",
             "voix_super": "M1", "effet_radio": "35", "son_radio": "f1", "volume": "100",
             "vitesse": "+20%", "vitesse_choisie": "non", "sortie": "",
             # voix du stratège (vide = Vivienne / Femme 1 / Tom) ; effet_strategie vide = 60 % de l'effet de l'ingénieur
             "voix_strategie": "", "voix_super_strategie": "", "voix_piper_strategie": "", "effet_strategie": "",
             # voix Kyutai (la plus réaliste, hors ligne) : voix_kyutai_strategie vide = Estelle
             "voix_kyutai": "", "voix_kyutai_strategie": "", "expressivite": "normal",
             # voix Voxtral (Mistral, en ligne ; clé = [cerveau] cle_mistral) : Camille pour l'ingénieur, Marie pour le stratège
             "voix_voxtral": "voice_3141", "voix_voxtral_strategie": "voice_592",
             # « ma voix » (Kyutai, clonée d'un enregistrement) : voix_kyutai = chemin du wav calme,
             # voix_kyutai_urgente = wav au ton urgent (drapeaux, box...) ; jeton_hf = jeton Hugging Face (gratuit)
             "voix_kyutai_urgente": "", "jeton_hf": ""},
    # Agents IA : deux (ingénieur + stratège, chacun sa voix) ou ingenieur_seul
    "agents": {"mode": "deux"},
    # mode : abonnement (ton Claude Code connecté à ton abonnement) ou api (clé API, facturée à l'usage)
    "cerveau": {"mode": "abonnement", "modele": "claude-haiku-5-5", "effort": "low", "cle_api": ""},
    # seuil_pluie_pct : humidité moyenne de la piste (%) à partir de laquelle les pneus pluie sont plus rapides
    "telemetrie": {"source": "simulation", "seuil_pluie_pct": "5"},
    # Analyse continue de la télémétrie par Claude : arret, eco, normal ou intense (voir ingenieur/veille.py).
    # modele vide = le même que pour les questions.
    "veille": {"niveau": "arret", "modele": ""},
    # Annonces spontanées de l'ingénieur : aucune, critiques, importantes (conseillé) ou toutes
    # max_par_tour : annonces spontanées par tour au plus (sauf urgences)
    # ligne_droite : oui = attendre une ligne droite pour parler (sauf urgence) ; non = tout de suite
    "annonces": {"niveau": "importantes", "max_par_tour": "10", "ligne_droite": "non"},
    # Personnalité de l'ingénieur : style court / normal / detaille ; ton calme / motivant / direct
    "ingenieur": {"prenom": "", "style": "normal", "ton": "calme", "pression": "kPa"},
    # mode_bouton : maintenir (parler tant qu'on appuie) ou bascule (un appui ouvre, un appui ferme)
    # bouton_strategie : 2e bouton pour parler directement au stratège (-1 = aucun, routage automatique)
    "radio": {"mode_bouton": "maintenir", "auto": "non", "manette_strategie": "", "bouton_strategie": "-1"},
    "interface": {"taille": "1.0"},
    # Mémoire longue (telemetrie/memoire_longue.py) : ce que l'ingénieur retient d'une session à l'autre.
    # actif : oui / non. dossier_resultats : dossier des fichiers de résultats de LMU
    # (…\Le Mans Ultimate\UserData\Log\Results) ; vide = trouvé tout seul via Steam.
    "memoire": {"actif": "oui", "dossier_resultats": ""},
}


def dossier():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
        return base / "IngenieurCourseIA"
    return Path.home() / ".config" / "ingenieur-course-ia"


FICHIER = dossier() / "config.ini"


def charger():
    config = configparser.ConfigParser(interpolation=None)
    config.read_dict(DEFAUTS)
    if FICHIER.exists():
        lu = configparser.ConfigParser(interpolation=None)
        lu.read(FICHIER, encoding="utf-8")
        config.read(FICHIER, encoding="utf-8")
        # Réglages d'une ancienne version : on garde la clé API si elle était utilisée.
        if lu.has_section("cerveau") and not lu.has_option("cerveau", "mode") and lu.get("cerveau", "cle_api", fallback=""):
            config.set("cerveau", "mode", "api")
        # V0.6.1 : voix plus rapide par défaut (+20 %), sauf si le pilote a choisi lui-même sa vitesse.
        if lu.get("voix", "vitesse", fallback="") == "+10%" and lu.get("voix", "vitesse_choisie", fallback="non") != "oui":
            config.set("voix", "vitesse", "+20%")
        if lu.get("voix", "moteur", fallback="") == "edge":
            config.set("voix", "moteur", "auto")
    return config


def enregistrer(config):
    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    with open(FICHIER, "w", encoding="utf-8") as f:
        f.write("; Réglages de l'ingénieur de course IA (modifiés par l'application).\n")
        config.write(f)


def modifier(section, cle, valeur):
    config = charger()
    config.set(section, cle, str(valeur))
    enregistrer(config)
    return config
