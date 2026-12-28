"""Le dialogue avec le service en ligne de l'édition « en équipe » (Supabase) : connexion Discord, demandes, direct.

Rien de propre à la course ici : ingenieur/equipe.py s'en sert. Les règles d'accès sont dans service/supabase.sql.
L'adresse et la clé du service sont publiques (edition.py) : elles ne donnent accès à rien sans connexion.
"""

import base64
import gzip
import hashlib
import http.server
import json
import secrets
import socket
import sys
import threading
import time
import urllib.parse

import httpx

PORT_RETOUR = 47813                 # le navigateur revient ici après Discord (réglé aussi dans Supabase)
RETOUR = f"http://localhost:{PORT_RETOUR}"
CONNEXION_S = 300                   # temps laissé pour se connecter dans le navigateur
MARGE_JETON_S = 120                 # la session est renouvelée un peu avant sa fin

PAGE_RETOUR = """<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><title>Ingénieur de course</title>
<body style="background:#040807;color:#eafff4;font:20px system-ui;display:grid;place-items:center;height:95vh;text-align:center">
<p><b style="font-size:32px;color:#c8ff5a">{titre}</b><br><br>{texte}</p></body></html>"""


class ErreurService(Exception):
    """Un problème expliqué en français, affichable tel quel. perdue : la session n'est plus valable."""

    def __init__(self, message, perdue=False, reseau=False):
        super().__init__(message)
        self.perdue, self.reseau = perdue, reseau


def compresser(objet):
    brut = json.dumps(objet, ensure_ascii=False, separators=(",", ":")).encode()
    return base64.b64encode(gzip.compress(brut, 6)).decode()


def decompresser(texte, maxi=5_000_000):
    """L'inverse. Un message venu d'ailleurs ne doit pas pouvoir remplir la mémoire : au-delà de maxi, il est refusé."""
    import zlib
    d = zlib.decompressobj(31)
    brut = d.decompress(base64.b64decode(texte), maxi)
    if d.unconsumed_tail:
        raise ValueError("message trop gros")
    return json.loads(brut)


class _Retour(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
        if not ({"code", "error", "error_description"} & set(q)):
            self.send_error(404)
            return
        ok = "code" in q
        page = PAGE_RETOUR.format(titre="Tu es connecté." if ok else "Connexion refusée.",
                                  texte="Tu peux fermer cette page et revenir à l'appli." if ok else "Reviens à l'appli et réessaie.")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode())
        self.server.recu = q

    def log_message(self, *a):
        pass


class Service:
    """session : {"access_token", "refresh_token", "expire", "id", "nom"} ou None ; garder(session) la range sur le PC."""

    def __init__(self, url, cle, session=None, garder=None):
        self.url, self.cle = url.rstrip("/"), cle
        self.session = session
        self.garder = garder or (lambda s: None)
        self._verrou = threading.Lock()
        self._client = httpx.Client(timeout=httpx.Timeout(12, connect=8), headers={"apikey": cle})

    def fermer(self):
        self._client.close()

    # ------------------------------------------------------------------ connexion
    def connecter(self, ouvrir, arret=None):
        """Ouvre Discord dans le navigateur, attend le retour, garde la session. Bloquant (5 minutes au plus)."""
        verificateur = secrets.token_urlsafe(64)
        defi = base64.urlsafe_b64encode(hashlib.sha256(verificateur.encode()).digest()).rstrip(b"=").decode()
        try:
            serveur = _serveur_retour()
        except OSError as err:
            raise ErreurService("Une autre fenêtre attend déjà la connexion Discord. Ferme-la, puis réessaie.") from err
        serveur.recu, serveur.timeout = None, 0.5
        try:
            ouvrir(f"{self.url}/auth/v1/authorize?" + urllib.parse.urlencode({
                "provider": "discord", "redirect_to": RETOUR, "code_challenge": defi, "code_challenge_method": "s256"}))
            fin = time.monotonic() + CONNEXION_S
            while serveur.recu is None:
                if time.monotonic() > fin or (arret is not None and arret.is_set()):
                    raise ErreurService("Connexion Discord abandonnée. Réessaie quand tu veux.")
                serveur.handle_request()
        finally:
            serveur.server_close()
        if "code" not in serveur.recu:
            raise ErreurService("Discord a refusé la connexion : " + serveur.recu.get("error_description", "sans raison donnée") + ".")
        self._ranger(self._http("POST", "/auth/v1/token?grant_type=pkce",
                                {"auth_code": serveur.recu["code"], "code_verifier": verificateur}))

    def deconnecter(self):
        try:
            self._http("POST", "/auth/v1/logout?scope=local", {}, self.jeton())
        except ErreurService:
            pass                    # déjà fermée ou pas de réseau : la session est de toute façon oubliée ici
        self.oublier()

    def oublier(self):
        self.session = None
        self.garder(None)

    def _ranger(self, r):
        u = r.get("user") or {}
        m = u.get("user_metadata") or {}
        nom = (m.get("custom_claims") or {}).get("global_name") or m.get("full_name") or m.get("name") or "Pilote"
        self.session = {"access_token": r["access_token"], "refresh_token": r["refresh_token"],
                        "expire": time.time() + (r.get("expires_in") or 3600), "id": u.get("id"), "nom": str(nom)[:40]}
        self.garder(self.session)

    def jeton(self):
        """Le jeton du moment, renouvelé s'il va expirer. Un seul renouvellement à la fois : il ne sert qu'une fois."""
        with self._verrou:
            s = self.session
            if s is None:
                raise ErreurService("Connecte-toi avec Discord.", perdue=True)
            if s["expire"] - time.time() < MARGE_JETON_S:
                self._ranger(self._http("POST", "/auth/v1/token?grant_type=refresh_token", {"refresh_token": s["refresh_token"]}))
            return self.session["access_token"]

    # ------------------------------------------------------------------ demandes
    def _http(self, methode, chemin, corps=None, jeton=None):
        entetes = {"Authorization": f"Bearer {jeton}"} if jeton else {}
        try:
            r = self._client.request(methode, self.url + chemin, json=corps, headers=entetes)
        except httpx.HTTPError as err:
            raise ErreurService("Pas de connexion au service de l'équipe. Je réessaie tout seul.", reseau=True) from err
        if r.status_code < 300:
            return r.json() if r.content else None
        try:
            d = r.json()
        except ValueError:
            d = {}
        d = d if isinstance(d, dict) else {}
        if r.status_code in (400, 401, 403) and chemin.startswith("/auth/v1/token"):
            raise ErreurService("Ta connexion Discord a expiré : reconnecte-toi.", perdue=True)
        if r.status_code == 429 or r.status_code >= 500:   # surcharge, ou service en pause : ça peut revenir tout seul
            raise ErreurService(f"Le service de l'équipe ne répond pas ({r.status_code}). Je réessaie tout seul.", reseau=True)
        if d.get("code") in ("P0001", "42501") and d.get("message") and "permission denied" not in d["message"]:
            raise ErreurService(d["message"])              # nos propres phrases, écrites dans supabase.sql
        raise ErreurService(f"Le service de l'équipe a refusé la demande ({r.status_code}).")

    def appeler(self, fonction, **parametres):
        return self._http("POST", f"/rest/v1/rpc/{fonction}", {f"p_{k}": v for k, v in parametres.items()}, self.jeton())

    def lire(self, table, **filtres):
        return self._http("GET", f"/rest/v1/{table}?" + urllib.parse.urlencode(filtres), jeton=self.jeton())


