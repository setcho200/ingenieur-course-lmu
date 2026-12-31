"""L'équipe : une salle partagée où chaque PC voit la même course, les mêmes plannings et les mêmes dashboards.

- Direct : le PC de celui qui CONDUIT envoie son tableau (2 s) ; les autres l'affichent, avec son âge. Un seul PC à
  la fois est montré, jamais un mélange de deux.
- Documents (plannings, dashboards, tuiles) : tout le monde peut les modifier. Si deux personnes modifient le même au
  même moment, la première modification reste et la seconde est prévenue.
- IA : un seul PC, le PC central, interroge la sienne. « valide » : les questions des autres attendent son accord, une
  par une. « seul » : lui seul pose des questions. Rien n'est jamais envoyé à une IA sans un geste de son propriétaire.

Trois fils : le direct (reçoit), l'envoi (calcule et envoie mon tableau), le travail (demandes au service, dans l'ordre).
"""

import json
import os
import queue
import re
import threading
import time
import traceback
from pathlib import Path

from ingenieur.miseajour import DEPOT
from ingenieur.service import Canal, ErreurService, Service, compresser, decompresser

ENVOI_S = 2.0           # rythme du tableau de celui qui conduit
FOND_S = 20.0           # tracé, texte pour l'IA : gros et presque fixes, envoyés moins souvent
PRESENCE_S = 20.0
ABSENT_S = 50.0         # sans signe depuis ce délai : hors ligne
VIEUX_S = 12.0          # au-delà, le tableau reçu n'est plus « en direct » : on passe à un autre PC s'il y en a un
GARDER_S = 60.0         # le dernier tableau est aussi rangé dans la salle, pour ceux qui arrivent ou reviennent
REPONSE_S = 300.0       # le pilote n'attend pas une réponse plus longtemps
FOND = ("trace", "contexte")
CLES_PARTAGEES = ("plan", "dashboards", "tuiles", "essais", "nom")
NOM_MAX = 16            # comme un pilote du planning
# Le lien envoyé aux équipiers : une page qui explique quoi faire. Le code est après le « # », il ne part donc pas à GitHub.
INVITATION = f"https://github.com/{DEPOT}/blob/equipe/INVITATION.md#invitation="


def lire_invitation(texte):
    """Un lien d'invitation, ou un code seul -> (code, endurance ou None)."""
    texte = str(texte or "").strip()
    m = re.search(r"#invitation=([A-Za-z0-9-]+)(?:\.(p\d+))?", texte)
    if m:
        return m[1], m[2]
    if not re.fullmatch(r"[A-Za-z0-9]{5}[\s-]?[A-Za-z0-9]{5}", texte):
        raise ErreurService("Ce n'est pas un lien d'invitation. Demande à ton équipier de le copier de nouveau.")
    return texte, None


