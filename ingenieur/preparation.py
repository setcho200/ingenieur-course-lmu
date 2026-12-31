"""Tout ce que l'IA reçoit pour une question, au même endroit pour la radio, le mode texte et le banc d'essai.

tableau(...) assemble : le tableau de bord (choisi selon le besoin du pilote), l'agent qui répond, les scénarios du
stratège, ce que l'autre agent vient de dire, puis, APRÈS le repère PILOTE, ce qui doit être lu en dernier par l'IA :
les consignes que le pilote lui a données et le besoin derrière la question (cerveau.construire_message les place
juste avant la question).
"""

from ingenieur import agents, besoin as B, pretraitement, scenarios, tableau_bord
from ingenieur.contexte import construire_contexte, temps_de_reference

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
    if autre:
        nom, qa, ra = autre
        texte += (f"\n\nDERNIER ÉCHANGE DU PILOTE AVEC {nom.upper()} : « {qa} » → « {ra} » "
                  "(ne le répète pas ; s'il le conteste, vérifie dans les mesures et corrige).")
    return texte + _partie_pilote(question, suivi, memoire)


def hors_piste(question, memoire=None, agent=None, dernier_debrief=""):
    """Le pilote parle à son ingénieur sans être en piste : avant, il n'obtenait qu'un message d'erreur."""
    texte = HORS_PISTE
    if agent:
        texte += f"\nAGENT : {'stratège' if agent == agents.STRATEGIE else 'ingénieur'}"
    if dernier_debrief:
        texte += f"\nDÉBRIEF DE SA DERNIÈRE SESSION : {dernier_debrief}"
    return texte + _partie_pilote(question, None, memoire)
