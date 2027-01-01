"""La fenêtre de l'appli : une page web (dossier fenetre/) affichée dans une vraie fenêtre Windows.

Tout ce qui réfléchit reste en Python. La page ne fait que dessiner : plusieurs fois par seconde, elle demande
Pont.etat() et affiche ce qu'elle reçoit ; ses boutons appellent Pont.agir(), Pont.parler()...

- Avant de rouler : cinq lampes (Claude, le jeu, le micro, la voix, le volant). Une lampe éteinte = une chose à
  faire, et la page ne montre que la première.
- En course, le pilote n'a que la voix : aucun écran n'est fait pour lui. Ce qu'elle dit s'affiche en haut d'En direct,
  pour l'équipier qui regarde.
- Dès que le jeu répond, la session est suivie et gardée toute seule (sans micro, sans IA) : il suffit de laisser
  l'appli ouverte pendant les essais pour que la course en profite (telemetrie/acquis.py).
- Endurance : trois tableaux de bord (Préparer, En direct, Revoir), chiffres calculés par ingenieur/tableau.py,
  et un assistant par page (ingenieur/assistant.py).
- Tous les réglages sont sur une page (Réglages) ; au premier lancement, la page Départ les fait passer un par un.
"""

import json
import os
import re
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

import edition
from ingenieur import affichage, assistant, config, diagnostic, dossier, envoi, miseajour, recolte, tableau
from ingenieur.carnet import Carnet, quelle_ia
from ingenieur.manettes import CLAVIER, MARQUES
from telemetrie import stock_pneus
from telemetrie.archive import DOSSIER, Archives
from telemetrie.courbes import Courbes
from telemetrie.autodiagnostic import Autodiagnostic
from telemetrie.circuits import identifiant

ORDRE = ("claude", "jeu", "micro", "voix", "volant")
NOMS = {"claude": "Claude", "jeu": "Le jeu", "micro": "Ton micro", "voix": "Sa voix", "volant": "Ton volant"}
PAR_DEFAUT = "Par défaut de Windows"
SUIVI_CONNEXION_S = 180    # après « Se connecter », on revérifie pendant 3 minutes
CONFIRMER_S = 15           # « Effacer ces données » demande un deuxième clic, dans ce délai
CAPTURE_S = 15             # temps laissé pour appuyer sur le bouton du volant
GENRES_REPONSE = {"inge": "Ingénieur", "annonce": "Ingénieur", "strategie": "Stratège", "annonce_strategie": "Stratège"}

REGLAGES = (  # (carte de la page Réglages, nom affiché, section, clé, [(valeur, libellé), ...], précision)
    ("volant", "Façon de parler", "radio", "mode_bouton",
     [("maintenir", "Maintenir pour parler"), ("bascule", "Un appui ouvre, un appui ferme")], ""),
    ("micro", "Précision de l'écoute", "ecoute", "modele",
     [("tiny", "Minimale (75 Mo)"), ("base", "Rapide (145 Mo)"), ("small", "Conseillée (480 Mo)"),
      ("medium", "Maximale (1,5 Go)")], "Si la compréhension est lente, prends « Rapide »."),
    ("micro", "Calculée par", "ecoute", "materiel",
     [("cpu", "Le processeur (conseillé)"), ("cuda", "La carte graphique NVIDIA")],
     "La carte graphique est plus rapide, mais le jeu s'en sert déjà."),
    ("voix", "Son ton", "ingenieur", "ton", [("energique", "Énergique"), ("calme", "Calme"), ("direct", "Direct")], ""),
    ("voix", "Volume de la voix", "voix", "volume", [(str(v), f"{v} %") for v in (60, 80, 100, 120, 150)], ""),
    ("voix", "Effet radio", "voix", "effet_radio",
     [("0", "Voix propre"), ("35", "Léger"), ("60", "Radio"), ("80", "Radio franche")], ""),
    ("ingenieur", "Longueur des réponses", "ingenieur", "style",
     [("court", "Très courtes"), ("normal", "Normales"), ("detaille", "Détaillées")], ""),
    ("ingenieur", "Il parle de lui-même", "annonces", "niveau",
     [("aucune", "Jamais"), ("critiques", "Alertes et « box » seulement"), ("importantes", "Quand ça compte"),
      ("toutes", "Souvent")], ""),
    ("ingenieur", "Qui te répond", "agents", "mode",
     [("deux", "L'ingénieur et le stratège"), ("ingenieur_seul", "L'ingénieur seul")],
     "À deux, ta question va toute seule au bon."),
    ("ingenieur", "Pressions des pneus", "ingenieur", "pression", [("kPa", "kPa"), ("psi", "psi"), ("bar", "bar")], ""),
    ("ingenieur", "Analyse continue par l'IA", "veille", "niveau",
     [("arret", "Arrêt"), ("eco", "Éco"), ("normal", "Normale"), ("intense", "Intense")], ""),
    ("appli", "Taille de l'affichage", "interface", "taille",
     [("0.92", "Compact"), ("1.0", "Normal"), ("1.12", "Grand")], ""),
    ("appli", "Radio à l'ouverture", "radio", "auto",
     [("non", "Je la lance moi-même"), ("oui", "Dès que tout est prêt")], ""),
)
CARTES = ("claude", "volant", "micro", "voix", "jeu", "ingenieur", "appli")     # l'ordre de la page Réglages
BOUTONS = {  # ce qu'on peut lier : (nom affiché, section et clé de l'appareil, du bouton et de la touche)
    "radio": ("Parler à l'ingénieur", ("volant", "manette"), ("volant", "bouton"), ("volant", "touche")),
    "strategie": ("Parler au stratège", ("radio", "manette_strategie"), ("radio", "bouton_strategie"),
                  ("radio", "touche_strategie")),
}
QUESTION_TEST = "Combien de tours je peux encore faire avec mon essence ?"

GARDER = ("Garder mes données pour améliorer l'appli", [("oui", "Oui, sur ce PC seulement"), ("non", "Non")])


def dossier_page():
    """Le dossier fenetre/ : à côté du code, ou dans l'application fabriquée par PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "fenetre"


def sans_details(texte):
    """« Dans deux tours.   [Claude 0.8 s, voix 1.2 s] » -> « Dans deux tours. »"""
    return re.sub(r"\s{2,}\[[^\[\]]*\]\s*$", "", texte).strip()


def disposition_valide(tuiles):
    """Un fichier abîmé ou modifié à la main ne doit pas casser la page : elle reprend alors sa disposition d'origine."""
    return isinstance(tuiles, dict) and all(
        isinstance(t, dict) and all(type(t.get(c)) is int and 0 <= t[c] <= 2000 for c in "xywh")
        and t["w"] >= 1 and t["h"] >= 1 and t["x"] + t["w"] <= 24 for t in tuiles.values())


def dashboards_valides(liste):
    """Les dashboards créés par l'utilisateur : [{id: "d123", nom, page}]."""
    return isinstance(liste, list) and all(
        isinstance(d, dict) and re.fullmatch(r"d\d+", str(d.get("id"))) and isinstance(d.get("nom"), str)
        and 0 < len(d["nom"]) <= 40 and d.get("page") in assistant.PAGES for d in liste)


