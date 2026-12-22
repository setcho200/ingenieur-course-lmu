"""La fenêtre de l'appli : une page web (dossier fenetre/) affichée dans une vraie fenêtre Windows.

Tout ce qui réfléchit reste en Python. La page ne fait que dessiner : plusieurs fois par seconde, elle demande
Pont.etat() et affiche ce qu'elle reçoit ; ses boutons appellent Pont.agir(), Pont.parler()...

- Avant de rouler : cinq lampes (Claude, le jeu, le micro, la voix, le volant). Une lampe éteinte = une chose à
  faire, et la page ne montre que la première.
- En course : ce que dit l'ingénieur, et cinq chiffres.
- Endurance : trois tableaux de bord (Préparer, En direct, Revoir), chiffres calculés par ingenieur/tableau.py,
  et un assistant par page (ingenieur/assistant.py).
- L'ancienne fenêtre (app.py --classique) garde tous les réglages avancés.
"""

import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

from ingenieur import assistant, config, diagnostic, tableau
from telemetrie.archive import DOSSIER, Archives
from telemetrie.autodiagnostic import Autodiagnostic
from telemetrie.circuits import trouver_circuit

ORDRE = ("claude", "jeu", "micro", "voix", "volant")
NOMS = {"claude": "Claude", "jeu": "Le jeu", "micro": "Ton micro", "voix": "Sa voix", "volant": "Ton volant"}
PAR_DEFAUT = "Par défaut de Windows"
SUIVI_CONNEXION_S = 180    # après « Se connecter », on revérifie pendant 3 minutes
CAPTURE_S = 15             # temps laissé pour appuyer sur le bouton du volant
GENRES_REPONSE = {"inge": "Ingénieur", "annonce": "Ingénieur", "strategie": "Stratège", "annonce_strategie": "Stratège"}

REGLAGES = (  # (nom affiché, section, clé, [(valeur, libellé), ...])
    ("Longueur des réponses", "ingenieur", "style",
     [("court", "Très courtes"), ("normal", "Normales"), ("detaille", "Détaillées")]),
    ("Ton", "ingenieur", "ton", [("calme", "Calme"), ("motivant", "Motivant"), ("direct", "Direct")]),
    ("Il parle de lui-même", "annonces", "niveau",
     [("aucune", "Jamais"), ("critiques", "Seulement si c'est grave"), ("importantes", "Quand ça compte"),
      ("toutes", "Souvent")]),
    ("Volume de la voix", "voix", "volume", [(str(v), f"{v} %") for v in (60, 80, 100, 120, 150)]),
    ("Effet radio", "voix", "effet_radio",
     [("0", "Voix propre"), ("35", "Léger"), ("60", "Radio"), ("80", "Radio franche")]),
    ("Bouton du volant", "radio", "mode_bouton",
     [("maintenir", "Maintenir pour parler"), ("bascule", "Un appui ouvre, un appui ferme")]),
)


