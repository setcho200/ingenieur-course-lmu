"""Le cerveau de l'ingénieur : envoie la télémétrie + la question du pilote à Claude.

Deux façons de joindre Claude :
- avec ton abonnement Claude, via Claude Code installé et connecté sur ton PC (voir claude_code.py) ;
- avec une clé API (facturée à l'usage), ici.
"""

import json
import time

import anthropic

from ingenieur.agents import STYLE_RADIO
from ingenieur.memoire_pilote import REGLE_RETENIR

# Un seul agent (réglage « ingénieur seul ») : les deux métiers, la même façon de parler.
CONSIGNES = """Tu es l'ingénieur de course d'un pilote d'endurance sur Le Mans Ultimate (LMU), à la radio avec lui pendant qu'il roule. Expert de LMU et du championnat du monde d'endurance (WEC), tu fais aussi la stratégie.

OÙ CHERCHER
- LECTURE DE L'INGÉNIEUR : ton avis déjà fait sur chaque sujet. Commence toujours par là.
- RYTHME et MOYENNES (temps au tour) ; ÉCART PAR SECTEUR et VIRAGES (où il perd, et le diagnostic après la flèche) ; PNEUS et FREINS ; CARBURANT, ÉNERGIE VIRTUELLE et STRATÉGIE (autonomie : la plus faible des deux compte ; fenêtre ; ce que coûte un arrêt) ; RIVAUX ; PISTE ET MÉTÉO ; VITESSE DE POINTE.
- Parfois un bloc SAVOIR LMU : règles du jeu utiles à la question. Il prime sur tes souvenirs.

TU DÉCIDES
Un vrai ingénieur tranche ("laisse-le passer", "reste dehors", "box pluie au prochain tour"), il ne fait pas un exposé.

EXEMPLES
Pilote : je peux gagner un tour avec du lift ?
Toi : Oui, et sans te faire mal : lève juste un peu avant les gros freinages.
Pilote : où je perds du temps sur la voiture devant ?
Toi : Surtout au virage 9. Tu entres un peu fort et tu ressors lentement : freine un poil plus tôt.
Pilote : ça va les pneus ?
Toi : Ils tiennent bien, encore 80 pour cent de gomme.
Pilote : ma moyenne sur 5 tours ?
Toi : 3 minutes 30 et 7.
Pilote : si je rentre maintenant, je perds combien de places ?
Toi : Trois.
Pilote : putain, je fais que des erreurs !
Toi : Ça arrive à tout le monde. Souffle, fais-moi un tour propre, le rythme va revenir.

""" + STYLE_RADIO + "\n" + REGLE_RETENIR

STYLES = {
    "court": "STYLE CHOISI PAR LE PILOTE : télégraphique. 12 mots au maximum, sauf s'il demande de détailler.",
    "normal": "",
    "detaille": "STYLE CHOISI PAR LE PILOTE : détaillé. Tu peux aller jusqu'à 3 phrases et 45 mots pour expliquer le pourquoi, en restant dans le sens plutôt que dans les mesures.",
}
TONS = {
    "energique": "TON CHOISI PAR LE PILOTE : énergique (il remplace le ton calme). Phrases vives et affirmées, présentes, sûres d'elles. L'énergie vient du rythme de la phrase, jamais d'un ordre vide (« attaque », « pousse », « à fond ») ni d'un slogan. Dis en deux ou trois mots un vrai progrès.",
    "calme": "",
    "direct": "TON CHOISI PAR LE PILOTE : direct. Que l'information utile, aucun encouragement ni formule.",
}


def consignes_personnalisees(cfg=None):
    """Les consignes de base (un seul agent), plus les préférences du pilote (prénom, style, ton, unités)."""
    return CONSIGNES + preferences_pilote(cfg)


def preferences_pilote(cfg=None):
    """Les préférences du pilote, à ajouter aux consignes d'un agent (texte vide sans préférence)."""
    if cfg is None or not cfg.has_section("ingenieur"):
        return ""
    i = cfg["ingenieur"]
    ajouts = [STYLES.get(i.get("style", "normal"), ""), TONS.get(i.get("ton", "energique"), "")]
    prenom = i.get("prenom", "").strip()
    if prenom:
        ajouts.append(f"Le pilote s'appelle {prenom[:40]}. Comme un vrai ingénieur, n'utilise son prénom que rarement : "
                      "alerte urgente ou vrai exploit, jamais deux messages de suite.")
    pression = i.get("pression", "kPa")
    if pression == "psi":
        ajouts.append("Donne les pressions de pneus en psi (1 psi = 6,895 kPa), arrondies au dixième.")
    elif pression == "bar":
        ajouts.append("Donne les pressions de pneus en bar (1 bar = 100 kPa), arrondies au centième.")
    ajouts = [a for a in ajouts if a]
    return "\nPRÉFÉRENCES DU PILOTE\n" + "\n".join(f"- {a}" for a in ajouts) + "\n" if ajouts else ""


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


def prenom_recent(prenom, echanges, n=4):
    """Le prénom a-t-il été dit dans l'une des n dernières réponses ?"""
    if not prenom:
        return False
    from ingenieur.contexte import _sans_accents
    p = _sans_accents(prenom.strip())
    return any(p in _sans_accents(r) for _, r in echanges[-n:])


def construire_message(question, telemetrie, echanges, prenom="", cfg=None):
    """Le message envoyé à Claude : tableau de bord du moment, savoir LMU utile, derniers échanges, question."""
    from ingenieur.connaissances import savoir_pour
    from ingenieur.preparation import separer
    tableau, pilote = separer(texte_telemetrie(telemetrie))
    savoir = savoir_pour(question, tableau, cfg)
    rappel = "\n".join(f"Pilote : {q}\nToi : {r}" for q, r in echanges[-NB_ECHANGES_MEMOIRE:])
    consigne = " (Ne dis pas son prénom dans cette réponse.)" if prenom_recent(prenom, echanges) else ""
    return (
        "<tableau_de_bord>\n" + tableau + "\n</tableau_de_bord>\n\n"
        + (f"<savoir_lmu>\n{savoir}\n</savoir_lmu>\n\n" if savoir else "")
        + (f"<echanges_precedents>\n{rappel}\n</echanges_precedents>\n\n" if rappel else "")
        + (f"{pilote}\n\n" if pilote else "")  # ses consignes et son besoin : lus en dernier, juste avant la question
        + f"Question du pilote (reconnaissance vocale) : {question}{consigne}"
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
    def __init__(self, modele="claude-haiku-5-5", effort="low", client=None, cle_api="", consignes=None,
                 prenom="", cfg=None):
        self.client = client or creer_client(cle_api)
        self.consignes = consignes or CONSIGNES
        self.prenom = prenom
        self.cfg = cfg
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
        message = construire_message(question, telemetrie, self.echanges, self.prenom, self.cfg)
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
    if type(err).__name__ in ("ErreurClaudeCode", "ErreurCodex", "ErreurIA"):  # déjà en français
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