class Pont:
    """Ce que la page peut demander. Les noms qui commencent par _ sont invisibles pour la page."""

    def __init__(self, version="", manettes=None):
        self._version = version
        self._cfg = config.charger()
        self._verrou = threading.RLock()
        self._occupe = set()
        self._radio = None
        self._etat_radio = "arret"
        self._niveau = 0.0
        self._question = self._reponse = self._qui = ""
        self._reponse_finie = True
        self._erreur = ""
        self._journal = []
        self._capture = 0.0
        self._capture_pour = "radio"    # le bouton en train d'être choisi (BOUTONS)
        self._auto_fait = False         # radio lancée toute seule à l'ouverture : une fois par ouverture
        self._effacer_jusqua = 0.0
        self._connexion_jusqua = 0.0
        self._micros, self._sorties = [], []
        self._modele_teste = None
        self._ferme = threading.Event()
        self._suivi_seul = None         # course suivie sans la voix (l'équipe au muret)
        self._suivi_refuse = False      # il a arrêté l'enregistrement : on ne le relance pas tout seul
        self._prepa = None              # (circuit, texte) : la course préparée, telle que la page la calcule, pour la voix
        self._essais = None             # ce que la session en cours a déjà rangé, pour l'accueil
        self._lu = ""                   # repère du dernier tour rangé
        self._cerveau = None            # IA de l'assistant écrit, ouverte à la première question
        self._cerveau_cfg = None
        self._demande = {}              # {id, page, texte, action, fini, erreur}
        self._archives = Archives(config.dossier() / DOSSIER, simulees=False)
        self._courbes = Courbes(config.dossier() / "boite_noire")
        self._session_vue = None        # dernière session ouverte sur Revoir, pour l'assistant
        self._diag = diagnostic.DiagnosticLMU()
        self._carnet = None             # tout ce que l'appli calcule et répond (ingenieur/carnet.py)
        self._export = None             # dossier à télécharger : {"etat": encours / pret / rate, "texte", "chemin"}
        self._menage = False            # « Nettoyer mes données » attend sa confirmation
        self._maj = miseajour.MiseAJour(version, lambda: self._radio is not None)
        self._a_installer = None        # la mise à jour à lancer une fois la fenêtre fermée
        self._quitter = lambda: None    # ferme la fenêtre (lancer)
        self._controle = None           # autodiagnostic de la télémétrie, en cours ou terminé
        self._lampes = {c: {"ok": False, "attente": True, "texte": "Je vérifie..."} for c in ORDRE}
        if manettes is None:
            from ingenieur.manettes import surveillance
            manettes = surveillance()
        self._manettes = manettes
        self._plans_donnes = {}         # les plannings de l'équipe tels que la page les a reçus
        self._essais_partages = {}
        self._question_radio = ""
        self._voix_quand = 0.0
        self._contexte_partage = (-1e9, "")
        self._ia_verrou = threading.Lock()
        self._cerveaux_radio = {}       # PC central : l'IA qui répond aux questions de radio des équipiers
        url, cle = (os.environ.get("INGENIEUR_" + x) or getattr(edition, x, "") for x in ("SERVICE_URL", "SERVICE_CLE"))
        self._ligne = None              # l'équipe en ligne (ingenieur/equipe.py) ; None = service pas encore réglé
        if url and cle:
            from ingenieur.equipe import Equipe
            self._ligne = Equipe(config.dossier() / "equipe.json", url, cle, self._conduire, self._question_acceptee)

    def _demarrer(self):
        """Vérifications de départ, puis petit contrôle régulier (jeu lancé, volant branché, chiffres)."""
        self._verifier_tout()
        self._recolter()
        self._ouvrir_carnet()
        threading.Thread(target=self._boucle, daemon=True, name="fenetre").start()
        if self._ligne:
            self._ligne.demarrer()
        self._maj.demarrer()

    # ------------------------------------------------------------------ appelé par la page
    def etat(self):
        with self._verrou:
            radio = self._radio
            return {
                "version": self._version,
                "lampes": [{"cle": c, "nom": self._nom_ia() if c == "claude" else NOMS[c], **self._lampes[c]}
                           for c in ORDRE],
                "manque": self._manque(),
                "radio": self._etat_radio if radio else "arret",
                "question": self._question, "reponse": self._reponse, "qui": self._qui,
                "erreur": self._erreur, "niveau": round(min(1.0, self._niveau * 2), 2),
                "lignes": len(self._journal),
                "capture": self._capture_pour if self._capture > time.monotonic() else "",
                "appui": {quoi: self._appuye(quoi) for quoi in BOUTONS},
                "regle": self._cfg.get("interface", "regle") == "oui",
                "taille": self._cfg.get("interface", "taille"),
                "suivi": self._suivi() is not None,
                "essais": self._essais, "lu": self._lu,
                "demande": dict(self._demande) if self._demande else None,
                "controle": self._controle.bilan() if self._controle else None,
                "equipe": self._etat_equipe(),
                "export": self._export["etat"] if self._export else None,
                "maj": self._maj.etat(),
            }

    def journal(self):
        with self._verrou:
            return list(self._journal)

    def panneau(self, cle):
        """Contenu du panneau ouvert en touchant une lampe : un texte, des menus, des boutons."""
        if cle in ("ingenieur", "appli"):
            return self._panneau_general(cle)
        if cle == "donnees":
            return self._panneau_donnees()
        lampe = self._lampes.get(cle)
        if lampe is None:
            return None
        p = {"titre": NOMS[cle], "texte": lampe["texte"], "menus": [], "boutons": []}
        if cle == "claude":
            self._panneau_ia(p)
        elif cle == "jeu":
            en_cours = self._controle and self._controle.bilan()["en_cours"]
            p["boutons"] = [["lancer_jeu", "Lancer le jeu"], ["ne_plus_controler", "Arrêter la vérification"] if en_cours
                            else ["controler", "Vérifier la télémétrie"]]
            p["aide_titre"] = "Le jeu n'envoie rien ?"
            p["aide"] = diagnostic.AIDE_LMU
        elif cle == "micro":
            p["menus"] = [["micro", "Micro", self._trouver(self._cfg["micro"]["appareil"], self._micros),
                           [["", PAR_DEFAUT]] + [[n, n] for n in self._micros]]]
            p["boutons"] = [["tester_micro", "Tester"], ["verifier", "Chercher à nouveau"]]
            if not self._modele_present():
                p["boutons"].insert(0, ["telecharger", "Télécharger l'écoute"])
        elif cle == "voix":
            from ingenieur.voix import MENU
            p["menus"] = [["voix", "Sa voix", self._cfg.get("voix", "choix"), [[code, nom] for nom, code in MENU.items()]],
                          ["sortie", "Où l'entendre", self._trouver(self._cfg["voix"]["sortie"], self._sorties),
                           [["", PAR_DEFAUT]] + [[n, n] for n in self._sorties]]]
            p["boutons"] = [["ecouter", "Écouter"]]
        elif cle == "volant":
            self._panneau_volant(p)
        p["menus"] += self._menus(cle)
        return p

    def reglages(self):
        """Toute la page Réglages : une carte par sujet, avec son état."""
        cartes = []
        for cle in CARTES:
            lampe = self._lampes.get(cle)
            cartes.append({"cle": cle, "ok": lampe is None or lampe["ok"], "attente": bool(lampe and lampe["attente"]),
                           "lampe": lampe is not None, **self.panneau(cle)})
        return cartes

    def recu(self):
        """Ce que l'ingénieur reçoit du jeu avant de répondre : [{titre, lignes, alerte}], ou None si rien n'est suivi."""
        suivi = self._suivi()
        if suivi is None:
            return None
        from telemetrie.themes import resume_affichage
        return resume_affichage(suivi)

    def _menus(self, carte):
        menus = []
        for c, nom, section, cle, choix, precision in REGLAGES:
            if c != carte:
                continue
            valeur = self._cfg.get(section, cle)
            if valeur not in [v for v, _ in choix]:  # réglage fait à la main dans config.ini
                choix = choix + [(valeur, f"{valeur} (réglé à la main)")]
            if cle == "niveau" and section == "veille":
                from ingenieur import veille
                precision = veille.estimation(valeur)["texte"]
            menus.append([f"{section}.{cle}", nom, valeur, [list(x) for x in choix], precision])
        return menus

    def _liaison(self, quoi):
        """(appareil, bouton, nom affiché) du bouton choisi, ou (None, -1, "")."""
        c, (_, appareil, bouton, touche) = self._cfg, BOUTONS[quoi]
        try:
            b = c.getint(*bouton)
        except ValueError:
            b = -1
        if b < 0:
            return None, -1, ""
        nom = c.get(*appareil)
        return nom, b, f"Touche {c.get(*touche) or b}" if nom == CLAVIER else f"{nom}, bouton {b + 1}"

    def _appuye(self, quoi):
        nom, b, _ = self._liaison(quoi)
        return nom is not None and self._manettes.est_appuye(nom, b)

    def _panneau_volant(self, p):
        c = self._cfg
        p["titre"] = "Tes touches"
        p["liaisons"] = [[quoi, BOUTONS[quoi][0], self._liaison(quoi)[2], "" if quoi == "radio" else "Facultatif"] for quoi in BOUTONS]
        appareils = self._manettes.appareils()
        if appareils:
            choisi = c.get("volant", "appareil")
            liste = [["", "N'importe lequel"]] + [[a["nom"], f"{a['marque']}, {a['nom']}"] for a in appareils]
            if choisi and choisi not in [x for x, _ in liste]:
                liste.append([choisi, f"{choisi} (débranché)"])
            p["menus"].append(["appareil", "Appareil à écouter", choisi, liste])
        else:           # Windows ne voit aucun volant : sa marque dit quel logiciel installer
            marque = c.get("volant", "marque")
            fiches = {f[0]: f for f in MARQUES if f[3] != "aucun"}
            p["menus"].append(["marque", "Marque de ton volant", marque if marque in fiches else "",
                               [["", "À choisir"]] + [[m, m] for m in fiches]])
            if marque in fiches:
                p["boutons"].append(["logiciel_volant", f"Télécharger {fiches[marque][3]}"])
                p["texte"] += f" Installe {fiches[marque][3]}, puis branche ton volant."

    def _nom_ia(self):
        from ingenieur.fournisseurs import nom_court
        return nom_court(self._cfg)

    def _panneau_ia(self, p):
        """Choisir son IA et s'y connecter sans quitter la fenêtre : abonnement (Claude Code, Codex) ou clé API."""
        from ingenieur import fournisseurs as F
        cfg = self._cfg
        f = F.fournisseur_choisi(cfg)
        mode, infos = F.mode_choisi(cfg, f), F.FOURNISSEURS[f]
        p["titre"] = f"Ton IA : {self._nom_ia()}"
        p["menus"] = [["ia", "Quelle IA ?", f, [[x, F.FOURNISSEURS[x]["nom"]] for x in F.ORDRE]]]
        if infos["abonnement"]:
            p["menus"].append(["mode_ia", "Comment ?", mode, [
                ["abonnement", f"Mon abonnement (via {infos['abonnement']})"], ["api", "Une clé API (payée à l'usage)"]]])
        choix = F.modeles_choix(cfg, f, mode)
        if choix:
            actuel = cfg.get("cerveau", F.cle_reglage_modele(f, mode), fallback="")
            if f != "openai" or mode != "abonnement":
                actuel = actuel or F.modele(cfg, f)
            p["menus"].append(["modele_ia", "Modèle", actuel, [list(c) for c in choix]])
        if mode == "api":
            cle_api = F.cle(cfg, f)
            p["champs"] = [["cle_ia", "Ta clé API",
                            f"Clé enregistrée (…{cle_api[-4:]}). Colle une autre clé pour la changer."
                            if cle_api else "Colle ta clé ici", "Enregistrer"]]
            p["boutons"] = [["page_cle", "Créer une clé gratuite" if f == "gemini" else "Créer une clé"],
                            ["verifier", "Vérifier"]]
        else:
            installe = self._module_abonnement()[1]()
            p["boutons"] = [["connecter", "Se connecter" if installe else f"Installer {infos['abonnement']}"],
                            ["verifier", "Vérifier"]]
        if f != "claude" and mode == "api":
            p["boutons"].append(["lister_modeles", "Actualiser les modèles"])
        p["boutons"].append(["tester_ia", "Poser une question test"])
        p["aide_titre"], p["aide"] = "Comment faire ?", F.aide(f, mode)

    def _changer_ia(self, action, valeur):
        from ingenieur import fournisseurs as F
        f = F.fournisseur_choisi(self._cfg)
        if action == "ia":
            if valeur not in F.FOURNISSEURS:
                return "IA inconnue."
            self._modifier("cerveau", "fournisseur", valeur)
        elif action == "mode_ia":
            if valeur not in ("abonnement", "api") or not F.FOURNISSEURS[f]["abonnement"]:
                return "Choix impossible pour cette IA."
            self._modifier("cerveau", "mode" if f == "claude" else f"mode_{f}", valeur)
        elif action == "modele_ia":
            mode = F.mode_choisi(self._cfg, f)
            if valeur not in [m for m, _ in F.modeles_choix(self._cfg, f, mode)]:
                return "Modèle inconnu."
            self._modifier("cerveau", F.cle_reglage_modele(f, mode), valeur)
        elif action == "cle_ia":
            cle_api = re.sub(r"\s+", "", str(valeur or ""))
            if not 10 <= len(cle_api) <= 300 or not cle_api.isascii():
                return "Cette clé ne ressemble pas à une clé API : copie-la en entier."
            self._modifier("cerveau", F.cle_reglage_cle(f), cle_api)
        elif action == "page_cle":
            page = F.FOURNISSEURS[f].get("page_cle")
            if page:
                webbrowser.open(page)
            return None
        self._connexion_jusqua = 0.0
        self._verifier_claude()
        return None

    def agir(self, cle, action, valeur=None):
        """Un bouton ou un menu d'un panneau. Renvoie un message d'erreur, ou None."""
        self._erreur = ""
        try:
            return self._agir(cle, action, valeur)
        except Exception as err:
            traceback.print_exc()
            return str(err)

    def rouler(self):
        """Démarre la radio (le moteur, inchangé)."""
        with self._verrou:
            if self._radio:
                return
            from ingenieur.moteur import Radio
            self._cfg = config.charger()
            self._question = self._reponse = self._qui = self._erreur = ""
            self._etat_radio = "demarrage"
            radio = Radio(self._cfg, self._manettes, journal=self._ecrire, niveau=self._recevoir_niveau,
                          fin=self._radio_finie, etat=self._changer_etat)
            radio.au_fil_ecran = self._au_fil
            radio.suivi, self._suivi_seul = self._suivi_seul, None  # la voix reprend la course déjà suivie
            radio.version, radio.carnet = self._version, self._carnet
            if self._ligne:
                from ingenieur.equipe import CerveauEquipe
                radio.fabrique = lambda agent, creer: CerveauEquipe(self._ligne, agent, creer)
            self._radio = radio
        radio.start()

    def arreter(self):
        radio = self._radio
        if radio:
            radio.arreter()

    def parler(self, appuye):
        radio = self._radio
        if radio:
            (radio.appui_ecran.set if appuye else radio.appui_ecran.clear)()

    # ------------------------------------------------------------------ écrans d'endurance
    def suivre(self):
        """Suit la session sans la voix : les tours sont gardés et les tableaux marchent, même sans micro ni IA."""
        self._suivi_refuse = False

        def ouvrir():
            from ingenieur.sources import ouvrir_suivi
            return ouvrir_suivi(self._cfg["telemetrie"]["source"])

        def fin(suivi):
            if isinstance(suivi, Exception):
                self._erreur = f"Impossible de suivre la course : {suivi}"
                self._suivi_refuse = True      # sinon l'enregistrement automatique réessaierait toutes les 2 secondes
                return
            with self._verrou:
                if self._radio is None and self._suivi_seul is None and not self._ferme.is_set():
                    self._suivi_seul = suivi
                    return
            suivi.arreter()

        self._suivi_refuse = False
        if self._suivi() is None and self._radio is None:
            self._tache("suivi", ouvrir, fin)

    def ne_plus_suivre(self):
        self._suivi_refuse = True
        with self._verrou:
            suivi, self._suivi_seul = self._suivi_seul, None
        if suivi:
            suivi.arreter()

    def direct(self, endurance=True):
        """La course vue de mon PC si je conduis ; sinon celle que l'équipe m'envoie. Jamais un mélange des deux.
        endurance : False en mode Course, où le planning préparé pour ce circuit ne compte pas."""
        moi, l = self._mon_direct(endurance), self._ligne
        if l is None or not l.active():
            return moi
        conduit = self._je_conduis()
        recu = l.recu()
        if recu and (l.choix or not conduit and (recu["source"]["direct"] or moi is None)):
            return recu
        return moi and {**moi, "source": {"moi": True, "conduit": conduit, "direct": True}}

    def _je_conduis(self):
        suivi = self._suivi()
        if suivi is None or not suivi.pret():
            return False
        e = suivi.dernier
        return e["joueur"].get("au_volant", True) and (e.get("fige_depuis_s") or 0) < 10

    def _mon_direct(self, endurance=True):
        suivi = self._suivi()
        if suivi is None or not suivi.pret():
            return None
        with suivi._verrou:         # l'écran et les valeurs du jeu gardées à côté viennent de la même lecture
            d = tableau.direct(suivi, self._equipe(suivi) if endurance else None)
            if d:
                d.update(pression=self._cfg.get("ingenieur", "pression"), lu=affichage.lectures(suivi.dernier))
        if d and self._ligne and self._ligne.active():
            d["depart"] = time.time() - (d["ecoule_h"] or 0) * 3600
            d = tableau.raccorder(d, self._ligne.precedent())
        return d

    def affiche(self, page, dashboard, lu, tuiles):
        """Le texte que l'utilisateur a sous les yeux, gardé pour vérifier les tableaux (ingenieur/affichage.py)."""
        if self._carnet and page in affichage.PAGES and isinstance(tuiles, dict) and sum(len(str(t)) for t in tuiles.values()) < affichage.MAXI:
            self._carnet.noter("affiche", page=page, dashboard=dashboard, lu=lu, tuiles=tuiles)

    # ------------------------------------------------------------------ l'équipe en ligne
    def _etat_equipe(self):
        return {"pret": True, **self._ligne.etat()} if self._ligne else {"pret": False}

    def _conduire(self):
        """Ce que mon PC envoie à l'équipe, seulement si c'est moi qui conduis : mon tableau, la radio, le texte pour l'IA."""
        if not self._je_conduis():
            return None
        d, suivi = self._mon_direct(), self._suivi()
        if d is None or suivi is None:
            return None
        d.pop("lu", None)          # sert à vérifier MON écran : inutile à l'équipe
        t = time.monotonic()
        if t - self._contexte_partage[0] > 15:
            from ingenieur.contexte import construire_contexte
            self._contexte_partage = (t, construire_contexte(suivi, "", agent="strategie"))
        d["contexte"] = self._contexte_partage[1]
        with self._verrou:
            if self._radio and self._reponse and self._reponse_finie:
                d["voix"] = {"qui": self._qui, "question": self._question, "dit": self._reponse[:1000],
                             "age": round(t - self._voix_quand)}
        return d

    def equipe(self, action, valeur=None):
        """Un bouton de la page Équipe. Renvoie un message d'erreur, ou None."""
        from ingenieur.service import ErreurService
        l = self._ligne
        if l is None:
            return "Le service de l'équipe n'est pas encore réglé."
        actions = {
            "connecter": lambda: l.connecter(webbrowser.open), "deconnecter": l.deconnecter,
            "supprimer_compte": l.supprimer_compte, "creer": lambda: l.creer(valeur),
            "rejoindre": lambda: l.rejoindre(valeur), "ouvrir": lambda: l.ouvrir(valeur), "quitter": l.quitter,
            "central": lambda: l.devenir_central(valeur), "regarder": lambda: l.regarder(valeur),
            "salon": lambda: l.entrer(valeur),
            "accepter": lambda: l.traiter(valeur, True), "refuser": lambda: l.traiter(valeur, False),
            "inviter": lambda: self._inviter(valeur), "nommer": lambda: l.nommer(valeur), "compris": lambda: setattr(l, "erreur", "")}
        if action not in actions:
            return "Action inconnue."
        try:
            actions[action]()
        except ErreurService as err:
            return str(err)
        except Exception as err:
            traceback.print_exc()
            return f"Ça n'a pas marché : {err}"

    def _en_equipe(self):
        return self._ligne if self._ligne and self._ligne.active() else None

    def plans_locaux(self):
        """Les endurances restées sur ce PC : elles partent dans l'équipe quand on invite des pilotes."""
        return [p for p in self._lire("plannings.json", [])
                if isinstance(p, dict) and not p.get("solo") and re.fullmatch(r"p\d+", str(p.get("id")))]

    def _inviter(self, numero):
        """Le lien d'invitation d'une endurance : l'équipe est créée si je n'en ai pas, et l'endurance y est mise."""
        plan = next((p for p in self.plans() + self.plans_locaux() if p.get("id") == numero), {})
        if not self._ligne.active():
            self._ligne.creer(plan.get("nom") or "Mon équipe")
        if f"plan:{numero}" not in self._ligne.cles("plan"):
            self._partager_plan(numero)

    def _partager_plan(self, numero):
        plan = next((p for p in self._lire("plannings.json", []) if isinstance(p, dict) and p.get("id") == numero), None)
        if plan and self._ligne:
            self._ligne.ecrire(f"plan:{numero}", plan)
            self._ligne.version += 1

    def _partager_essais(self):
        """Mes essais (relais d'au moins trois tours propres) servent à la préparation de toute l'équipe."""
        l = self._en_equipe()
        if l is None or not l.charge:
            return
        archives = [(n, c) for n, c in self._archives.toutes() if not c.get("simulation")]
        for circuit in {tableau.cle_session(c) for _, c in archives if c.get("circuit")}:
            mes = [{**e, "id": f"{l.moi[:8]}/{e['id']}"} for e in tableau.essais(archives, circuit)[:12]]
            cle = f"essais:{l.moi[:8]}-{re.sub(r'[^A-Za-z0-9_-]', '_', circuit)[:30]}"
            if mes and self._essais_partages.get((l.salle_id, cle)) != mes:
                l.ecrire(cle, {"circuit": circuit, "essais": mes})
                self._essais_partages[l.salle_id, cle] = mes

    def _question_acceptee(self, q):
        """PC central : je viens d'accepter la question d'un équipier, je la pose à mon IA et je renvoie la réponse."""
        from ingenieur.cerveau import message_erreur
        m = re.match(r"\[radio:(\w+)\]\n", q.get("donnees") or "")

        donnees, debut = (q.get("donnees") or "")[m.end() if m else 0:], time.monotonic()

        def travail():
            with self._ia_verrou:
                if m:
                    from ingenieur.moteur import creer_ingenieur, mode_agents
                    agent = m[1] if mode_agents(self._cfg) == "deux" and m[1] in ("strategie", "ingenieur") else None
                    reglages = json.dumps(dict(self._cfg["cerveau"]))
                    if self._cerveaux_radio.get(agent, (None,))[0] != reglages:
                        self._cerveaux_radio[agent] = (reglages, creer_ingenieur(self._cfg, agent))
                    ia = self._cerveaux_radio[agent][1]
                else:
                    ia = self._ia()
                return ia.repondre(q["texte"], donnees, afficher=lambda *a, **k: None,
                                   au_fil=lambda x: None)

        def fin(r):
            texte = f"L'IA n'a pas répondu. {message_erreur(r)}" if isinstance(r, Exception) else r or "Pas de réponse."
            self._ligne.repondre(q["id"], texte)
            if self._carnet:
                self._carnet.noter("echange", ou="equipe", question=q["texte"], tableau=donnees, brut=texte, dit=texte,
                                   ia=quelle_ia(self._cfg), duree_s=round(time.monotonic() - debut, 1))

        self._tache(f"question-{q['id']}", travail, fin)

    def sessions(self):
        return tableau.liste_sessions(self._archives.toutes())

    def revoir(self, cle):
        self._session_vue = next((tableau.revoir(c) for n, c in self._archives.toutes() if n == cle), None)
        return self._session_vue

    def relief(self):
        """Le tracé et la vitesse du meilleur tour connu : la course en cours, sinon la dernière session enregistrée."""
        suivi = self._suivi()
        if suivi is not None and suivi.plan_circuit and suivi.vitesses_relais:
            return {"trace": suivi.plan_circuit, "v": min(suivi.vitesses_relais.values(), key=lambda x: x["temps"])["v"]}
        for _, c in self._archives.toutes():
            if c.get("trace") and c.get("vitesses"):
                return {"trace": c["trace"], "v": min(c["vitesses"].values(), key=lambda x: x["temps"])["v"]}
        return None

    def circuits(self):
        return tableau.liste_circuits(self._archives.toutes())

    def preparer(self, circuit, voiture=None):
        if circuit not in [c for c, _, _ in self.circuits()]:
            return None
        boites = self._courbes.boites()
        p = tableau.preparer(self._archives.toutes(), circuit, voiture or None, lambda c: self._courbes.dessinables(c, boites))
        l = self._en_equipe()
        if l:
            for cle in l.cles("essais"):
                d = l.lire(cle)
                if not cle.startswith(f"essais:{l.moi[:8]}-") and d.get("circuit") == circuit:
                    # Plusieurs PC peuvent avoir enregistré le même relais : il ne compte qu'une fois.
                    vus = {(e.get("pilote"), e.get("moyen"), len(e["l"])) for e in p["essais"]}
                    p["essais"] += [e for e in d["essais"] if (not voiture or e.get("voiture") == voiture)
                                    and (e.get("pilote"), e.get("moyen"), len(e["l"])) not in vus]
            p["essais"] = sorted(p["essais"], key=lambda e: e.get("date") or "", reverse=True)[:30]
        return {**p, "pneus": {"jeu": p["pneus_jeu"], "regle": stock_pneus.reglages(config.dossier()).get(circuit)}}

    def courbe(self, date, num):
        """La vitesse et le temps tout au long d'un de mes tours, à sa demande : {v, t}, ou None s'il n'en reste rien."""
        c = next((c for _, c in self._archives.toutes() if c.get("debut") == date), None)
        return c and self._courbes.tour(c, int(num))

    def preparation(self, circuit, texte):
        """Le plan de la course préparée, relu par la page à chaque tour : l'ingénieur le connaît à la radio pendant les essais."""
        self._prepa = (circuit, str(texte)[:20000]) if circuit and texte else None

    def plans(self):
        """Les plannings enregistrés, dans l'ordre où ils ont été créés. En équipe : ceux de l'équipe et mes courses solo,
        qui restent sur ce PC."""
        l = self._en_equipe()
        if l:
            p = sorted((l.lire(c) for c in l.cles("plan")), key=lambda x: str(x.get("id")))
            self._plans_donnes = {x["id"]: x for x in p}
            return sorted(json.loads(json.dumps(p)) + self._plans_solo(), key=lambda x: str(x.get("id")))
        p = self._lire("plannings.json", [])
        return p if isinstance(p, list) else []

    def _plans_solo(self):
        p = self._lire("plannings.json", [])
        return [x for x in p if isinstance(x, dict) and x.get("solo")] if isinstance(p, list) else []

    @staticmethod
    def _lire(nom, defaut):
        try:
            return json.loads((config.dossier() / nom).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return defaut

    def _ecrire_equipe(self, cle, contenu):
        """Une modification d'un document de l'équipe. Renvoie un message d'erreur, ou None."""
        from ingenieur.service import ErreurService
        try:
            self._ligne.ecrire(cle, contenu)
        except ErreurService as err:
            self._ligne.erreur = str(err)
            return str(err)

    def enregistrer_plans(self, plans):
        if not isinstance(plans, list):
            return "Plannings illisibles."
        if self._en_equipe():
            # Seulement ce que la page a changé : un planning ajouté entre-temps par un équipier ne doit pas disparaître.
            solo = [p for p in plans if p.get("solo")]
            if solo != self._plans_solo():      # les plannings pas encore partagés avec l'équipe restent à côté
                locaux = self._lire("plannings.json", [])
                self._ranger("plannings.json", [p for p in (locaux if isinstance(locaux, list) else [])
                                                if not (isinstance(p, dict) and p.get("solo"))] + solo)
            avant, nouveaux = self._plans_donnes, {p["id"]: p for p in plans if not p.get("solo") and re.fullmatch(r"p\d+", str(p.get("id")))}
            erreurs = [self._ecrire_equipe(f"plan:{n}", nouveaux.get(n)) for n in {**avant, **nouveaux}
                       if avant.get(n) != nouveaux.get(n)]
            retires = {n for n in avant if n not in nouveaux}
            if retires & {p["id"] for p in self.plans_locaux()}:      # supprimée ici : sa copie d'avant le partage ne doit pas revenir
                self._ranger("plannings.json", [p for p in self._lire("plannings.json", []) if p.get("id") not in retires])
            self._plans_donnes = json.loads(json.dumps(nouveaux))
            return next((e for e in erreurs if e), None)
        self._ranger("plannings.json", plans)

    def dispositions(self):
        """Les tuiles de chaque dashboard, telles que l'utilisateur les a placées : {dashboard: {tuile: {x, y, w, h, off}}}."""
        l = self._en_equipe()
        d = {c.partition(":")[2]: l.lire(c) for c in l.cles("tuiles")} if l else self._lire("tuiles.json", {})
        connus = {*assistant.PAGES, *(x["id"] for x in self.dashboards())}
        d = {p: t for p, t in d.items() if p in connus and disposition_valide(t)} if isinstance(d, dict) else {}
        return {**{x["id"]: {} for x in self.dashboards()}, **d}

    def dashboards(self):
        l = self._en_equipe()
        d = l.lire("dashboards", []) if l else self._lire("dashboards.json", [])
        return d if dashboards_valides(d) else []

    def enregistrer_dashboards(self, liste):
        if not dashboards_valides(liste):
            return "Dashboards illisibles."
        if self._en_equipe():
            return self._ecrire_equipe("dashboards", liste)
        self._ranger("dashboards.json", liste)

    def enregistrer_disposition(self, page, tuiles):
        """tuiles = None : la page reprend sa disposition d'origine."""
        if not (page in assistant.PAGES or re.fullmatch(r"d\d+", str(page))) or not (tuiles is None or disposition_valide(tuiles)):
            return "Disposition illisible."
        if self._en_equipe():
            return self._ecrire_equipe(f"tuiles:{page}", tuiles or None)
        d = {**self.dispositions(), page: tuiles}
        self._ranger("tuiles.json", {p: t for p, t in d.items() if t})

    def _ranger(self, nom, contenu):
        chemin = config.dossier() / nom
        provisoire = chemin.with_suffix(".tmp")
        with self._verrou:
            chemin.parent.mkdir(parents=True, exist_ok=True)
            provisoire.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")
            os.replace(provisoire, chemin)

    def demander(self, page, question, texte=""):
        """Une question écrite à l'assistant de la page. La réponse arrive au fil de l'eau dans etat()["demande"]."""
        question = (question or "").strip()[:1000]
        if page not in assistant.PAGES or not question:
            return None
        with self._verrou:
            if self._demande and not self._demande["fini"]:
                return None
            numero = self._demande.get("id", 0) + 1
            self._demande = {"id": numero, "page": page, "texte": "", "action": None, "dite": False, "fini": False, "erreur": False}

        def au_fil(morceau):
            with self._verrou:
                brut[0] += morceau
                self._demande["texte"] = brut[0].split("PLAN:")[0].strip()

        def repondre():
            l = self._en_equipe()
            relais = l.contexte() if l and page == "direct" and not self._je_conduis() else None
            donnees = envoye[0] = assistant.contexte(page, self._suivi(), question, self._session_vue, texte, relais)
            if l and l.ia_ailleurs():       # l'IA est sur le PC d'un équipier : c'est lui qui décide de l'envoi
                envoye[1] = l.nom_de(l.central())
                numero_question = l.poser(question, donnees)
                with self._verrou:
                    self._demande["texte"] = f"Envoyée à {l.nom_de(l.central())}, qui décide de la poser à son IA."
                return l.attendre(numero_question)
            with self._ia_verrou:
                return self._ia().repondre(question, donnees, afficher=lambda *a, **k: None, au_fil=au_fil)

        def fin(r):
            rate = isinstance(r, Exception)
            t, action = (str(r), None) if rate else assistant.separer(r or brut[0])
            with self._verrou:
                self._demande.update(texte=t or "Je n'ai pas de réponse.", action=action if assistant.permis(page, action) else None,
                                     dite=assistant.dite(question, action), erreur=rate, fini=True)
            if self._ligne and not rate and t and not self._ligne.ia_ailleurs():
                self._ligne.publier(question, t)
            if self._carnet:
                self._carnet.noter("echange", ou=page, question=question, tableau=envoye[0], brut=brut[0] or r, dit=None if rate else t,
                                   erreur=t if rate else None, ia={"pc_central": envoye[1]} if envoye[1] else quelle_ia(self._cfg), duree_s=round(time.monotonic() - debut, 1))

        brut, envoye, debut = [""], ["", None], time.monotonic()
        self._tache("assistant", repondre, fin)
        return numero

    def _ia(self):
        """L'IA de l'assistant, rouverte si les réglages de connexion ont changé."""
        reglages = dict(self._cfg["cerveau"])
        if self._cerveau is None or self._cerveau_cfg != reglages:
            from ingenieur.fournisseurs import creer
            if hasattr(self._cerveau, "fermer"):
                self._cerveau.fermer()
            self._cerveau, self._cerveau_cfg = creer(self._cfg, assistant.CONSIGNES), reglages
        return self._cerveau

    def _suivi(self):
        radio = self._radio
        return radio.suivi if radio else self._suivi_seul

    def _equipe(self, suivi):
        """Le planning préparé pour ce circuit (le plus récent, jamais une course solo) : il dit qui
        prend les prochains relais."""
        s = suivi.dernier["session"]
        circuit = identifiant(s.get("circuit"), s.get("longueur_circuit_m"))
        return next((p for p in reversed(self.plans()) if p.get("circuit") == circuit and not p.get("solo")), None)

    # ------------------------------------------------------------------ actions des panneaux
    def _agir(self, cle, action, valeur):
        if action == "reglage":  # valeur = [section, clé, valeur]
            section, nom, v = valeur
            permis = next((c for _, _, s, k, c, _ in REGLAGES if (s, k) == (section, nom)), None)
            if permis is None or v not in [x for x, _ in permis]:
                return "Réglage inconnu."
            self._modifier(section, nom, v)
            radio = self._radio
            if radio and nom == "effet_radio" and radio.voix is not None:
                radio.voix.effet_radio = float(v)
            if radio and section == "veille" and getattr(radio, "veille", None) is not None:
                radio.veille.changer_niveau(v)
            if section == "ecoute":
                self._verifier_micro()
        elif action in ("ia", "mode_ia", "modele_ia", "cle_ia", "page_cle"):
            return self._changer_ia(action, valeur)
        elif action == "tester_ia":
            self._tester_ia()
        elif action == "pneus":         # cle = le circuit, valeur = {nom : nombre, None pour effacer}, voir stock_pneus.LIMITES
            regles = stock_pneus.reglages(config.dossier())
            refus = stock_pneus.refuser(valeur or {})
            if refus:
                return refus
            regles[cle] = {k: v for k, v in {**regles.get(cle, {}), **(valeur or {})}.items() if v}
            self._ranger(stock_pneus.FICHIER, regles)
            suivi = self._suivi()
            if suivi is not None:
                suivi.regler_pneus(regles)
        elif action == "lister_modeles":
            self._lister_modeles()
        elif action == "prenom":
            self._modifier("ingenieur", "prenom", " ".join(str(valeur or "").split())[:30])
        elif action == "regle":         # la page de premier lancement est passée (ou à revoir)
            self._modifier("interface", "regle", "oui" if valeur else "non")
        elif action == "ouvrir_dossier":
            config.dossier().mkdir(parents=True, exist_ok=True)
            self._ouvrir_fichier(config.dossier())
        elif action == "installer_maj":
            return self._installer_maj()
        elif action == "chercher_maj":
            return self._maj.rechercher()
        elif action == "page_maj":
            webbrowser.open(miseajour.PAGE)
        elif action == "ouvrir_journal":
            journal = config.dossier() / "journal.txt"
            if not journal.exists():
                return "Il n'y a pas encore de journal technique."
            self._ouvrir_fichier(journal)
        elif action == "garder":
            if valeur not in ("oui", "non"):
                return "Réglage inconnu."
            if valeur == "oui" and not recolte.active(self._cfg):
                recolte.repartir(config.dossier())
            self._modifier("donnees", "recolte", valeur)
            self._ouvrir_carnet()
        elif action == "exporter":
            self._exporter()
        elif action == "ouvrir_export":
            if self._export and self._export.get("chemin"):
                self._ouvrir_fichier(self._export["chemin"])
        elif action == "nettoyer":
            if self._en_course():
                return "Attends la fin de la course : l'envoi pourrait ralentir ta connexion au jeu."
            self._menage = True
        elif action == "ne_pas_nettoyer":
            self._menage = False
        elif action == "code_envoi":
            code = envoi.lire_code(valeur)
            if code is None:
                return "Ce code n'est pas complet : il a 12 lettres et chiffres."
            self._modifier("donnees", "jeton_envoi", code)
        elif action == "nettoyer_confirme":
            return self._nettoyer()
        elif action == "voir_donnees":
            if not recolte.active(self._cfg) and not (config.dossier() / recolte.DOSSIER / "bilan.txt").exists():
                return "Rien n'est gardé : tu as choisi « Non »."
            self._recolter(ouvrir=True)
        elif action == "effacer_donnees":
            if time.monotonic() > self._effacer_jusqua:
                self._effacer_jusqua = time.monotonic() + CONFIRMER_S
            else:
                self._effacer_jusqua = 0.0
                recolte.effacer(config.dossier())
        elif action == "verifier":
            {"claude": self._verifier_claude, "micro": self._verifier_micro}[cle]()
        elif action == "connecter":
            self._connecter()
        elif action == "controler":
            self._controler()
        elif action == "ne_plus_controler":
            self._ne_plus_controler()
        elif action == "lancer_jeu":
            webbrowser.open(f"steam://rungameid/{diagnostic.ID_STEAM_LMU}")
        elif action == "micro":
            self._modifier("micro", "appareil", valeur)
            self._verifier_micro()
        elif action == "telecharger":
            self._telecharger()
        elif action == "tester_micro":
            self._tester_micro()
        elif action == "voix":
            self._modifier("voix", "choix", valeur)
            self._verifier_voix()
        elif action == "sortie":
            self._modifier("voix", "sortie", valeur)
            self._verifier_voix()
        elif action == "ecouter":
            self._ecouter()
        elif action == "choisir_bouton":
            self._capturer(valeur or "radio")
        elif action == "annuler_bouton":
            self._fin_capture()
        elif action == "effacer_bouton":
            self._modifier(*BOUTONS[valeur or "radio"][2], -1)
            self._verifier_volant()
        elif action == "appareil":
            if valeur and valeur not in [a["nom"] for a in self._manettes.appareils()]:
                return "Cet appareil n'est pas branché."
            self._modifier("volant", "appareil", valeur)
        elif action == "marque":
            if valeur and valeur not in [f[0] for f in MARQUES]:
                return "Marque inconnue."
            self._modifier("volant", "marque", valeur)
        elif action == "logiciel_volant":
            page = next((f[4] for f in MARQUES if f[0] == self._cfg.get("volant", "marque")), "")
            if page:
                webbrowser.open(page)
        else:
            return "Action inconnue."

    def _panneau_general(self, cle):
        """Les deux cartes sans lampe : la personnalité de l'ingénieur, et l'appli elle-même."""
        if cle == "ingenieur":
            return {"titre": "Ton ingénieur", "texte": "Les changements s'appliquent à la prochaine prise de piste.",
                    "champs": [["prenom", "Ton prénom", "Il ne le dit que quand c'est utile", "Enregistrer",
                                self._cfg.get("ingenieur", "prenom")]],
                    "menus": self._menus(cle), "boutons": []}
        m = self._maj.etat()
        texte = {"telechargement": f"La version {m['version']} se télécharge.",
                 "prete": f"La version {m['version']} est prête. Redémarre l'appli pour l'installer.",
                 "ratee": f"La version {m['version']} n'a pas pu s'installer toute seule.",
                 "a_la_main": f"La version {m['version']} est sortie.", "a_jour": "C'est la dernière.", "recherche": "Je cherche une mise à jour...",
                 "attente": f"La version {m['version']} est sortie. Je la télécharge dès que LMU et la radio sont fermés.",
                 "echec": f"La version {m['version']} est sortie, mais le téléchargement a échoué.",
                 "hors_ligne": "Impossible de chercher une mise à jour : pas de réponse d'internet."}.get(m["etape"], "Elle se met à jour toute seule.")
        maj = {"prete": [["installer_maj", "Redémarrer maintenant"]], "ratee": [["installer_maj", "Réessayer"]],
               "a_la_main": [["page_maj", "Télécharger"]],
               "recherche": [], "telechargement": []}.get(m["etape"], [["chercher_maj", "Rechercher une mise à jour"]])
        return {"titre": "L'appli", "texte": f"Version {self._version}. {texte}", "menus": self._menus(cle),
                "boutons": maj + [["revoir_depart", "Refaire le réglage de départ"], ["voir_recu", "Voir ce que l'ingénieur reçoit"],
                            ["ouvrir_dossier", "Dossier des réglages"], ["ouvrir_journal", "Journal technique"]]}

    def _installer_maj(self):
        """Ferme la fenêtre ; app.py lance ensuite l'installeur, qui rouvre l'appli à jour."""
        if self._radio or self._en_course():
            return "Attends la fin de la course et coupe la radio : l'appli doit se fermer pour s'installer."
        self._a_installer = miseajour.prete(self._version)
        if self._a_installer is None:
            return "Le fichier n'est plus là. Je le retélécharge tout seul."
        threading.Timer(0.3, self._quitter).start()     # la page reçoit d'abord sa réponse
        return None

    # ------------------------------------------------------------------ les données de l'utilisateur
    def _panneau_donnees(self):
        x = self._export or {}
        if self._menage:
            return self._panneau_nettoyer()
        boutons = [] if x.get("etat") == "encours" else [["exporter", "Télécharger les données"], ["nettoyer", "Nettoyer mes données"]]
        if x.get("chemin"):
            boutons.append(["ouvrir_export", "Ouvrir le dossier"])
        boutons += [["voir_donnees", "Voir mes remarques"],
                    ["effacer_donnees", "Confirmer (temps et arrêts gardés)" if time.monotonic() < self._effacer_jusqua else "Effacer ces données"]]
        return {"titre": "Mes données", "texte": x.get("texte") or (
                    "Tout ce que l'appli a lu, calculé et répondu, dans un dossier à envoyer pour la vérifier. "
                    "Il marche pendant la course et après."),
                "menus": [["garder", GARDER[0], "oui" if recolte.active(self._cfg) else "non", [list(c) for c in GARDER[1]]]],
                "boutons": boutons}

    def _panneau_nettoyer(self):
        """Ce qui part, à qui, et ce qui est effacé : dit avant, pas après."""
        carnets, bruts = envoi.a_nettoyer(config.dossier(), self._carnet and self._carnet.fichier)
        code = self._cfg.get("donnees", "jeton_envoi", fallback="")
        p = {"titre": "Nettoyer mes données", "menus": [],
             "texte": "J'envoie à la personne qui t'a donné ton code : les calculs, les tableaux affichés, la télémétrie allégée (la mienne et celle que LMU enregistre), tes sessions, tes questions, celles de ton équipe et "
                      "les réponses, et les noms des pilotes en course. Jamais ta voix ni tes clés.\n\nUne fois l'envoi vérifié, "
                      f"j'efface de ce PC les relevés envoyés ({envoi.taille_mo(carnets):.0f} Mo) et les enregistrements complets "
                      f"({envoi.taille_mo(bruts):.0f} Mo), trop lourds pour être envoyés.\n\nPour chaque circuit, je garde tout ce qui sert "
                      "à ton retour : tes temps, tes arrêts, ta consommation, l'usure de tes pneus, au sec et sous la pluie. "
                      "Tes courses et tes réglages restent aussi.",
             "champs": [["code_envoi", "Ton code d'envoi", f"Code enregistré (…{code[-3:]})" if code else "Colle ton code ici", "Enregistrer"]],
             "boutons": [["ne_pas_nettoyer", "Annuler"]]}
        if code:
            p["boutons"].insert(0, ["nettoyer_confirme", "Envoyer et nettoyer"])
        return p

    def _en_course(self):
        suivi = self._suivi()
        return bool(suivi and suivi.pret() and not suivi.drapeau_a_damier)     # après le drapeau, tout est permis

    def _nettoyer(self):
        """Envoie le dossier puis libère la place (ingenieur/envoi.py), en arrière-plan."""
        code = envoi.lire_code(self._cfg.get("donnees", "jeton_envoi", fallback=""))
        if not self._menage or code is None:
            return "Il me faut d'abord ton code d'envoi."
        if self._en_course():
            return "Attends la fin de la course : l'envoi pourrait ralentir ta connexion au jeu."
        self._menage = False
        controle = self._controle.bilan() if self._controle else None
        self._export = {"etat": "encours", "texte": "J'envoie tes données. Laisse l'appli ouverte."}

        def travail():
            if self._carnet:            # le carnet du jour part aussi : on le ferme, un nouveau prend la suite
                self._carnet.fermer()
                self._carnet = None
                self._ouvrir_carnet()
            return envoi.nettoyer(self._version, config.dossier(), code, self._carnet and self._carnet.fichier, controle)

        def fin(r):
            if isinstance(r, envoi.ErreurEnvoi):
                self._export = {"etat": "rate", "texte": f"{r} Rien n'a été effacé."}
            elif isinstance(r, Exception):
                self._export = {"etat": "rate", "texte": f"L'envoi n'a pas marché : {r}. Rien n'a été effacé."}
            else:
                self._export = {"etat": "pret", "texte": f"C'est envoyé et bien arrivé ({max(1, round(r['envoye_mo']))} Mo). "
                                                         f"{r['libere_mo']:.0f} Mo libérés sur ton PC."}

        self._tache("export", travail, fin)
        return None

    def _ouvrir_carnet(self):
        """Le carnet suit le réglage : ouvert si l'utilisateur garde ses données, fermé sinon."""
        actif = recolte.active(self._cfg)
        if actif and self._carnet is None:
            self._carnet = Carnet(config.dossier())
            self._carnet.noter("lancement", version=self._version, ia=quelle_ia(self._cfg), source=self._cfg["telemetrie"]["source"])
            self._carnet.demarrer(self._suivi)
        elif not actif and self._carnet is not None:
            self._carnet.fermer()
            self._carnet = None
        if self._radio:
            self._radio.carnet = self._carnet

    def _exporter(self):
        """Prépare le dossier à télécharger, en arrière-plan. Pendant la course, sans l'enregistrement complet (lourd)."""
        en_course = self._en_course()
        controle = self._controle.bilan() if self._controle else None
        self._export = {"etat": "encours", "texte": "Je prépare le dossier, tu peux continuer."}

        def preparer():
            if self._carnet:
                self._carnet.vider()
            return dossier.preparer(self._version, en_course=en_course, controle=controle)

        def fin(r):
            if isinstance(r, Exception):
                self._export = {"etat": "rate", "texte": f"Le dossier n'a pas pu être préparé : {r}"}
                return
            t = f"C'est prêt, dans tes Téléchargements. Envoie « {r['leger'].name} » ({max(1, round(r['leger_mo']))} Mo)."
            if r["complet"]:
                t += f" Garde « {r['complet'].name} » ({r['complet_mo']:.0f} Mo) : il servira si on doit chercher plus loin."
            elif en_course:
                t += " Refais-le après la course pour avoir aussi l'enregistrement complet."
            self._export = {"etat": "pret", "texte": t + (f" {r['erreur']}" if r.get("erreur") else ""), "chemin": r["dossier"]}
            if not en_course:       # en pleine course, une fenêtre qui s'ouvre passerait devant le jeu
                self._ouvrir_fichier(r["dossier"])

        self._tache("export", preparer, fin)

    @staticmethod
    def _ouvrir_fichier(chemin):
        os.startfile(chemin) if sys.platform == "win32" else webbrowser.open(Path(chemin).as_uri())

    def _recolter(self, ouvrir=False):
        """Range les données de la dernière session (ingenieur/recolte.py). Rien ne sort du PC."""
        reglages = config.dossier()

        def fin(r):
            fichier = reglages / recolte.DOSSIER / "bilan.txt"
            if ouvrir and fichier.exists():
                self._ouvrir_fichier(fichier)

        self._tache("recolte", lambda: recolte.recolter(reglages, self._cfg), fin)

    def _modifier(self, section, cle, valeur):
        self._cfg = config.modifier(section, cle, valeur)
        radio = self._radio
        if radio:
            radio.cfg = self._cfg

    # ------------------------------------------------------------------ outils
    def _tache(self, nom, fonction, fin=None):
        """fonction() en arrière-plan, une seule à la fois par nom ; puis fin(résultat ou exception)."""
        with self._verrou:
            if nom in self._occupe:
                return
            self._occupe.add(nom)

        def executer():
            try:
                resultat = fonction()
            except Exception as err:
                traceback.print_exc()
                resultat = err
            with self._verrou:
                self._occupe.discard(nom)
            if fin:
                fin(resultat)

        threading.Thread(target=executer, daemon=True, name=f"tache-{nom}").start()

    def _lampe(self, cle, ok, texte, attente=False):
        with self._verrou:
            self._lampes[cle] = {"ok": bool(ok), "attente": attente, "texte": texte}

    @staticmethod
    def _trouver(voulu, noms):
        return next((n for n in noms if voulu and voulu.lower() in n.lower()), "")

    def _manque(self):
        """La première chose à régler : {cle, titre, aide, action, bouton}, ou None si tout est prêt."""
        if self._erreur and not self._radio:  # la radio s'est coupée toute seule : on dit pourquoi
            return {"cle": "radio", "titre": "La radio s'est coupée.", "aide": self._erreur, "action": "", "bouton": ""}
        for cle in ORDRE:
            l = self._lampes[cle]
            if l["ok"] or l["attente"]:
                continue
            titre, action, bouton = {
                "claude": ("Il manque la connexion.", "connecter", "Se connecter") if self._abonnement()
                else ("Il manque ta clé.", "ouvrir", "Entrer ma clé"),
                "jeu": ("Il manque le jeu.", "lancer_jeu", "Lancer le jeu"),
                "micro": ("Il manque l'écoute.", "telecharger", "Télécharger") if self._micros and not self._modele_present()
                else ("Il manque ton micro.", "verifier", "Chercher à nouveau"),
                "voix": ("Il manque sa voix.", "ecouter", "Essayer"),
                "volant": ("Il manque ton bouton radio.", "choisir_bouton", "Choisir le bouton"),
            }[cle]
            return {"cle": cle, "titre": titre, "aide": l["texte"], "action": action, "bouton": bouton}
        return None

    def _boucle(self):
        n = 0
        while not self._ferme.wait(0.5):
            n += 1
            try:
                radio = self._radio
                if n % 4 == 0:
                    if self._capture and time.monotonic() > self._capture:
                        self._fin_capture()
                    if not self._capture:
                        self._verifier_volant()
                    if not radio and self._cfg["telemetrie"]["source"] == "lmu":
                        self._verifier_jeu()
                        if self._lampes["jeu"]["ok"] and not self._suivi_refuse:
                            self.suivre()
                    self._essais, self._lu = self._resumer_essais(), self._archives.version() + self._essais_equipe()
                    if suivi := self._suivi():
                        suivi.preparation = self._prepa
                    self._lancer_toute_seule()
                if n % 60 == 20 and self._en_equipe():
                    self._tache("partage-essais", self._partager_essais)
                if n % 8 == 0 and time.monotonic() < self._connexion_jusqua and not self._lampes["claude"]["ok"]:
                    self._verifier_claude(discret=True)
            except Exception:
                traceback.print_exc()

    def _essais_equipe(self):
        """Change dès qu'un équipier a partagé un tour de plus : le plan se recalcule aussi avec les siens."""
        l = self._en_equipe()
        return "".join(f"|{c}:{sum(len(e['l']) for e in l.lire(c)['essais'])}" for c in sorted(l.cles("essais"))) if l else ""

    def _lancer_toute_seule(self):
        """« Radio à l'ouverture » : une seule fois, quand toutes les lampes sont allumées."""
        if not self._auto_fait and self._cfg.get("radio", "auto") == "oui" and all(l["ok"] for l in self._lampes.values()):
            self._auto_fait = True
            self.rouler()

    def _resumer_essais(self):
        """{circuit, course, qualif, tours, avant} : les tours propres gardés dans cette session, et ce que les
        sessions passées ont déjà appris sur ce circuit avec cette voiture. None si rien n'est suivi."""
        suivi = self._suivi()
        if suivi is None or suivi.memoire is None or not suivi.pret():
            return None
        with suivi._verrou:
            s, connu = suivi.dernier["session"], suivi.acquis
            return {"circuit": tableau.nom_court(s.get("circuit"), s.get("longueur_circuit_m")),
                    "course": bool(s.get("est_course")), "qualif": tableau.en_qualif(s.get("type")), "tours": sum(bool(t.get("propre")) for t in suivi.tours_joueur),
                    "avant": connu.get("tours", 0)}

    # ------------------------------------------------------------------ vérifications
    def _verifier_tout(self):
        self._verifier_claude()
        self._verifier_jeu()
        self._verifier_micro()
        self._verifier_volant()

        def fin(noms):
            if isinstance(noms, Exception):
                self._lampe("voix", False, "Windows ne trouve ni casque ni haut-parleur. Branche ton casque.")
                return
            self._sorties = noms
            self._verifier_voix()

        def lister():
            from ingenieur.voix import sorties_audio
            return sorties_audio()

        self._tache("sorties", lister, fin)

    def _abonnement(self):
        from ingenieur.fournisseurs import mode_choisi
        return mode_choisi(self._cfg) == "abonnement"

    def _module_abonnement(self):
        """(module, trouver, installer, connecter) du programme officiel : Claude Code ou Codex."""
        from ingenieur.fournisseurs import fournisseur_choisi
        if fournisseur_choisi(self._cfg) == "openai":
            from ingenieur import codex_cli as m
            return m, m.trouver_codex, m.installer_codex, m.connecter_codex
        from ingenieur import claude_code as m
        return m, m.trouver_claude, m.installer_claude_code, m.connecter_claude_code

    def _verifier_claude(self, discret=False):
        from ingenieur.fournisseurs import cle, fournisseur_choisi, modele, verifier_cle
        cfg, f = self._cfg, fournisseur_choisi(self._cfg)
        if not discret:
            self._lampe("claude", False, "Je vérifie la connexion...", attente=True)

        def verifier():
            if self._abonnement():
                m = cfg.get("cerveau", "modele_codex" if f == "openai" else "modele", fallback="")
                return self._module_abonnement()[0].verifier_complet(m)
            if f == "claude":
                return diagnostic.verifier_claude(cle(cfg, f), modele(cfg, f))
            return verifier_cle(f, cle(cfg, f), modele(cfg, f))

        def fin(r):
            if not isinstance(r, tuple):
                r = "rouge", str(r)
            if not discret or r[0] == "vert":
                self._lampe("claude", r[0] in ("vert", "orange"), r[1])

        self._tache("claude", verifier, fin)

    def _tester_ia(self):
        """Une vraie question sur une fausse course, pour vérifier que l'IA répond."""
        self._lampe("claude", False, f"Je lui demande : « {QUESTION_TEST} »", attente=True)
        cfg = self._cfg

        def test():
            from ingenieur.contexte import construire_contexte
            from ingenieur.moteur import creer_ingenieur
            from ingenieur.sources import ouvrir_suivi
            suivi = ouvrir_suivi("simulation", demarrer=False)
            suivi.source.avance_rapide(suivi.ingerer)
            ia = creer_ingenieur(cfg)
            try:
                debut = time.monotonic()
                return ia.repondre(QUESTION_TEST, construire_contexte(suivi), au_fil=lambda x: None), time.monotonic() - debut
            finally:
                if hasattr(ia, "fermer"):
                    ia.fermer()

        def fin(r):
            if isinstance(r, Exception):
                from ingenieur.cerveau import message_erreur
                self._lampe("claude", False, f"Pas de réponse. {message_erreur(r)}")
            else:
                self._lampe("claude", True, f"Réponse en {r[1]:.1f} s : « {r[0]} »".replace(".", ",", 1))

        self._tache("test_ia", test, fin)

    def _lister_modeles(self):
        from ingenieur import fournisseurs as F
        f = F.fournisseur_choisi(self._cfg)
        cle_api = F.cle(self._cfg, f)

        def fin(r):
            if isinstance(r, Exception):
                self._lampe("claude", False, str(r))
                return
            self._modifier("cerveau", f"liste_{f}", ",".join(r))
            self._lampe("claude", True, f"{len(r)} modèles trouvés. Choisis-en un dans la liste.")

        self._tache("modeles", lambda: F.lister_modeles(f, cle_api), fin)

    def _connecter(self):
        _, trouver, installer, connecter = self._module_abonnement()
        if trouver():
            connecter()
            texte = "Connecte-toi dans ton navigateur. La lampe s'allume toute seule."
        else:
            installer()
            texte = "Installation en cours dans l'autre fenêtre. Quand elle dit « Terminé », clique sur « Se connecter »."
        self._lampe("claude", False, texte)
        self._connexion_jusqua = time.monotonic() + SUIVI_CONNEXION_S

    def _verifier_jeu(self):
        if self._cfg["telemetrie"]["source"] != "lmu":
            self._lampe("jeu", True, "Course enregistrée, relue sans le jeu.")
            return

        def fin(r):
            if self._cfg["telemetrie"]["source"] != "lmu":
                return
            if not isinstance(r, tuple):
                r = "rouge", str(r)
            self._lampe("jeu", r[0] in ("vert", "orange"), r[1])

        self._tache("jeu", self._diag.verifier, fin)

    def _controler(self):
        """Autodiagnostic : une lecture à part, sans boîte noire, qui ne gêne ni la radio ni les tableaux."""
        self._ne_plus_controler()
        nom = self._cfg["telemetrie"]["source"]

        def ouvrir():
            if nom == "lmu":
                from telemetrie.lecteur_lmu import SourceLMU
                return SourceLMU()
            from ingenieur.sources import ouvrir_source
            return ouvrir_source(nom)

        self._controle = Autodiagnostic(ouvrir, lambda: diagnostic.sans_donnees()[1])
        self._controle.start()

    def _ne_plus_controler(self):
        if self._controle:
            self._controle.arreter()

    def _modele_present(self):
        m = self._cfg["ecoute"]["modele"]
        if self._modele_teste != m and diagnostic.modele_ecoute_present(m):
            self._modele_teste = m  # présent une fois = présent : pas la peine de relire le disque
        return self._modele_teste == m

    def _verifier_micro(self):
        self._lampe("micro", False, "Je cherche ton micro...", attente=True)

        def lister():
            from ingenieur.micro import micros
            return [n for _, n in micros()], self._modele_present()

        def fin(r):
            if isinstance(r, Exception):
                self._lampe("micro", False, f"Impossible de lire les micros : {r}")
                return
            self._micros, present = r
            voulu = self._cfg["micro"]["appareil"]
            trouve = self._trouver(voulu, self._micros)
            taille = diagnostic.TAILLES_MODELES.get(self._cfg["ecoute"]["modele"], "?")
            if not self._micros:
                self._lampe("micro", False, "Aucun micro branché. Branche ton casque.")
            elif voulu and not trouve:
                self._lampe("micro", False, f"« {voulu} » n'est pas branché. Branche-le ou choisis-en un autre.")
            elif not present:
                self._lampe("micro", False, f"Pour te comprendre, je télécharge un module une seule fois ({taille}).")
            else:
                self._lampe("micro", True, trouve or "Le micro par défaut de Windows.")
                self._precharger()

        self._tache("micro", lister, fin)

    def _precharger(self):
        """Charge la reconnaissance vocale tout de suite : la radio démarre ensuite sans attendre."""
        e = self._cfg["ecoute"]

        def charger():
            from ingenieur.moteur import charger_ecoute
            charger_ecoute(e["modele"], e["materiel"])

        self._tache("ecoute", charger, lambda r: self._lampe(
            "micro", False, f"L'écoute ne se charge pas : {r}") if isinstance(r, Exception) else None)

    def _telecharger(self):
        m = self._cfg["ecoute"]["modele"]
        self._lampe("micro", False, "Téléchargement de l'écoute, quelques minutes...", attente=True)
        self._tache("telechargement", lambda: diagnostic.telecharger_modele_ecoute(m),
                    lambda r: self._lampe("micro", False, f"Téléchargement raté : {r}")
                    if isinstance(r, Exception) else self._verifier_micro())

    def _tester_micro(self):
        if self._radio:
            return
        c = self._cfg
        self._lampe("micro", False, "Parle maintenant, pendant 4 secondes...", attente=True)

        def test():
            from ingenieur.micro import Enregistreur, trouver_micro
            micro = Enregistreur(trouver_micro(c["micro"]["appareil"]), self._recevoir_niveau)
            micro.demarrer()
            time.sleep(4)
            son = micro.arreter()
            if not len(son) or float(abs(son).max()) < 0.05:
                return None
            if not self._modele_present():
                return ""
            from ingenieur.moteur import charger_ecoute
            return charger_ecoute(c["ecoute"]["modele"], c["ecoute"]["materiel"]).transcrire(son) or "...rien"

        def fin(r):
            if isinstance(r, Exception):
                self._lampe("micro", False, f"Micro inutilisable : {r}")
            elif r is None:
                self._lampe("micro", False, "Je n'entends presque rien. Micro coupé, ou mauvais micro choisi ?")
            elif r == "":
                self._lampe("micro", False, "Je t'entends. Il reste à télécharger l'écoute pour te comprendre.")
            else:
                self._lampe("micro", True, f"J'ai compris : « {r} »")

        self._tache("test_micro", test, fin)

    def _verifier_voix(self):
        from ingenieur.voix import libelle
        voulu = self._cfg["voix"]["sortie"]
        if voulu and self._sorties and not self._trouver(voulu, self._sorties):
            self._lampe("voix", False, f"« {voulu} » n'est pas branché. Branche-le ou choisis une autre sortie.")
            return
        self._lampe("voix", True, f"{libelle(self._cfg.get('voix', 'choix'))}.")

    def _ecouter(self):
        if self._radio:
            return
        v = dict(self._cfg["voix"])
        ton = self._cfg.get("ingenieur", "ton", fallback="energique")
        phrase = "Radio check. Les pneus sont chauds, on rentre dans deux tours. Tu m'entends bien ?"

        def test():
            from ingenieur.voix import Voix
            voix = Voix.depuis_config(v, ton=ton)
            voix.dire(phrase)
            return voix.moteur, voix.dernier_moteur, voix.nom_sortie()

        def fin(r):
            if isinstance(r, Exception):
                self._lampe("voix", False, f"Pas de son : {r}")
            elif r[0] != r[1]:
                self._lampe("voix", True, "La voix choisie n'est pas encore prête : tu as entendu celle de secours.")
            else:
                self._lampe("voix", True, f"Il vient de parler dans « {r[2]} ». Rien entendu ? Choisis ton casque dans « Où l'entendre ».")

        self._tache("test_voix", test, fin)

    def _verifier_volant(self):
        c = self._cfg
        appareils = self._manettes.appareils()
        nom, b = c["volant"]["manette"], c.getint("volant", "bouton")
        if b >= 0 and nom == CLAVIER:
            self._lampe("volant", True, f"{self._liaison('radio')[2]}, même en jeu.")
        elif self._manettes.erreur:
            self._lampe("volant", False, f"Lecture du volant impossible : {self._manettes.erreur}")
        elif b >= 0 and nom in [a["nom"] for a in appareils]:
            marque = next(a["marque"] for a in appareils if a["nom"] == nom)
            self._lampe("volant", True, f"{marque}, bouton {b + 1}.")
        elif b >= 0:
            self._lampe("volant", False, f"{nom} n'est pas branché.")
        elif appareils:
            self._lampe("volant", False, f"{appareils[0]['marque']} trouvé. Choisis le bouton qui ouvrira la radio.")
        else:
            self._lampe("volant", False, "Aucun volant branché. Tu peux choisir une touche du clavier.")

    def _capturer(self, quoi):
        """Le prochain bouton du volant, ou la prochaine touche du clavier (touche()), devient ce bouton."""
        if quoi not in BOUTONS:
            return
        self._fin_capture()
        self._capture_pour = quoi
        self._capture = time.monotonic() + CAPTURE_S
        if quoi == "radio":
            self._lampe("volant", False, "Appuie maintenant sur le bouton de ton choix.")
        if not self._manettes.erreur:
            self._manettes.capturer_sur(self._cfg.get("volant", "appareil") or None, self._bouton_recu)

    def _bouton_recu(self, nom, bouton, touche=""):
        quoi = self._capture_pour
        for autre in BOUTONS:           # un bouton ne sert qu'à une chose : l'ancien usage est oublié
            if autre != quoi and self._liaison(autre)[:2] == (nom, bouton):
                self._modifier(*BOUTONS[autre][2], -1)
        for cle, valeur in zip(BOUTONS[quoi][1:], (nom, bouton, touche)):
            self._modifier(*cle, valeur)
        self._fin_capture()

    def touche(self, code, nom):
        """Une touche du clavier appuyée dans la page pendant qu'on choisit un bouton. Échap annule."""
        if self._capture <= time.monotonic() or type(code) is not int or not 8 <= code <= 254:
            return
        if code == 27:
            self._fin_capture()
        else:
            self._bouton_recu(CLAVIER, code, str(nom)[:20])

    def _fin_capture(self):
        self._manettes.annuler_capture()
        self._capture = 0.0
        self._verifier_volant()

    # ------------------------------------------------------------------ appelé par la radio (autres fils)
    def _recevoir_niveau(self, niveau):
        self._niveau = niveau

    def _changer_etat(self, etat):
        with self._verrou:
            self._etat_radio = etat
            if etat == "ecoute":
                self._question = self._reponse = self._qui = self._erreur = ""

    def _au_fil(self, agent, morceau):
        """Les mots de l'IA dès qu'ils arrivent : ils s'affichent en même temps que la voix."""
        with self._verrou:
            if self._reponse_finie:
                self._reponse, self._reponse_finie = "", False
            self._reponse += morceau
            self._qui = "Stratège" if agent == "strategie" else "Ingénieur"

    def _ecrire(self, texte, genre="info"):
        propre = sans_details(texte)
        if genre == "pilote":
            self._question_radio = propre
        elif genre in ("inge", "strategie"):
            self._voix_quand = time.monotonic()
            if self._ligne and self._question_radio and not propre.startswith("Je regarde, je reviens"):
                from ingenieur.memoire_pilote import sans_retenir
                self._ligne.publier(self._question_radio, sans_retenir(propre))
                self._question_radio = ""
        elif genre in GENRES_REPONSE:
            self._voix_quand = time.monotonic()
        if self._carnet:
            self._carnet.noter("journal", type=genre, texte=texte)
        with self._verrou:
            self._journal.append([time.strftime("%H:%M:%S"), genre, propre])
            del self._journal[:-300]
            if genre == "pilote":
                self._question, self._reponse, self._reponse_finie = propre, "", True
            elif genre in GENRES_REPONSE:
                if genre.startswith("annonce"):
                    self._question = ""
                self._erreur = ""  # il parle de nouveau : l'ancien problème ne doit pas cacher sa réponse
                self._reponse, self._qui, self._reponse_finie = propre, GENRES_REPONSE[genre], True
            elif genre == "erreur":
                self._erreur, self._reponse_finie = propre.removeprefix("La radio s'est arrêtée : "), True
                if "Se connecter" in propre:
                    self._lampe("claude", False, propre)

    def _radio_finie(self):
        with self._verrou:
            arret_voulu = self._radio is None or self._radio.arret.is_set()
            if arret_voulu:
                self._erreur = ""  # « Rentrer » : une vieille erreur n'a plus d'intérêt
            self._radio, self._etat_radio = None, "arret"
            self._niveau = 0.0
        self._recolter()

    def _fermer(self):
        self._ferme.set()
        self._maj.arreter()
        self._ne_plus_controler()
        radio = self._radio
        if radio:
            radio.arreter()
            radio.join(timeout=2)
            for cerveau in set(radio.cerveaux.values()):
                if hasattr(cerveau, "fermer"):
                    cerveau.fermer()  # ne pas laisser Claude Code tourner après la fermeture
        self.ne_plus_suivre()
        if self._ligne:
            self._ligne.fermer()
        for _, ia in self._cerveaux_radio.values():
            if hasattr(ia, "fermer"):
                ia.fermer()
        if hasattr(self._cerveau, "fermer"):
            self._cerveau.fermer()
        if self._carnet:
            self._carnet.fermer()


def lancer(version="", essai=None):
    """Ouvre la fenêtre (bloquant). essai(fenetre, pont) : vérification automatique, puis fermeture.
    Renvoie la mise à jour à installer maintenant que la fenêtre est fermée, ou None."""
    import webview
    page = dossier_page() / "index.html"
    if not page.exists():
        raise FileNotFoundError(page)
    pont = Pont(version)
    fenetre = webview.create_window(edition.NOM, str(page), js_api=pont, width=1440, height=900,
                                    min_size=(900, 600), maximized=True, background_color="#040807")

    pont._quitter = fenetre.destroy

    def pret():
        pont._demarrer()
        if essai:
            try:
                essai(fenetre, pont)
            finally:
                fenetre.destroy()

    try:
        webview.start(pret, gui="edgechromium" if sys.platform == "win32" else None)
    finally:
        pont._fermer()
    return pont._a_installer
