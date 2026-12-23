"""
Analyse CONTINUE par Claude : l'ingénieur surveille la télémétrie même quand tu ne lui parles pas.

Toutes les X secondes (selon le niveau choisi), on regarde quels THÈMES de la télémétrie ont
vraiment changé (telemetrie/themes.py : un tour de plus, la pluie qui monte, une place perdue...).
S'il n'y a rien de neuf : aucun appel, zéro jeton. Sinon on envoie à Claude un court briefing +
seulement les paquets qui ont changé, et il répond soit « RAS », soit une remarque radio courte
avec sa priorité. La remarque est dite à la radio quand tu ne parles pas (comme les annonces
automatiques) et gardée dans le tableau de bord (« ANALYSE CONTINUE ») pour tes questions.

Niveaux (config.ini, [veille] niveau) :
  arret   : pas d'analyse continue (seulement les annonces automatiques calculées, 0 jeton) ;
  eco     : toutes les 2 min, thèmes essentiels, sans briefing ;
  normal  : toutes les 60 s, tous les thèmes utiles + briefing ;
  intense : toutes les 25 s, tout, avec le détail rythme/secteurs/virages.

La consommation est MESURÉE en direct (jetons réellement utilisés, renvoyés par Claude) : voir
stats(). estimation(niveau) donne l'ordre de grandeur avant de choisir.
"""

import re
import threading
import time

from ingenieur import voisins
from ingenieur.discipline import tenir
from telemetrie.themes import Changements, paquets

CONSIGNES_VEILLE = """Tu es l'ingénieur de course d'un pilote d'endurance sur Le Mans Ultimate. Tu SURVEILLES sa télémétrie en continu, il ne t'a rien demandé. Tu reçois un court briefing et seulement les thèmes qui viennent de changer.

Ta seule question : y a-t-il quelque chose que le pilote doit savoir MAINTENANT, qu'il ne sait pas déjà ?
- Si non (cas le plus fréquent) : réponds exactement RAS.
- Si oui : réponds sur une seule ligne « priorité|agent|message ».
  priorité 1 = danger ou action immédiate (box ce tour, crevaison, pneus pluie à monter, dégâts graves) ;
  priorité 2 = utile ce tour-ci (rival qui revient vite, conso à corriger, pneu qui surchauffe, tendance qui se dégrade) ;
  priorité 3 = information (rythme qui s'améliore, arrêt d'un rival).
  agent = qui le dit au pilote : S pour le stratège (carburant, énergie, arrêts, météo et pneus pluie, rivaux, position, temps restant) ; I pour l'ingénieur (pilotage, virages, pneus et freins qui chauffent ou s'usent, voiture, dégâts, limites de piste).
- Message : 10 mots maximum, chaque mot sert : ce que ça change pour lui et quoi faire, sans décrire la voiture de devant ou de derrière (ni marque, ni numéro) et sans commentaire. Dans le doute, RAS : le déranger pour rien est une faute. Un chiffre seulement s'il compte, arrondi. Pas de prénom, pas de politesse, jamais de kilomètres : virages par leur nom, ou secteur.
- Adapte-toi à la session (première ligne SESSION) : en qualification, ni carburant ni stratégie ; en essais, le rythme, la conso et l'usure sur la durée ; en course, la position et la stratégie.
- Ne répète jamais ce qui figure dans « DÉJÀ ANNONCÉ » ou « ANALYSE CONTINUE », ni ce que tu as déjà dit dans les échanges précédents, sauf si la situation a nettement empiré.
- N'invente rien : seulement ce que disent les chiffres reçus.

Exemples :
RAS
2|S|Ça revient fort derrière, sur toi dans 3 tours.
1|S|Box ce tour, pneus pluie.
2|I|Ton avant gauche chauffe, épargne-le.
3|S|Arrêt devant, tu gagnes une place.
"""

QUESTION_VEILLE = "Nouveautés de la télémétrie ci-dessus. RAS ou priorité|agent|message ?"

