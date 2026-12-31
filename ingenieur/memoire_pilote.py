"""Ce que l'ingénieur apprend DE SON PILOTE : « parle moins », « pas besoin de me dire les écarts », « je préfère... ».

Trois façons d'apprendre, toutes gardées dans pilote.json (dossier des réglages), donc d'une session à l'autre :
1. en piste, tout de suite, sans IA : les consignes courantes sont reconnues ici (entendre) et appliquées dans la
   seconde, y compris sur les annonces automatiques (autorise, max_par_tour) ;
2. en piste, par l'IA : une consigne dite autrement est repérée par l'IA, qui termine sa réponse par une ligne cachée
   [RETENIR ...] (FiltreRetenir l'enlève avant la voix) ;
3. après la session : ingenieur/apprentissage.py relit la radio et en tire les leçons.

Il obéit sans commenter : « Reçu. », et c'est tout (le détail s'écrit dans le journal, pas dans le casque).
« Stop » s'adapte : ce qu'il vise et jusqu'à quand sont décidés dans ingenieur/silence.py.
Garde-fou : une annonce de priorité 1 (box ce tour, crevaison, pénalité, gros choc) passe TOUJOURS, même après « stop ».
Le pilote reste maître : « qu'est-ce que tu as retenu ? », « oublie ça », « oublie toutes mes consignes ».
"""

import json
import re
import threading
import time
from pathlib import Path

from ingenieur import silence
from ingenieur.contexte import _sans_accents

# thème : (mots du pilote, catégories d'annonces concernées, nom à l'oral)
THEMES = {
    "carburant": (r"essence|carbu|energie|\bconso|autonomie", ("carburant",), "l'essence et l'énergie"),
    "pneus": (r"pneu|gomme", ("pneus",), "les pneus"),
    "freins": (r"\bfreins?\b", ("freins",), "les freins"),
    "rivaux": (r"rival|rivaux|ecart|derriere|devant|autres|adversaire|concurrent",
               ("rivaux", "rivaux_carburant", "rivaux_arret"), "les rivaux"),
    "position": (r"position|classement|\bplaces?\b", ("position",), "ta position"),
    "meteo": (r"meteo|pluie|pleu|\btemps qu", ("meteo",), "la météo"),
    "drapeaux": (r"drapeau|jaune|incident|accident", ("drapeau", "incident"), "les drapeaux"),
    "limites": (r"limites?\b|track limit", ("limites",), "les limites de piste"),
    "pilotage": (r"pilotage|virage|coach|freinage|trajectoire|conduite|conduire", ("coaching", "pilotage"), "le pilotage"),
    "degats": (r"degat|contact|choc|carrosserie", ("degats", "voiture"), "les petits dégâts"),
    "strategie": (r"strateg|\barrets?\b|stand", ("strategie", "arret", "projection"), "la stratégie"),
    "temps": (r"temps restant|temps de course|fin de (la )?course", ("course",), "le temps restant"),
}
# Annonces automatiques qui existent vraiment : « préviens-moi si... » n'est promis que pour celles-là.
SURVEILLES = ("carburant", "meteo", "drapeaux", "limites", "degats")
VOLUMES = ("urgences", "minimum", "moins", "normal", "plus")    # du plus silencieux au plus bavard
PAR_TOUR = {"minimum": 1, "moins": 2}       # annonces spontanées par tour, hors urgences
TEXTES_VOLUME = {
    "minimum": "Parle le moins possible : le strict nécessaire, en quelques mots.",
    "moins": "Parle moins : seulement ce qui compte vraiment.",
    "plus": "Il veut que tu parles davantage : plus d'infos, plus d'explications.",
}
RECU = "Reçu."
MAX_CONSIGNES = 25
LONGUEUR_MAX = 160

# ---------------------------------------------------------------------- reconnaissance locale
# « Stop. » : la phrase entière, pour ne pas confondre avec « stop and go » ou « je stoppe quand ? »
_STOP = re.compile(r"((ok|non|bon|allez|he|oh|c'est bon|merci) )*(stop|chut|silence|assez|arrete( ca)?|ca suffit|la ferme|on se tait)"
                   r"( (stop|merci|c'est bon|arrete|ca suffit|assez|maintenant|la|chut|silence))*")
