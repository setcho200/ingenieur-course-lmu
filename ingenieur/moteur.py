"""La radio : bouton > micro > reconnaissance vocale > Claude + télémétrie > voix.

Tourne dans un fil d'exécution à part pour que la fenêtre reste réactive.
L'application reçoit ce qui se passe par des fonctions de rappel (journal, niveau du micro...).
"""

import threading
import time

from ingenieur.cerveau import IngenieurCourse, message_erreur
from ingenieur.contexte import construire_contexte, estimer_jetons
from ingenieur import reponses_rapides
from ingenieur.micro import FREQUENCE, Enregistreur, trouver_micro
from ingenieur.sources import ouvrir_suivi

FIN_ENREGISTREMENT_S = 0.25  # on écoute encore un quart de seconde après le relâchement (fin de mot)
# Annonces spontanées (style CrewChief) : niveau réglé dans config.ini, [annonces] niveau
NIVEAUX_ANNONCES = {"aucune": 0, "critiques": 1, "importantes": 2, "toutes": 3}

_ecoutes = {}  # modèles de reconnaissance déjà chargés (pour relancer la radio sans attendre)


def charger_ecoute(modele, materiel):
    cle = (modele, materiel)
    if cle not in _ecoutes:
        from ingenieur.ecoute import Ecoute
        _ecoutes[cle] = Ecoute(modele, materiel)
    return _ecoutes[cle]


