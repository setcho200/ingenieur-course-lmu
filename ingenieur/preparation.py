"""Tout ce que l'IA reçoit pour une question, au même endroit pour la radio, le mode texte et le banc d'essai.

tableau(...) assemble : le tableau de bord (choisi selon le besoin du pilote), l'agent qui répond, les scénarios du
stratège, ce que l'autre agent vient de dire, puis, APRÈS le repère PILOTE, ce qui doit être lu en dernier par l'IA :
les consignes que le pilote lui a données et le besoin derrière la question (cerveau.construire_message les place
juste avant la question).
"""

import re

from ingenieur import agents, besoin as B, pretraitement, scenarios, tableau_bord
from ingenieur.contexte import _sans_accents, construire_contexte, temps_de_reference
from telemetrie.circuits import identifiant

PILOTE = "\n=== PILOTE ===\n"

HORS_PISTE = ("SESSION : aucune en cours. Le pilote n'est pas en piste (au garage, dans les menus, ou la session est finie). "
              "Tu n'as aucune mesure en direct : s'il en demande une, dis-lui simplement qu'il n'est pas en piste. "
              "Sinon, discute avec lui normalement : son ressenti, ce qu'il veut changer dans ta façon de parler, la suite.")


def separer(tableau):
    """(tableau de bord, partie PILOTE) ; la seconde est vide si le tableau n'en a pas."""
    if isinstance(tableau, str) and PILOTE in tableau:
        avant, apres = tableau.split(PILOTE, 1)
        return avant, apres.strip()
    return tableau, ""


_SUR_LA_COURSE = re.compile(r"\b(prepar|cours[ea]|endurance|plan|relais|strateg|arret|plein|autonomie|train|energie|conso|usure|pneus?\b|\d+ ?h(eures?)?\b)")


def course_preparee(suivi, question):
    """Le plan de l'endurance préparée sur ce circuit, si la question en parle. Pendant la course, c'est la stratégie en direct qui compte."""
    prepa = getattr(suivi, "preparation", None)
    if not isinstance(prepa, tuple) or not question or not _SUR_LA_COURSE.search(_sans_accents(question)):
        return ""
    s = (suivi.dernier or {}).get("session") or {}
    if s.get("est_course") or (s.get("circuit") and identifiant(s["circuit"], s.get("longueur_circuit_m")) != prepa[0]):
        return ""
    return ("\nLA COURSE QU'IL PRÉPARE (pas encore commencée ; recalculée avec ses tours d'essais, jamais avec ceux de qualification ; "
            "n'en parle que s'il le demande) :\n" + prepa[1])


def volume(memoire):
    return memoire.volume if memoire is not None else "normal"


def _partie_pilote(question, suivi, memoire):
    morceaux = []
    if memoire is not None and memoire.texte_ia():
        morceaux.append(memoire.texte_ia())
    if question:
        morceaux.append(B.comprendre(question, suivi, volume(memoire)).texte())
    return PILOTE + "\n".join(morceaux) if morceaux else ""


def tableau(suivi, question, agent=None, memoire=None, cfg=None, autre=None, avec_pretraitement=None, precedents=()):
    """autre : (nom de l'autre agent, question, réponse) de son dernier échange avec le pilote.
    precedents : ses dernières questions, pour savoir de qui il parle quand il dit « lui »."""
    besoin = B.comprendre(question, suivi, volume(memoire)) if question else None
    texte = construire_contexte(suivi, question, agent=agent, besoin=besoin)
    if besoin is not None and besoin.nature in ("reference", "reponse", "remarque", "ou", "pourquoi"):
        texte += "\n" + temps_de_reference(suivi)
    if besoin is None or besoin.nature != "emotion":
        affiche = tableau_bord.bloc(suivi, question, precedents)
        if affiche:
            texte += "\n" + affiche
    if avec_pretraitement if avec_pretraitement is not None else pretraitement.actif(cfg):
        texte = pretraitement.enrichir(texte, question, suivi)  # essai, coupé par défaut
    if agent:  # dit au cerveau (et au tri des fiches de savoir) quel agent répond
        texte += f"\nAGENT : {'stratège' if agent == agents.STRATEGIE else 'ingénieur'}"
    if agent == agents.STRATEGIE and (besoin is None or besoin.nature not in ("emotion", "point", "avis", "remarque", "reponse", "reference", "mesure")):
        bloc = scenarios.bloc(suivi)
        if bloc:
            texte += "\n\n" + bloc
    texte += course_preparee(suivi, question)
    if autre:
        nom, qa, ra = autre
        texte += (f"\n\nDERNIER ÉCHANGE DU PILOTE AVEC {nom.upper()} : « {qa} » → « {ra} » "
                  "(ne le répète pas ; s'il le conteste, vérifie dans les mesures et corrige).")
    return texte + _partie_pilote(question, suivi, memoire)


def hors_piste(question, memoire=None, agent=None, dernier_debrief="", suivi=None):
    """Le pilote parle à son ingénieur sans être en piste : avant, il n'obtenait qu'un message d'erreur."""
    texte = HORS_PISTE
    if agent:
        texte += f"\nAGENT : {'stratège' if agent == agents.STRATEGIE else 'ingénieur'}"
    if dernier_debrief:
        texte += f"\nDÉBRIEF DE SA DERNIÈRE SESSION : {dernier_debrief}"
    texte += course_preparee(suivi, question)
    return texte + _partie_pilote(question, None, memoire)
