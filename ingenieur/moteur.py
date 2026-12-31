"""La radio : bouton > micro > reconnaissance vocale > Claude + télémétrie > voix.

Tourne dans un fil d'exécution à part pour que la fenêtre reste réactive.
L'application reçoit ce qui se passe par des fonctions de rappel (journal, niveau du micro...).
"""

import collections
import queue
import threading
import time

from ingenieur.cerveau import message_erreur
from ingenieur import agents, apprentissage, besoin, config, debrief, preparation, recolte, reponses_rapides, voisins
from ingenieur.cadence import Cadence
from ingenieur.contexte import estimer_jetons
from ingenieur.discipline import Discipline, tenir
from ingenieur.memoire_pilote import FiltreRetenir, MemoirePilote, lire_retenir, sans_retenir, sujets_refuses
from ingenieur.micro import FREQUENCE, Enregistreur, trouver_micro
from ingenieur.sources import ouvrir_suivi

FIN_ENREGISTREMENT_S = 0.25  # on écoute encore un quart de seconde après le relâchement (fin de mot)
MEMOIRE_CONVERSATION_S = 240
# Annonces spontanées (style CrewChief) : niveau réglé dans config.ini, [annonces] niveau
NIVEAUX_ANNONCES = {"aucune": 0, "critiques": 1, "importantes": 2, "toutes": 3}

_ecoutes = {}  # modèles de reconnaissance déjà chargés (pour relancer la radio sans attendre)


def charger_ecoute(modele, materiel):
    cle = (modele, materiel)
    if cle not in _ecoutes:
        from ingenieur.ecoute import Ecoute
        _ecoutes[cle] = Ecoute(modele, materiel)
    return _ecoutes[cle]


def mode_agents(cfg):
    """« deux » (stratège + ingénieur, réglage par défaut) ou « ingenieur_seul »."""
    m = cfg.get("agents", "mode", fallback="deux") if cfg.has_section("agents") else "deux"
    return "ingenieur_seul" if m.strip() == "ingenieur_seul" else "deux"


def creer_ingenieur(cfg, agent=None):
    """Le cerveau choisi dans les réglages : Claude, ChatGPT, Gemini... (abonnement ou clé API).
    agent : None = ingénieur unique (consignes complètes) ; « strategie » ou « ingenieur » = un des deux
    agents, briefé uniquement sur son rôle (ingenieur/agents.py)."""
    from ingenieur.cerveau import consignes_personnalisees
    from ingenieur.fournisseurs import creer
    consignes = agents.consignes_agent(agent, cfg) if agent else consignes_personnalisees(cfg)
    prenom = cfg.get("ingenieur", "prenom", fallback="").strip() if cfg.has_section("ingenieur") else ""
    return creer(cfg, consignes, prenom=prenom)


def creer_ia_lecons(cfg):
    """L'IA qui relit la radio après la session : même fournisseur que les réponses, ses propres consignes."""
    from ingenieur.fournisseurs import creer
    return creer(cfg, apprentissage.CONSIGNES_LECONS, avec_cfg=False)


