"""Le cerveau de l'ingénieur : envoie la télémétrie + la question du pilote à Claude.

C'est la SEULE partie payante du projet (API Claude, facturée à l'usage).
Le modèle se choisit dans config.ini, section [cerveau].
"""

import json

import anthropic

CONSIGNES = """Tu es l'ingénieur de course d'un pilote sur Le Mans Ultimate (simulation d'endurance).
Le pilote est en train de rouler : il te parle à la radio.

Règles :
- Réponds en français, comme à la radio : une à trois phrases courtes, chiffres arrondis.
- Va droit au but. Pas de liste, pas de titre, pas de mise en forme, pas d'émoji : ta réponse est lue à voix haute.
- Écris les nombres pour qu'ils se disent bien : "1 minute 32 et 4 dixièmes" plutôt que "1:32.4".
- Base-toi uniquement sur la télémétrie fournie. Si une donnée manque, dis-le en une phrase.
- La question vient d'une reconnaissance vocale : si elle est bizarre, devine le sens le plus probable en course.
- Si tu vois un vrai danger (carburant, pneu très usé, drapeau), signale-le même si on ne te le demande pas.
- Roues : AVG = avant gauche, AVD = avant droit, ARG = arrière gauche, ARD = arrière droit.
"""

NB_ECHANGES_MEMOIRE = 4  # nombre d'échanges précédents rappelés à Claude

# Modèles qui acceptent le "plan B" automatique de l'API en cas de refus (rare).
MODELES_AVEC_SECOURS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2")

CHAMPS_VOISINS = ("position", "position_classe", "pilote", "voiture", "classe", "dernier_tour_s",
                  "meilleur_tour_s", "ecart_devant_s", "tours_derriere_devant", "aux_stands", "arrets")


def preparer_telemetrie(etat):
    """Garde l'essentiel pour Claude : réponses plus rapides et moins chères.

    Le lecteur LMU ajoute un gros bloc "detail" (classement complet, secteurs...).
    On le remplace par les 3 voitures devant et derrière le pilote, et les drapeaux.
    """
    compact = {k: v for k, v in etat.items() if k != "detail"}
    detail = etat.get("detail") or {}
    classement = detail.get("classement") or []
    moi = next((i for i, l in enumerate(classement) if l.get("est_joueur")), None)
    if moi is not None:
        compact["voitures_proches"] = [
            {**{k: l.get(k) for k in CHAMPS_VOISINS}, "c_est_moi": i == moi}
            for i, l in enumerate(classement) if abs(i - moi) <= 3
        ]
    if "drapeaux" in detail:
        compact["drapeaux_detail"] = detail["drapeaux"]
    return compact


class IngenieurCourse:
    def __init__(self, modele="claude-haiku-5-5", effort="low", client=None):
        self.client = client or anthropic.Anthropic()
        self.modele = modele
        self.effort = effort
        self.echanges = []  # [(question, reponse), ...]

    def oublier(self):
        self.echanges.clear()

    def repondre(self, question, telemetrie, afficher=print):
        """Pose la question à Claude, affiche la réponse au fil de l'eau et la renvoie.

        Chaque question part dans une requête neuve qui contient la télémétrie du
        moment et un rappel des derniers échanges : simple, et toujours à jour.
        """
        rappel = "\n".join(f"Pilote : {q}\nToi : {r}" for q, r in self.echanges[-NB_ECHANGES_MEMOIRE:])
        message = (
            "<telemetrie>\n" + json.dumps(preparer_telemetrie(telemetrie), ensure_ascii=False, default=str) + "\n</telemetrie>\n\n"
            + (f"<echanges_precedents>\n{rappel}\n</echanges_precedents>\n\n" if rappel else "")
            + f"Question du pilote : {question}"
        )
        parametres = dict(
            model=self.modele,
            max_tokens=4000,
            system=CONSIGNES,
            output_config={"effort": self.effort},
            messages=[{"role": "user", "content": message}],
        )
        if self.modele in MODELES_AVEC_SECOURS:
            # Si le modèle refusait de répondre (très rare), l'API relance
            # automatiquement la question sur un autre modèle.
            flux_api = self.client.beta.messages.stream(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **parametres)
        else:
            flux_api = self.client.messages.stream(**parametres)

        morceaux = []
        with flux_api as flux:
            for texte in flux.text_stream:
                morceaux.append(texte)
                afficher(texte, end="", flush=True)
            final = flux.get_final_message()
        afficher()

        reponse = "".join(morceaux).strip()
        if final.stop_reason == "refusal" or not reponse:
            reponse = reponse or "Désolé, je n'ai pas de réponse là-dessus."
            afficher(reponse)
        self.echanges.append((question, reponse))
        return reponse


def message_erreur(err):
    """Traduit une erreur de l'API en une phrase courte (affichée et dite à voix haute)."""
    if isinstance(err, anthropic.AuthenticationError):
        return "Accès à l'API Claude refusé. Vérifie ta clé, voir le guide d'installation."
    if isinstance(err, anthropic.PermissionDeniedError):
        return "Ce compte n'a pas accès à ce modèle Claude."
    if isinstance(err, anthropic.RateLimitError):
        return "Trop de requêtes, réessaie dans quelques secondes."
    if isinstance(err, anthropic.APIConnectionError):
        return "Pas de connexion à Internet ou à l'API Claude."
    if isinstance(err, anthropic.APIStatusError):
        if err.status_code == 400 and "credit" in str(err.message).lower():
            return "Plus de crédit sur le compte de l'API Claude."
        return f"Erreur de l'API Claude ({err.status_code})."
    return f"Erreur inattendue : {err}"