_STOP_DUREE = re.compile(r"((ok|bon|non) )*(stop|chut|silence|tais.toi|arrete( de (me )?parler)?|(ne )?(me )?parle plus|laisse.moi( tranquille| me concentrer| rouler)?) "
                         r"(?=(pendant|pour|encore|jusqu|avant la fin))")
_PAS_MAINTENANT = re.compile(r"((ok|non|bon) )*((c'est |ce n'est |c est )?pas (maintenant|le moment)|pas la)( merci| stop)?")
_STOP_SUJET = r"^(ok |bon |non )?(stop|arrete|assez|ca suffit|fini)( avec| de| sur)?( les?| la| l'| des| du| tes| mes| ta| ma)"
_SILENCE = (r"^(la )?ferme(.la)?\b(?! la porte)", r"tais.toi", r"\bsilence( radio)?\b", r"laisse.moi (tranquille|me concentrer|rouler|conduire)",
            r"\b(ne |me |ne me )parle plus( du tout)?$", r"\b(ne )?(me )?dis plus rien$", r"arrete de (me )?parler$", r"plus un mot")
_MOINS = (r"(?<!il )(?<!elle )parles? (un peu |beaucoup )?moins", r"tu parles trop", r"trop bavard", r"moins (de )?(bavard|messages?|annonces?|blabla)",
          r"tu me saoules")
_NORMAL = (r"tu peux (me )?(re)?parler", r"^reprends( la radio| les annonces)?$", r"reparle(.moi)?$", r"parle normalement", r"tu ne dis plus rien",
           r"^tu peux y aller$")
_PLUS = (r"(?<!ne )(?<!me )\bparles? (un peu |beaucoup )?plus( souvent)?$", r"plus d.(annonces|infos)", r"tu (ne )?parles pas assez")
_MUET = (r"(arrete|evite|cesse|inutile|(pas|plus) (besoin|la peine)|pas necessaire|je veux plus|j.ai pas besoin).{0,25}"
         r"(dire|parler|donner|annoncer|repeter|rappeler|prevenir|savoir|que tu (me )?(dises|parles|donnes))",
         r"(ne )?me (dis|parle|donne|annonce|rappelle|previens) (plus|pas)\b", r"(je m.en|je me) (fous|fiche|moque|tape)",
         r"m.interesse(nt)? pas")
# « Je m'en fiche des chronos de l'Hypercar, ce qui m'intéresse c'est les siens » : il précise sa question, il ne coupe rien
_DEDAIN = r"(je m.en|je me) (fous|fiche|moque|tape)|m.interesse(nt)? pas"
_PRECISE = r"hypercars?|\blmp[23]\b|\bgte\b|ce qui m.interesse\b(?! pas)|ce que je (veux|demande)|moi je veux"
_REMETTRE = (r"(re)?parle.moi (a nouveau|encore|de nouveau)", r"reparle.moi", r"redonne.moi (les infos|les annonces)",
             r"remets?.{0,15}(annonces|infos)", r"tu peux (me )?(reparler|redonner|redire)")
_PREVENIR = (r"previens?.moi", r"alerte.moi", r"avertis.moi")
_RETENIR = (r"^(alors )?(retiens|note|souviens.toi|rappelle.toi|sache) (bien )?que ", r"a partir de maintenant", r"\bdesormais\b",
            r"a l.avenir", r"dorenavant", r"je prefere que tu", r"j.aime(rais)? (bien )?(quand|que) tu", r"je veux que tu\b",
            r"appelle.moi ")
