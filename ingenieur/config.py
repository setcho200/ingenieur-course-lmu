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
    # choix_ingenieur / choix_strategie : la voix de chaque agent, choisie dans le menu unique des réglages
    # ("" = par défaut, "appli:<nom>" = voix préparée avec l'atelier, "kyutai:<nom>", "en_ligne:<voix>", "windows").
    # effet_strategie vide = 60 % de l'effet de l'ingénieur ; expressivite (Kyutai) : calme, normal ou vivant.
    "voix": {"choix_ingenieur": "", "choix_strategie": "", "effet_radio": "35", "son_radio": "f1", "volume": "100",
             "vitesse": "+20%", "vitesse_choisie": "non", "sortie": "", "effet_strategie": "",
             "expressivite": "normal"},
    # Agents IA : deux (ingénieur + stratège, chacun sa voix) ou ingenieur_seul
    "agents": {"mode": "deux"},
    # mode : abonnement (ton Claude Code connecté à ton abonnement) ou api (clé API, facturée à l'usage)
    "cerveau": {"mode": "abonnement", "modele": "claude-haiku-5-5", "effort": "low", "cle_api": ""},
    # seuil_pluie_pct : humidité moyenne de la piste (%) à partir de laquelle les pneus pluie sont plus rapides
    # source : simulation (fausse course), lmu (le vrai jeu) ou rejeu (une course enregistrée, fichier dans rejeu)
    # boite_noire : oui = chaque session du vrai jeu est enregistrée en entier dans le dossier boite_noire des
    # réglages (telemetrie/boite_noire.py ; 2 Go au plus, les plus vieilles sont effacées)
    "telemetrie": {"source": "simulation", "seuil_pluie_pct": "5", "boite_noire": "oui", "rejeu": ""},
    # Analyse continue de la télémétrie par Claude : arret, eco, normal ou intense (voir ingenieur/veille.py).
    # modele vide = le même que pour les questions.
    "veille": {"niveau": "arret", "modele": ""},
    # Annonces spontanées de l'ingénieur : aucune, critiques (défaut : alertes et « box », rien d'autre),
    # importantes ou toutes. choix = 2 : réglage fait depuis que « critiques » est le défaut (V0.10)
    # max_par_tour : annonces spontanées par tour au plus ; espace_s : secondes entre deux (sauf urgences)
    # ligne_droite : oui = attendre une ligne droite pour parler (sauf urgence) ; non = tout de suite
    "annonces": {"niveau": "critiques", "choix": "2", "max_par_tour": "4", "espace_s": "15", "ligne_droite": "non"},
    # Personnalité de l'ingénieur : style court / normal / detaille ; ton calme / motivant / direct
    "ingenieur": {"prenom": "", "style": "normal", "ton": "calme", "pression": "kPa"},
    # mode_bouton : maintenir (parler tant qu'on appuie) ou bascule (un appui ouvre, un appui ferme)
    # bouton_strategie : 2e bouton pour parler directement au stratège (-1 = aucun, routage automatique)
    "radio": {"mode_bouton": "maintenir", "auto": "non", "manette_strategie": "", "bouton_strategie": "-1"},
    "interface": {"taille": "1.0"},
    # Mémoire longue (telemetrie/memoire_longue.py) : ce que l'ingénieur retient d'une session à l'autre.
    # actif : oui / non. dossier_resultats : dossier des fichiers de résultats de LMU
    # (…\Le Mans Ultimate\UserData\Log\Results) ; vide = trouvé tout seul via Steam.
    # apprentissage : garder la radio sur le PC et la relire après la session pour retenir tes préférences
    # (ingenieur/apprentissage.py ; un appel à l'IA par session).
    "memoire": {"actif": "oui", "dossier_resultats": "", "apprentissage": "oui"},
    # recolte : préparer, sur ce PC seulement, les données qui serviront un jour à améliorer l'IA (ingenieur/recolte.py)
    "donnees": {"recolte": "oui"},
}


def dossier():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
        return base / "IngenieurCourseIA"
    return Path.home() / ".config" / "ingenieur-course-ia"


FICHIER = dossier() / "config.ini"