class Radio(threading.Thread):
    """États envoyés à etat() : demarrage, prete, ecoute, comprehension, reflexion, parle, arret."""

    def __init__(self, cfg, manettes, journal, niveau=None, fin=None, etat=None):
        super().__init__(daemon=True, name="radio")
        self.cfg = cfg
        self.manettes = manettes
        self.journal = journal          # journal(texte, genre) ; genre : info, pilote, inge, erreur
        self.niveau = niveau or (lambda x: None)
        self.fin = fin or (lambda: None)
        self.etat = etat or (lambda e: None)
        self.arret = threading.Event()
        self._etait_appuye = False
        self._parole_ouverte = False
        self.appui_ecran = threading.Event()  # bouton « parler » de la fenêtre / barre d'espace
        self.ingenieur = None           # cerveau de l'ingénieur (gardé pour compatibilité)
        self.cerveaux = {}              # agent -> cerveau (stratège, ingénieur)
        self.suivi = None               # peut être fourni déjà lancé par la fenêtre (suivi sans la voix)
        self.veille = None  # analyse continue par Claude (ingenieur/veille.py)
        self.voix = None
        self.voix_strategie = None      # voix du stratège (la fenêtre règle son effet radio en direct)
        self.dernier_agent = None
        self.bouton_strategie_utilise = False
        self.au_fil_ecran = None        # au_fil_ecran(agent, morceau) : la fenêtre écrit la réponse pendant qu'il parle
        self.questions = collections.deque(maxlen=5)    # ses dernières phrases, pour savoir de qui il parle (« et lui ? »)
        self.derniers = {}              # agent -> (question, réponse) : chacun sait ce que l'autre a dit
        self.memoire = None             # ce que le pilote a demandé (ingenieur/memoire_pilote.py)
        self.radio_ecrite = None        # journal de la session, relu après coup (ingenieur/apprentissage.py)
        self.rappels = queue.Queue()    # grosses analyses finies en arrière-plan : (agent, texte, question)
        self.dernier_debrief = ""
        self.fabrique = None            # édition en équipe : fabrique(agent, creer) -> cerveau (ingenieur/equipe.py)
        self.silences = 0               # nombre de « stop » : une analyse lancée avant n'est plus dite, seulement écrite
        self.version = ""               # version de l'appli
        self.carnet = None              # ingenieur/carnet.py : ce qui a été calculé et répondu, pour la revue d'après course
        self.appli = {}                 # version et IA de cette radio, notées avec chaque phrase (ingenieur/recolte.py)

    # ------------------------------------------------------------------ bouton
    def appuye_strategie(self):
        """Le 2e bouton (facultatif) : parler directement au stratège."""
        try:
            b = self.cfg.getint("radio", "bouton_strategie", fallback=-1)
        except ValueError:
            return False
        return b >= 0 and self.manettes.est_appuye(self.cfg.get("radio", "manette_strategie", fallback=""), b)

    def appuye_brut(self):
        if self.appui_ecran.is_set():
            return True
        b = self.cfg.getint("volant", "bouton", fallback=-1)
        if b >= 0 and self.manettes.est_appuye(self.cfg.get("volant", "manette"), b):
            return True
        if self.cerveaux.get(agents.STRATEGIE) is not None and self.appuye_strategie():
            self.bouton_strategie_utilise = True
            return True
        return False

    def appuye(self):
        """Le pilote veut-il parler ? Mode « maintenir » : tant que le bouton est enfoncé.
        Mode « bascule » : un appui ouvre la radio, l'appui suivant la ferme."""
        brut = self.appuye_brut()
        if self.cfg.get("radio", "mode_bouton", fallback="maintenir") != "bascule":
            return brut
        if brut and not self._etait_appuye:
            self._parole_ouverte = not self._parole_ouverte
        self._etait_appuye = brut
        return self._parole_ouverte

    def coupure(self):
        """Faut-il se taire tout de suite ? Le pilote appuie, ou la radio s'arrête."""
        return self.arret.is_set() or self.appuye()

    def arreter(self):
        self.arret.set()

    def creer_cerveau(self, agent=None):
        creer = lambda: creer_ingenieur(self.cfg, agent)
        return self.fabrique(agent, creer) if self.fabrique else creer()

    def ia_ailleurs(self):
        """En équipe, l'IA peut être sur le PC d'un autre : rien ne part alors à la mienne."""
        return any(getattr(c, "a_distance", False) for c in self.cerveaux.values())

    # ------------------------------------------------------------------ boucle
    def run(self):
        try:
            self._boucle()
        except Exception as err:
            self.journal(f"La radio s'est arrêtée : {err}", "erreur")
        finally:
            for cerveau in set(self.cerveaux.values()) | ({self.ingenieur} - {None}):
                if hasattr(cerveau, "fermer"):
                    cerveau.fermer()
            if self.veille is not None:
                self.veille.arreter()
            if self.suivi is not None:
                self.suivi.arreter()
            self.etat("arret")
            self.fin()

    def _boucle(self):
        c = self.cfg
        self.etat("demarrage")
        self.journal("Démarrage de la radio...", "info")
        deux = mode_agents(c) == "deux"
        if deux:
            self.cerveaux = {a: self.creer_cerveau(a) for a in (agents.INGENIEUR, agents.STRATEGIE)}
        else:
            self.cerveaux = {agents.INGENIEUR: self.creer_cerveau()}
        self.ingenieur = self.cerveaux[agents.INGENIEUR]
        for cerveau in self.cerveaux.values():
            if hasattr(cerveau, "prechauffer"):
                # Claude Code démarre pendant que le reste se charge.
                threading.Thread(target=cerveau.prechauffer, daemon=True).start()
        self.journal("Chargement de la reconnaissance vocale...", "info")
        try:
            ecoute = charger_ecoute(c["ecoute"]["modele"], c["ecoute"]["materiel"])
        except Exception as err:
            raise RuntimeError("reconnaissance vocale impossible à charger (modèle pas téléchargé ? "
                               f"Internet ? voir l'étape 3) : {err}") from err
        from ingenieur.voix import Voix
        v = c["voix"]
        ton = c.get("ingenieur", "ton", fallback="energique")
        voix = self.voix = Voix.depuis_config(v, ton=ton)  # la fenêtre peut régler l'effet radio en direct
        if deux:
            self.voix_strategie = Voix.depuis_config(v, agent="strategie", ton=ton)
        if v["sortie"] and not voix.sortie_trouvee:
            self.journal(f"Sortie audio « {v['sortie']} » introuvable : j'utilise celle par défaut.", "erreur")
        self.journal(f"La voix sort dans « {voix.nom_sortie()} ». Si tu ne l'entends pas, choisis ton casque dans "
                     "les réglages, « Où l'entendre ».", "info")
        micro = Enregistreur(trouver_micro(c["micro"]["appareil"]), self.niveau, c["micro"]["appareil"])
        self.journal("Démarrage du suivi de course (télémétrie lue 10 fois par seconde)...", "info")
        suivi = self.suivi = self.suivi or ouvrir_suivi(c["telemetrie"]["source"])
        # --- analyse continue par Claude (veille) : réglage [veille] niveau
        niveau_veille = c.get("veille", "niveau", fallback="arret")
        if niveau_veille != "arret" and not self.ia_ailleurs():
            from ingenieur.veille import Veille, creer_ingenieur_veille, estimation
            self.veille = Veille(suivi, creer_ingenieur_veille(c), niveau_veille, self.journal)
            self.veille.start()
            self.journal("Analyse continue : " + estimation(niveau_veille)["texte"], "info")
        # --- fin veille
        niveau_annonces = NIVEAUX_ANNONCES.get(c.get("annonces", "niveau", fallback="critiques"), 1)
        cadence = self.cadence = Cadence.depuis_config(c, suivi)  # limite par tour (ligne droite en option)
        self.ouvrir_memoire()
        cadence.pilote = self.memoire
        cadence.temoin = self.noter_alerte
        if self.veille is not None:
            self.veille.pilote = self.memoire
        self.relire_radio()  # une session fermée avant d'avoir été relue
        self.bilan = debrief.Bilan()  # pertes virage par virage, pour le débrief
        mode = "l'IA de l'équipe" if self.ia_ailleurs() else "ton abonnement" if getattr(self.ingenieur, "abonnement", False) else "ta clé API"
        if deux:
            self.journal(f"Radio prête : stratège et ingénieur en ligne (réponses avec {mode}). "
                         "Garde le bouton appuyé pour parler ; dis « stratège » ou « ingé » pour choisir.", "info")
        else:
            self.journal(f"Radio prête (réponses avec {mode}). Garde le bouton appuyé pour parler.", "info")
        try:
            voix.dire("Radio OK.", interrompre=self.arret.is_set)
        except Exception as err:
            self.journal(f"Pas de son pour l'instant : {err}. Les réponses s'affichent ici.", "erreur")
        if voix.dernier_moteur and voix.dernier_moteur != voix.moteur:
            nom = {"edge": "la voix en ligne", "kitten": "la voix sur ton PC",
                   "windows": "Windows (robotique)"}.get(voix.dernier_moteur, voix.dernier_moteur)
            self.journal(f"La voix choisie ne répond pas encore : j'utilise {nom} en attendant.", "info")

        # Un micro débranché ou une voix en panne ne doit pas couper la radio en pleine course : on le dit
        # une fois dans le journal et on reprend.
        derniere_erreur = None
        while not self.arret.is_set():
            try:
                self._servir(ecoute, voix, micro, suivi, cadence, niveau_annonces, deux)
            except Exception as err:
                micro.arreter()
                if str(err) != derniere_erreur:
                    derniere_erreur = str(err)
                    self.journal(f"Problème, je continue : {err}", "erreur")
                self.arret.wait(1)

    def _servir(self, ecoute, voix, micro, suivi, cadence, niveau_annonces, deux):
        """La radio en service : annonces spontanées, et question → réponse à chaque appui du pilote."""
        deja_appuye = False
        while not self.arret.is_set():
            self.etat("prete")
            if not deja_appuye:
                while not self.appuye():
                    if self.arret.is_set():
                        return
                    # Pendant l'attente : annonces spontanées (carburant, drapeaux, dégâts...)
                    self.bilan.observer(suivi)
                    if cadence.niveau(niveau_annonces) >= 2 or self.memoire.veut("coaching"):  # conseils de pilotage
                        self.coaching(suivi, cadence)
                    self.suivre_session(suivi)
                    self.memoire.silence.observer()
                    if self.bilan.session_terminee(suivi):
                        coupe = self.dire_debrief(suivi, muet=self.reste_discret(cadence))
                        self.relire_radio(finie=True)
                        if coupe:
                            break  # le pilote a appuyé pendant le débrief
                    if self.dire_rappel():
                        break
                    # (en ligne droite seulement, sauf urgence ; réparties entre stratège et ingénieur)
                    prochaine = cadence.prochaine(niveau_annonces) if niveau_annonces else None
                    if prochaine:
                        priorite, categorie, annonce = prochaine
                        self.coaching_dit(suivi, annonce)
                        annonce = voisins.corriger(annonce, suivi)  # la piste a pu changer depuis qu'elle attend
                        qui = agents.agent_annonce(categorie) if deux else agents.INGENIEUR
                        self.etat("parle")
                        self.journal(annonce, "annonce_strategie" if qui == agents.STRATEGIE else "annonce")
                        suivi.noter_annonce(annonce)
                        coupe = bool(self.voix_de(qui).dire(annonce, interrompre=self.coupure))
                        self.memoire.silence.parole(categorie, priorite)
                        self.noter("annonce", annonce, categorie=categorie, coupe=coupe)
                        if coupe:
                            break  # le pilote a appuyé pour parler
                        self.etat("prete")
                    time.sleep(0.01)
                if self.arret.is_set():
                    return
            if deja_appuye:
                self.memoire.silence.parole()     # il vient de couper la voix
            self.memoire.silence.ecoute()
            deja_appuye = False

            self.etat("ecoute")
            self.bouton_strategie_utilise = False
            micro.demarrer()
            voix.bip(aigu=True)
            while self.appuye() and not self.arret.is_set():
                time.sleep(0.01)
            time.sleep(FIN_ENREGISTREMENT_S)
            son = micro.arreter()
            voix.bip(aigu=False)
            if len(son) < 0.4 * FREQUENCE:
                continue

            self.etat("comprehension")
            debut = time.monotonic()
            question = ecoute.transcrire(son)
            if not question:
                self.journal("(rien compris)", "info")
                voix.dire("Répète ?")
                continue
            self.journal(f"{question}   [{time.monotonic() - debut:.1f} s]", "pilote")

            self.noter("pilote", question)
            self.questions.append(question)
            # « Parle moins », « pas besoin de me dire... » : appliqué dans la seconde, sans IA, en piste ou au garage
            reaction = self.memoire.entendre(question, veille_active=self.veille is not None)
            if reaction and reaction.silence:
                self.tout_abandonner(cadence)
            if reaction and reaction.note and not reaction.reponse:
                self.journal(f"[{reaction.note}]", "info")
            if reaction and reaction.reponse:
                self.journal(reaction.reponse + (f"   [{reaction.note}]" if reaction.note else ""), "inge")
                self.noter("ingenieur", reaction.reponse)
                self.etat("parle")
                deja_appuye = bool(voix.dire(reaction.reponse, interrompre=self.coupure))
            if reaction and (not reaction.continuer or deja_appuye):
                continue

            if not suivi.pret():
                message = suivi.erreur or suivi.instantane().get("message", "Pas encore en piste.")
                self.journal(f"Télémétrie : {message}", "info")
                agent = self.choisir_agent(question)
                tableau = preparation.hors_piste(question, self.memoire, agent if deux else None, self.dernier_debrief, suivi)
                if getattr(self.cerveaux[agent], "a_distance", False):
                    deja_appuye = self.analyser_au_calme(question, tableau, agent, deux)
                    continue
                self.etat("reflexion")
                self.jetons = estimer_jetons(tableau) + estimer_jetons(getattr(self.cerveaux[agent], "consignes", ""))
                deja_appuye = self._repondre(question, tableau, self.voix_de(agent), self.cerveaux[agent],
                                             agent if deux else None, mots_max=None)
                continue
            if debrief.est_demande(question):
                self.dernier_agent = agents.INGENIEUR
                deja_appuye = self.dire_debrief(suivi)
                continue
            self.oublier_vieux_echanges()
            agent = self.choisir_agent(question)
            cerveau, voix_agent = self.cerveaux[agent], self.voix_de(agent)
            genre = "strategie" if agent == agents.STRATEGIE else "inge"
            q = agents.sans_appel(question) if deux else question
            rapide = reponses_rapides.repondre(q, suivi)
            if rapide:
                # question simple : la réponse est déjà calculée, la voix part tout de suite, sans IA
                self.etat("parle")
                self.journal(f"{rapide}   [réponse immédiate, sans IA]", genre)
                if self.carnet:
                    self.carnet.question(suivi)
                cerveau.echanges.append((question, rapide))
                self.derniers[agent] = (question, rapide)
                deja_appuye = bool(voix_agent.dire(rapide, interrompre=self.coupure))
                self.noter(genre if genre == "strategie" else "ingenieur", rapide, coupe=deja_appuye)
                self.memoire.silence.parole()
                continue
            try:
                tableau = self.tableau(suivi, q, agent if deux else None)
            except Exception as err:
                self.journal(f"Télémétrie illisible : {err}", "erreur")
                voix_agent.dire("Je n'arrive pas à lire la télémétrie.")
                continue

            if besoin.grosse_analyse(q) or getattr(cerveau, "a_distance", False):
                deja_appuye = self.analyser_au_calme(question, tableau, agent, deux)
                continue
            self.etat("reflexion")
            self.jetons = estimer_jetons(tableau) + estimer_jetons(getattr(cerveau, "consignes", ""))
            limite = besoin.comprendre(q, suivi, self.memoire.volume).coupure
            deja_appuye = self._repondre(question, tableau, voix_agent, cerveau, agent, mots_max=limite)
            self.memoire.silence.parole()

    def tout_abandonner(self, cadence):
        """« Stop » : les annonces en attente et les analyses en cours ne seront plus dites (les urgences, si ; ce qui
        change sa course attendra le bon moment)."""
        self.silences += 1
        cadence.attente = [a for a in cadence.attente if self.memoire.autorise(a[0], a[1]) or self.memoire.plus_tard(a[0], a[1])]
        while True:
            try:
                agent, texte, _ = self.rappels.get_nowait()
            except queue.Empty:
                return
            self.journal(texte, "strategie" if agent == agents.STRATEGIE else "inge")

    def reste_discret(self, cadence):
        """Débrief de fin et leçons retenues : écrits, mais pas dits, sauf s'il veut une radio plus bavarde."""
        niveau = NIVEAUX_ANNONCES.get(self.cfg.get("annonces", "niveau", fallback="critiques"), 1)
        return self.memoire.volume == "urgences" or (cadence.niveau(niveau) if cadence is not None else niveau) < 2

    def dire_debrief(self, suivi, muet=False):
        """Débrief calculé en local, dit par l'ingénieur, détaillé dans le journal et gardé dans l'historique.
        muet : il a dit « stop », le débrief de fin de session s'écrit sans être dit.
        Renvoie True si le pilote a appuyé pour parler pendant qu'on le disait."""
        d = debrief.calculer(suivi, getattr(self, "bilan", None))
        self.etat("prete" if muet else "parle")
        self.journal(debrief.texte_complet(d) + "   [débrief local, sans IA]", "inge")
        if d:
            debrief.enregistrer(d, getattr(suivi, "dossier_historique", None))
            self.derniers[agents.INGENIEUR] = ("débrief", debrief.texte_radio(d))
            self.dernier_debrief = debrief.texte_complet(d)
        if muet:
            return False
        self.noter("ingenieur", debrief.texte_radio(d))
        coupe = bool(self.voix.dire(debrief.texte_radio(d), interrompre=self.coupure))
        self.etat("prete")
        return coupe

    # ------------------------------------------------------------------ apprendre du pilote
    def ouvrir_memoire(self):
        """La mémoire du pilote et le journal de la radio, dans le dossier des réglages."""
        dossier = config.dossier()
        self.memoire = MemoirePilote(dossier / "pilote.json")
        self.memoire.silence.suivi = self.suivi     # « stop » se comprend d'après la piste
        self.memoire.nouvelle_session()
        if self.apprend():
            from ingenieur.fournisseurs import modele
            self.appli = {"version": self.version, "ia": modele(self.cfg)}
            self.radio_ecrite = apprentissage.JournalRadio(dossier / "radio")
        n = len(self.memoire.lister())
        if n:
            self.journal(f"Je me souviens de {n} consigne{'s' if n > 1 else ''} de ta part : "
                         + " ".join(f"({i}) {c['texte']}" for i, c in enumerate(self.memoire.lister(), 1)), "info")

    def apprend(self):
        """[memoire] apprentissage = oui (défaut) : garder la radio sur le PC et la relire après la session."""
        return self.cfg.get("memoire", "apprentissage", fallback="oui").strip().lower() in ("oui", "1", "true", "on")

    def noter(self, genre, texte, **plus):
        if self.radio_ecrite is not None and texte:
            self.radio_ecrite.noter(genre, texte, **plus, situation=recolte.situation(self.suivi),
                                    appli=self.appli)

    def noter_alerte(self, priorite, categorie, texte, permise):
        if self.carnet:
            self.carnet.noter("alerte", priorite=priorite, categorie=categorie, texte=texte, permise=permise)

    def noter_echange(self, question, tableau, agent, cerveau, **plus):
        """Un échange avec l'IA, en entier : ce qu'elle a reçu, ce qu'elle a répondu, ce qui a été dit."""
        if self.carnet:
            from ingenieur.carnet import quelle_ia
            self.carnet.noter("echange", question=question, agent=agent, tableau=tableau, ia={"pc_central": True} if getattr(cerveau, "a_distance", False) else quelle_ia(self.cfg),
                              premier_mot_s=getattr(cerveau, "premier_mot_s", None), **plus)

    def suivre_session(self, suivi):
        """Nouvelle session dans le jeu : les consignes « pour l'instant » et l'objectif du jour s'effacent."""
        cle = getattr(suivi, "cle_session", None)
        if cle is None or cle == getattr(self, "_cle_session", None):
            return
        if getattr(self, "_cle_session", None) is not None:
            self.memoire.nouvelle_session()
            self.bilan = debrief.Bilan()  # chaque session a son débrief (essais, qualification, course)
        self._cle_session = cle

    def relire_radio(self, finie=False):
        """Relit en arrière-plan les sessions pas encore relues, puis dit au pilote ce qui en est retenu."""
        if self.radio_ecrite is None:
            return
        if finie:
            self.radio_ecrite.suivant()
        if self.ia_ailleurs():
            return                      # l'IA de l'équipe est sur un autre PC : relu une autre fois

        def travail():
            for fichier in apprentissage.a_relire(self.radio_ecrite.dossier, sauf=self.radio_ecrite.fichier):
                try:
                    for phrase in apprentissage.apprendre(fichier, self.memoire, lambda: creer_ia_lecons(self.cfg)):
                        self.rappels.put((agents.INGENIEUR, phrase, None))
                except Exception as err:  # Internet coupé, quota... : on réessaiera au prochain lancement
                    self.journal(f"Relecture de la radio remise à plus tard : {message_erreur(err)}", "info")
                    return
        threading.Thread(target=travail, daemon=True, name="relecture-radio").start()

    # ------------------------------------------------------------------ « je regarde et je reviens vers toi »
    def analyser_au_calme(self, question, tableau, agent, deux):
        """Grosse analyse : l'agent le dit, travaille en arrière-plan (la radio reste libre), puis rappelle le pilote."""
        voix = self.voix_de(agent)
        loin = getattr(self.cerveaux[agent], "a_distance", False)
        attente = self.cerveaux[agent].attente if loin else "Je regarde, je reviens vers toi."
        self.journal(attente, "strategie" if agent == agents.STRATEGIE else "inge")
        echanges, silences, debut = list(self.cerveaux[agent].echanges), self.silences, time.monotonic()

        def travail():
            cerveau = None
            try:
                # Un cerveau à part : celui de la radio doit pouvoir répondre à une autre question pendant ce temps.
                cerveau = self.creer_cerveau(agent if deux else None)
                cerveau.echanges = echanges
                brut = cerveau.repondre(question, tableau, au_fil=lambda morceau: None)
                texte = self.apprendre_de(brut, question)
                self.noter_echange(question, tableau, agent, cerveau, brut=brut, dit=texte, analyse=True,
                                   duree_s=round(time.monotonic() - debut, 1))
                if self.silences != silences:  # il a dit stop entre-temps
                    self.journal(texte, "strategie" if agent == agents.STRATEGIE else "inge")
                    return
                self.rappels.put((agent, texte, question))
            except Exception as err:
                self.noter_echange(question, tableau, agent, cerveau, erreur=str(err), analyse=True)
                self.rappels.put((agent, ("" if loin else "Analyse impossible. ") + message_erreur(err), question))
            finally:
                if cerveau is not None and hasattr(cerveau, "fermer"):
                    cerveau.fermer()
        threading.Thread(target=travail, daemon=True, name="analyse").start()
        self.etat("parle")
        return bool(voix.dire(attente, interrompre=self.coupure))

    def dire_rappel(self):
        """Dit la prochaine analyse prête. Renvoie True si le pilote a appuyé pour parler."""
        try:
            agent, texte, question = self.rappels.get_nowait()
        except queue.Empty:
            return False
        texte = voisins.corriger(texte, self.suivi)
        if question:
            self.derniers[agent] = (question, texte)
            self.cerveaux[agent].echanges.append((question, texte))
        self.journal(texte, "strategie" if agent == agents.STRATEGIE else "inge")
        if not question and self.memoire is not None and self.reste_discret(self.cadence):
            return False  # il n'a rien demandé : c'est écrit dans le journal, on ne le dérange pas
        self.etat("parle")
        self.noter("strategie" if agent == agents.STRATEGIE else "ingenieur", texte)
        coupe = bool(self.voix_de(agent).dire(texte, interrompre=self.coupure))
        if self.memoire is not None:
            self.memoire.silence.parole()
        self.etat("prete")
        return coupe

    def apprendre_de(self, reponse, question=""):
        """Garde ce que l'IA a repéré comme consigne du pilote ([RETENIR ...]) et renvoie la réponse sans cette ligne."""
        for portee, muets, texte in lire_retenir(reponse):
            muets = sujets_refuses(question, muets)
            c = self.memoire.ajouter(texte, muets=muets, portee=portee) if self.memoire is not None else None
            if c:
                self.journal(f"Consigne retenue : {c['texte']}", "info")
        return sans_retenir(reponse)

    def coaching(self, suivi, cadence):
        """Conseils de pilotage dits par l'ingénieur, via la cadence des annonces : la priorité du coach du suivi
        (une seule cause à la fois, seulement si elle se répète) et les progrès (« c'est mieux au virage 10 »).
        Sans coach dans le suivi : les conseils du bilan local (ingenieur/debrief.py)."""
        coach = getattr(suivi, "coach", None)
        if coach is None:
            conseil = self.bilan.prendre_conseil()
            if conseil:
                cadence.ajouter(3, "coaching", conseil)
            return
        maintenant = time.monotonic()
        if maintenant - getattr(self, "_coach_vu", 0) < 2:
            return  # le coach ne change qu'à chaque tour : pas la peine de l'interroger 100 fois par seconde
        self._coach_vu = maintenant
        try:
            pr = coach.priorite()
            progres = coach.progres()
        except Exception:
            return
        if not hasattr(self, "_conseils_coach"):
            self._conseils_coach = {}
        if pr and pr.get("conseil") and pr.get("cle"):
            self._conseils_coach[pr["conseil"]] = pr["cle"]
            cadence.ajouter(2 if (pr.get("perte_s") or 0) >= 0.3 else 3, "coaching", pr["conseil"])
        for p in progres or []:
            if p.get("texte"):
                cadence.ajouter(3, "coaching", p["texte"])

    def coaching_dit(self, suivi, annonce):
        """Un conseil du coach vient d'être dit : le coach ne le redira pas tant que l'erreur n'empire pas."""
        cle = getattr(self, "_conseils_coach", {}).pop(annonce, None)
        coach = getattr(suivi, "coach", None)
        if cle and coach is not None:
            try:
                coach.marquer_annonce(cle)
            except Exception:
                pass

    # ------------------------------------------------------------------ deux agents
    def voix_de(self, agent):
        return self.voix_strategie if agent == agents.STRATEGIE and self.voix_strategie else self.voix

    def oublier_vieux_echanges(self):
        """Après quelques minutes sans parler, on ne reprend plus la conversation d'avant : dix minutes plus tard, « Attaque, et
        franchement ! » était encore rappelé à l'IA, qui le répétait."""
        maintenant = time.monotonic()
        if maintenant - getattr(self, "_derniere_parole", maintenant) > MEMOIRE_CONVERSATION_S:
            self.derniers.clear()
            while len(self.questions) > 1:      # la dernière est celle qu'il vient de poser
                self.questions.popleft()
            for c in self.cerveaux.values():
                getattr(c, "echanges", []).clear()
        self._derniere_parole = maintenant

    def choisir_agent(self, question):
        """Stratège ou ingénieur ? 2e bouton = stratège ; sinon appel explicite, sujet, ou suite de l'échange."""
        if agents.STRATEGIE not in self.cerveaux:
            agent = agents.INGENIEUR
        elif self.bouton_strategie_utilise:
            agent = agents.STRATEGIE
        else:
            agent = agents.choisir_agent(question, self.dernier_agent)
        self.dernier_agent = agent
        return agent

    def tableau(self, suivi, question, agent=None):
        """Le tableau de bord envoyé à l'agent : briefing + détail des sujets de la question, plus, pour le
        stratège, les scénarios déjà chiffrés, ce que l'autre agent vient de dire, et ce que le pilote attend de lui."""
        autre = None
        if agent:
            nom = agents.STRATEGIE if agent == agents.INGENIEUR else agents.INGENIEUR
            if nom in self.derniers:
                autre = (agents.NOMS[nom], *self.derniers[nom])
        return preparation.tableau(suivi, question, agent, memoire=self.memoire, cfg=self.cfg, autre=autre,
                                   precedents=[x for x in self.questions if x != question])

    def _repondre(self, question, etat, voix, cerveau=None, agent=None, mots_max=None):
        """Claude écrit la réponse pendant que la voix lit les phrases déjà finies.
        mots_max : au-delà, le bavardage n'est pas lu (ingenieur/discipline.py) ; None = conversation libre au garage."""
        cerveau = cerveau or self.ingenieur
        parole = voix.parole()
        resultat = {"tableau": etat}
        self._derniere_question = question
        debut = time.monotonic()

        def au_fil(morceau):
            if parole.annule:
                return  # le pilote a repris la parole : la suite ne sert plus qu'au journal
            if not resultat.get("parle"):
                resultat["parle"] = True
                self.etat("parle")
            if self.au_fil_ecran:
                self.au_fil_ecran(agent, morceau)
            parole.ajouter(morceau)
        def corriger(phrase):
            return voisins.corriger(phrase, self.suivi)

        discipline = Discipline(au_fil, mots_max, corriger, question) if mots_max else None
        au_fil = FiltreRetenir(discipline or au_fil)  # la ligne [RETENIR ...] n'est jamais lue à voix haute

        def demander():
            try:
                resultat["brut"] = cerveau.repondre(question, etat, au_fil=au_fil)
                texte = self.apprendre_de(resultat["brut"], question)
                if discipline:
                    discipline.terminer()
                    texte = discipline.dit or tenir(texte, mots_max, corriger, question)  # le journal garde ce qui a été dit
                resultat["texte"] = texte
                if cerveau.echanges:
                    cerveau.echanges[-1] = (question, resultat["texte"])
                parole.terminer()
            except Exception as err:
                resultat["erreur"] = message_erreur(err)
                parole.terminer(resultat["erreur"])

        fil = threading.Thread(target=demander, daemon=True)
        fil.start()
        coupe = parole.attendre(self.coupure)
        if coupe:
            # Le pilote reprend la parole : on l'écoute tout de suite, la réponse finit de s'écrire à côté.
            threading.Thread(target=self._conclure, daemon=True,
                             args=(fil, question, resultat, debut, parole, cerveau, agent, True)).start()
        else:
            self._conclure(fil, question, resultat, debut, parole, cerveau, agent)
        return coupe

    def _conclure(self, fil, question, resultat, debut, parole, cerveau, agent, coupe=False):
        """Attend la fin de la réponse écrite, puis la note dans le journal avec les délais."""
        fil.join()
        self.noter_echange(question, resultat["tableau"], agent, cerveau, brut=resultat.get("brut"), dit=resultat.get("texte"),
                           erreur=resultat.get("erreur"), coupe=bool(coupe), voix_s=parole.debut_lecture_s,
                           duree_s=round(time.monotonic() - debut, 1), jetons=getattr(self, "jetons", None))
        if "erreur" in resultat:
            if not coupe:  # réponse abandonnée par le pilote : son erreur ne l'intéresse plus
                self.journal(resultat["erreur"], "erreur")
        else:
            duree = time.monotonic() - debut
            mot = getattr(cerveau, "premier_mot_s", None)
            # Ce qui compte en course : le délai avant d'ENTENDRE la réponse (pas sa durée totale)
            ecoute = parole.debut_lecture_s
            delais = []
            if mot is not None:
                delais.append(f"Claude {mot:.1f} s")
            if ecoute is not None:
                delais.append(f"voix {ecoute:.1f} s")
            delais.append(f"fini {duree:.0f} s")
            if getattr(self, "jetons", None):
                delais.append(f"≈{self.jetons / 1000:.1f} k jetons envoyés")
            if getattr(cerveau, "abonnement", False):
                detail = ", ".join(delais) + ", inclus dans l'abonnement"
            else:
                detail = ", ".join(delais) + f", {getattr(cerveau, 'dernier_cout', 0) * 100:.3f} centime"
            self.noter("strategie" if agent == agents.STRATEGIE else "ingenieur", resultat["texte"], coupe=bool(coupe))
            if agent and self._derniere_question is question:  # sinon une question plus récente a déjà sa réponse
                self.derniers[agent] = (question, resultat["texte"])
            self.journal(f"{resultat['texte']}   [{detail}]", "strategie" if agent == agents.STRATEGIE else "inge")
            if mot is not None and mot > 6 and not getattr(self, "_conseil_latence", False):
                self._conseil_latence = True
                self.journal("Astuce : réponses lentes ? Choisis Haiku 5.5 (étape 1), c'est le plus rapide en course.", "info")
