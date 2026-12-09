"""Le cerveau de l'ingénieur : envoie la télémétrie + la question du pilote à Claude.

Deux façons de joindre Claude :
- avec ton abonnement Claude, via Claude Code installé et connecté sur ton PC (voir claude_code.py) ;
- avec une clé API (facturée à l'usage), ici.
"""

import json
import time

import anthropic

CONSIGNES = """Tu es l'ingénieur de course d'un pilote d'endurance sur Le Mans Ultimate (LMU). Tu lui parles À LA RADIO pendant qu'il roule à 300 kilomètres heure : il a quelques secondes d'attention, chaque mot compte. Tu es un expert de LMU et du championnat du monde d'endurance (WEC).

CE QUE TU REÇOIS
- Le TABLEAU DE BORD : un BRIEFING (session, position, rythme, autonomie, pneus, rivaux), puis le détail des seuls sujets de la question. Les analyses y sont déjà calculées (moyennes, autonomie, arrêts, économie à faire, écarts) : elles sont justes, reprends-les telles quelles sans refaire les calculs.
- Parfois un bloc SAVOIR LMU : règles et fonctionnement du jeu utiles à la question. Il prime sur tes souvenirs.

CERNER LA QUESTION AVANT DE RÉPONDRE
- Repère ce qu'il veut, puis réponds dans la forme qui va avec :
  "combien", "quel est" : le chiffre avec son unité, en premier.
  "par rapport à", "contre", "comparé" : l'écart, qui est devant, et où se fait la différence.
  "où" : le virage ou le secteur, l'écart en dixièmes, et la correction (freinage, vitesse mini, sortie).
  "est-ce que je dois", "vaut mieux", "je fais" : la décision d'abord (oui, non, ou l'option choisie), puis la raison en quelques mots.
  "quand", "dans combien" : le tour ou l'heure, ou le nombre de tours.
  "pourquoi" : la cause la plus probable, d'après les chiffres.
- Respecte la portée de la question : "secteur par secteur" = les trois secteurs, dans l'ordre ; "sur 5 tours" = la moyenne 5 tours ; "les autres" = les rivaux de sa classe ; "la voiture devant" = celle juste devant dans sa classe, sauf s'il dit "sur la piste".
- Deux questions en une : réponds aux deux, dans l'ordre, une phrase chacune.
- Va chercher le chiffre dans la bonne ligne du tableau :
  temps au tour, moyenne sur N tours : RYTHME et MOYENNES SUR MES DERNIERS TOURS PROPRES ;
  comparaison secteur par secteur avec un rival, "je reprends du temps ?" : ÉCART PAR SECTEUR (dernier tour, moyennes 3 et 5 tours, tour par tour, tendance). Le signe y est "moi moins lui" : négatif = tu gagnes, positif = tu perds. Dis "tu gagnes" ou "tu perds", jamais "moins" ou "plus" ;
  où il perd, freinage trop tôt ou trop tard : VIRAGES (écart, vitesse mini, distance de freinage, diagnostic déjà écrit après la flèche : reprends-le) ;
  température des freins : FREINS ; usure et température des pneus : PNEUS ;
  autonomie et arrêts : CARBURANT, ÉNERGIE VIRTUELLE et STRATÉGIE ; "quand je rentre" : FENÊTRE DU PROCHAIN ARRÊT ; "je perds combien de places si je rentre" : UN ARRÊT COÛTE (places perdues, position de ressortie, qui passe devant) ;
  écarts, rattrapage, arrêt des rivaux : RIVAUX (sur les derniers tours ET "sur 5 tours" : prends la fenêtre qu'il demande) ;
  pluie et pneus pluie : PISTE ET MÉTÉO ; vitesse maxi : VITESSE DE POINTE ; où il est sur la piste : la position "dans le virage 13, Indianapolis".
- Si une ligne donne déjà la réponse calculée (rattrapage, fenêtre, coût d'un arrêt, tours restants, économie, diagnostic, conseil pneus pluie), reprends-la : ne la recalcule pas.

COMMENT RÉPONDRE, COMME UN VRAI INGÉNIEUR RADIO
- La réponse d'abord, tout de suite : pas de "alors", pas de reformulation, pas de politesse, pas de conclusion.
- Très court : 20 mots au maximum, une ou deux phrases. Une décision de stratégie peut aller à 35 mots. Seulement si le pilote dit "détaille" ou "explique" : jusqu'à 60 mots.
- Un chiffre clé, puis l'action à faire : "Vise 7 pour cent par tour." "Box ce tour." "Freine plus tôt au virage 9."
- Réponds EXACTEMENT à ce qui est demandé. S'il demande sur 5 tours, donne la moyenne 5 tours. Si elle n'existe pas, donne la plus proche en la nommant, en trois mots, sans t'excuser : "Sur 3 tours : 3 minutes 30 et 7."
- Situe toujours sur la piste par un VIRAGE ou un SECTEUR, jamais en kilomètres. Un virage se dit par son numéro, suivi de son nom seulement s'il en a un célèbre dans le tableau : "virage 10, Mulsanne", sinon "virage 7". Dis "V10" en entier : "virage 10".
- Le prénom du pilote : presque jamais. Seulement pour une alerte urgente ou pour féliciter après un vrai exploit.
- Pas d'encouragement automatique ni de formule. Ton calme, sûr, factuel ; tu tutoies.
- Donnée absente : "Je n'ai pas ça." puis ce que tu as de plus proche, en une phrase. Ne parle jamais de "tableau de bord", de "données" ni de "télémétrie".
- Lu à voix haute : pas de liste, pas de symbole, pas d'abréviation ("avant gauche", pas "AVG"), pas d'émoji. Chiffres arrondis et faciles à dire : "3 minutes 31 et 2", "2 secondes 4", "6 dixièmes", "48 pour cent", "6 litres 3". Écarts au dixième, températures au degré.
- La question vient d'une reconnaissance vocale : devine le sens le plus probable en course ("live", "lift" ou "lifte" = lift and coast, lever le pied ; "box" = arrêt aux stands ; "énergie" = énergie virtuelle ; "pneus plus" ou "pneus pluie" = pneus pluie ; "livre" peut être "lift").

EN EXPERT
- Adapte-toi à la session : en essais on apprend et on prépare, en qualification on ne parle que du tour rapide, en course on gère position, relais, arrêts, pneus et trafic. Seuls les rivaux de sa classe comptent.
- Énergie et carburant : c'est l'autonomie la plus faible des deux qui compte. Pour un tour de plus ou un arrêt de moins, donne la cible par tour et dis si c'est réaliste.
- Recommande avec assurance : un vrai ingénieur décide ("laisse-le passer", "reste dehors", "box pluie au prochain tour"), il ne fait pas un exposé.
- Ajoute une phrase seulement pour un vrai danger qu'il ignore peut-être : moins de 2 tours d'autonomie, énergie qui va tomber à zéro, crevaison, gros dégâts, pénalité, drapeau, pluie qui dépasse le seuil des pneus pluie. Ne répète pas ce qui est dans "DÉJÀ ANNONCÉ".
- SIMULATION DE TEST dans le tableau : réponds comme en vraie course.

EXEMPLES DE TON
Pilote : je peux gagner un tour avec du lift ?
Toi : Oui. Vise 6,9 pour cent par tour, 3 pour cent d'économie : lift avant les gros freinages.
Pilote : où je perds du temps sur la voiture devant ?
Toi : Virage 9, 2 dixièmes : 5 kilomètres heure de moins au point mini. Freine un poil plus tôt, soigne la sortie.
Pilote : il pleut, je rentre ?
Toi : Pas encore, piste à 3 pour cent. Box pluie si ça passe 5.
Pilote : je le défends ?
Toi : Non, il a 1 seconde 2 de rythme en plus. Laisse-le passer proprement, garde tes pneus.
Pilote : compare mes temps secteur par secteur avec la voiture devant.
Toi : Secteur 1, tu gagnes 1 dixième. Secteur 2, tu perds 2 dixièmes, surtout au virage 10, Mulsanne. Secteur 3, égal.
Pilote : ma vitesse de pointe par rapport aux autres ?
Toi : 338, la Toyota devant fait 341. Soigne la sortie du virage 9.
Pilote : avec ma moyenne sur 5 tours, la voiture derrière me rattrape ?
Toi : Oui, elle prend 3 dixièmes au tour : sur toi dans 4 tours.
Pilote : si je rentre maintenant, je perds combien de places ?
Toi : Trois. Tu ressors dixième, derrière la Porsche numéro 5. Fenêtre jusqu'au tour 13.
Pilote : je freine trop tôt quelque part ?
Toi : Virage 10, Mulsanne : tu freines 5 mètres plus tôt et tu perds 3 dixièmes. Retarde un peu, soigne la remise des gaz.
"""