def _serveur_retour():
    class Serveur(http.server.HTTPServer):
        allow_reuse_address = sys.platform != "win32"     # sous Windows, True laisserait un autre programme prendre le port

    try:
        return Serveur(("127.0.0.1", PORT_RETOUR), _Retour)
    except OSError:
        if socket.has_ipv6:
            Serveur.address_family = socket.AF_INET6
            return Serveur(("::1", PORT_RETOUR), _Retour)
        raise


class Canal:
    """Le canal en direct d'une salle (protocole « Phoenix » 2.0.0 de Supabase Realtime)."""

    def __init__(self, service, salle):
        from websockets.sync.client import connect
        self._sujet, self._n = f"realtime:salle:{salle}", 1
        adresse = service.url.replace("http", "ws", 1) + "/realtime/v1/websocket?" + urllib.parse.urlencode(
            {"apikey": service.cle, "vsn": "2.0.0"})
        self._jeton = service.jeton()
        try:
            self._ws = connect(adresse, open_timeout=10, close_timeout=2, max_size=2_000_000)
        except Exception as err:
            raise ErreurService("Pas de connexion au direct de l'équipe. Je réessaie tout seul.", reseau=True) from err
        self._battement = time.monotonic()
        self._envoyer("phx_join", {"config": {"broadcast": {"ack": False, "self": False}, "presence": {"enabled": False},
                                              "private": True}, "access_token": self._jeton})
        fin = time.monotonic() + 10
        while True:
            m = self._recevoir(max(0.1, fin - time.monotonic()))
            if m and m[3] == "phx_reply" and m[1] == "1":
                if m[4].get("status") == "ok":
                    return
                self.fermer()
                raise ErreurService("Le direct de l'équipe refuse la connexion.", reseau=True)
            if time.monotonic() > fin:
                self.fermer()
                raise ErreurService("Le direct de l'équipe ne répond pas. Je réessaie tout seul.", reseau=True)

    def _envoyer(self, evenement, contenu, sujet=None):
        trame = ["1" if sujet is None else None, str(self._n), sujet or self._sujet, evenement, contenu]
        self._n += 1
        self._ws.send(json.dumps(trame, ensure_ascii=False, separators=(",", ":")))

    def _recevoir(self, delai):
        try:
            m = json.loads(self._ws.recv(timeout=delai))
        except TimeoutError:
            return None
        return m if isinstance(m, list) and len(m) == 5 else None

    def diffuser(self, evenement, contenu):
        self._envoyer("broadcast", {"type": "broadcast", "event": evenement, "payload": contenu})

    def ecouter(self, delai):
        """(événement, contenu) reçu d'un équipier, ou None. Lève une exception si le canal est coupé."""
        m = self._recevoir(delai)
        if m is None:
            return None
        if m[2] == self._sujet and m[3] in ("phx_close", "phx_error"):
            raise ErreurService("Le direct de l'équipe s'est coupé.", reseau=True)
        if m[2] == self._sujet and m[3] == "broadcast" and isinstance(m[4], dict):
            return m[4].get("event"), m[4].get("payload")
        return None

    def entretenir(self, service):
        """Battement toutes les 20 s, et nouveau jeton dès qu'il change (sinon le canal se ferme à l'expiration)."""
        if time.monotonic() - self._battement > 20:
            self._battement = time.monotonic()
            self._envoyer("heartbeat", {}, "phoenix")
            jeton = service.jeton()
            if jeton != self._jeton:
                self._jeton = jeton
                self._envoyer("access_token", {"access_token": jeton})

    def fermer(self):
        try:
            self._ws.close()
        except Exception:
            pass
