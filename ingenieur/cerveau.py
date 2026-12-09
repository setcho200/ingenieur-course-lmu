"""Le cerveau de l'ingénieur : envoie la télémétrie + la question du pilote à Claude.

Deux façons de joindre Claude :
- avec ton abonnement Claude, via Claude Code installé et connecté sur ton PC (voir claude_code.py) ;
- avec une clé API (facturée à l'usage), ici.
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


def construire_message(question, telemetrie, echanges):
    """Le message envoyé à Claude : télémétrie du moment, derniers échanges, question."""
    rappel = "\n".join(f"Pilote : {q}\nToi : {r}" for q, r in echanges[-NB_ECHANGES_MEMOIRE:])
    return (
        "<telemetrie>\n" + json.dumps(preparer_telemetrie(telemetrie), ensure_ascii=False, default=str) + "\n</telemetrie>\n\n"
        + (f"<echanges_precedents>\n{rappel}\n</echanges_precedents>\n\n" if rappel else "")
        + f"Question du pilote : {question}"
    )


# Prix en dollars par million de jetons (entrée, sortie), tarif de décembre 2026.
PRIX = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}


def creer_client(cle_api=""):
    """Client de l'API Claude. Sans clé saisie dans l'appli, il utilise la variable
    ANTHROPIC_API_KEY ou la connexion faite avec « ant auth login »."""
    return anthropic.Anthropic(api_key=cle_api) if cle_api else anthropic.Anthropic()


class IngenieurCourse:
    def __init__(self, modele="claude-haiku-5-5", effort="low", client=None, cle_api=""):
        self.client = client or creer_client(cle_api)
        self.modele = modele
        self.effort = effort
        self.echanges = []  # [(question, reponse), ...]
        self.cout_total = 0.0  # dollars dépensés depuis le lancement (estimation)
        self.dernier_cout = 0.0

    def oublier(self):
        self.echanges.clear()

    def repondre(self, question, telemetrie, afficher=print, au_fil=None):
        """Pose la question à Claude, affiche la réponse au fil de l'eau et la renvoie.

        Chaque question part dans une requête neuve qui contient la télémétrie du
        moment et un rappel des derniers échanges : simple, et toujours à jour.
        """
        message = construire_message(question, telemetrie, self.echanges)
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
                if au_fil:
                    au_fil(texte)
                else:
                    afficher(texte, end="", flush=True)
            final = flux.get_final_message()
        if not au_fil:
            afficher()
        prix_entree, prix_sortie = PRIX.get(self.modele, (0, 0))
        u = final.usage
        self.dernier_cout = (u.input_tokens * prix_entree + u.output_tokens * prix_sortie) / 1e6
        self.cout_total += self.dernier_cout

        reponse = "".join(morceaux).strip()
        if final.stop_reason == "refusal" or not reponse:
            reponse = reponse or "Désolé, je n'ai pas de réponse là-dessus."
            if au_fil:
                au_fil(reponse)
            else:
                afficher(reponse)
        self.echanges.append((question, reponse))
        return reponse


def message_erreur(err):
    """Traduit une erreur de l'API en une phrase courte (affichée et dite à voix haute)."""
    if type(err).__name__ == "ErreurClaudeCode":  # déjà en français (voie abonnement)
        return str(err)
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
    if "api_key" in str(err) or "auth" in str(err).lower():
        return "Aucune clé API Claude. Entre ta clé dans l'application."
    return f"Erreur inattendue : {err}"
