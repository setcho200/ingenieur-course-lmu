"""La fenêtre de l'appli : une page web (dossier fenetre/) affichée dans une vraie fenêtre Windows.

Tout ce qui réfléchit reste en Python. La page ne fait que dessiner : plusieurs fois par seconde, elle demande
Pont.etat() et affiche ce qu'elle reçoit ; ses boutons appellent Pont.agir(), Pont.parler()...

- Avant de rouler : cinq lampes (Claude, le jeu, le micro, la voix, le volant). Une lampe éteinte = une chose à
  faire, et la page ne montre que la première.
- En course, le pilote n'a que la voix : aucun écran n'est fait pour lui. Ce qu'elle dit s'affiche en haut d'En direct,
  pour l'équipier qui regarde.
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

import edition
from ingenieur import assistant, config, diagnostic, recolte, tableau
from telemetrie.archive import DOSSIER, Archives
from telemetrie.autodiagnostic import Autodiagnostic
from telemetrie.circuits import identifiant

ORDRE = ("claude", "jeu", "micro", "voix", "volant")
NOMS = {"claude": "Claude", "jeu": "Le jeu", "micro": "Ton micro", "voix": "Sa voix", "volant": "Ton volant"}
PAR_DEFAUT = "Par défaut de Windows"
SUIVI_CONNEXION_S = 180    # après « Se connecter », on revérifie pendant 3 minutes
CONFIRMER_S = 15           # « Effacer ces données » demande un deuxième clic, dans ce délai
CAPTURE_S = 15             # temps laissé pour appuyer sur le bouton du volant
GENRES_REPONSE = {"inge": "Ingénieur", "annonce": "Ingénieur", "strategie": "Stratège", "annonce_strategie": "Stratège"}

REGLAGES = (  # (nom affiché, section, clé, [(valeur, libellé), ...])
    ("Longueur des réponses", "ingenieur", "style",
     [("court", "Très courtes"), ("normal", "Normales"), ("detaille", "Détaillées")]),
    ("Ton", "ingenieur", "ton", [("calme", "Calme"), ("motivant", "Motivant"), ("direct", "Direct")]),
    ("Il parle de lui-même", "annonces", "niveau",
     [("aucune", "Jamais"), ("critiques", "Alertes et « box » seulement"), ("importantes", "Quand ça compte"),
      ("toutes", "Souvent")]),
    ("Volume de la voix", "voix", "volume", [(str(v), f"{v} %") for v in (60, 80, 100, 120, 150)]),
    ("Effet radio", "voix", "effet_radio",
     [("0", "Voix propre"), ("35", "Léger"), ("60", "Radio"), ("80", "Radio franche")]),
    ("Bouton du volant", "radio", "mode_bouton",
     [("maintenir", "Maintenir pour parler"), ("bascule", "Un appui ouvre, un appui ferme")]),
    ("Garder mes données pour améliorer l'IA", "donnees", "recolte",
     [("oui", "Oui, sur ce PC seulement"), ("non", "Non")]),
)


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
        self._effacer_jusqua = 0.0
        self._connexion_jusqua = 0.0
        self._micros, self._sorties = [], []
        self._modele_teste = None
        self._ferme = threading.Event()
        self._suivi_refuse = False      # il a arrêté le suivi lui-même : ne pas le relancer tout seul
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
        threading.Thread(target=self._boucle, daemon=True, name="fenetre").start()
        if self._ligne:
            self._ligne.demarrer()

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
                "suivi": self._suivi() is not None,
                "demande": dict(self._demande) if self._demande else None,
                "controle": self._controle.bilan() if self._controle else None,
                "equipe": self._etat_equipe(),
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
            self._etat_radio = "demarrage"
            radio = Radio(self._cfg, self._manettes, journal=self._ecrire, niveau=self._recevoir_niveau,
                          fin=self._radio_finie, etat=self._changer_etat)
            radio.au_fil_ecran = self._au_fil
            radio.suivi, self._suivi_seul = self._suivi_seul, None  # la voix reprend la course déjà suivie
            radio.version = self._version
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

        self._suivi_refuse = False
        if self._suivi() is None and self._radio is None:
            self._tache("suivi", ouvrir, fin)

    def ne_plus_suivre(self):
        self._suivi_refuse = True
        with self._verrou:
            suivi, self._suivi_seul = self._suivi_seul, None
        if suivi:
            suivi.arreter()

    def direct(self):
        """La course vue de mon PC si je conduis ; sinon celle que l'équipe m'envoie. Jamais un mélange des deux."""
        moi, l = self._mon_direct(), self._ligne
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

    def _mon_direct(self):
        suivi = self._suivi()
        if suivi is None or not suivi.pret():
            return None
        d = tableau.direct(suivi, self._equipe(suivi))
        if d and self._ligne and self._ligne.active():
            d["depart"] = time.time() - (d["ecoule_h"] or 0) * 3600
            d = tableau.raccorder(d, self._ligne.precedent())
        return d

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
            "accepter": lambda: l.traiter(valeur, True), "refuser": lambda: l.traiter(valeur, False),
            "partager_plan": lambda: self._partager_plan(valeur), "compris": lambda: setattr(l, "erreur", "")}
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
        """Les plannings restés sur ce PC, pour les partager avec l'équipe."""
        return [{"id": p["id"], "nom": p.get("nom")} for p in self._lire("plannings.json", [])
                if isinstance(p, dict) and re.fullmatch(r"p\d+", str(p.get("id")))]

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
                return ia.repondre(q["texte"], (q.get("donnees") or "")[m.end() if m else 0:], afficher=lambda *a, **k: None,
                                   au_fil=lambda x: None)

        def fin(r):
            texte = f"L'IA n'a pas répondu. {message_erreur(r)}" if isinstance(r, Exception) else r or "Pas de réponse."
            self._ligne.repondre(q["id"], texte)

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
        p = tableau.preparer(self._archives.toutes(), circuit, voiture or None)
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
        return p

    def plans(self):
        """Les plannings enregistrés, dans l'ordre où ils ont été créés."""
        l = self._en_equipe()
        if l:
            p = sorted((l.lire(c) for c in l.cles("plan")), key=lambda x: str(x.get("id")))
            self._plans_donnes = {x["id"]: x for x in p}
            return json.loads(json.dumps(p))
        p = self._lire("plannings.json", [])
        return p if isinstance(p, list) else []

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
            avant, nouveaux = self._plans_donnes, {p["id"]: p for p in plans if re.fullmatch(r"p\d+", str(p.get("id")))}
            erreurs = [self._ecrire_equipe(f"plan:{n}", nouveaux.get(n)) for n in {**avant, **nouveaux}
                       if avant.get(n) != nouveaux.get(n)]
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
            self._demande = {"id": numero, "page": page, "texte": "", "action": None, "fini": False, "erreur": False}

        def au_fil(morceau):
            with self._verrou:
                brut[0] += morceau
                self._demande["texte"] = brut[0].split("PLAN:")[0].strip()

        def repondre():
            l = self._en_equipe()
            relais = l.contexte() if l and page == "direct" and not self._je_conduis() else None
            donnees = assistant.contexte(page, self._suivi(), question, self._session_vue, texte, relais)
            if l and l.ia_ailleurs():       # l'IA est sur le PC d'un équipier : c'est lui qui décide de l'envoi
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
                self._demande.update(texte=t or "Je n'ai pas de réponse.", action=action if page == "preparer" else None,
                                     erreur=rate, fini=True)
            if self._ligne and not rate and t and not self._ligne.ia_ailleurs():
                self._ligne.publier(question, t)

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
        s = suivi.dernier["session"]
        circuit = identifiant(s.get("circuit"), s.get("longueur_circuit_m"))
        return next((p for p in reversed(self.plans()) if p.get("circuit") == circuit), None)

    # ------------------------------------------------------------------ actions des panneaux
    def _agir(self, cle, action, valeur):
        if action == "reglage":  # valeur = [section, clé, valeur]
            section, nom, v = valeur
            permis = next((c for _, s, k, c in REGLAGES if (s, k) == (section, nom)), None)
            if permis is None or v not in [x for x, _ in permis]:
                return "Réglage inconnu."
            if (section, nom, v) == ("donnees", "recolte", "oui") and not recolte.active(self._cfg):
                recolte.repartir(config.dossier())
            self._modifier(section, nom, v)
            radio = self._radio
            if radio and nom == "effet_radio" and radio.voix is not None:
                radio.voix.effet_radio = float(v)
        elif action == "classique":
            self._ouvrir_classique()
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
                "menus": menus, "boutons": [
                    ["classique", "Tous les réglages"], ["voir_donnees", "Voir mes données"],
                    ["effacer_donnees", "Confirmer : tout effacer" if time.monotonic() < self._effacer_jusqua else "Effacer ces données"]]}

    def _recolter(self, ouvrir=False):
        """Range les données de la dernière session (ingenieur/recolte.py). Rien ne sort du PC."""
        dossier = config.dossier()

        def fin(r):
            fichier = dossier / recolte.DOSSIER / "bilan.txt"
            if ouvrir and fichier.exists():
                os.startfile(fichier) if sys.platform == "win32" else webbrowser.open(fichier.as_uri())

        self._tache("recolte", lambda: recolte.recolter(dossier, self._cfg), fin)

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
                radio = self._radio
                if n % 4 == 0:
                    if self._capture and time.monotonic() > self._capture:
                        self._manettes.annuler_capture()
                        self._capture = 0.0
                    if not self._capture:
                        self._verifier_volant()
                    if not radio and self._cfg["telemetrie"]["source"] == "lmu":
                        self._verifier_jeu()
                if n % 60 == 20 and self._en_equipe():
                    self._tache("essais", self._partager_essais)
                if n % 10 == 0 and self._en_equipe() and self._cfg["telemetrie"]["source"] == "lmu" \
                        and self._lampes["jeu"]["ok"] and not self._suivi_refuse:
                    self.suivre()       # en équipe, la course doit partir aux autres même si on oublie de la suivre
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
        from ingenieur.voix import cle_choix, libelle
        voulu = self._cfg["voix"]["sortie"]
        if voulu and self._sorties and not self._trouver(voulu, self._sorties):
            self._lampe("voix", False, f"« {voulu} » n'est pas branché. Branche-le ou choisis une autre sortie.")
            return
        self._lampe("voix", True, f"{libelle(self._cfg.get('voix', cle_choix('ingenieur')))}.")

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


def lancer(version="", essai=None):
    """Ouvre la fenêtre (bloquant). essai(fenetre, pont) : vérification automatique, puis fermeture."""
    import webview
    page = dossier_page() / "index.html"
    if not page.exists():
        raise FileNotFoundError(page)
    pont = Pont(version)
    fenetre = webview.create_window(edition.NOM, str(page), js_api=pont, width=1440, height=900,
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
