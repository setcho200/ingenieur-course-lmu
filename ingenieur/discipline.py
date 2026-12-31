"""Chaque mot sert : ce que la voix a le droit de dire d'une réponse ou d'une remarque de l'IA.

Les consignes demandent déjà à l'IA d'être brève, mais une IA déborde parfois. Ici on le garantit, pendant que la
réponse s'écrit et sans la retarder :
- les entrées en matière (« Alors, », « Reçu, ») et les politesses de fin (« Dis-moi si... ») ne sont jamais lues ;
- la première phrase passe toujours en entier : c'est la réponse ;
- les phrases suivantes passent jusqu'à la coupure prévue pour ce besoin (ingenieur/besoin.py), plus courte si le pilote
  a demandé de parler moins ; un ordre vide (« Attaque ! ») n'est jamais une suite utile ;
- une phrase qui parle d'un danger ou d'un arrêt à faire passe toujours ;
- « personne derrière » est corrigé si une voiture est là (ingenieur/voisins.py).
"""

import re

from ingenieur import voisins
from ingenieur.contexte import _sans_accents

# Un ordre vide : « Attaque ! », « Attaque, et franchement ! », « Tu peux y aller. ». Il sait ce qu'il a à faire.
CREUX = re.compile(r"^(allez|et|donc|maintenant|vas.y|tout est bon|,|\s)*(tu peux |il faut )?(y aller|vas.y|attaquer?|pousser?|fonce|go|donne tout|"
                   r"lache.toi|a fond|on y va|allons.y|continue comme ca|concentre.toi)(\W+(et )?(franchement|fort|a fond|maintenant|tranquille|dessus|"
                   r"donne tout|fonce|pousse|attaque|vas.y))*\W*$")
ENTREE = re.compile(r"^\s*(alors|bon|ok|okay|d.accord|bien s[uû]r|bonne question|[ée]coute|eh bien|donc|euh|voil[aà]|tr[eè]s bien|"
                    r"bien re[cç]u|re[cç]u|compris|entendu|[cç]a marche)\s*[,.!:]+\s*(?=\S)", re.I)
POLITESSE = (r"^(dis|fais|tiens).moi (si|signe|au courant|quand)", r"n.hesite", r"^je (reste|suis) (la|a l.ecoute|avec toi|dispo)",
             r"^je te tiens au courant", r"^si tu (veux|as besoin)", r"^(tu veux|veux.tu|besoin)\b.*\?$", r"^bonne (route|chance|course)")
PAS_COMPRIS = (r"(mal|pas) (bien )?(compris|entendu|saisi)", r"repete")
DANGER = (r"\bbox\b", r"\brentre\b", r"crev", r"danger", r"attention", r"drapeau", r"penalite", r"dernier tour", r"\bstands?\b", r"accident")
_FIN = re.compile(r"[.!?…]+(?=\s)")
# « Tu perds au virage 12 : attaque ! » : la fin est retirée, le reste est utile
FIN_CREUSE = re.compile(r"\s*[,;:]\s*(et )?(attaque|pousse|fonce|vas.y|donne tout|à fond|a fond)( maintenant| fort| à fond)?\s*[!.]+(\s*)$", re.I)
VEUT_POUSSER = re.compile(r"attaqu|pouss|y aller|fonce|doubl|depass|passer|a fond")     # là, « vas-y » est la réponse
REPETE = "J'ai mal compris, répète ?"
ENTREE_MAX = 24     # caractères attendus avant de savoir si la réponse commence par un mot inutile


def nombre_mots(texte):
    return sum(1 for m in re.split(r"[\s'’]+", texte or "") if re.search(r"\w", m))


def _contient(phrase, motifs):
    t = _sans_accents(phrase).replace("’", "'").strip()
    return any(re.search(m, t) for m in motifs)