class Equipe:
    def __init__(self, chemin, url, cle, conduire=None, prevenir=None):
        """chemin : equipe.json. conduire() : mon tableau si JE conduis, sinon None. prevenir(q) : une question acceptée
        à poser à mon IA (PC central)."""
        self.chemin = Path(chemin)
        self.conduire = conduire or (lambda: None)
        self.prevenir = prevenir or (lambda q: None)
        self._verrou = threading.RLock()
        self._ecriture = threading.Lock()
        garde = self._lire_fichier()
        self.service = Service(url, cle, garde.get("session"), self._garder_session)
        self.salle_id = garde.get("salle")
        self.erreur = ""
        self.connexion = False              # connexion Discord en cours dans le navigateur
        self._arret = threading.Event()
        self._travaux = queue.Queue()
        self._messages = queue.Queue()
        self._canal_ok = False
        self._vider()
        self._fils = []

    # ------------------------------------------------------------------ fichier et session
    def _lire_fichier(self):
        try:
            d = json.loads(self.chemin.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _garder(self):
        with self._ecriture:
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
            provisoire = self.chemin.with_suffix(".tmp")
            provisoire.write_text(json.dumps({"session": self.service.session, "salle": self.salle_id}), encoding="utf-8")
            os.replace(provisoire, self.chemin)

    def _garder_session(self, _):
        if hasattr(self, "service"):
            self._garder()

    def _vider(self):
        """Tout ce qui appartient à la salle ouverte."""
        self.salles = getattr(self, "salles", [])
        self.salle = None
        self.membres = []
        self.questions = []
        self.documents = {}                 # clé -> [contenu, version]
        self._attente = {}                  # clé -> contenu pas encore enregistré en ligne
        self.presents = {}                  # utilisateur -> {vu, roule}
        self.recus = {}                     # utilisateur -> {etat, fond, recu, debut}
        self.choix = None                   # le PC qu'on a choisi de regarder ; None = celui qui conduit
        self._suivi = None                  # le PC montré en ce moment
        self.version = getattr(self, "version", 0) + 1
        self.charge = False
        self._je_roule = False
        self.salon = None                   # l'endurance que je regarde (numéro du planning)

    # ------------------------------------------------------------------ état pour la page
    @property
    def moi(self):
        s = self.service.session
        return s["id"] if s else None

    def active(self):
        return bool(self.moi and self.salle)

    def central(self):
        return self.salle.get("central") if self.salle else None

    def ia_ailleurs(self):
        """L'IA de l'équipe est-elle sur un autre PC que le mien ?"""
        with self._verrou:
            return self.active() and self.central() != self.moi

    def nom_de(self, uid):
        return self._choisi(uid) or next((m["nom"] for m in self.membres if m["utilisateur"] == uid), "un équipier")

    def _choisi(self, uid):
        """Le nom que ce pilote s'est donné dans l'équipe, ou None : c'est alors son nom Discord qui s'affiche."""
        nom = self.lire(f"nom:{uid}")
        return nom.strip()[:NOM_MAX] or None if isinstance(nom, str) else None

    def nommer(self, nom):
        nom = " ".join(str(nom or "").split())[:NOM_MAX].strip()
        if not nom:
            raise ErreurService("Écris ton nom.")
        with self._verrou:
            pris = any(m["utilisateur"] != self.moi and self.nom_de(m["utilisateur"]).casefold() == nom.casefold() for m in self.membres)
        if pris:
            raise ErreurService(f"{nom} est déjà pris par un équipier.")
        self.ecrire(f"nom:{self.moi}", nom)
        with self._verrou:
            self.version += 1

    def etat(self):
        with self._verrou:
            t = time.monotonic()
            s = self.service.session
            source = self._source()
            en_ligne = lambda u: u == self.moi or t - self.presents.get(u, {}).get("vu", -1e9) < ABSENT_S
            roule = lambda u: self._je_roule if u == self.moi else self._vivant(u)
            return {
                "connecte": bool(s), "nom": s["nom"] if s else "", "moi": self.moi, "connexion": self.connexion,
                "erreur": self.erreur, "direct": self._canal_ok, "charge": self.charge, "version": self.version,
                "salles": [{"id": x["id"], "nom": x["nom"]} for x in self.salles],
                "salle": self.salle and {"id": self.salle["id"], "nom": self.salle["nom"], "code": self.salle["code"],
                                         "lien": INVITATION + self.salle["code"],
                                         "central": self.central(), "mode": self.salle["mode_ia"],
                                         "nom_central": self.nom_de(self.central()) if self.central() else None},
                "membres": [{"id": m["utilisateur"], "nom": self.nom_de(m["utilisateur"]), "discord": m["nom"],
                             "nomme": bool(self._choisi(m["utilisateur"])), "moi": m["utilisateur"] == self.moi,
                             "en_ligne": en_ligne(m["utilisateur"]),
                             "salon": self.salon if m["utilisateur"] == self.moi else self.presents.get(m["utilisateur"], {}).get("salon"),
                             "roule": roule(m["utilisateur"])} for m in self.membres],
                "questions": [{**{k: q.get(k) for k in ("id", "de", "nom", "texte", "etat", "reponse", "posee_le")},
                               "nom": self._choisi(q.get("de")) or q.get("nom")}
                              for q in self.questions],
                "sources": [{"id": u, "nom": self.nom_de(u)} for u in self.recus if self._vivant(u)],
                "source": source and {"id": source, "nom": self.nom_de(source), "age": self._age(source),
                                      "direct": self._vivant(source)},
                "choix": self.choix,
            }

    # ------------------------------------------------------------------ le direct des autres
    def _age(self, u):
        return round(time.monotonic() - self.recus[u]["recu"], 1)

    def _vivant(self, u):
        return u in self.recus and time.monotonic() - self.recus[u]["recu"] < VIEUX_S

    def _source(self):
        """Le PC à montrer : celui qu'on a choisi, sinon celui qui conduit ; à défaut, le dernier vu (données anciennes)."""
        if self.choix in self.recus:
            return self.choix
        if self._suivi in self.recus and self._vivant(self._suivi):
            return self._suivi
        if self.recus:      # le plus récemment vu ; à égalité, celui qui a pris le volant en dernier
            self._suivi = max(self.recus, key=lambda u: (self._vivant(u), self.recus[u]["debut"] if self._vivant(u)
                                                         else self.recus[u]["recu"]))
            return self._suivi
        return None

    def recu(self):
        """Le tableau d'un équipier, prêt à afficher, ou None."""
        with self._verrou:
            u = self._source() if self.active() else None
            if u is None or not self.recus[u].get("etat"):
                return None
            r = self.recus[u]
            return {**r["etat"], **r["fond"], "source": {"id": u, "nom": self.nom_de(u), "age": self._age(u),
                                                         "direct": self._vivant(u)}}

    def contexte(self):
        """Le texte de la course pour l'IA, préparé par le PC de celui qui conduit."""
        with self._verrou:
            u = self._source() if self.active() else None
            return self.recus[u]["fond"].get("contexte") if u else None

    def precedent(self):
        """Le dernier tableau connu de la course, d'où qu'il vienne : pour garder les relais des autres au changement."""
        with self._verrou:
            v = [{**r["etat"], **r["fond"]} for r in sorted(self.recus.values(), key=lambda r: r["recu"]) if r.get("etat")]
            return v[-1] if v else None

    def entrer(self, salon):
        """L'endurance ouverte sur ce PC (None : aucune). Les équipiers voient qui est dans chaque salon."""
        salon = salon if isinstance(salon, str) else None
        if salon != self.salon:
            self.salon = salon
            self._dire("ici", {"de": self.moi, "roule": self._je_roule, "salon": salon})

    def regarder(self, uid):
        with self._verrou:
            self.choix = uid if uid in self.recus else None

    # ------------------------------------------------------------------ documents partagés
    def lire(self, cle, defaut=None):
        with self._verrou:
            v = self._attente[cle] if cle in self._attente else self.documents.get(cle, [None])[0]
            return defaut if v is None else json.loads(json.dumps(v))

    def cles(self, prefixe):
        with self._verrou:
            return [c for c in {**self.documents, **self._attente} if c.startswith(prefixe + ":") and self.lire(c) is not None]

    def ecrire(self, cle, contenu):
        """Visible tout de suite ici, enregistré en ligne juste après. Plusieurs modifications rapides partent en une fois."""
        with self._verrou:
            if not self.charge:
                raise ErreurService("L'équipe n'est pas encore chargée : ta modification n'est pas gardée.")
            if self.lire(cle) == contenu:
                return
            deja = cle in self._attente
            self._attente[cle] = contenu
        if not deja:
            self._faire(lambda: self._enregistrer(cle), "enregistrer")

    def _enregistrer(self, cle):
        salle = self.salle_id
        with self._verrou:
            if cle not in self._attente:
                return
            contenu, version = self._attente[cle], self.documents.get(cle, [None, 0])[1]
        r = self.service.appeler("ecrire_document", salle=salle, cle=cle, contenu=contenu, version=version)[0]
        with self._verrou:
            if salle != self.salle_id:
                return
            self.documents[cle] = [r["contenu"], r["version"]]
            encore = r["ecrit"] and self._attente.get(cle) != contenu    # modifié de nouveau pendant l'envoi
            if not encore:
                self._attente.pop(cle, None)
            if not r["ecrit"]:
                self.version += 1
                self.erreur = "Un équipier a modifié la même chose juste avant toi : sa version est affichée, refais ta modification."
        if encore:
            self._enregistrer(cle)
        elif r["ecrit"]:
            self._dire("maj", {"quoi": "documents"})

    # ------------------------------------------------------------------ questions à l'IA de l'équipe
    def poser(self, texte, donnees=""):
        """Envoie ma question au PC central. Renvoie son numéro."""
        n = self.service.appeler("poser_question", salle=self.salle_id, texte=texte[:1000], donnees=(donnees or "")[:40000])
        self._dire("maj", {"quoi": "questions"})
        self._relire("questions")
        return n

    def publier(self, texte, reponse):
        """PC central : ma propre question et sa réponse, pour que toute l'équipe ait la même information."""
        if not self.active() or self.central() != self.moi or not texte or not reponse:
            return

        def envoyer():
            self.service.appeler("poser_question", salle=self.salle_id, texte=texte[:1000], reponse=reponse[:8000])
            self._dire("maj", {"quoi": "questions"})
            self._questions()
        self._faire(envoyer, "publier")

    def traiter(self, numero, accepter):
        """PC central : le propriétaire de l'IA accepte la question comme la sienne, ou la refuse."""
        q = self._question(numero)
        if q is None or not self.service.appeler("traiter_question", id=numero, etat="acceptee" if accepter else "refusee"):
            self._relire("questions")
            raise ErreurService("Cette question a déjà été traitée.")
        with self._verrou:
            q = self._question(numero) or q
            q["etat"] = "acceptee" if accepter else "refusee"
        self._dire("maj", {"quoi": "questions"})
        if accepter:
            self.prevenir(dict(q))

    def repondre(self, numero, reponse):
        def envoyer():
            self.service.appeler("traiter_question", id=numero, etat="repondue", reponse=reponse[:8000] or "Pas de réponse.")
            self._dire("maj", {"quoi": "questions"})
            self._questions()
        self._faire(envoyer, "repondre")

    def attendre(self, numero, arret=None, delai=REPONSE_S):
        """Attend la réponse du PC central à ma question. Renvoie le texte."""
        fin, central = time.monotonic() + delai, self.nom_de(self.central())
        while time.monotonic() < fin and not self._arret.is_set() and not (arret is not None and arret.is_set()):
            q = self._question(numero)
            if q and q["etat"] == "repondue":
                return q["reponse"] or ""
            if q and q["etat"] == "refusee":
                raise ErreurService(f"{central} n'a pas transmis la question.")
            time.sleep(0.2)
        try:
            self.service.appeler("traiter_question", id=numero, etat="annulee")
            self._dire("maj", {"quoi": "questions"})
        except ErreurService:
            pass
        raise ErreurService(f"Pas de réponse de {central}.")

    def _question(self, numero):
        with self._verrou:
            return next((q for q in self.questions if q["id"] == numero), None)

    # ------------------------------------------------------------------ actions de la page (bloquantes, erreurs en français)
    def connecter(self, ouvrir):
        if self.connexion:
            return
        self.connexion, self.erreur = True, ""

        def travail():
            try:
                self.service.connecter(ouvrir, self._arret)
                self._faire(self._charger, "charger")
            except ErreurService as err:
                self.erreur = str(err)
            except Exception:
                traceback.print_exc()
                self.erreur = "La connexion Discord n'a pas marché. Réessaie."
            finally:
                self.connexion = False
        threading.Thread(target=travail, daemon=True, name="equipe-connexion").start()

    def deconnecter(self):
        self.service.deconnecter()
        self._changer(None)
        self.salles = []

    def _oublier_nom(self, salles):
        """Le nom choisi part avec celui qui s'en va."""
        for s in salles:
            try:
                self.service.appeler("ecrire_document", salle=s, cle=f"nom:{self.moi}", contenu=None)
            except ErreurService as err:
                if err.reseau:
                    raise

    def supprimer_compte(self):
        self._oublier_nom([s["id"] for s in self.salles])
        self.service.appeler("supprimer_mon_compte")
        self._dire("maj", {"quoi": "salle"})
        self.service.oublier()
        self._changer(None)
        self.salles = []

    def creer(self, nom):
        nom = (nom or "").strip()[:60]
        if not nom:
            raise ErreurService("Donne un nom à ton équipe.")
        self._changer(self.service.appeler("creer_salle", nom=nom))
        self._charger()

    def rejoindre(self, lien):
        code, _ = lire_invitation(lien)
        self._changer(self.service.appeler("rejoindre_salle", code=code))
        self._charger()

    def ouvrir(self, salle):
        if salle in [x["id"] for x in self.salles] and salle != self.salle_id:
            self._changer(salle)
            self._charger()

    def quitter(self):
        if self._choisi(self.moi):
            self._oublier_nom([self.salle_id])
        self.service.appeler("quitter_salle", salle=self.salle_id)
        self._dire("maj", {"quoi": "salle"})
        time.sleep(0.4)                     # le temps que le message parte avant de fermer le canal
        self._changer(None)
        self._charger()

    def devenir_central(self, mode):
        self.service.appeler("devenir_central", salle=self.salle_id, mode=mode)
        self._dire("maj", {"quoi": "salle"})
        self._charger()

    def _changer(self, salle):
        with self._verrou:
            self.salle_id = salle
            self._vider()
        self._garder()

    # ------------------------------------------------------------------ lecture du service
    def _charger(self):
        """Mes équipes, puis tout ce que contient celle qui est ouverte."""
        if not self.moi:
            return
        toutes = self.service.lire("salles", select="*", order="cree_le")
        voulue = self.salle_id
        salle = next((s for s in toutes if s["id"] == voulue), None) or (toutes[-1] if toutes else None)
        if salle is None or salle["id"] != voulue:
            self._changer(salle["id"] if salle else None)
        if salle is None:
            with self._verrou:
                self.salles, self.erreur = [], ""
            return
        membres = self.service.lire("membres", select="utilisateur,nom", salle=f"eq.{salle['id']}", order="depuis")
        with self._verrou:
            if salle["id"] != self.salle_id:
                return
            self.salles, self.salle, self.membres = toutes, salle, membres
        self._documents()
        self._questions()
        with self._verrou:
            self.charge, self.erreur = True, ""

    def _documents(self):
        salle = self.salle_id
        lus = self.service.lire("documents", select="cle,version,par,modifie_le", salle=f"eq.{salle}")
        changes = [d["cle"] for d in lus if self.documents.get(d["cle"], [None, 0])[1] != d["version"]]
        for i in range(0, len(changes), 40):
            liste = ",".join(f'"{c}"' for c in changes[i:i + 40])
            for d in self.service.lire("documents", select="cle,contenu,version,par", salle=f"eq.{salle}", cle=f"in.({liste})"):
                with self._verrou:
                    if salle != self.salle_id:
                        return
                    if d["cle"].startswith("direct:"):
                        self._reprendre(d)
                    elif d["version"] > self.documents.get(d["cle"], [None, 0])[1]:
                        self.version += 1
                    self.documents[d["cle"]] = [None if d["cle"].startswith("direct:") else d["contenu"], d["version"]]

    def _reprendre(self, d):
        """Le dernier tableau rangé dans la salle : utile à celui qui arrive, jamais présenté comme du direct."""
        u, c = d["par"], d["contenu"] or {}
        if not u or (u in self.recus and self.recus[u].get("etat")):
            return
        try:
            age = max(VIEUX_S, time.time() - c["quand"])
            if age < 86400:
                self.recus[u] = {"etat": decompresser(c["z"]), "fond": decompresser(c["f"]),
                                 "recu": time.monotonic() - age, "debut": 0.0}
        except (KeyError, TypeError, ValueError, OSError):
            pass

    def _questions(self):
        salle = self.salle_id
        lues = self.service.lire("questions", select="*", salle=f"eq.{salle}", order="id.desc", limit="40")
        with self._verrou:
            if salle == self.salle_id:
                self.questions = lues[::-1]

    def _relire(self, quoi):
        self._faire({"questions": self._questions, "documents": self._documents, "salle": self._charger}[quoi], quoi)

    # ------------------------------------------------------------------ fils
    def demarrer(self):
        for nom, f in (("travail", self._boucle_travail), ("direct", self._boucle_direct), ("envoi", self._boucle_envoi)):
            fil = threading.Thread(target=f, daemon=True, name=f"equipe-{nom}")
            fil.start()
            self._fils.append(fil)
        self._faire(self._charger, "charger")
        return self

    def fermer(self):
        self._arret.set()
        for fil in self._fils:
            fil.join(timeout=3)
        self.service.fermer()

    def _faire(self, travail, nom):
        self._travaux.put((nom, travail))

    def _dire(self, evenement, contenu):
        self._messages.put((evenement, contenu))

    def _boucle_travail(self):
        """Une demande au service à la fois. Sans réseau, elle est refaite jusqu'à ce qu'elle passe."""
        while not self._arret.is_set():
            try:
                nom, travail = self._travaux.get(timeout=0.3)
            except queue.Empty:
                continue
            attente = 1.0
            while not self._arret.is_set():
                try:
                    if self.moi:
                        travail()
                    break
                except ErreurService as err:
                    self.erreur = str(err)
                    if err.perdue:
                        self.service.oublier()
                        self._changer(self.salle_id)
                    if not err.reseau:
                        if nom == "enregistrer":        # refusé : ce qui est affiché doit redevenir ce qui est en ligne
                            with self._verrou:
                                self._attente.clear()
                                self.version += 1
                        break
                    self._arret.wait(attente)
                    attente = min(30.0, attente * 2)
                except Exception:
                    traceback.print_exc()
                    break

    def _boucle_direct(self):
        attente = 1.0
        while not self._arret.is_set():
            salle = self.salle_id
            if not (self.moi and salle and self.charge):
                self._arret.wait(0.2)
                continue
            canal = None
            try:
                canal = Canal(self.service, salle)
                while True:                             # les messages d'avant la connexion n'ont plus d'intérêt
                    try:
                        self._messages.get_nowait()
                    except queue.Empty:
                        break
                attente, presence, self._canal_ok = 1.0, 0.0, True
                self._relire("salle")                   # ce qui a changé pendant la coupure
                canal.diffuser("ici", {"de": self.moi, "roule": self._je_roule, "salon": self.salon, "bonjour": True})
                while not self._arret.is_set() and salle == self.salle_id and self.moi:
                    m = canal.ecouter(0.1)
                    if m:
                        self._entendre(*m)
                    while not self._messages.empty():
                        canal.diffuser(*self._messages.get_nowait())
                    if time.monotonic() - presence > PRESENCE_S:
                        presence = time.monotonic()
                        self._dire("ici", {"de": self.moi, "roule": self._je_roule, "salon": self.salon})
                    canal.entretenir(self.service)
            except ErreurService as err:
                self.erreur = str(err)
                if err.perdue:
                    self.service.oublier()
            except Exception as err:                    # réseau coupé en plein message : websockets a plusieurs exceptions
                print(f"Direct de l'équipe coupé : {type(err).__name__} : {err}")
            finally:
                self._canal_ok = False
                if canal:
                    canal.fermer()
            if salle == self.salle_id:
                self._arret.wait(attente)
                attente = min(20.0, attente * 2)

    def _entendre(self, evenement, contenu):
        u = contenu.get("de") if isinstance(contenu, dict) else None
        if evenement == "maj" and isinstance(contenu, dict) and contenu.get("quoi") in ("questions", "documents", "salle"):
            self._relire(contenu["quoi"])
            return
        if not u or u == self.moi:
            return
        with self._verrou:
            connu = any(m["utilisateur"] == u for m in self.membres)
            salon = contenu.get("salon") if evenement == "ici" else self.presents.get(u, {}).get("salon")
            self.presents[u] = {"vu": time.monotonic(), "salon": salon if isinstance(salon, str) and len(salon) <= 40 else None}
        if not connu:
            self._relire("salle")                       # quelqu'un vient de nous rejoindre
        if evenement == "ici" and contenu.get("bonjour"):
            self._dire("ici", {"de": self.moi, "roule": self._je_roule, "salon": self.salon})
            self._fond_du = True                        # il lui faut aussi le tracé et le reste
        elif evenement == "direct":
            try:
                etat, fond = decompresser(contenu["z"]), decompresser(contenu["f"]) if contenu.get("f") else {}
            except (KeyError, TypeError, ValueError, OSError):
                return
            if not isinstance(etat, dict) or not isinstance(fond, dict):
                return
            with self._verrou:
                r = self.recus.get(u)
                t = time.monotonic()
                if r is None or t - r["recu"] > VIEUX_S:
                    r = self.recus[u] = {"fond": (r or {}).get("fond", {}), "debut": t}
                r["fond"] = {**r["fond"], **fond}
                r.update(etat=etat, recu=t)

    _fond_du = True

    def _boucle_envoi(self):
        fond, garde = -1e9, -1e9
        while not self._arret.wait(ENVOI_S):
            if not (self.active() and self.charge):
                self._je_roule = False
                continue
            try:
                d = self.conduire()
            except Exception:
                traceback.print_exc()
                d = None
            self._je_roule = d is not None
            if d is None:
                continue
            t = time.monotonic()
            etat, gros = {k: v for k, v in d.items() if k not in FOND}, {k: d.get(k) for k in FOND}
            message = {"de": self.moi, "z": compresser(etat)}
            if self._fond_du or t - fond > FOND_S:
                fond, self._fond_du = t, False
                message["f"] = compresser(gros)
            if self._canal_ok:
                self._dire("direct", message)
            if t - garde > GARDER_S and self._travaux.empty():
                garde = t
                c = {"quand": time.time(), "z": message["z"], "f": compresser(gros)}
                salle, cle = self.salle_id, f"direct:{self.moi}"
                self._faire(lambda c=c: self.service.appeler("ecrire_document", salle=salle, cle=cle, contenu=c), "garder")


class CerveauEquipe:
    """Le cerveau de la radio en équipe. Si l'IA est sur mon PC (ou si je n'ai pas d'équipe ouverte), c'est la mienne ;
    sinon la question part au PC central, dont le propriétaire valide l'envoi. S'utilise comme les autres cerveaux."""

    def __init__(self, equipe, agent, creer_la_mienne):
        self.equipe, self.agent, self._creer = equipe, agent, creer_la_mienne
        self._mienne = None
        self._echanges = []
        self._verrou = threading.Lock()
        if not self.a_distance:
            self.mienne()                   # une clé absente ou refusée se dit au démarrage, pas à la première question

    @property
    def a_distance(self):
        return self.equipe.ia_ailleurs()

    @property
    def attente(self):
        """Ce que la radio dit pendant que la question attend."""
        return f"Je demande à {self.equipe.nom_de(self.equipe.central())}." if self.equipe.central() else "Je demande au stand."

    def mienne(self):
        with self._verrou:
            if self._mienne is None:
                self._mienne = self._creer()
                self._mienne.echanges[:] = self._echanges
            return self._mienne

    @property
    def echanges(self):
        return self._mienne.echanges if self._mienne is not None else self._echanges

    @echanges.setter
    def echanges(self, liste):
        if self._mienne is not None:
            self._mienne.echanges = liste
        else:
            self._echanges = liste

    def __getattr__(self, nom):             # consignes, abonnement, dernier_cout... : ceux de mon IA si elle sert
        if nom.startswith("__") or self.__dict__.get("_mienne") is None:
            raise AttributeError(nom)
        return getattr(self._mienne, nom)

    def prechauffer(self):
        if not self.a_distance:
            m = self.mienne()
            if hasattr(m, "prechauffer"):
                m.prechauffer()

    def repondre(self, question, telemetrie, afficher=print, au_fil=None):
        if not self.a_distance:
            return self.mienne().repondre(question, telemetrie, afficher=afficher, au_fil=au_fil)
        from ingenieur.fournisseurs import ErreurIA
        try:
            n = self.equipe.poser(question, f"[radio:{self.agent or 'ingenieur'}]\n{telemetrie}")
            texte = self.equipe.attendre(n)
        except ErreurService as err:
            raise ErreurIA(str(err)) from err
        if au_fil:
            au_fil(texte)
        self.echanges.append((question, texte))
        return texte

    def fermer(self):
        if hasattr(self._mienne, "fermer"):
            self._mienne.fermer()