TOUS = ("session", "piste_meteo", "rythme", "carburant", "pneus", "rivaux", "voiture", "evenements")
NIVEAUX = {
    "arret": None,
    "eco": {"nom": "Éco", "intervalle_s": 120, "briefing": False,
            "themes": ("session", "piste_meteo", "carburant", "pneus", "voiture")},
    "normal": {"nom": "Normal", "intervalle_s": 60, "briefing": True,
               "themes": ("session", "piste_meteo", "carburant", "pneus", "rivaux", "voiture", "evenements")},
    "intense": {"nom": "Intense", "intervalle_s": 25, "briefing": True, "themes": TOUS},
}
# Mesuré sur la fausse course (Le Mans, tours de 3 min 30, 30 min de course) avec outils/mesure_veille.py :
# appels réellement faits par heure (un appel seulement si un thème a changé) et jetons par appel
# (consignes + briefing + paquets changés + 3 derniers échanges + réponse), plus 10 % de marge.
MESURES = {
    "eco": {"appels_par_heure": 30, "jetons_par_appel": 1300},
    "normal": {"appels_par_heure": 50, "jetons_par_appel": 1550},
    "intense": {"appels_par_heure": 95, "jetons_par_appel": 1600},
}
JETONS_QUESTION = 2000   # une question radio (briefing + détail du sujet), pour comparer


def estimation(niveau, tour_s=None):
    """Ordre de grandeur de la consommation d'un niveau, avant de le choisir.

    tour_s : durée d'un tour (s) ; sur un circuit court les tours changent plus souvent, donc un
    peu plus d'appels (au maximum un appel par intervalle).
    Renvoie {"appels_par_heure", "jetons_par_heure", "equivalent_questions", "texte"}.
    """
    p = NIVEAUX.get(niveau)
    if not p:
        return {"appels_par_heure": 0, "jetons_par_heure": 0, "equivalent_questions": 0,
                "texte": "Analyse continue arrêtée : 0 jeton (les annonces automatiques restent actives)."}
    m = MESURES[niveau]
    appels = m["appels_par_heure"]
    if tour_s:
        appels = min(3600 / p["intervalle_s"], appels * max(1.0, 210 / tour_s) ** 0.6)
    appels = round(appels)
    jetons = appels * m["jetons_par_appel"]
    equiv = round(jetons / JETONS_QUESTION)
    texte = (f"{p['nom']} : analyse toutes les {p['intervalle_s']} s si quelque chose a changé, environ {appels} appels "
             f"et {round(jetons / 1000)} 000 jetons par heure, soit autant que {equiv} questions radio par heure.")
    return {"appels_par_heure": appels, "jetons_par_heure": jetons, "equivalent_questions": equiv, "texte": texte}


def estimer_jetons(texte):
    return round(len(texte) / 3.2)


def lire_reponse(texte):
    """« 2|message » ou « 2|S|message » -> (2, "message") ; « RAS » ou réponse illisible -> None."""
    lu = lire_reponse_agent(texte)
    return (lu[0], lu[2]) if lu else None


def lire_reponse_agent(texte):
    """« 2|S|message » -> (2, "strategie", "message") ; sans agent -> (2, None, "message") ; RAS -> None."""
    t = (texte or "").strip().strip("`").strip()
    if not t or t.upper().startswith("RAS"):
        return None
    m = re.match(r"^\s*([123])\s*[|:\-]\s*(?:(S|I|strat\w*|ing\w*)\s*\|\s*)?(.+)$", t.splitlines()[0], re.I)
    if not m:
        return None
    agent = None
    if m.group(2):
        agent = "strategie" if m.group(2)[0].lower() == "s" else "ingenieur"
    message = m.group(3).strip().strip('"« »')
    return (int(m.group(1)), agent, message) if len(message) > 3 else None


def creer_ingenieur_veille(cfg):
    """Une IA à part pour la veille (ses propres consignes, sa propre session), chez le même fournisseur."""
    from ingenieur.fournisseurs import creer
    modele = cfg.get("veille", "modele", fallback="") or None
    return creer(cfg, CONSIGNES_VEILLE, modele_force=modele, effort="low", avec_cfg=False)


