"""Couverture de la télémétrie : quelles rubriques du tableau de bord sont activées, envoyées, exploitées.

- ACTIVÉE : la rubrique existe dans au moins un scénario (sinon : jamais produite, donnée muette ou
  code jamais déclenché dans les fausses courses) ;
- ENVOYÉE : au moins une question l'a fait partir vers l'IA (tri par sujet de contexte.py) ;
- EXPLOITÉE : au moins une réponse reprend un de ses chiffres (estimation : chiffres en commun).
Gratuit, sans IA (sauf la colonne « exploitée », qui a besoin des réponses).
"""

import inspect
import re

from ingenieur import contexte
from banc.regles import nombres


def toutes_les_rubriques():
    """Les rubriques que contexte.sections sait produire (lues dans son code : la liste se met à jour seule)."""
    src = inspect.getsource(contexte.sections)
    vues = []
    for r in re.findall(r'R\.rubrique = "(\w+)"', src):
        if r not in vues:
            vues.append(r)
    return vues


def rubriques_scenario(suivi):
    """{rubrique: texte} produites dans ce scénario, et la liste des « non disponible »."""
    R = contexte.sections(suivi)
    textes = {}
    for rub, txt in R.textes:
        textes[rub] = textes.get(rub, "") + "\n" + txt
    return textes, [txt for _, txt in R.manques]


def rubriques_envoyees(textes_scenario, tableau_envoye):
    return {rub for rub, txt in textes_scenario.items()
            if any(ligne.strip() and ligne.strip() in tableau_envoye for ligne in txt.splitlines()[1:2])}


def _chiffres_distinctifs(texte):
    # on ignore les petits entiers (1 à 10), trop fréquents pour prouver qu'une rubrique a servi
    return {round(x, 1) for x in nombres(texte) if not (x.is_integer() and x <= 10)}


def rubriques_exploitees(textes_scenario, envoyees, reponse):
    chiffres = _chiffres_distinctifs(reponse)
    if not chiffres:
        return set()
    return {rub for rub in envoyees if chiffres & _chiffres_distinctifs(textes_scenario.get(rub, ""))}


class Couverture:
    def __init__(self):
        self.connues = toutes_les_rubriques()
        self.activees, self.envoyees, self.exploitees = {}, {}, {}
        self.manques = {}

    def scenario(self, nom, suivi):
        textes, manques = rubriques_scenario(suivi)
        for r in textes:
            self.activees.setdefault(r, set()).add(nom)
        for m in manques:
            self.manques.setdefault(m, set()).add(nom)
        return textes

    def question(self, textes, tableau_envoye, reponse=None):
        env = rubriques_envoyees(textes, tableau_envoye)
        for r in env:
            self.envoyees[r] = self.envoyees.get(r, 0) + 1
        if reponse:
            for r in rubriques_exploitees(textes, env, reponse):
                self.exploitees[r] = self.exploitees.get(r, 0) + 1
        return env

    def tableau(self, avec_reponses):
        """Lignes (rubrique, activée dans, envoyée n fois, exploitée n fois, verdict)."""
        lignes = []
        for r in self.connues:
            act, env, exp = self.activees.get(r, set()), self.envoyees.get(r, 0), self.exploitees.get(r, 0)
            if not act:
                verdict = "JAMAIS ACTIVÉE dans les fausses courses"
            elif not env:
                verdict = "jamais envoyée à l'IA (aucune question ne la demande)"
            elif avec_reponses and not exp:
                verdict = "envoyée mais jamais reprise dans une réponse"
            else:
                verdict = "ok"
            lignes.append((r, len(act), env, exp if avec_reponses else None, verdict))
        return lignes
