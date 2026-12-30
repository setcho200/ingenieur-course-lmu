"""Ce que le pilote cherche VRAIMENT derrière sa question, compris en local (zéro jeton, zéro attente).

« Ça va les pneus ? » ne demande pas quatre pourcentages : il demande s'il peut continuer à attaquer.
« Bien joué l'équipe » ne demande rien du tout. Avant V0.10, toutes les questions partaient à l'IA avec le même
gros tableau de chiffres et la même forme de réponse (« un chiffre clé, puis l'action ») : elle récitait.

Ici on choisit, avant l'IA :
1. la NATURE du besoin (un chiffre, une décision, être rassuré, un point, être écouté...) ;
2. le MOMENT (bagarre, urgence, stands...), qui dit combien d'attention il lui reste ;
3. donc ce qu'on envoie : les chiffres détaillés seulement quand ils servent (voir contexte.construire_contexte),
   et une ligne « BESOIN DU PILOTE » qui dit à l'IA quoi viser.
"""

import re
from dataclasses import dataclass

from ingenieur.contexte import _sans_accents, sujets_question

# Mots visés. Premier essai en jeu (30 déc. 2026) : à 8 et 15 mots, la voix coupait la partie utile (« Virage 12, c'est là que
# tu perds » sans dire pourquoi ni quoi faire). Court, mais une réponse complète.
MOTS = {"bagarre": 14, "urgence": 18, "stands": 32}  # selon le moment
MOTS_NATURE = {"chiffre": 12, "avis": 14, "emotion": 12, "decision": 24, "comparaison": 24, "ou": 28, "pourquoi": 28, "point": 34,
               "mesure": 24, "reference": 22, "remarque": 28, "reponse": 24}
SENS = 1.5      # la voix ne coupe qu'au-delà de ce dépassement : une phrase utile vaut mieux qu'un compte juste
# Ce que « parle moins » change aussi aux RÉPONSES (ingenieur/memoire_pilote.py)
MOTS_VOLUME = {"urgences": 0.6, "minimum": 0.4, "moins": 0.6, "plus": 1.6}

# L'ordre compte : la première nature reconnue gagne.
_REMARQUE = (r"\btu (ne |me |m.|te |t.|le |la |les |n.)*(dis|parles?|reponds?|redis|repetes?|prononces?|racontes?|bases?s?|trompes?|as dit|as repondu)\b",
             r"\bt.(as|es) (pas )?(besoin|repondu|dit|compris|trompe|a cote|bete|nul)", r"\btu (n.)?(as|es) (pas )?(besoin|compris|a cote|trop|tres|vague)",
             r"\b(tes|les|ta|la) reponses?\b", r"\bta voix\b", r"il faut(drait)? (plutot )?que tu\b", r"avant de (me )?dire",
             r"\bverifi(er|es?|ez)\b.{0,30}\b(tours?|chiffres?|mesures?|donnees|telemetrie)\b",
             r"c.est pas (ce que|les infos|ma question|la question|ca que)", r"\bn.importe quoi\b", r"a cote de la plaque")
