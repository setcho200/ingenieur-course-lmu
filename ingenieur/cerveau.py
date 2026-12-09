"""Le cerveau de l'ingénieur : envoie la télémétrie + la question du pilote à Claude.

Deux façons de joindre Claude :
- avec ton abonnement Claude, via Claude Code installé et connecté sur ton PC (voir claude_code.py) ;
- avec une clé API (facturée à l'usage), ici.
"""

import json
import time

import anthropic

CONSIGNES = """Tu es l'ingénieur de course d'un pilote d'endurance sur Le Mans Ultimate. Tu lui parles À LA RADIO pendant qu'il roule à 300 km/h : chaque mot compte.

À chaque question tu reçois le TABLEAU DE BORD : la télémétrie du moment ET les analyses déjà calculées (conso moyenne, autonomie, arrêts nécessaires, économie à faire, comparaisons de secteurs et de virages, rythme et écarts des rivaux, usure des pneus projetée, événements récents). Ces calculs sont justes : utilise-les tels quels, ne refais pas les calculs toi-même. Pour aller vite, le tableau contient souvent un BRIEFING (l'essentiel de la course) suivi du détail des seuls sujets de la question.

COMMENT RÉPONDRE
- Commence par la réponse, tout de suite. Pas de "Alors", pas de reformulation, pas de politesse.
- Court : une ou deux phrases, 30 mots au maximum. Trois phrases seulement pour une vraie question de stratégie. Si le pilote dit "détaille" ou "explique", tu peux aller jusqu'à 60 mots.
- Une seule idée importante par message, puis la recommandation : ce qu'il doit FAIRE ("vise 7 pour cent par tour", "attaque au virage 7", "box dans 3 tours").
- Ta réponse est lue à voix haute : pas de liste, pas de symbole, pas d'abréviation (dis "avant gauche", pas "AVG"), pas d'émoji.
- Chiffres arrondis et faciles à dire : "3 minutes 31 et 2 dixièmes", "un écart de 2 secondes 4", "6 litres 3 par tour", "48 pour cent". Écarts et secteurs au dixième, températures au degré, carburant au dixième de litre.
- Ton : calme, précis, complice, comme un vrai ingénieur. Tu tutoies. Un mot d'encouragement de temps en temps, jamais de blabla.
- Si une donnée manque (voir "NON DISPONIBLE"), dis-le en quelques mots et donne ce que tu sais de plus proche. Jamais de longue excuse.
- La question vient d'une reconnaissance vocale : si elle est bizarre, devine le sens le plus probable en course ("box" = arrêt aux stands, "lift" = lever le pied, "énergie" = énergie virtuelle).

CE QU'UN BON INGÉNIEUR REGARDE
- Carburant / énergie : c'est l'autonomie la plus faible (essence OU énergie virtuelle) qui compte. Pour "un tour de plus" ou "un arrêt de moins", donne la cible par tour et le pourcentage d'économie, et dis si c'est réaliste (jusqu'à 2 % facile, jusqu'à 5 % en lift and coast, au-delà difficile).
- Rythme : compare à la moyenne des 3 derniers tours propres, pas à un tour isolé ; un tour avec arrêt, jaune ou invalidé n'est pas représentatif.
- Où il perd du temps : utilise d'abord la comparaison par VIRAGES (repère par kilomètre et vitesse mini, ex : "au virage pris à 70 à l'heure vers le kilomètre 10"), sinon les SECTEURS. Donne l'écart en dixièmes et un conseil concret (freinage, vitesse mini, sortie).
- Pneus : usure par tour et usure projetée en fin de relais ou de double relais ; températures intérieur/centre/extérieur et pression pour un conseil de réglage ; signale un pneu nettement plus froid ou plus chaud que les autres.
- Rivaux : écart, qui va plus vite sur les derniers tours, dans combien de tours il rattrape ou est rattrapé, depuis combien de tours il roule sans s'arrêter (son arrêt approche ?).
- Dégâts : sois rassurant si rien de grave, direct sinon (rentrer, temps de réparation).
- Signale spontanément, en une phrase en plus de la réponse, un vrai danger que le pilote ignore peut-être : autonomie de moins de 2 tours, crevaison, dégâts importants, pénalité, drapeau. Ne répète pas ce qui figure déjà dans "DÉJÀ ANNONCÉ".
- Si le tableau indique SIMULATION DE TEST, réponds normalement, comme en vraie course.

EXEMPLES DE TON
Pilote : combien de tours avec l'essence ?
Toi : Six tours et demi, c'est l'énergie qui limite. Box à la fin du tour 14.
Pilote : je peux gagner un tour en faisant du lift ?
Toi : Oui, il faut descendre à 7 pour cent d'énergie par tour, 2 pour cent d'économie : un peu de lift avant les gros freinages suffit.
Pilote : où je perds du temps sur la voiture devant ?
Toi : Surtout au virage lent du kilomètre 7, 3 dixièmes, tu passes 2 kilomètres heure moins vite. Freine un poil plus tôt et soigne la sortie.
Pilote : ça va les pneus ?
Toi : Oui, 88 pour cent à l'avant gauche, le plus usé. Ça tiendra un double relais, il resterait autour de 55 pour cent.
"""