class Veille(threading.Thread):
    """Analyse continue en tâche de fond. journal(texte, genre) reçoit les remarques et les erreurs."""

    def __init__(self, suivi, ingenieur, niveau="normal", journal=None):
        super().__init__(daemon=True, name="veille")
        self.suivi = suivi
        self.ingenieur = ingenieur
        self.journal = journal or (lambda texte, genre: None)
        self.niveau = niveau
        self._arret = threading.Event()
        self.changements = Changements()
        self.debut = time.monotonic()
        self.dernier_appel = 0.0
        self.appels = 0
        self.sans_changement = 0
        self.remarques = 0
        self.jetons_entree = 0
        self.jetons_sortie = 0
        self.jetons_estimes = False
        self.erreur = None
        self.pilote = None  # MemoirePilote : ses consignes valent aussi pour les remarques spontanées

    def arreter(self):
        self._arret.set()
        if hasattr(self.ingenieur, "fermer"):
            try:
                self.ingenieur.fermer()
            except Exception:
                pass

    def changer_niveau(self, niveau):
        self.niveau = niveau if niveau in NIVEAUX else "arret"

    def run(self):
        if hasattr(self.ingenieur, "prechauffer"):
            try:
                self.ingenieur.prechauffer()
            except Exception as err:
                self.erreur = str(err)
        while not self._arret.wait(1.0):
            p = NIVEAUX.get(self.niveau)
            if not p or time.monotonic() - self.dernier_appel < p["intervalle_s"]:
                continue
            try:
                self.tour_de_veille(p)
            except Exception as err:  # la veille ne doit jamais gêner la radio
                self.erreur = str(err)
                self.journal(f"Analyse continue : {err}", "erreur")
                self.dernier_appel = time.monotonic()

    def preparer(self, p):
        """(texte à envoyer, thèmes envoyés, signatures) ou (None, [], sig) s'il n'y a rien de neuf."""
        if not self.suivi.pret():
            return None, [], {}
        nouveaux, sig = self.changements.nouveaux(self.suivi, p["themes"])
        nouveaux = [t for t in nouveaux if t != "analyse"]
        if not nouveaux:
            return None, [], sig
        textes = paquets(self.suivi, set(nouveaux))
        if not textes:
            return None, [], sig
        from ingenieur.contexte import briefing, ligne_session
        tete = briefing(self.suivi) if p["briefing"] else ligne_session(self.suivi)
        corps = "\n\n".join(f"[{t.upper()}]\n{textes[t]}" for t in nouveaux if t in textes)
        return tete + "\n\nCE QUI A CHANGÉ :\n" + corps, nouveaux, sig

    def tour_de_veille(self, p):
        self.dernier_appel = time.monotonic()
        texte, envoyes, sig = self.preparer(p)
        if texte is None:
            self.sans_changement += 1
            return None
        consignes_pilote = self.pilote.texte_ia() if self.pilote is not None else ""
        if consignes_pilote:
            texte += "\n\n" + consignes_pilote
        reponse = self.ingenieur.repondre(QUESTION_VEILLE, texte, au_fil=lambda x: None)
        self.changements.marquer(sig, envoyes)
        self.appels += 1
        self._compter(texte, reponse)
        lu = lire_reponse_agent(reponse)
        if lu:
            priorite, agent, message = lu
            message = tenir(message, 12, lambda t: voisins.corriger(t, self.suivi))
            self.remarques += 1
            try:  # la radio à deux agents fait dire la remarque par le bon agent
                self.suivi.noter_analyse(message, priorite,
                                         categorie="analyse_strategie" if agent == "strategie" else "analyse")
            except TypeError:
                self.suivi.noter_analyse(message, priorite)
            lu = (priorite, message)
            self.journal(f"(analyse) {message}", "info")
        return lu

    def _compter(self, texte, reponse):
        u = getattr(self.ingenieur, "dernier_usage", None) or {}
        entree = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        if entree:
            self.jetons_entree += entree
            self.jetons_sortie += u.get("output_tokens") or 0
        else:  # pas de mesure renvoyée : on estime
            self.jetons_estimes = True
            consignes = getattr(self.ingenieur, "consignes", CONSIGNES_VEILLE)
            self.jetons_entree += estimer_jetons(consignes + texte)
            self.jetons_sortie += estimer_jetons(reponse or "")

    def stats(self):
        """Pour l'affichage : appels faits, jetons utilisés, rythme horaire mesuré."""
        heures = max((time.monotonic() - self.debut) / 3600, 1 / 60)
        total = self.jetons_entree + self.jetons_sortie
        return {"niveau": self.niveau, "appels": self.appels, "sans_changement": self.sans_changement,
                "remarques": self.remarques, "jetons": total, "jetons_par_heure": round(total / heures),
                "appels_par_heure": round(self.appels / heures), "mesure": not self.jetons_estimes,
                "erreur": self.erreur}