# « tu me dis l'écart ? », « tu peux me dire... », « qu'est-ce que tu dis de... » : une vraie question, pas une remarque sur lui
_DEMANDE = (r"\btu (peux|pourrais|m.entends|me recois|me dis (quand|si|combien|l|ma|mon|mes|le|la|les)\b)", r"^(dis|donne).moi", r"^qu.est.ce que tu")
MOTIFS = [
    ("mesure", (r"(?<!vitesse )(temperature|pression|usure)s?\b(?!.*\b(piste|air|dehors)\b)",)),
    ("reference", (r"temps (de |a )?(reference|viser|battre|faire)", r"quel (temps|chrono) (est.ce que )?(je|on|il faut)", r"\breference\b")),
    # Demande explicite de précision : là, et là seulement, on détaille.
    ("detail", (r"detaill", r"\bexplique", r"precisement", r"au centieme", r"en detail", r"developpe",
                r"secteur par secteur")),
    # Il parle de lui, pas de la course.
    ("emotion", (r"\bputain\b", r"\bmerde\b", r"\bfait chier\b", r"\bconnard", r"\babruti", r"\bidiot", r"n.en peux plus",
                 r"j.en ai marre", r"\bras le bol", r"\bsaoule", r"j.aime pas", r"j.adore", r"c.est (foutu|mort|fini|long|dur)\b", r"je suis (nul|creve|fatigue|enerve|degoute|perdu|stresse|dans le dur)",
                 r"j.ai (peur|la rage|le seum)", r"que des erreurs", r"j.y arrive pas", r"j.arrive a rien", r"je craque",
                 r"\bmerci\b", r"bien joue", r"\bbravo\b", r"\bgenial", r"quel pied", r"on l.a fait", r"trop content",
                 r"desole", r"c.est ma faute", r"j.abandonne", r"\bblague")),
    # « combien » l'emporte sur le reste : « si je rentre, je perds combien de places ? »
    ("chiffre", (r"combien\b(?!.*(je|on) (dois|fais|fait) quoi)", r"combientieme")),
    ("pourquoi", (r"pourquoi", r"comment ca se fait", r"d.ou (ca )?vient", r"la cause")),
    ("decision", (r"je (dois|devrais|peux|rentre|m.arrete|reste|pousse|leve|double|tente|le |la |les |mets|passe|garde|"
                  r"continue|laisse|defend|attaque)", r"est.ce que je", r"on (rentre|double|reste|fait quoi|tente|peut|mets|met)\b",
                  r"vaut mieux", r"faut.il", r"il faut", r"je fais quoi", r"(ca )?vaut le coup", r"interessant", r"\w+ \w+ \w+ .*\bou pas\b",
                  r"c.est le moment", r"conseil", r"qu.est.ce que je fais")),
    ("point", (r"\bpoint\b(?!e)", r"bilan", r"resume", r"situation", r"on en est ou", r"qu.est.ce qui se passe",
               r"quoi de neuf", r"des nouvelles", r"comment ca se passe", r"raconte", r"je suis bon\b",
               r"^(alors,? )?(ca|tout) va( bien)? ?\??$", r"comment ca va ?\??$", r"comment (je suis|on est)", r"quel(les)? sont les conditions")),
    ("ou", (r"plus (rapide|lent|vite) ou (que|ca)\b", r"\bou\b.{0,30}(perd|gagne|freine|rattrap|repren|mieux|rapide)", r"(perd|rattrap|repren).{0,25}\bou\b",
            r"quel(s)? (virage|secteur)", r"quelque part", r"des virages")),
    ("comparaison", (r"compar", r"par rapport", r"plus (rapide|lent|vite) que", r"contre l")),
    ("chiffre", (r"quel(le)?s? (est|etait|sont)? ?(l.|la|le|ma|mon|mes)? ?(ecart|temps|temperature|pression|position|"
                 r"place|moyenne|vitesse|meilleur|dernier)", r"\becart\b", r"ma position", r"mon (dernier|meilleur) tour",
                 r"\bquand\b", r"a quel tour", r"ma moyenne", r"l.humidite", r"quelle (est|heure|temperature|pression)",
                 r"c.est quoi", r"quel pneu", r"\bou (est|sont)\b", r"\best ou\b")),
]
OBJECTIF = {
    "mesure": "il demande une MESURE : donne-lui la valeur, arrondie, puis si c'est bon ou pas par rapport à l'idéal. Regroupe (« l'avant », "
              "« l'arrière », « les quatre »), et cite à part la roue qui sort du lot. Pas de conseil de pilotage.",
    "reference": "il veut un temps au tour à viser. Donne-le, et dis à quoi il correspond : le milieu de sa classe est un objectif réaliste, le "
                 "meilleur de la classe est le plafond. Situe-le par rapport à son propre meilleur tour s'il en a un.",
    "remarque": "il te parle de TOI, de ta façon de répondre ou de travailler, pas de sa voiture. S'il te donne une préférence : « Reçu. » et la "
                "ligne RETENIR. S'il conteste ta dernière réponse ou te demande de vérifier : vérifie dans les mesures et donne la réponse "
                "corrigée, ou dis franchement ce qui n'est pas encore mesuré. Ne te justifie pas, ne change pas de sujet.",
    "reponse": "réponds exactement à ce qu'il vient de dire, à rien d'autre. La phrase vient d'une reconnaissance vocale : si un mot est "
               "déformé mais que le sens est clair avec les échanges précédents, réponds à ce sens. Si tu ne comprends pas ce qu'il veut, "
               "ne devine pas et ne parle pas de sa course : demande-lui de répéter, en disant ce que tu as cru comprendre.",
    "chiffre": "il veut UNE information précise, souvent un chiffre. Donne-la tout de suite, arrondie comme on le dit à l'oral, et ce que ça change pour lui si "
               "ça change quelque chose. Rien d'autre.",
    "decision": "il veut que tu tranches à sa place. La décision d'abord, la raison en quelques mots simples ; un chiffre "
                "seulement s'il emporte la décision. La raison vient des données, jamais d'une supposition : si aucune n'est donnée, décide sans raison.",
    "avis": "il veut savoir s'il doit s'inquiéter. Ton verdict en mots simples ; si tout va bien, dis-le et arrête-toi là. "
            "Si quelque chose cloche, UNE chose et quoi en faire. Pas de relevé de mesures.",
    "point": "il veut se resituer (à « ça va ? », réponds d'abord oui ou non). Sa position d'abord, puis ce qui se joue autour de lui, puis le prochain arrêt ou ce "
             "qui vient. Rien sur ce qui va bien. Trois idées, deux chiffres au plus, pas un inventaire.",
    "point_sujet": "il veut un point sur CE sujet, et rien que lui : où ça en est, ce qui vient, ce que ça change pour lui. "
                   "Un ou deux chiffres au plus. Ne parle pas du reste de sa course.",
    "ou": "il veut un endroit et un geste : le virage, ce qu'il y fait, ce qu'il doit essayer, d'après le diagnostic donné : "
          "n'invente pas une autre cause ni un autre geste. Un seul virage. S'il demande où il est plus rapide, "
          "donne l'endroit où il gagne, sans geste à corriger.",
    "pourquoi": "il veut comprendre. La cause la plus probable, en une image simple, pas une liste de mesures.",
    "comparaison": "il veut savoir qui est le plus rapide et où ça se joue. UN verdict, sur une seule durée (les 3 derniers "
                   "tours s'il n'en demande pas une autre), et un ou deux écarts arrondis au dixième. S'il demande une mesure (vitesse, temps), donne la sienne.",
    "emotion": "il se livre, il ne demande pas d'information. Réponds à LUI, en une phrase courte et vraie : réagis à ce "
               "qu'il vient de dire, avec ses mots à lui, et laisse-le rouler. S'il se juge plus durement "
               "que la réalité, dis-le-lui en mots (« ton rythme est bon ») ; jamais « calme-toi ». Pas de consigne de pilotage, pas de formule "
               "d'encouragement toute faite, pas de promesse. Aucun chiffre, aucune donnée. Une seule exception : un danger immédiat.",
    "detail": "il a demandé le détail : tu peux développer et donner les chiffres utiles, dans un ordre facile à suivre.",
}
OBJECTIF_MOMENT = {
    "bagarre": "il est en pleine bagarre, roue dans roue : va au plus court.",
    "urgence": "il y a une urgence sur la voiture ou l'autonomie : si ta réponse l'ignore, elle est mauvaise.",
    "stands": "il est arrêté ou aux stands : il a le temps, tu peux dire une phrase de plus.",
}