def _lire_fichier():
    """Le contenu de config.ini. Fichier abîmé (coupure de courant, modification à la main) : il est mis de côté
    dans config_abime.ini et l'application s'ouvre avec les réglages par défaut, au lieu de ne plus s'ouvrir."""
    lu = configparser.ConfigParser(interpolation=None)
    try:
        lu.read(FICHIER, encoding="utf-8-sig")  # -sig : le Bloc-notes ajoute parfois une marque au début
        return lu
    except (configparser.Error, UnicodeDecodeError):
        os.replace(FICHIER, FICHIER.with_name("config_abime.ini"))
        return configparser.ConfigParser(interpolation=None)


def charger():
    config = configparser.ConfigParser(interpolation=None)
    config.read_dict(DEFAUTS)
    if FICHIER.exists():
        lu = _lire_fichier()
        config.read_dict(lu)
        # Réglages d'une ancienne version : on garde la clé API si elle était utilisée.
        if lu.has_section("cerveau") and not lu.has_option("cerveau", "mode") and lu.get("cerveau", "cle_api", fallback=""):
            config.set("cerveau", "mode", "api")
        # V0.6.1 : voix plus rapide par défaut (+20 %), sauf si le pilote a choisi lui-même sa vitesse.
        if lu.get("voix", "vitesse", fallback="") == "+10%" and lu.get("voix", "vitesse_choisie", fallback="non") != "oui":
            config.set("voix", "vitesse", "+20%")
        # V0.10 : dix annonces par tour, c'était trop. 10 était la valeur par défaut, jamais proposée à l'écran.
        if lu.get("annonces", "max_par_tour", fallback="") == "10" and not lu.has_option("annonces", "espace_s"):
            config.set("annonces", "max_par_tour", DEFAUTS["annonces"]["max_par_tour"])
        # V0.10 : il ne parle plus de lui-même que pour les alertes et « box ». « importantes » était l'ancien défaut,
        # écrit dans tous les fichiers : on ne peut pas savoir s'il avait été choisi.
        if lu.get("annonces", "niveau", fallback="") == "importantes" and not lu.has_option("annonces", "choix"):
            config.set("annonces", "niveau", DEFAUTS["annonces"]["niveau"])
        migrer_voix(lu, config)
    return config


VOIX_CATALOGUE_KYUTAI = {"marius", "jean", "paul", "charles", "javert", "michael", "estelle", "fantine", "alba"}


def migrer_voix(lu, config):
    """V0.9.1 : un seul choix de voix par agent. On reprend ce qui avait été choisi avec l'ancien écran."""
    if not lu.has_section("voix"):
        return
    for agent, ancienne in (("ingenieur", "voix_kyutai"), ("strategie", "voix_kyutai_strategie")):
        cle = f"choix_{agent}"
        if lu.has_option("voix", cle):
            continue
        valeur = lu.get("voix", ancienne, fallback="").strip()
        if lu.get("voix", "moteur", fallback="") == "windows":
            code = "windows"
        elif valeur.endswith(".safetensors"):
            code = "appli:" + Path(valeur.replace("\\", "/")).stem
        elif valeur in VOIX_CATALOGUE_KYUTAI:
            code = "kyutai:" + valeur
        else:
            code = ""  # ancienne « ma voix » enregistrée dans l'appli, Voxtral, Supertonic, Piper : voix par défaut
        config.set("voix", cle, code)
    for vieille in ("moteur", "voix_edge", "voix_piper", "voix_super", "voix_strategie", "voix_super_strategie",
                    "voix_piper_strategie", "voix_kyutai", "voix_kyutai_strategie", "voix_voxtral",
                    "voix_voxtral_strategie", "voix_kyutai_urgente", "jeton_hf"):
        config.remove_option("voix", vieille)


def enregistrer(config):
    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    # Écrit à côté puis remplacé d'un coup : un plantage en pleine écriture ne perd pas les réglages.
    provisoire = FICHIER.with_name("config.ini.tmp")
    with open(provisoire, "w", encoding="utf-8") as f:
        f.write("; Réglages de l'ingénieur de course IA (modifiés par l'application).\n")
        config.write(f)
    os.replace(provisoire, FICHIER)


def modifier(section, cle, valeur):
    config = charger()
    config.set(section, cle, str(valeur))
    enregistrer(config)
    return config
