"""La radio : bouton > micro > reconnaissance vocale > Claude + télémétrie > voix.

Tourne dans un fil d'exécution à part pour que la fenêtre reste réactive.
L'application reçoit ce qui se passe par des fonctions de rappel (journal, niveau du micro...).
"""

import threading
import time

from ingenieur.cerveau import IngenieurCourse, message_erreur
from ingenieur.micro import FREQUENCE, Enregistreur, trouver_micro
from ingenieur.sources import ouvrir_source

_ecoutes = {}  # modèles de reconnaissance déjà chargés (pour relancer la radio sans attendre)


def charger_ecoute(modele, materiel):
    cle = (modele, materiel)
    if cle not in _ecoutes:
        from ingenieur.ecoute import Ecoute
        _ecoutes[cle] = Ecoute(modele, materiel)
    return _ecoutes[cle]


class Radio(threading.Thread):
    def __init__(self, cfg, manettes, journal, niveau=None, fin=None):
        super().__init__(daemon=True, name="radio")
        self.cfg = cfg
        self.manettes = manettes
        self.journal = journal          # journal(texte, genre) ; genre : info, pilote, inge, erreur
        self.niveau = niveau or (lambda x: None)
        self.fin = fin or (lambda: None)
        self.arret = threading.Event()
        self.appui_ecran = threading.Event()  # bouton « parler » de la fenêtre / barre d'espace
        self.ingenieur = None

    # ------------------------------------------------------------------ bouton
    def appuye(self):
        if self.appui_ecran.is_set():
            return True
        b = self.cfg.getint("volant", "bouton", fallback=-1)
        return b >= 0 and self.manettes.est_appuye(self.cfg.get("volant", "manette"), b)

    def arreter(self):
        self.arret.set()

    # ------------------------------------------------------------------ boucle
    def run(self):
        try:
            self._boucle()
        except Exception as err:
            self.journal(f"La radio s'est arrêtée : {err}", "erreur")
        finally:
            self.fin()

    def _boucle(self):
        c = self.cfg
        self.journal("Démarrage de la radio...", "info")
        self.journal("Chargement de la reconnaissance vocale...", "info")
        try:
            ecoute = charger_ecoute(c["ecoute"]["modele"], c["ecoute"]["materiel"])
        except Exception as err:
            raise RuntimeError("reconnaissance vocale impossible à charger (modèle pas téléchargé ? "
                               f"Internet ? voir l'étape 3) : {err}") from err
        from ingenieur.voix import Voix
        v = c["voix"]
        voix = Voix(v["moteur"], v["voix_edge"], v["vitesse"], v["sortie"])
        micro = Enregistreur(trouver_micro(c["micro"]["appareil"]), self.niveau)
        source = ouvrir_source(c["telemetrie"]["source"])
        self.ingenieur = IngenieurCourse(c["cerveau"]["modele"], c["cerveau"]["effort"], cle_api=c["cerveau"]["cle_api"])
        self.journal("Radio prête. Garde le bouton appuyé pour parler.", "info")
        voix.dire("Radio OK, je t'écoute.")

        deja_appuye = False
        while not self.arret.is_set():
            if not deja_appuye:
                while not self.appuye():
                    if self.arret.is_set():
                        return
                    time.sleep(0.01)
            deja_appuye = False

            voix.bip(aigu=True)
            micro.demarrer()
            while self.appuye() and not self.arret.is_set():
                time.sleep(0.01)
            son = micro.arreter()
            voix.bip(aigu=False)
            if len(son) < 0.4 * FREQUENCE:
                continue

            debut = time.monotonic()
            question = ecoute.transcrire(son)
            if not question:
                self.journal("(rien compris)", "info")
                voix.dire("Pas compris, répète.")
                continue
            self.journal(f"{question}   [{time.monotonic() - debut:.1f} s]", "pilote")

            try:
                etat = source.lire_etat()
            except Exception as err:
                self.journal(f"Télémétrie illisible : {err}", "erreur")
                voix.dire("Je n'arrive pas à lire la télémétrie.")
                continue
            if "tour_actuel" not in etat:
                self.journal(etat.get("message", "Pas encore en piste."), "info")
                voix.dire("Je n'ai pas encore de télémétrie, tu n'es pas en piste.")
                continue

            deja_appuye = self._repondre(question, etat, voix)

    def _repondre(self, question, etat, voix):
        """Claude écrit la réponse pendant que la voix lit les phrases déjà finies."""
        parole = voix.parole()
        resultat = {}
        debut = time.monotonic()

        def demander():
            try:
                resultat["texte"] = self.ingenieur.repondre(question, etat, au_fil=parole.ajouter)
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
            cout = self.ingenieur.dernier_cout * 100
            self.journal(f"{resultat['texte']}   [{time.monotonic() - debut:.1f} s, {cout:.3f} centime]", "inge")
        return coupe