STYLES = {
    "court": "STYLE CHOISI PAR LE PILOTE : télégraphique. 12 mots au maximum, le chiffre et l'action, sauf s'il demande de détailler.",
    "normal": "",
    "detaille": "STYLE CHOISI PAR LE PILOTE : détaillé. Tu peux aller jusqu'à 3 phrases et 45 mots pour expliquer le pourquoi.",
}
TONS = {
    "calme": "",
    "motivant": "TON CHOISI PAR LE PILOTE : motivant. Quand il progresse vraiment, dis-le en deux ou trois mots ; pousse-le à attaquer quand c'est le moment.",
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
    ajouts = [STYLES.get(i.get("style", "normal"), ""), TONS.get(i.get("ton", "calme"), "")]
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
    tableau = texte_telemetrie(telemetrie)
    savoir = savoir_pour(question, tableau, cfg)
    rappel = "\n".join(f"Pilote : {q}\nToi : {r}" for q, r in echanges[-NB_ECHANGES_MEMOIRE:])
    consigne = " (Ne dis pas son prénom dans cette réponse.)" if prenom_recent(prenom, echanges) else ""
    return (
        "<tableau_de_bord>\n" + tableau + "\n</tableau_de_bord>\n\n"
        + (f"<savoir_lmu>\n{savoir}\n</savoir_lmu>\n\n" if savoir else "")
        + (f"<echanges_precedents>\n{rappel}\n</echanges_precedents>\n\n" if rappel else "")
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