def creer_ingenieur(cfg):
    """Le cerveau choisi dans les réglages : abonnement (via Claude Code) ou clé API."""
    from ingenieur.cerveau import consignes_personnalisees
    c = cfg["cerveau"]
    consignes = consignes_personnalisees(cfg)
    prenom = cfg.get("ingenieur", "prenom", fallback="").strip() if cfg.has_section("ingenieur") else ""
    if c.get("mode", "abonnement") == "abonnement":
        from ingenieur.claude_code import IngenieurClaudeCode
        return IngenieurClaudeCode(c["modele"], c["effort"], consignes=consignes, prenom=prenom, cfg=cfg)
    return IngenieurCourse(c["modele"], c["effort"], cle_api=c["cle_api"], consignes=consignes, prenom=prenom, cfg=cfg)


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
        self.ingenieur = None
        self.suivi = None
        self.veille = None  # analyse continue par Claude (ingenieur/veille.py)
        self.voix = None

    # ------------------------------------------------------------------ bouton
    def appuye_brut(self):
        if self.appui_ecran.is_set():
            return True
        b = self.cfg.getint("volant", "bouton", fallback=-1)
        return b >= 0 and self.manettes.est_appuye(self.cfg.get("volant", "manette"), b)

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

    def arreter(self):
        self.arret.set()

    # ------------------------------------------------------------------ boucle
    def run(self):
        try:
            self._boucle()
        except Exception as err:
            self.journal(f"La radio s'est arrêtée : {err}", "erreur")
        finally:
            if self.ingenieur is not None and hasattr(self.ingenieur, "fermer"):
                self.ingenieur.fermer()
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
        self.ingenieur = creer_ingenieur(c)
        if hasattr(self.ingenieur, "prechauffer"):
            # Claude Code démarre pendant que le reste se charge.
            threading.Thread(target=self.ingenieur.prechauffer, daemon=True).start()
        self.journal("Chargement de la reconnaissance vocale...", "info")
        try:
            ecoute = charger_ecoute(c["ecoute"]["modele"], c["ecoute"]["materiel"])
        except Exception as err:
            raise RuntimeError("reconnaissance vocale impossible à charger (modèle pas téléchargé ? "
                               f"Internet ? voir l'étape 3) : {err}") from err
        from ingenieur.voix import Voix
        v = c["voix"]
        voix = self.voix = Voix.depuis_config(v)  # la fenêtre peut régler l'effet radio en direct
        if v["sortie"] and not voix.sortie_trouvee:
            self.journal(f"Sortie audio « {v['sortie']} » introuvable : j'utilise celle par défaut.", "erreur")
        micro = Enregistreur(trouver_micro(c["micro"]["appareil"]), self.niveau)
        self.journal("Démarrage du suivi de course (télémétrie lue 10 fois par seconde)...", "info")
        suivi = self.suivi = ouvrir_suivi(c["telemetrie"]["source"])
        # --- analyse continue par Claude (veille) : réglage [veille] niveau
        niveau_veille = c.get("veille", "niveau", fallback="arret")
        if niveau_veille != "arret":
            from ingenieur.veille import Veille, creer_ingenieur_veille, estimation
            self.veille = Veille(suivi, creer_ingenieur_veille(c), niveau_veille, self.journal)
            self.veille.start()
            self.journal("Analyse continue : " + estimation(niveau_veille)["texte"], "info")
        # --- fin veille
        niveau_annonces = NIVEAUX_ANNONCES.get(c.get("annonces", "niveau", fallback="importantes"), 2)
        mode = "ton abonnement Claude" if getattr(self.ingenieur, "abonnement", False) else "ta clé API"
        self.journal(f"Radio prête (réponses avec {mode}). Garde le bouton appuyé pour parler.", "info")
        voix.dire("Radio OK, je t'écoute.")
        if voix.dernier_moteur and voix.dernier_moteur != "edge":
            nom = {"supertonic": "Supertonic (hors ligne)", "piper": "Piper (hors ligne)",
                   "windows": "Windows (robotique : Internet ? sinon télécharge Supertonic)"}.get(voix.dernier_moteur,
                                                                                                voix.dernier_moteur)
            self.journal(f"Voix utilisée : {nom}.", "info")

        deja_appuye = False
        while not self.arret.is_set():
            self.etat("prete")
            if not deja_appuye:
                while not self.appuye():
                    if self.arret.is_set():
                        return
                    # Pendant l'attente : annonces spontanées (carburant, drapeaux, dégâts...)
                    annonce = suivi.prendre_alerte(niveau_annonces) if niveau_annonces else None
                    if annonce:
                        self.etat("parle")
                        self.journal(annonce, "annonce")
                        suivi.noter_annonce(annonce)
                        if voix.dire(annonce, interrompre=self.appuye):
                            break  # le pilote a appuyé pour parler
                        self.etat("prete")
                    time.sleep(0.01)
                if self.arret.is_set():
                    return
            deja_appuye = False

            self.etat("ecoute")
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
                voix.dire("Pas compris, répète.")
                continue
            self.journal(f"{question}   [{time.monotonic() - debut:.1f} s]", "pilote")

            if not suivi.pret():
                message = suivi.erreur or suivi.instantane().get("message", "Pas encore en piste.")
                self.journal(f"Télémétrie : {message}", "info")
                voix.dire("Je n'ai pas encore de télémétrie, tu n'es pas en piste.")
                continue
            rapide = reponses_rapides.repondre(question, suivi)
            if rapide:
                # question simple : la réponse est déjà calculée, la voix part tout de suite, sans IA
                self.etat("parle")
                self.journal(f"{rapide}   [réponse immédiate, sans IA]", "inge")
                self.ingenieur.echanges.append((question, rapide))
                deja_appuye = bool(voix.dire(rapide, interrompre=self.appuye))
                continue
            try:
                tableau = construire_contexte(suivi, question)  # briefing + détail des sujets de la question
            except Exception as err:
                self.journal(f"Télémétrie illisible : {err}", "erreur")
                voix.dire("Je n'arrive pas à lire la télémétrie.")
                continue

            self.etat("reflexion")
            self.jetons = estimer_jetons(tableau) + estimer_jetons(getattr(self.ingenieur, "consignes", ""))
            deja_appuye = self._repondre(question, tableau, voix)

    def _repondre(self, question, etat, voix):
        """Claude écrit la réponse pendant que la voix lit les phrases déjà finies."""
        parole = voix.parole()
        resultat = {}
        debut = time.monotonic()

        def au_fil(morceau):
            if not resultat.get("parle"):
                resultat["parle"] = True
                self.etat("parle")
            parole.ajouter(morceau)

        def demander():
            try:
                resultat["texte"] = self.ingenieur.repondre(question, etat, au_fil=au_fil)
                parole.terminer()
            except Exception as err:
                resultat["erreur"] = message_erreur(err)
                parole.terminer(resultat["erreur"])

        fil = threading.Thread(target=demander, daemon=True)
        fil.start()
        coupe = parole.attendre(self.appuye)
        fil.join()
        if "erreur" in resultat:
            self.journal(resultat["erreur"], "erreur")
        else:
            duree = time.monotonic() - debut
            mot = getattr(self.ingenieur, "premier_mot_s", None)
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
            if getattr(self.ingenieur, "abonnement", False):
                detail = ", ".join(delais) + ", inclus dans l'abonnement"
            else:
                detail = ", ".join(delais) + f", {self.ingenieur.dernier_cout * 100:.3f} centime"
            self.journal(f"{resultat['texte']}   [{detail}]", "inge")
            if mot is not None and mot > 6 and not getattr(self, "_conseil_latence", False):
                self._conseil_latence = True
                self.journal("Astuce : réponses lentes ? Choisis Haiku 5.5 (étape 1), c'est le plus rapide en course.", "info")
        return coupe