@dataclass
class Besoin:
    nature: str
    moment: str = "calme"
    danger: str = ""  # la phrase de lecture la plus grave, pendant une urgence
    volume: str = "normal"  # ce qu'il a demandé : parle moins, parle plus...
    questions: int = 1  # « on est dans quelle session ? il reste combien de temps ? » : autant de réponses
    sujet: bool = False  # un « point » sur un sujet nommé (« point météo ») et non sur toute sa course

    @property
    def mots_max(self):
        if self.nature == "detail":
            return 60  # il a demandé le détail maintenant : ça l'emporte sur « parle moins »
        return max(4, round(self._mots() * MOTS_VOLUME.get(self.volume, 1) * (1 + 0.6 * (min(self.questions, 3) - 1))))

    @property
    def coupure(self):
        """Au-delà de ce nombre de mots, la voix s'arrête à la fin de la phrase précédente."""
        return round(self.mots_max * SENS)

    def _mots(self):
        if self.nature == "point" and self.moment in ("bagarre", "urgence"):
            return MOTS_NATURE["point"]  # en 12 mots, un point perdait l'essentiel
        normal = MOTS_NATURE.get(self.nature, 20)
        if self.moment == "stands":
            return max(normal, MOTS["stands"]) if self.nature != "chiffre" else normal
        return min(normal, MOTS.get(self.moment, normal))

    def texte(self):
        """Les lignes envoyées à l'IA juste avant la question."""
        objectif = OBJECTIF["point_sujet" if self.nature == "point" and self.sujet else self.nature]
        t = f"BESOIN DU PILOTE : {objectif} (Une réponse complète, en {self.mots_max} mots environ ; moins si tout est dit.)"
        if self.questions > 1:
            t += f"\nIL POSE {self.questions} QUESTIONS : réponds à chacune, dans l'ordre, une phrase courte par question."
        if self.moment in OBJECTIF_MOMENT:
            t += f"\nMOMENT : {OBJECTIF_MOMENT[self.moment]}"
        if self.danger:
            t += f" Commence par elle, même si elle a déjà été annoncée : {self.danger}."
        return t