class Discipline:
    """Filtre au fil de l'eau : Discipline(sortie, mots_max)(morceau)..., puis terminer(). `dit` = ce qui est passé.
    corriger : phrase -> phrase vraie, appliqué avant la voix."""

    def __init__(self, sortie, mots_max, corriger=None, question=None):
        # sans question (ou s'il demande s'il peut attaquer), un « attaque » reste tel quel
        self.trier = question is not None and not VEUT_POUSSER.search(_sans_accents(question))
        self.sortie, self.limite, self.corriger = sortie, mots_max, corriger
        self.dit = ""
        self._attente = ""
        self._debut = True      # on n'a encore rien laissé passer
        self._creux = False     # un ordre vide a été retiré
        self._premiere = True   # la première phrase n'est pas finie

    def _passer(self, texte):
        if texte:
            self.dit += texte
            self.sortie(texte)

    def __call__(self, morceau):
        self._attente += morceau
        self._avancer(False)

    def terminer(self):
        self._avancer(True)
        if self.trier and self._creux and not self.dit.strip():
            self._passer(REPETE)
        self.dit = self.dit.strip()

    def _verifier(self, phrase):
        return self.corriger(phrase) if self.corriger else phrase

    def _vide(self, phrase):
        """Un ordre vide (« Attaque ! »), à ne pas dire."""
        if self.trier and phrase.strip() and CREUX.match(_sans_accents(phrase).replace("’", "'").strip()):
            self._creux = True
            return True
        return False

    def _sans_fin_creuse(self, phrase):
        return FIN_CREUSE.sub(r".\3", phrase) if self.trier else phrase

    def _avancer(self, fini):
        if self._debut:
            if not fini and len(self._attente) < ENTREE_MAX:
                return
            while (m := ENTREE.match(self._attente)):
                self._attente = self._attente[m.end():]
                self._attente = self._attente[:1].upper() + self._attente[1:]
            # ordre vide en tête : retiré ; phrase pas finie qui commence comme lui : on attend son point
            while self.trier:
                m = _FIN.search(self._attente)
                if not m and not fini and re.match(r"(tout est bon|attaque|pousse|fonce|vas.y|allez|tu peux (y aller|attaquer|pousser))\b",
                                                   self._attente, re.I):
                    return
                tete = self._attente[:m.end()] if m else self._attente if fini else ""
                if not self._vide(tete):
                    self._attente = self._sans_fin_creuse(tete) + self._attente[len(tete):]
                    break
                self._attente = self._attente[len(tete):].lstrip()
                if not self._attente and not fini:
                    return
            self._debut = False
        while True:
            m = _FIN.search(self._attente)
            if self._premiere:
                # un point tout au bout : on attend la suite pour savoir s'il finit la phrase (« 1.5 »)
                fin = m.end() if m else len(self._attente) if fini else len(self._attente.rstrip(".!?…"))
                if self.corriger and not m and not fini:
                    # une phrase qui parle peut-être des voisins attend son point, pour être vérifiée en entier
                    fin = voisins.sur(self._attente[:fin])
                    self._passer(self._attente[:fin])
                else:
                    self._passer(self._verifier(self._attente[:fin]))  # la voix part sans attendre le point
                self._attente = self._attente[fin:]
                if not m:
                    return
                self._premiere = False
                continue
            if m:
                phrase, self._attente = self._attente[:m.end()], self._attente[m.end():]
            elif fini and self._attente.strip():
                phrase, self._attente = self._attente, ""
            else:
                return
            phrase = self._verifier(phrase)
            if self._vide(phrase):
                continue
            phrase = self._sans_fin_creuse(phrase)
            pas_compris = _contient(self.dit, PAS_COMPRIS)      # « Tu veux parler de laquelle ? » est alors la partie utile
            if _contient(phrase, DANGER) or ((pas_compris or not _contient(phrase, POLITESSE))
                                             and nombre_mots(self.dit + " " + phrase) <= self.limite):
                self._passer(phrase)


def tenir(texte, mots_max, corriger=None, question=None):
    """La même règle pour un texte déjà complet."""
    d = Discipline(lambda x: None, mots_max, corriger, question)
    d(texte or "")
    d.terminer()
    return d.dit
