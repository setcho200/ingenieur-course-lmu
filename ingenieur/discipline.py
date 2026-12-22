"""Chaque mot sert : ce que la voix a le droit de dire d'une réponse ou d'une remarque de l'IA.

Les consignes demandent déjà à l'IA d'être brève, mais une IA déborde parfois. Ici on le garantit, pendant que la
réponse s'écrit et sans la retarder :
- les entrées en matière (« Alors, », « Reçu, ») et les politesses de fin (« Dis-moi si... ») ne sont jamais lues ;
- la première phrase passe toujours en entier : c'est la réponse ;
- les phrases suivantes passent tant qu'on reste dans le nombre de mots prévu pour ce besoin (ingenieur/besoin.py),
  plus court si le pilote a demandé de parler moins ;
- une phrase qui parle d'un danger ou d'un arrêt à faire passe toujours ;
- « personne derrière » est corrigé si une voiture est là (ingenieur/voisins.py).
"""

import re

from ingenieur import voisins
from ingenieur.contexte import _sans_accents

MARGE = 1.15    # on ne coupe pas pour deux mots de trop
ENTREE = re.compile(r"^\s*(alors|bon|ok|okay|d.accord|bien s[uû]r|bonne question|[ée]coute|eh bien|donc|euh|voil[aà]|tr[eè]s bien|"
                    r"bien re[cç]u|re[cç]u|compris|entendu|[cç]a marche)\s*[,.!:]+\s*(?=\S)", re.I)
POLITESSE = (r"^(dis|fais|tiens).moi (si|signe|au courant|quand)", r"n.hesite", r"^je (reste|suis) (la|a l.ecoute|avec toi|dispo)",
             r"^je te tiens au courant", r"^si tu (veux|as besoin)", r"^(tu veux|veux.tu|besoin)\b.*\?$", r"^bonne (route|chance|course)")
DANGER = (r"\bbox\b", r"\brentre\b", r"crev", r"danger", r"attention", r"drapeau", r"penalite", r"dernier tour", r"\bstands?\b", r"accident")
_FIN = re.compile(r"[.!?…]+(?=\s)")
ENTREE_MAX = 24     # caractères attendus avant de savoir si la réponse commence par un mot inutile


def nombre_mots(texte):
    return sum(1 for m in re.split(r"[\s'’]+", texte or "") if re.search(r"\w", m))


def _contient(phrase, motifs):
    t = _sans_accents(phrase).replace("’", "'").strip()
    return any(re.search(m, t) for m in motifs)


class Discipline:
    """Filtre au fil de l'eau : Discipline(sortie, mots_max)(morceau)..., puis terminer(). `dit` = ce qui est passé.
    corriger : phrase -> phrase vraie, appliqué avant la voix."""

    def __init__(self, sortie, mots_max, corriger=None):
        self.sortie, self.limite, self.corriger = sortie, mots_max * MARGE, corriger
        self.dit = ""
        self._attente = ""
        self._debut = True      # on n'a encore rien laissé passer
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
        self.dit = self.dit.strip()

    def _verifier(self, phrase):
        return self.corriger(phrase) if self.corriger else phrase

    def _avancer(self, fini):
        if self._debut:
            if not fini and len(self._attente) < ENTREE_MAX:
                return
            while (m := ENTREE.match(self._attente)):
                self._attente = self._attente[m.end():]
                self._attente = self._attente[:1].upper() + self._attente[1:]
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
            if _contient(phrase, DANGER) or (not _contient(phrase, POLITESSE)
                                             and nombre_mots(self.dit + " " + phrase) <= self.limite):
                self._passer(phrase)


def tenir(texte, mots_max, corriger=None):
    """La même règle pour un texte déjà complet."""
    d = Discipline(lambda x: None, mots_max, corriger)
    d(texte or "")
    d.terminer()
    return d.dit