_FORME = (
    ((r"(moins|trop) de (chiffres|details)", r"trop precis"), "Donne-lui moins de chiffres : le sens d'abord."),
    ((r"(reponds?|dis|donne).{0,12}(juste|seulement|uniquement|que) (a |la |ce que )?(ma question|la reponse|je (te )?demande)",
      r"rien d.autre que (ce que|ma question|la reponse)"),
     "Réponds seulement à ce qu'il demande, sans rien ajouter."),
    ((r"quelle voiture c.est", r"(marque|modele|nom)s? (des?|de la|du) (voiture|rival|rivaux|autres)"),
     "Ne nomme pas les autres voitures : « devant », « derrière », il sait qui c'est."),
    ((r"(sois|fais|reponds?|reponses?).{0,12}plus courte?s?", r"trop long"), "Fais des réponses encore plus courtes."),
    ((r"(donne|dis|fais).{0,20}plus de (chiffres|details)", r"sois plus precis"), "Donne-lui plus de détails et de chiffres."),
)
_LISTE = (r"qu.est.ce que tu (as retenu|retiens|sais) (de|sur) moi", r"qu.est.ce que tu as retenu", r"c.est quoi mes consignes",
          r"(liste|rappelle|redis).{0,8}mes consignes", r"tu as retenu quoi")
_OUBLI_TOUT = (r"oublie (tout\b|toutes? mes consignes|toutes? les consignes)", r"efface (tout\b|mes consignes)")
_OUBLI = (r"^(non )?oublie( ca| cette consigne| la derniere consigne| ce que (je viens de dire|j.ai dit))?$",
          r"annule (ca|la consigne|la derniere consigne)")
_OBJECTIF = r"(?:mon|notre|l.) ?objectif(?: (?:du jour|aujourd.?hui|de la course|ce soir))?,? (?:c.est|est)(?: de| d.)? ?(.+)"
_SESSION = (r"pour l.instant", r"pour le moment", r"aujourd.?hui", r"cette (session|course|fois)", r"ce soir", r"\bla$",
            r"pendant (ce|cette|le|la)")
_QUESTION = (r"combien", r"\bquand\b", r"est.ce que", r"\bdis.moi\b(?! plus)", r"quel(le)?s?\b", r"et (l.ecart|mes|mon|ma|on|je)\b")


def _m(q, motifs):
    return any(re.search(m, q) for m in motifs)


def _propre(question):
    q = _sans_accents(question or "").replace("’", "'")
    q = re.sub(r"^\s*(le )?(strateg\w*|inge\w*|coach|muret)\s*[,:!.]?\s*", "", q)
    return re.sub(r"\s+", " ", re.sub(r"[?!.,;:]+", " ", q)).strip()


def themes_dans(texte):
    q = _propre(texte)
    return [t for t, (motif, _, _) in THEMES.items() if re.search(motif, q)]


def _liste_orale(noms):
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


class Reaction:
    """Ce que la radio doit faire d'une phrase reconnue comme consigne.
    reponse : à dire tout de suite, un mot si possible ; continuer : la phrase contient aussi une question, l'IA doit
    y répondre (et cette réponse suffit : pas de « reçu » avant) ; note : ce qui a été compris, pour le journal ;
    silence : il a dit stop, tout ce qui attendait d'être dit est abandonné."""

    def __init__(self, reponse, continuer=False, note="", silence=False):
        self.reponse, self.continuer = "" if continuer else reponse, continuer
        self.note, self.silence = note, silence