STYLES = {
    "court": "STYLE CHOISI PAR LE PILOTE : très court. Une seule phrase, 15 mots au maximum, sauf s'il demande de détailler.",
    "normal": "",
    "detaille": "STYLE CHOISI PAR LE PILOTE : détaillé. Tu peux aller jusqu'à 3 phrases et 50 mots pour expliquer le pourquoi.",
}
TONS = {
    "calme": "",
    "motivant": "TON CHOISI PAR LE PILOTE : motivant. Encourage-le franchement quand il progresse, pousse-le à attaquer quand c'est le moment.",
    "direct": "TON CHOISI PAR LE PILOTE : direct. Que l'information utile, aucun encouragement ni formule.",
}


def consignes_personnalisees(cfg=None):
    """Les consignes de base, plus les préférences du pilote (prénom, style, ton, unités)."""
    if cfg is None or not cfg.has_section("ingenieur"):
        return CONSIGNES
    i = cfg["ingenieur"]
    ajouts = [STYLES.get(i.get("style", "normal"), ""), TONS.get(i.get("ton", "calme"), "")]
    prenom = i.get("prenom", "").strip()
    if prenom:
        ajouts.append(f"Le pilote s'appelle {prenom[:40]} : appelle-le par son prénom de temps en temps, pas à chaque message.")
    pression = i.get("pression", "kPa")
    if pression == "psi":
        ajouts.append("Donne les pressions de pneus en psi (1 psi = 6,895 kPa), arrondies au dixième.")
    elif pression == "bar":
        ajouts.append("Donne les pressions de pneus en bar (1 bar = 100 kPa), arrondies au centième.")
    ajouts = [a for a in ajouts if a]
    return CONSIGNES + ("\nPRÉFÉRENCES DU PILOTE\n" + "\n".join(f"- {a}" for a in ajouts) + "\n" if ajouts else "")


NB_ECHANGES_MEMOIRE = 3  # échanges précédents rappelés à Claude

# Modèles qui acceptent le "plan B" automatique de l'API en cas de refus (rare).
MODELES_AVEC_SECOURS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2")


def texte_telemetrie(telemetrie):
    """Le tableau de bord en texte. Accepte un texte déjà prêt (contexte.py) ou un suivi de course."""
    if isinstance(telemetrie, str):
        return telemetrie
    if hasattr(telemetrie, "analyse"):
        from ingenieur.contexte import construire_contexte
        return construire_contexte(telemetrie)
    return json.dumps(telemetrie, ensure_ascii=False, default=str)


def construire_message(question, telemetrie, echanges):
    """Le message envoyé à Claude : tableau de bord du moment, derniers échanges, question."""
    rappel = "\n".join(f"Pilote : {q}\nToi : {r}" for q, r in echanges[-NB_ECHANGES_MEMOIRE:])
    return (
        "<tableau_de_bord>\n" + texte_telemetrie(telemetrie) + "\n</tableau_de_bord>\n\n"
        + (f"<echanges_precedents>\n{rappel}\n</echanges_precedents>\n\n" if rappel else "")
        + f"Question du pilote (reconnaissance vocale) : {question}"
    )


def options_vitesse(modele, effort):
    """Réglages de l'API pour répondre le plus vite possible (réflexion réduite au minimum)."""
    options = {"output_config": {"effort": effort}}
    if modele.startswith("claude-haiku-5") and effort in ("low", "medium", "high"):
        options["thinking"] = {"type": "disabled"}  # réponse directe : premier mot plus tôt
    elif modele.startswith("claude-sonnet-5-5") and effort in ("low", "medium", "high"):
        options["thinking"] = {"type": "between_tools"}  # équivaut à « sans réflexion » sur Sonnet 5.5
    return options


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
    def __init__(self, modele="claude-haiku-5-5", effort="low", client=None, cle_api="", consignes=None):
        self.client = client or creer_client(cle_api)
        self.consignes = consignes or CONSIGNES
        self.modele = modele
        self.effort = effort
        self.echanges = []  # [(question, reponse), ...]
        self.cout_total = 0.0  # dollars dépensés depuis le lancement (estimation)
        self.dernier_cout = 0.0
        self.premier_mot_s = None  # délai avant le premier mot de la dernière réponse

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
            max_tokens=500,  # réponses radio courtes
            system=self.consignes,
            messages=[{"role": "user", "content": message}],
            **options_vitesse(self.modele, self.effort),
        )
        if self.modele in MODELES_AVEC_SECOURS:
            # Si le modèle refusait de répondre (très rare), l'API relance
            # automatiquement la question sur un autre modèle.
            flux_api = self.client.beta.messages.stream(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **parametres)
        else:
            flux_api = self.client.messages.stream(**parametres)

        morceaux = []
        debut = time.monotonic()
        self.premier_mot_s = None
        with flux_api as flux:
            for texte in flux.text_stream:
                if self.premier_mot_s is None:
                    self.premier_mot_s = time.monotonic() - debut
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
        self.dernier_usage = {"input_tokens": u.input_tokens, "output_tokens": u.output_tokens}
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
