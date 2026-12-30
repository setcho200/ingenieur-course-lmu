"""Le carnet de bord : tout ce que l'appli a calculé et dit, au moment où elle l'a fait. Reste sur le PC.

La boîte noire (telemetrie/boite_noire.py) garde ce qui ENTRE : les lectures du jeu. Le carnet garde ce qui est
TRAITÉ et ce qui SORT, pour pouvoir vérifier après coup si l'appli avait raison :

  carnet/<date>.jsonl            une ligne par événement :
      lancement   version, IA choisie, réglages utiles
      calculs     toutes les prévisions (essence, énergie, pneus, arrêts, plan, météo) : à chaque tour, en entrant aux
                  stands, en ressortant, et à chaque réponse donnée sans IA
      echange     une question à l'IA : ce qu'on lui a envoyé, sa réponse brute, ce qui a été dit, les délais, quelle IA
      alerte      chaque alerte produite, même si la radio a choisi de ne pas la dire
      journal     tout ce que la radio a affiché ; lecture : jeu perdu ou retrouvé, erreur de lecture
      affiche     le texte des tableaux à l'écran et les valeurs du jeu au même moment (ingenieur/affichage.py)
      controle    l'autodiagnostic de la télémétrie, tenu en continu pendant la course
  carnet/<date>.telemetrie.jsonl.gz   la télémétrie allégée (une lecture toutes les 5 s), au format de la boîte noire

ingenieur/dossier.py met tout ça dans le dossier à télécharger, ingenieur/revue.py compare prévisions et réalité.
Rien ici ne doit gêner la course : toutes les erreurs sont avalées, et le disque est écrit hors de la radio.
"""

import json
import queue
import threading
import time
from pathlib import Path

from telemetrie import strategie
from telemetrie.autodiagnostic import Controle
from telemetrie.boite_noire import Enregistreur

DOSSIER = "carnet"
ALLEGEE = ".telemetrie.jsonl.gz"
PERIODE_S = 0.5            # on regarde la course deux fois par seconde
ALLEGEE_S = 5.0
GARDES = 60                # lancements gardés
_FIN = object()


def quelle_ia(cfg):
    """Claude, ChatGPT ou Gemini, quel modèle, et par abonnement ou clé."""
    try:
        from ingenieur.fournisseurs import fournisseur_choisi, mode_choisi, modele
        f = fournisseur_choisi(cfg)
        mode = mode_choisi(cfg, f)
        if f == "openai" and mode == "abonnement":     # Codex a son propre réglage de modèle
            return {"fournisseur": f, "modele": cfg.get("cerveau", "modele_codex", fallback="") or "par défaut", "mode": mode}
        return {"fournisseur": f, "modele": modele(cfg, f), "mode": mode}
    except Exception as err:
        return {"erreur": str(err)}


def calculs(suivi):
    """Toutes les prévisions du moment. Une analyse en panne est notée comme telle, sans empêcher les autres."""
    e = suivi.dernier
    j, s = e["joueur"], e["session"]
    res = {"tour": j["tours_completes"], "et": s.get("temps_ecoule_s"), "position_classe": j.get("position_classe"),
           "aux_stands": bool(j.get("aux_stands")), "pilote": j.get("pilote")}
    for nom, analyse in (("carburant", suivi.analyse_carburant), ("strategie", suivi.analyse_strategie),
                         ("stratege", lambda: strategie.analyse(suivi)), ("pneus", suivi.analyse_pneus),
                         ("meteo", suivi.analyse_meteo), ("rythme", suivi.analyse_rythme),
                         ("freins", suivi.analyse_freins), ("urgence", suivi.urgence.lignes)):
        try:
            res[nom] = analyse()
        except Exception as err:
            res[nom] = {"erreur": f"{type(err).__name__} : {err}"}
    return res