class MemoirePilote:
    def __init__(self, fichier=None):
        self.fichier = Path(fichier) if fichier else None
        self._verrou = threading.RLock()
        self.consignes = []     # {id, texte, muets, volume, portee, origine, type, cree}
        self.archives = []      # consignes oubliées (rien n'est perdu si le pilote s'est trompé)
        self._prochain = 1
        self.silence = silence.Silence()    # « stop » : ce qu'il vise, et jusqu'à quand
        self._lire()

    # ------------------------------------------------------------------ fichier
    def _lire(self):
        if not self.fichier or not self.fichier.exists():
            return
        try:
            d = json.loads(self.fichier.read_text(encoding="utf-8"))
            self.consignes = [c for c in d.get("consignes", []) if isinstance(c, dict) and c.get("texte")]
            self.archives = d.get("archives", [])[-50:]
            self._prochain = max([c.get("id", 0) for c in self.consignes + self.archives] + [0]) + 1
        except (OSError, ValueError, AttributeError, TypeError):
            try:  # fichier abîmé : on le garde de côté au lieu de l'écraser
                self.fichier.replace(self.fichier.with_suffix(".abime.json"))
            except OSError:
                pass

    def _ecrire(self):
        if not self.fichier:
            return
        try:
            self.fichier.parent.mkdir(parents=True, exist_ok=True)
            provisoire = self.fichier.with_suffix(".tmp")
            provisoire.write_text(json.dumps({"version": 1, "consignes": self.consignes, "archives": self.archives[-50:]},
                                             ensure_ascii=False, indent=1), encoding="utf-8")
            provisoire.replace(self.fichier)
        except OSError:
            pass

    # ------------------------------------------------------------------ modifier
    def ajouter(self, texte, muets=(), volume=None, portee="toujours", origine="dit", type_="consigne", voulus=()):
        """Ajoute une consigne (sans doublon). Renvoie la consigne, ou None si elle était déjà connue."""
        texte = re.sub(r"\s+", " ", (texte or "").strip())[:LONGUEUR_MAX]
        muets = [t for t in dict.fromkeys(muets) if t in THEMES]
        volume = volume if volume in VOLUMES else None
        portee = "session" if portee == "session" else "toujours"
        if not texte:
            return None
        with self._verrou:
            pareille = next((c for c in self.consignes if _propre(c["texte"]) == _propre(texte)), None)
            if pareille:
                if portee == "toujours" and pareille["portee"] == "session":
                    pareille["portee"] = "toujours"
                    self._ecrire()
                return None
            if volume:  # un seul volume à la fois ; « stop » (une session) ne fait pas oublier « parle moins » (toujours)
                self._retirer(lambda c: c.get("volume") and (portee == "toujours" or c["portee"] == "session"))
            if type_ == "objectif":
                self._retirer(lambda c: c.get("type") == "objectif")
            c = {"id": self._prochain, "texte": texte, "muets": muets, "volume": volume, "portee": portee,
                 "origine": origine, "type": type_, "cree": time.strftime("%Y-%m-%d %H:%M")}
            if voulus:
                c["voulus"] = [t for t in dict.fromkeys(voulus) if t in THEMES]
            self._prochain += 1
            self.consignes.append(c)
            while len(self.consignes) > MAX_CONSIGNES:
                self.archives.append(self.consignes.pop(0))
            self._ecrire()
            return c

    def _retirer(self, condition):
        partis = [c for c in self.consignes if condition(c)]
        self.consignes = [c for c in self.consignes if not condition(c)]
        self.archives += partis
        return partis

    def supprimer(self, id_):
        with self._verrou:
            partis = self._retirer(lambda c: c["id"] == id_)
            self._ecrire()
            return bool(partis)

    def oublier_derniere(self):
        with self._verrou:
            if not self.consignes:
                return None
            c = self.consignes[-1]
            if c["origine"] == "appris":  # leçons tirées ensemble après une session : annoncées ensemble, oubliées ensemble
                partis = self._retirer(lambda x: x["origine"] == "appris" and x["cree"] == c["cree"])
            else:
                partis = self._retirer(lambda x: x["id"] == c["id"])
            self._ecrire()
            return {**c, "texte": " ; ".join(x["texte"].rstrip(".") for x in partis) + "."}

    def tout_oublier(self):
        with self._verrou:
            n = len(self._retirer(lambda c: True))
            self._ecrire()
            return n

    def nouvelle_session(self):
        """« Pour l'instant », « silence » et l'objectif du jour ne valent que pour une session."""
        with self._verrou:
            self.silence.nouvelle_session()
            if self._retirer(lambda c: c.get("portee") == "session"):
                self._ecrire()

    # ------------------------------------------------------------------ lire
    def lister(self):
        """Pour l'affichage : copies des consignes, la plus ancienne d'abord."""
        with self._verrou:
            return [dict(c) for c in self.consignes]

    @property
    def muets(self):
        with self._verrou:
            return {t for c in self.consignes for t in c.get("muets") or []}

    def veut(self, categorie):
        """Il a demandé qu'on lui parle de ce sujet (« préviens-moi s'il pleut ») : dit même si le réglage le tait."""
        sujet = self._sujet(categorie)
        with self._verrou:
            return sujet is not None and sujet not in self.muets and any(sujet in (c.get("voulus") or []) for c in self.consignes)

    @property
    def volume(self):
        with self._verrou:
            volume = next((c["volume"] for c in reversed(self.consignes) if c.get("volume")), "normal")
            if volume == "urgences" and not self.silence.actif():
                self._retirer(lambda c: c.get("volume") == "urgences")  # le silence a fait son temps : retour au réglage d'avant
                self._ecrire()
                return self.volume
            return volume

    def autorise(self, priorite, categorie):
        """Cette annonce automatique peut-elle être dite ? Une urgence passe toujours."""
        return self._verdict(priorite, categorie) == "oui"

    def plus_tard(self, priorite, categorie):
        """Utile, mais pas maintenant (il vient de dire stop, il se bat) : à garder un peu au lieu de l'oublier."""
        return self._verdict(priorite, categorie) == "attendre"

    def _verdict(self, priorite, categorie):
        volume = self.volume        # termine aussi un silence qui a fait son temps
        if priorite > 1 and categorie != "memoire" and (
                any(categorie in THEMES[t][1] for t in self.muets) or (volume in PAR_TOUR and priorite >= 3)):
            return "non"
        if categorie == "memoire":
            return "oui"
        return self.silence.verdict(priorite, categorie, self._sujet(categorie))

    @staticmethod
    def _sujet(categorie):
        return next((t for t, (_, categories, _) in THEMES.items() if categorie in categories), None)

    def max_par_tour(self, normal):
        return min(normal, PAR_TOUR.get(self.volume, normal))

    def texte_ia(self):
        """Ce que l'IA doit savoir de lui (vide s'il n'a rien demandé)."""
        with self._verrou:
            objectifs = [c["texte"] for c in self.consignes if c.get("type") == "objectif"]
            autres = [c["texte"] for c in self.consignes if c.get("type") != "objectif"]
        t = ""
        if autres:
            t += ("CE QUE TON PILOTE T'A DEMANDÉ (ça passe avant tes habitudes ; ne le lui rappelle pas ; s'il pose lui-même "
                  "la question, réponds-lui normalement) :\n" + "\n".join(f"- {x}" for x in autres))
        if objectifs:
            t += ("\n" if t else "") + f"SON OBJECTIF : {objectifs[-1]} Juge chaque décision par rapport à ça."
        return t

    def texte_oral(self):
        cs = self.lister()
        if not cs:
            return "Rien pour l'instant."
        derniers = [c["texte"].rstrip(".") for c in cs[-3:]]
        suite = f" Et {len(cs) - 3} autres, dans le journal." if len(cs) > 3 else ""
        return "J'ai retenu : " + " ; ".join(derniers) + "." + suite

    # ------------------------------------------------------------------ écouter
    def entendre(self, question, tout_garder=False):
        """La phrase est-elle une consigne ? Renvoie une Reaction, ou None (question normale, pour l'IA)."""
        q = _propre(question)
        if not q:
            return None
        court = len(q.split()) <= 14
        portee = "session" if _m(q, _SESSION) else "toujours"
        themes = themes_dans(q)
        suite = _m(q, _QUESTION)
        if _STOP.fullmatch(q) or _PAS_MAINTENANT.fullmatch(q) or (_STOP_DUREE.match(q) and silence.duree(q)):
            return self._silence(q)
        if _m(q, _LISTE):
            return Reaction(self.texte_oral())
        sujet = re.search(_STOP_SUJET, q)
        if sujet and court and not suite and themes_dans(q[sujet.end():]):
            return self._taire(themes_dans(q[sujet.end():]), portee, False)
        if _m(q, _OUBLI_TOUT) and court:
            n = self.tout_oublier()
            return Reaction("Oublié." if n else "Je n'avais rien retenu.", note="toutes les consignes sont effacées" if n else "")
        if _m(q, _OUBLI):
            c = self.oublier_derniere()
            return Reaction("Oublié." if c else "Je n'avais rien retenu.", note=f"oublié : {c['texte']}" if c else "")
        if _m(q, _REMETTRE) and themes:
            return self._remettre(themes)
        if re.search(_DEDAIN, q) and re.search(_PRECISE, q):
            return None
        if _m(q, _MUET) and not re.search(r"^(pourquoi|est.ce que)|\btu (ne )?(me|m) ?(dis|parle|donne|annonce|rappelle|previens)", q):
            # « ne me donne plus ma position, et dis-moi combien d'essence » : la consigne s'arrête à la question
            fin = min((m.start() for motif in _QUESTION for m in re.finditer(motif, q)
                       if m.start() > re.search("|".join(_MUET), q).start()), default=len(q))
            if themes_dans(q[:fin]):
                return self._taire(themes_dans(q[:fin]), portee, suite)
            if themes:  # « pas besoin de me dire quand les autres s'arrêtent » : tout est la consigne
                return self._taire(themes, portee, False)
        if _m(q, _SILENCE) and court:
            return self._silence(q, suite)
        if _m(q, _NORMAL) and court:
            return self._reparler(suite)
        if _m(q, _MOINS):  # le redire, c'est vouloir encore moins
            if self.volume == "urgences":
                return Reaction(RECU, suite, "déjà silencieux")
            return self._regler("minimum" if self.volume in PAR_TOUR else "moins", portee, suite)
        if _m(q, _PLUS) and court:
            if self.volume == "urgences":
                return self._reparler(suite)
            return self._regler({"minimum": "moins", "normal": "plus", "plus": "plus"}.get(self.volume, "normal"), portee, suite)
        for motifs, texte in _FORME:
            if court and _m(q, motifs):
                self.ajouter(texte, portee=portee)
                return Reaction(RECU, suite, texte)
        if _m(q, _PREVENIR):
            return self._prevenir(question, themes, portee, tout_garder)
        m = re.search(_OBJECTIF, q)
        if m and not re.search(r"^(c.est quoi|quel)", q):
            self.ajouter(self._phrase(question), portee="session", type_="objectif")
            return Reaction("", continuer=True)  # l'ingénieur réagit à l'objectif, il ne dit pas juste « noté »
        if _m(q, _RETENIR) and len(q.split()) >= 4:
            self.ajouter(self._phrase(question), muets=(), portee=portee)
            return Reaction(RECU, suite, "c'est noté")
        return None

    def _silence(self, q, suite=False):
        """Ce que « stop » vise et jusqu'à quand dépend de ce qu'on disait et de la piste (ingenieur/silence.py)."""
        note, sujet = self.silence.commencer(q, self._sujet)
        self.ajouter("Il a dit stop : ne dis rien de toi-même, sauf ce qui change sa course.", volume="urgences", portee="session")
        if sujet:
            self.ajouter(f"Ne parle plus de toi-même de : {THEMES[sujet][2]}.", muets=[sujet], portee="session")
            note += f" ; plus rien sur {THEMES[sujet][2]} cette session, tu l'as coupé deux fois"
        return Reaction(RECU, suite, note, silence=True)

    def _reparler(self, suite=False):
        """Fin du silence : on revient au volume d'avant (« parle moins » reste), sinon à la normale."""
        self.silence.finir()
        self.silence.pauses.clear()
        with self._verrou:
            if not self._retirer(lambda c: c.get("volume") and c["portee"] == "session"):
                self._retirer(lambda c: c.get("volume"))
            self._ecrire()
        return Reaction(RECU, suite, TEXTES_VOLUME.get(self.volume, "je reparle normalement"))

    def _regler(self, volume, portee, suite):
        if volume not in TEXTES_VOLUME:
            with self._verrou:
                self._retirer(lambda c: c.get("volume"))
                self._ecrire()
        if volume in TEXTES_VOLUME:
            self.ajouter(TEXTES_VOLUME[volume], volume=volume, portee=portee)
        return Reaction(RECU, suite, TEXTES_VOLUME.get(volume, "je reparle normalement"))

    @staticmethod
    def _phrase(question):
        t = question.strip().rstrip("?!. ")
        return "Il a dit : « " + t[:LONGUEUR_MAX - 20] + " »."

    def _taire(self, themes, portee, suite):
        noms = _liste_orale([THEMES[t][2] for t in themes])
        self.ajouter(f"Ne parle plus de toi-même de : {noms}.", muets=themes, portee=portee)
        return Reaction(RECU, suite, f"plus rien sur {noms}, sauf urgence")

    def _remettre(self, themes):
        with self._verrou:
            for c in [c for c in self.consignes if set(c.get("muets") or []) & set(themes)]:
                reste = [t for t in c["muets"] if t not in themes]
                self._retirer(lambda x, i=c["id"]: x["id"] == i)
                if reste:
                    self.ajouter(f"Ne parle plus de toi-même de : {_liste_orale([THEMES[t][2] for t in reste])}.",
                                 muets=reste, portee=c["portee"], origine=c["origine"])
            self._ecrire()
        self.ajouter(f"Parle-lui de toi-même de : {_liste_orale([THEMES[t][2] for t in themes])}.", voulus=themes)
        return Reaction(RECU, note=f"je reparle de : {_liste_orale([THEMES[t][2] for t in themes])}")

    def _prevenir(self, question, themes, portee, tout_garder):
        """Ne promettre que ce qui sera vraiment surveillé. tout_garder : relecture d'anciennes sessions (recolte.py)."""
        surveilles = [t for t in themes if t in SURVEILLES]
        if surveilles:
            if set(surveilles) & self.muets:
                self._remettre(surveilles)
            self.ajouter(self._phrase(question), portee=portee, voulus=surveilles)
            return Reaction(RECU, note="je te préviendrai")
        if tout_garder:
            self.ajouter(self._phrase(question), portee=portee)
            return Reaction(RECU, note="je garde un œil dessus")
        return Reaction("Ça, je ne sais pas le surveiller.")