def dossier_page():
    """Le dossier fenetre/ : à côté du code, ou dans l'application fabriquée par PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "fenetre"


def sans_details(texte):
    """« Dans deux tours.   [Claude 0.8 s, voix 1.2 s] » -> « Dans deux tours. »"""
    return re.sub(r"\s{2,}\[[^\[\]]*\]\s*$", "", texte).strip()


def _temps(s):
    if not s or s <= 0:
        return "–"
    minutes, reste = divmod(round(float(s), 1), 60)
    return f"{int(minutes)}:{reste:04.1f}".replace(".", ",")


def _ecart(moi, lui):
    if lui is None:
        return "–"
    tours = (lui.get("tours_derriere_leader") or 0) - (moi.get("tours_derriere_leader") or 0)
    if tours:
        return f"{abs(tours)} tour{'s' if abs(tours) > 1 else ''}"
    return f"{abs((lui.get('ecart_leader_s') or 0) - (moi.get('ecart_leader_s') or 0)):.1f} s".replace(".", ",")


def _duree(s):
    minutes = int(s // 60)
    return f"{minutes // 60} h {minutes % 60:02d}" if minutes >= 60 else f"{minutes} min"


def resume_course(suivi):
    """Les quelques chiffres de l'écran de course, ou None tant que la voiture n'est pas en piste."""
    if suivi is None or not suivi.pret():
        return None
    e = suivi.instantane()
    s, classement = e["session"], e.get("classement") or []
    moi = next((l for l in classement if l.get("est_joueur")), None)
    if moi is None:
        return None
    classe = [l for l in classement if l.get("classe") == moi.get("classe")]
    i = classe.index(moi)
    place = moi.get("position_classe") or moi.get("position")
    try:
        carburant = suivi.analyse_carburant()
    except Exception:
        carburant = {}
    autonomie = carburant.get("tours_restants")
    if autonomie is None:
        autonomie = "–"
    else:
        n = int(autonomie)  # des tours entiers : c'est ce qu'on peut vraiment boucler
        autonomie = f"{n} tour{'s' if n > 1 else ''}"
    ecoule, restant = s.get("temps_ecoule_s") or 0, s.get("temps_restant_s")
    tour, tours_max = (moi.get("tours") or 0) + 1, s.get("tours_max")
    if restant and restant > 0:
        fraction, reste = ecoule / (ecoule + restant), f"encore {_duree(restant)}"
    elif tours_max:
        fraction, reste = min(1.0, (tour - 1) / tours_max), f"sur {tours_max}"
    else:
        fraction, reste = None, ""
    return {
        "tour": tour, "reste": reste, "fraction": fraction,
        "heure": s.get("heure_du_jour") or time.strftime("%H:%M"),
        "numero": tableau.numero(moi.get("voiture")),
        "simulation": bool(e.get("simulation")), "trace": suivi.plan_circuit is not None,
        "f": round((moi.get("distance_tour_m") or 0) / suivi.longueur, 3),
        "chiffres": [
            ["Place", "1er" if place == 1 else f"{place}e"],
            ["Devant", _ecart(moi, classe[i - 1] if i else None)],
            ["Derrière", _ecart(moi, classe[i + 1] if i + 1 < len(classe) else None)],
            ["Autonomie", autonomie],
            ["Dernier tour", _temps(moi.get("dernier_tour_s"))],
        ],
    }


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
        self._course = None
        self._capture = 0.0
        self._connexion_jusqua = 0.0
        self._micros, self._sorties = [], []
        self._kyutai_rate = False
        self._modele_teste = None
        self._ferme = threading.Event()
        self._suivi_seul = None         # course suivie sans la voix (l'équipe au muret)
        self._cerveau = None            # IA de l'assistant écrit, ouverte à la première question
        self._cerveau_cfg = None
        self._demande = {}              # {id, page, texte, action, fini, erreur}
        self._archives = Archives(config.dossier() / DOSSIER)
        self._session_vue = None        # dernière session ouverte sur Revoir, pour l'assistant
        self._diag = diagnostic.DiagnosticLMU()
        self._controle = None           # autodiagnostic de la télémétrie, en cours ou terminé
        self._lampes = {c: {"ok": False, "attente": True, "texte": "Je vérifie..."} for c in ORDRE}
        if manettes is None:
            from ingenieur.manettes import surveillance
            manettes = surveillance()
        self._manettes = manettes

    def _demarrer(self):
        """Vérifications de départ, puis petit contrôle régulier (jeu lancé, volant branché, chiffres)."""
        self._verifier_tout()
        threading.Thread(target=self._boucle, daemon=True, name="fenetre").start()

    # ------------------------------------------------------------------ appelé par la page
    def etat(self):
        with self._verrou:
            radio = self._radio
            return {
                "version": self._version,
                "lampes": [{"cle": c, "nom": NOMS[c], **self._lampes[c]} for c in ORDRE],
                "manque": self._manque(),
                "radio": self._etat_radio if radio else "arret",
                "question": self._question, "reponse": self._reponse, "qui": self._qui,
                "erreur": self._erreur, "niveau": round(min(1.0, self._niveau * 2), 2),
                "lignes": len(self._journal),
                "capture": self._capture > time.monotonic(),
                "course": self._course,
                "suivi": self._suivi() is not None,
                "demande": dict(self._demande) if self._demande else None,
                "controle": self._controle.bilan() if self._controle else None,
            }

    def journal(self):
        with self._verrou:
            return list(self._journal)

    def panneau(self, cle):
        """Contenu du panneau ouvert en touchant une lampe : un texte, des menus, des boutons."""
        if cle == "reglages":
            return self._panneau_reglages()
        lampe = self._lampes.get(cle)
        if lampe is None:
            return None
        p = {"titre": NOMS[cle], "texte": lampe["texte"], "menus": [], "boutons": []}
        if cle == "claude":
            from ingenieur.fournisseurs import nom_court
            p["titre"] = nom_court(self._cfg)
            p["boutons"] = [["verifier", "Vérifier"]]
            if self._abonnement():
                p["boutons"].insert(0, ["connecter", "Se connecter"])
            p["boutons"].append(["classique", "Changer d'IA"])
        elif cle == "jeu":
            p["menus"] = [["source", "Que lire ?", self._cfg["telemetrie"]["source"],
                           [["lmu", "Le Mans Ultimate"], ["simulation", "Une fausse course, pour essayer"]]]]
            en_cours = self._controle and self._controle.bilan()["en_cours"]
            p["boutons"] = [["ne_plus_controler", "Arrêter la vérification"] if en_cours
                            else ["controler", "Vérifier la télémétrie"], ["lancer_jeu", "Lancer le jeu"]]
            p["aide"] = diagnostic.AIDE_LMU
        elif cle == "micro":
            p["menus"] = [["micro", "Micro", self._trouver(self._cfg["micro"]["appareil"], self._micros),
                           [["", PAR_DEFAUT]] + [[n, n] for n in self._micros]]]
            p["boutons"] = [["tester_micro", "Tester"], ["verifier", "Chercher à nouveau"]]
            if not self._modele_present():
                p["boutons"].insert(0, ["telecharger", "Télécharger l'écoute"])
        elif cle == "voix":
            from ingenieur.voix import catalogue, cle_choix
            choix = [[code, nom] for nom, code in catalogue().items()]
            p["menus"] = [["voix_ingenieur", "L'ingénieur", self._cfg.get("voix", cle_choix("ingenieur")), choix],
                          ["voix_strategie", "Le stratège", self._cfg.get("voix", cle_choix("strategie")), choix],
                          ["sortie", "Où l'entendre", self._trouver(self._cfg["voix"]["sortie"], self._sorties),
                           [["", PAR_DEFAUT]] + [[n, n] for n in self._sorties]]]
            p["boutons"] = [["ecouter", "Écouter l'ingénieur"], ["ecouter_strategie", "Écouter le stratège"]]
        elif cle == "volant":
            p["boutons"] = [["choisir_bouton", "Choisir le bouton"]]
            if self._cfg.getint("volant", "bouton") >= 0:
                p["boutons"].append(["effacer_bouton", "Oublier ce bouton"])
        return p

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
            self._course = None
            self._etat_radio = "demarrage"
            radio = Radio(self._cfg, self._manettes, journal=self._ecrire, niveau=self._recevoir_niveau,
                          fin=self._radio_finie, etat=self._changer_etat)
            radio.au_fil_ecran = self._au_fil
            radio.suivi, self._suivi_seul = self._suivi_seul, None  # la voix reprend la course déjà suivie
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
        """Suit la course sans la voix : les tableaux marchent, même sans micro ni IA."""
        def ouvrir():
            from ingenieur.sources import ouvrir_suivi
            return ouvrir_suivi(self._cfg["telemetrie"]["source"])

        def fin(suivi):
            if isinstance(suivi, Exception):
                self._erreur = f"Impossible de suivre la course : {suivi}"
                return
            with self._verrou:
                if self._radio is None and self._suivi_seul is None and not self._ferme.is_set():
                    self._suivi_seul = suivi
                    return
            suivi.arreter()

        if self._suivi() is None and self._radio is None:
            self._tache("suivi", ouvrir, fin)

    def ne_plus_suivre(self):
        with self._verrou:
            suivi, self._suivi_seul = self._suivi_seul, None
        if suivi:
            suivi.arreter()

    def direct(self):
        suivi = self._suivi()
        if suivi is None or not suivi.pret():
            return None
        return tableau.direct(suivi, self._equipe(suivi))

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
        return tableau.liste_circuits()

    def preparer(self, circuit, voiture=None):
        if circuit not in [c for c, _, _ in tableau.liste_circuits()]:
            return None
        return tableau.preparer(self._archives.toutes(), circuit, voiture or None)

    def plans(self):
        """Les plannings enregistrés, dans l'ordre où ils ont été créés."""
        try:
            p = json.loads((config.dossier() / "plannings.json").read_text(encoding="utf-8"))
            return p if isinstance(p, list) else []
        except (OSError, ValueError):
            return []

    def enregistrer_plans(self, plans):
        if not isinstance(plans, list):
            return "Plannings illisibles."
        chemin = config.dossier() / "plannings.json"
        provisoire = chemin.with_suffix(".tmp")
        with self._verrou:
            chemin.parent.mkdir(parents=True, exist_ok=True)
            provisoire.write_text(json.dumps(plans, ensure_ascii=False), encoding="utf-8")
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
            self._demande = {"id": numero, "page": page, "texte": "", "action": None, "fini": False, "erreur": False}

        def au_fil(morceau):
            with self._verrou:
                brut[0] += morceau
                self._demande["texte"] = brut[0].split("PLAN:")[0].strip()

        def repondre():
            donnees = assistant.contexte(page, self._suivi(), question, self._session_vue, texte)
            return self._ia().repondre(question, donnees, afficher=lambda *a, **k: None, au_fil=au_fil)

        def fin(r):
            rate = isinstance(r, Exception)
            t, action = (str(r), None) if rate else assistant.separer(r or brut[0])
            with self._verrou:
                self._demande.update(texte=t or "Je n'ai pas de réponse.", action=action if page == "preparer" else None,
                                     erreur=rate, fini=True)

        brut = [""]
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
        """Le planning préparé pour ce circuit (le plus récent) : il dit qui prend les prochains relais."""
        circuit = trouver_circuit(suivi.dernier["session"].get("circuit"))
        return next((p for p in reversed(self.plans()) if circuit and p.get("circuit") == circuit), None)

    # ------------------------------------------------------------------ actions des panneaux
    def _agir(self, cle, action, valeur):
        if action == "reglage":  # valeur = [section, clé, valeur]
            section, nom, v = valeur
            permis = next((c for _, s, k, c in REGLAGES if (s, k) == (section, nom)), None)
            if permis is None or v not in [x for x, _ in permis]:
                return "Réglage inconnu."
            self._modifier(section, nom, v)
            radio = self._radio
            if radio and nom == "effet_radio" and radio.voix is not None:
                radio.voix.effet_radio = float(v)
        elif action == "classique":
            self._ouvrir_classique()
        elif action == "verifier":
            {"claude": self._verifier_claude, "micro": self._verifier_micro}[cle]()
        elif action == "connecter":
            self._connecter()
        elif action == "source":
            if valeur not in ("lmu", "simulation"):
                return "Source inconnue."
            self._modifier("telemetrie", "source", valeur)
            self._ne_plus_controler()
            self._controle = None       # ce résultat parlait de l'autre source
            self._verifier_jeu()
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
        elif action in ("voix_ingenieur", "voix_strategie"):
            from ingenieur.voix import cle_choix
            self._modifier("voix", cle_choix(action.split("_")[1]), valeur)
            self._verifier_voix()
        elif action == "sortie":
            self._modifier("voix", "sortie", valeur)
            self._verifier_voix()
        elif action in ("ecouter", "ecouter_strategie"):
            self._ecouter("strategie" if action.endswith("strategie") else "ingenieur")
        elif action == "choisir_bouton":
            self._capturer()
        elif action == "effacer_bouton":
            self._modifier("volant", "bouton", -1)
            self._verifier_volant()
        else:
            return "Action inconnue."

    def _panneau_reglages(self):
        menus = []
        for nom, section, cle, choix in REGLAGES:
            valeur = self._cfg.get(section, cle)
            if valeur not in [v for v, _ in choix]:  # valeur réglée finement dans la fenêtre classique
                choix = choix + [(valeur, f"{valeur} (réglé à la main)")]
            menus.append([f"{section}.{cle}", nom, valeur, [list(c) for c in choix]])
        return {"titre": "Réglages", "texte": "Le volume, le ton et la longueur changent à la prochaine prise de piste.",
                "menus": menus, "boutons": [["classique", "Tous les réglages"]]}

    def _modifier(self, section, cle, valeur):
        self._cfg = config.modifier(section, cle, valeur)
        radio = self._radio
        if radio:
            radio.cfg = self._cfg

    def _ouvrir_classique(self):
        commande = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, sys.argv[0]]
        subprocess.Popen(commande + ["--classique"])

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
                else ("Il manque ta clé.", "classique", "Entrer ma clé"),
                "jeu": ("Il manque le jeu.", "lancer_jeu", "Lancer le jeu"),
                "micro": ("Il manque l'écoute.", "telecharger", "Télécharger") if self._micros and not self._modele_present()
                else ("Il manque ton micro.", "verifier", "Chercher à nouveau"),
                "voix": ("Il manque sa voix.", "ecouter", "Essayer"),
                "volant": ("Il manque ton volant.", "choisir_bouton", "Choisir le bouton"),
            }[cle]
            return {"cle": cle, "titre": titre, "aide": l["texte"], "action": action, "bouton": bouton}
        return None

    def _boucle(self):
        n = 0
        while not self._ferme.wait(0.5):
            n += 1
            try:
                radio, suivi = self._radio, self._suivi()
                course = resume_course(suivi) if suivi else None
                with self._verrou:
                    self._course = course or (self._course if suivi else None)
                if n % 4 == 0:
                    if self._capture and time.monotonic() > self._capture:
                        self._manettes.annuler_capture()
                        self._capture = 0.0
                    if not self._capture:
                        self._verifier_volant()
                    if not radio and self._cfg["telemetrie"]["source"] == "lmu":
                        self._verifier_jeu()
                if n % 8 == 0 and time.monotonic() < self._connexion_jusqua and not self._lampes["claude"]["ok"]:
                    self._verifier_claude(discret=True)
            except Exception:
                traceback.print_exc()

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
            self._lampe("jeu", True, "Fausse course : parfait pour essayer sans le jeu.")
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
        from ingenieur.voix import cle_choix, kyutai_presente, libelle, resoudre
        voulu = self._cfg["voix"]["sortie"]
        if voulu and self._sorties and not self._trouver(voulu, self._sorties):
            self._lampe("voix", False, f"« {voulu} » n'est pas branché. Branche-le ou choisis une autre sortie.")
            return
        choix = {a: resoudre(self._cfg.get("voix", cle_choix(a)), a) for a in ("ingenieur", "strategie")}
        nom = libelle(self._cfg.get("voix", cle_choix("ingenieur")))
        if kyutai_presente() or choix["ingenieur"][0] != "kyutai":
            self._lampe("voix", True, f"{nom}.")
        elif self._kyutai_rate:
            self._lampe("voix", True, "La voix choisie n'a pas pu se télécharger : voix en ligne en attendant.")
        else:
            from ingenieur.voix import kyutai_par_defaut, telecharger_kyutai
            self._lampe("voix", True, "Sa voix se télécharge (500 Mo, une seule fois). Voix en ligne en attendant.")
            voix = [v if m == "kyutai" else kyutai_par_defaut(a) for a, (m, v) in choix.items()]

            def fin(r):
                self._kyutai_rate = isinstance(r, Exception)
                self._verifier_voix()

            self._tache("kyutai", lambda: telecharger_kyutai(voix), fin)

    def _ecouter(self, agent):
        if self._radio:
            return
        v = dict(self._cfg["voix"])
        phrase = ("Radio check. Les pneus sont chauds, on rentre dans deux tours. Tu m'entends bien ?"
                  if agent == "ingenieur" else "Ici la stratégie. On reste sur le plan, je surveille la pluie.")

        def test():
            from ingenieur.voix import Voix
            voix = Voix.depuis_config(v, agent)
            voix.dire(phrase)
            return voix.moteur, voix.dernier_moteur

        def fin(r):
            if isinstance(r, Exception):
                self._lampe("voix", False, f"Pas de son : {r}")
            elif r[0] != r[1]:
                self._lampe("voix", True, "La voix choisie n'est pas encore prête : tu as entendu celle de secours.")
            else:
                self._lampe("voix", True, "Tu dois avoir entendu sa voix.")

        self._tache("test_voix", test, fin)

    def _verifier_volant(self):
        c = self._cfg
        appareils = self._manettes.appareils()
        nom, b = c["volant"]["manette"], c.getint("volant", "bouton")
        if self._manettes.erreur:
            self._lampe("volant", False, f"Lecture du volant impossible : {self._manettes.erreur}")
        elif b >= 0 and nom in [a["nom"] for a in appareils]:
            marque = next(a["marque"] for a in appareils if a["nom"] == nom)
            self._lampe("volant", True, f"{marque}, bouton {b + 1}.")
        elif b >= 0:
            self._lampe("volant", False, f"{nom} n'est pas branché.")
        elif appareils:
            self._lampe("volant", False, f"{appareils[0]['marque']} trouvé. Choisis le bouton qui ouvrira la radio.")
        else:
            self._lampe("volant", False, "Aucun volant branché. Tu peux parler avec la barre d'espace.")

    def _capturer(self):
        if self._manettes.erreur:
            return
        appareil = self._cfg.get("volant", "appareil", fallback="")
        self._capture = time.monotonic() + CAPTURE_S
        self._lampe("volant", False, "Appuie maintenant sur le bouton de ton choix.")

        def recu(nom, bouton):
            self._modifier("volant", "manette", nom)
            self._modifier("volant", "bouton", bouton)
            self._capture = 0.0
            self._verifier_volant()

        self._manettes.capturer_sur(appareil or None, recu)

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
            self._radio, self._etat_radio, self._course = None, "arret", None
            self._niveau = 0.0

    def _fermer(self):
        self._ferme.set()
        self._ne_plus_controler()
        radio = self._radio
        if radio:
            radio.arreter()
            radio.join(timeout=2)
            for cerveau in set(radio.cerveaux.values()):
                if hasattr(cerveau, "fermer"):
                    cerveau.fermer()  # ne pas laisser Claude Code tourner après la fermeture
        self.ne_plus_suivre()
        if hasattr(self._cerveau, "fermer"):
            self._cerveau.fermer()


def lancer(version="", essai=None):
    """Ouvre la fenêtre (bloquant). essai(fenetre, pont) : vérification automatique, puis fermeture."""
    import webview
    page = dossier_page() / "index.html"
    if not page.exists():
        raise FileNotFoundError(page)
    pont = Pont(version)
    fenetre = webview.create_window("Ingénieur de course", str(page), js_api=pont, width=1440, height=900,
                                    min_size=(900, 600), maximized=True, background_color="#040807")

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