class Carnet:
    def __init__(self, dossier):
        self.dossier = Path(dossier) / DOSSIER
        self.fichier = self.dossier / f"{time.strftime('%Y-%m-%d_%Hh%Mm%S')}.jsonl"
        self._file = queue.SimpleQueue()
        self._fil = None
        self._veilleur = None
        self._ferme = threading.Event()
        self._controle, self._tour, self._stands, self._session = None, None, None, None
        self._lecture = None
        self._evenement = None
        self._allegee, self._prochaine = None, 0.0

    # ------------------------------------------------------------------ écrire
    def noter(self, genre, **donnees):
        """Met une ligne dans la file. Ne bloque jamais et ne lève jamais d'erreur."""
        try:
            ligne = json.dumps({"quand": time.strftime("%Y-%m-%d %H:%M:%S"), "genre": genre, "session": self._session, **donnees},
                               ensure_ascii=False, default=str)
        except (TypeError, ValueError, RuntimeError):
            return
        if self._fil is None:
            self._fil = threading.Thread(target=self._ecrire, daemon=True, name="carnet")
            self._fil.start()
        self._file.put(ligne)

    def _ecrire(self):
        while (ligne := self._file.get()) is not _FIN:
            if isinstance(ligne, threading.Event):
                ligne.set()
                continue
            try:
                self.dossier.mkdir(parents=True, exist_ok=True)
                with open(self.fichier, "a", encoding="utf-8") as f:
                    f.write(ligne + "\n")
            except OSError:
                pass       # disque plein, dossier effacé : la course continue

    def vider(self, delai=5):
        """Attend que tout soit sur le disque (avant de préparer le dossier à télécharger)."""
        if self._fil is not None:
            fait = threading.Event()
            self._file.put(fait)
            fait.wait(delai)

    # ------------------------------------------------------------------ suivre la course
    def demarrer(self, suivi_en_cours):
        """suivi_en_cours() : le suivi de course du moment, ou None."""
        self._ranger()

        def boucle():
            while not self._ferme.wait(PERIODE_S):
                self.regarder(suivi_en_cours())
        self._veilleur = threading.Thread(target=boucle, daemon=True, name="carnet-course")
        self._veilleur.start()

    def fermer(self):
        self._ferme.set()
        if self._veilleur is not None:
            self._veilleur.join(timeout=2)
        self._finir_session()
        if self._fil is not None:
            self._file.put(_FIN)
            self._fil.join(timeout=3)

    def _ranger(self):
        for vieux in sorted(self.dossier.glob("*.jsonl"))[:-GARDES]:
            for f in (vieux, vieux.with_name(vieux.stem + ALLEGEE)):
                try:
                    f.unlink(missing_ok=True)
                except OSError:
                    pass

    def regarder(self, suivi):
        """Un coup d'œil à la course : note ce qui a changé depuis le précédent."""
        try:
            if suivi is None:
                if self._session is not None:
                    self._finir_session()
                self._lecture = None
                return
            with suivi._verrou:     # une photo cohérente : pas de nouvelle lecture au milieu des calculs
                self._regarder(suivi)
        except Exception as err:
            if str(err) != self._lecture:
                self._lecture = str(err)
                self.noter("erreur", ou="carnet", texte=f"{type(err).__name__} : {err}")

    def _regarder(self, suivi):
        e = suivi.dernier
        lue = bool(e.get("connecte") and "session" in e)
        lecture = suivi.erreur or ("ok" if lue else e.get("message") or "rien reçu")
        if lecture != self._lecture:
            self._lecture = lecture
            self.noter("lecture", etat=lecture)
        if not lue:
            return
        s = e["session"]
        cle = {"debut": suivi.debut_reel, "circuit": s.get("circuit"), "type": s.get("type")}
        if cle != self._session:
            self._finir_session()
            self._session = cle
            self._controle = Controle(simulation=bool(e.get("simulation")))
            self._tour = self._stands = self._evenement = None
            self.noter("session", simulation=bool(e.get("simulation")), version_jeu=e.get("version_jeu"),
                       longueur_m=s.get("longueur_circuit_m"), circuit_reconnu=bool(suivi.carte and suivi.carte.cle),
                       voitures=len(e.get("classement") or []))
        self._controle.noter(e)
        self._noter_evenements(suivi)
        if time.monotonic() >= self._prochaine:
            self._prochaine = time.monotonic() + ALLEGEE_S
            if self._allegee is None:
                self._allegee = Enregistreur(self.fichier.with_name(self.fichier.stem + ALLEGEE), {"allegee_s": ALLEGEE_S})
            self._allegee.noter("L", e)
        j = e.get("joueur")
        if not j:
            return
        tour, stands = j.get("tours_completes"), bool(j.get("aux_stands"))
        quand = ("tour" if tour != self._tour else None if stands == self._stands
                 else "entree_stands" if stands else "sortie_stands")
        self._tour, self._stands = tour, stands
        if quand:
            self.noter("calculs", quand=quand, **calculs(suivi))
            if quand == "tour":
                self.noter("controle", **self._controle.bilan())

    def _noter_evenements(self, suivi):
        nouveaux = []
        for x in reversed(suivi.evenements):
            if x is self._evenement:
                break
            nouveaux.append(x)
        if nouveaux:
            self._evenement = nouveaux[0]
            for x in reversed(nouveaux):
                self.noter("evenement", **x)

    def _finir_session(self):
        if self._controle is not None:
            self.noter("controle", **self._controle.bilan(en_cours=False))
        self._controle = self._session = None
        if self._allegee is not None:
            self._allegee.fermer()
            self._allegee = None
            # le prochain enregistrement ne doit pas écraser celui-ci
            self._suite()

    def _suite(self):
        """Une session finie : la suivante a ses propres fichiers."""
        base = self.dossier / f"{time.strftime('%Y-%m-%d_%Hh%Mm%S')}.jsonl"
        n = 2
        while base == self.fichier or base.exists():
            base, n = base.with_name(f"{time.strftime('%Y-%m-%d_%Hh%Mm%S')}-{n}.jsonl"), n + 1
        self.vider()
        self.fichier = base

    def question(self, suivi):
        """Les chiffres au moment d'une réponse donnée sans IA : elle vient directement d'eux."""
        try:
            with suivi._verrou:
                self.noter("calculs", quand="reponse_immediate", **calculs(suivi))
        except Exception:
            pass