# ====================================================================== ce que l'IA retient elle-même
REGLE_RETENIR = """APPRENDRE DE LUI
- S'il te dit comment il veut que tu travailles ou quelque chose de durable sur lui (une préférence, un agacement, une habitude), réponds "Reçu." et rien de plus (sauf s'il a aussi posé une question), puis ajoute à la toute fin, sur une ligne à part : [RETENIR toujours | sujets | la consigne en une phrase]. "session" au lieu de "toujours" si ça ne vaut que pour aujourd'hui. Sujets dont il ne veut PLUS DU TOUT entendre parler, parmi : """ + ", ".join(THEMES) + """ ; "aucun" sinon. Cette ligne n'est pas lue à voix haute.
- Pas si c'est déjà dans CE QUE TON PILOTE T'A DEMANDÉ ou SON OBJECTIF. Seulement s'il l'a vraiment dit. Une question, un juron ou un commentaire sur la course n'est pas une consigne.
"""
_LIGNE_RETENIR = re.compile(r"\[\s*RETENIR\s+([^|\]]*)\|([^|\]]*)\|([^\]]*)\]?", re.I)


def lire_retenir(texte):
    """[(portée, thèmes, consigne)] trouvés dans la réponse de l'IA."""
    res = []
    for portee, sujets, consigne in _LIGNE_RETENIR.findall(texte or ""):
        consigne = consigne.strip().strip("\"«» ")
        if len(consigne) < 5:
            continue
        muets = [t for t in THEMES if t in _sans_accents(sujets)]
        res.append(("session" if "session" in portee.lower() else "toujours", muets, consigne))
    return res


_VOULU = (r"c.est (voulu|expres|normal)", r"t.inquiete", r"(fais|fait) expres", r"laisse tomber")


def sujets_refuses(question, muets):
    """Les sujets que l'IA propose de taire, gardés seulement s'il a dit ne plus vouloir en entendre parler. « Vérifie mes tours
    avant de parler des dégâts » coupait toutes les annonces de dégâts."""
    q = _propre(question)
    if _m(q, _VOULU):       # « les vibreurs, c'est voulu » : il parle d'une remarque précise, l'IA sait laquelle
        return list(muets)
    return [t for t in muets if t in themes_dans(question)] if _m(q, _MUET) else []


def sans_retenir(texte):
    return re.sub(r"\s*\[\s*RETENIR.*", "", texte or "", flags=re.I | re.S).strip()


class FiltreRetenir:
    """Laisse passer la réponse mot à mot vers la voix, mais retient tout à partir de « [ » : jamais lu à voix haute."""

    def __init__(self, sortie):
        self.sortie, self.coupe = sortie, False

    def __call__(self, morceau):
        if self.coupe:
            return
        avant, crochet, _ = morceau.partition("[")
        if crochet:
            self.coupe = True
            avant = avant.rstrip()
        if avant:
            self.sortie(avant)
