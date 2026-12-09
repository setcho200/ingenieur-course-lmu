"""
Petit serveur web local : il lit LMU 10 fois par seconde et répond en JSON.

Adresses (à ouvrir dans un navigateur pendant que le serveur tourne) :
  http://localhost:8765/            liste des adresses
  http://localhost:8765/etat        tout l'état de la course
  http://localhost:8765/resume      résumé en texte (pratique pour Claude)
  http://localhost:8765/joueur      ma position, mes chronos, mes écarts
  http://localhost:8765/pneus       pneus (températures, pressions, usure)
  http://localhost:8765/carburant   carburant et énergie virtuelle
  http://localhost:8765/meteo       météo et état de la piste
  http://localhost:8765/drapeaux    drapeaux
  http://localhost:8765/classement  classement complet
  http://localhost:8765/session     infos de session

Le serveur n'écoute que sur ton PC (127.0.0.1) : personne d'autre ne peut s'y connecter.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .lecteur_lmu import SourceLMU
from .resume import resume_texte

BLOCS = ("session", "joueur", "pneus", "carburant", "meteo", "drapeaux", "classement", "voiture")


class Collecteur(threading.Thread):
    """Lit la source en boucle et garde le dernier état en mémoire."""

    def __init__(self, source, frequence_hz=10):
        super().__init__(daemon=True)
        self.source = source
        self.periode = 1 / frequence_hz
        self.etat = {"connecte": False, "message": "Démarrage..."}
        self.verrou = threading.Lock()

    def run(self):
        while True:
            try:
                etat = self.source.lire()
            except Exception as err:  # on ne veut jamais que le serveur s'arrête
                etat = {"connecte": False, "message": f"Erreur de lecture : {err}"}
            with self.verrou:
                self.etat = etat
            time.sleep(self.periode)

    def dernier_etat(self):
        with self.verrou:
            return self.etat


def lancer_serveur(port=8765, source=None):
    collecteur = Collecteur(source or SourceLMU())
    collecteur.start()

    class Gestionnaire(BaseHTTPRequestHandler):
        def do_GET(self):
            chemin = self.path.strip("/").split("?")[0]
            etat = collecteur.dernier_etat()
            if chemin == "":
                corps = {"adresses": ["/etat", "/resume"] + [f"/{b}" for b in BLOCS]}
            elif chemin == "etat":
                corps = etat
            elif chemin == "resume":
                return self._repondre(resume_texte(etat).encode("utf-8"), "text/plain; charset=utf-8")
            elif chemin in BLOCS:
                corps = etat.get(chemin, {"message": etat.get("message", "Pas disponible pour l'instant.")})
            else:
                return self._repondre(b'{"erreur": "adresse inconnue"}', "application/json", 404)
            self._repondre(json.dumps(corps, ensure_ascii=False, indent=2).encode("utf-8"),
                           "application/json; charset=utf-8")

        def _repondre(self, contenu, type_contenu, code=200):
            self.send_response(code)
            self.send_header("Content-Type", type_contenu)
            self.send_header("Content-Length", str(len(contenu)))
            self.end_headers()
            self.wfile.write(contenu)

        def log_message(self, *args):
            pass  # pas de ligne affichée à chaque requête

    serveur = ThreadingHTTPServer(("127.0.0.1", port), Gestionnaire)
    print(f"Serveur prêt : ouvre http://localhost:{port}/resume dans ton navigateur (Ctrl+C pour arrêter).")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("Serveur arrêté.")