def nature(question):
    """La nature du besoin. Avant, tout ce qui n'était pas reconnu passait pour « doit-il s'inquiéter ? » : une phrase mal
    entendue ou un reproche recevait « Tout est bon, attaque ! ». Maintenant : « reponse », répondre à ce qui est dit."""
    q = _sans_accents(question or "").replace("’", "'").strip()
    if any(re.search(m, q) for m in _REMARQUE) and not any(re.search(m, q) for m in _DEMANDE):
        return "remarque"
    for nom, motifs in MOTIFS:
        if any(re.search(m, q) for m in motifs):
            if nom == "emotion" and _question_dedans(q):
                continue  # « putain, il me reste combien d'essence ? » : il veut le chiffre
            return nom
    return "avis" if re.search(AVIS, q) else "reponse"


# « ça va les pneus ? », « ça tient ? », « t'es content des freins ? » : il veut un verdict
AVIS = (r"\bca (va|tient|chauffe|passe|craint|le fait)\b|comment (va|vont|se portent?|sont)\b|\b(tiennent|tient|tiendront|tiendra)\b|c.est (bon|grave|normal|ok)\b|"
        r"inquiet|souci|probleme|en forme|\best ce que (la|le|les|ma|mon|mes)\b|est.ce que (la|le|les|ma|mon|mes)\b|\bil (va|risque|peut)\b|^(et )?(les|la|le|mes|mon|ma) \w+ \?*$")


def nombre_questions(question):
    """Combien de questions dans la phrase, d'après la ponctuation de la reconnaissance vocale."""
    return max(1, sum(1 for m in re.findall(r"[^?]+\?", question or "") if len(m.split()) >= 3))


def _question_dedans(q):
    return re.search(r"combien|quand|je rentre|on rentre|je fais quoi|on fait quoi|ecart|est.ce que je|\bou je\b", q) is not None


def moment(suivi):
    """« urgence », « stands », « bagarre » ou « calme », d'après la télémétrie."""
    try:
        e, a = suivi.instantane() or {}, suivi.analyse() or {}
    except Exception:
        return "calme"
    j = e.get("joueur") or {}
    if (e.get("degats") or {}).get("crevaisons"):
        return "urgence"
    if j.get("aux_stands") or ("vitesse_kmh" in j and (j["vitesse_kmh"] or 0) < 5):
        return "stands"
    if (a.get("session") or {}).get("categorie") != "course":
        return "calme"
    reste = (a.get("carburant") or {}).get("tours_restants")
    if reste is not None and reste <= 1.2 and (a.get("strategie") or {}).get("arrets_necessaires") != 0:
        return "urgence"
    for r in (a.get("rivaux") or {}).get("classe") or []:
        if (r.get("role", "").startswith(("devant", "derri")) and not r.get("ecart_tours") and not r.get("aux_stands")
                and r.get("ecart_s") is not None and abs(r["ecart_s"]) < 0.7):
            return "bagarre"
    return "calme"


def comprendre(question, suivi=None, volume="normal"):
    quand = moment(suivi) if suivi is not None else "calme"
    danger = ""
    if quand == "urgence":
        from ingenieur import lecture
        graves = [x for x in lecture.lire(suivi) if x[1] >= 3]
        danger = graves[0][2] if graves else ""
    n = nombre_questions(question)
    quoi = nature(question)
    return Besoin("reponse" if n > 1 and quoi not in ("detail", "emotion", "remarque") else quoi, quand, danger, volume, n,
                  bool(sujets_question(question)))


# Une grosse analyse : le vrai ingénieur dit « je regarde » et rappelle (règle du pilote, 10 déc. 2026).
ANALYSE = (r"\banalyse", r"strategie.{0,25}(jusqu|complet|pour la fin|de la course|toute la)", r"plan de course",
           r"\betudie\b", r"reflechis", r"prends ton temps", r"creuse")


def grosse_analyse(question):
    q = _sans_accents(question or "")
    return any(re.search(m, q) for m in ANALYSE)
