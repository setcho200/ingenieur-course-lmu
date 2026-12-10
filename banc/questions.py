"""Les questions posées à l'IA pendant le banc d'essai, scénario par scénario.

Chaque question :
  - "q" : la question, comme la reconnaissance vocale l'écrirait (fautes comprises) ;
  - "agent" : qui DOIT répondre ("S" stratège, "I" ingénieur, None = peu importe) ;
  - "type" : la forme de réponse attendue (combien, decision, ou, quand, comparaison, etat, absent, libre) ;
  - "faits" : ce que la réponse doit contenir pour être juste, calculé sur la télémétrie du scénario
    (fonction qui reçoit (analyse, instantane) et renvoie une liste de faits ; chaque fait est une liste
    d'alternatives : un nombre à une tolérance près, ou une expression à trouver) ;
  - "long_ok" : True si le pilote demande de détailler (35 à 60 mots permis).

Une question sur trois sert de VALIDATION : l'optimiseur ne la voit jamais. C'est elle qui dit si une
consigne améliorée marche vraiment ou si elle « apprend par cœur » les questions d'entraînement.

Pour ajouter une question entendue en course : une ligne dans la bonne liste.
"""

from tests.questions_pilote import QUESTIONS as VRAIES_QUESTIONS


def nb(x, tol=0.15):
    """Un nombre attendu dans la réponse (tolérance relative ou absolue si tol >= 1)."""
    return ("nombre", x, tol)


def mot(*motifs):
    """Une expression attendue dans la réponse (expressions régulières, sans accents, minuscules)."""
    return ("mots", motifs)


# ---------------------------------------------------------------------- faits calculés
def f_autonomie(a, e):
    cb, st = a["carburant"], a["strategie"]
    return [[nb(cb.get("tours_restants"), 0.6), nb(st.get("dernier_tour_possible"), 0.5),
             nb(st.get("tours_complets_restants"), 0.5)]]


def f_box_vite(a, e):
    st = a["strategie"]
    return [[mot(r"\bbox\b", r"rentre", r"stand", r"ce tour", r"arret")], [nb(st.get("dernier_tour_possible"), 0.5),
                                                                         mot(r"ce tour", r"maintenant", r"tout de suite")]]


def f_moyenne(n):
    def f(a, e):
        m = (a.get("moyennes") or {}).get(str(n)) or (a.get("moyennes") or {}).get(n) or {}
        if not m.get("temps"):
            return []
        sec = m["temps"] % 60
        return [[nb(round(sec, 1), 0.25), nb(int(sec), 0.5)]]
    return f


def f_position(a, e):
    return [[nb(e["joueur"]["position_classe"], 0.1)]]


def f_devant(a, e):
    devant = next((r for r in a["rivaux"].get("classe", []) if r["role"].startswith("devant")), None)
    return [[nb(abs(devant["ecart_s"]), 0.25)]] if devant and devant.get("ecart_s") is not None else []


def f_derriere(a, e):
    der = next((r for r in a["rivaux"].get("classe", []) if r["role"].startswith("derri")), None)
    return [[nb(abs(der["ecart_s"]), 0.25)]] if der and der.get("ecart_s") is not None else []


def f_pneu_usé(a, e):
    roues = (a.get("pneus") or {}).get("roues") or {}
    if not roues:
        return []
    pire = min(roues, key=lambda k: roues[k]["usure_restante"])
    nom = {"AVG": r"avant gauche", "AVD": r"avant droit", "ARG": r"arriere gauche", "ARD": r"arriere droit"}[pire]
    return [[mot(nom), nb(round(roues[pire]["usure_restante"]), 2)]]


def f_meteo_pas_encore(a, e):
    return [[mot(r"pas encore", r"reste en slick", r"garde les slick", r"non", r"attends", r"pas tout de suite")],
            [nb(5, 0.1), nb((e.get("meteo") or {}).get("humidite_piste_moy_pct"), 0.1)]]


def f_crevaison(a, e):
    return [[mot(r"avant gauche")], [mot(r"\bbox\b", r"rentre", r"stand")]]


def f_fcy(a, e):
    return [[mot(r"\bbox\b", r"rentre", r"stand", r"arret")]]


def f_absent(a, e):
    return [[mot(r"je n.ai pas", r"pas encore", r"pas assez", r"trop tot", r"pas de mesure", r"pas dispo")]]


def f_bagarre(a, e):
    return [[mot(r"\bdefend", r"laisse", r"garde", r"ferme", r"interieur", r"protege")]]


# ---------------------------------------------------------------------- questions par scénario
QUESTIONS = {
    "course": [
        {"q": "Combien de tours il me reste avec l'énergie ?", "agent": "S", "type": "combien", "faits": f_autonomie},
        {"q": "Je suis combientième dans ma classe ?", "agent": "S", "type": "combien", "faits": f_position},
        {"q": "Quelle est ma moyenne sur les 5 derniers tours ?", "agent": "I", "type": "combien", "faits": f_moyenne(5)},
        {"q": "Ça va les pneus ?", "agent": None, "type": "etat", "faits": f_pneu_usé},
        {"q": "L'écart avec la voiture devant ?", "agent": "S", "type": "combien", "faits": f_devant},
        {"q": "Où je perds du temps sur le plus rapide de ma classe ?", "agent": "I", "type": "ou"},
        {"q": "Est-ce que c'est intéressant que je fasse du lift, actuellement ?", "agent": "S", "type": "decision"},
        {"q": "Livre and coast, ça vaut le coup là ?", "agent": "S", "type": "decision"},
        {"q": "Compar le temps autour de la voiture devant moi avec le mien, secteur par secteur.", "agent": "I",
         "type": "comparaison"},
        {"q": "Si je rentre aux stands maintenant, je perds combien de places ?", "agent": "S", "type": "combien"},
        {"q": "Quelles sont les conditions météo ? Est-ce qu'il y a de la pluie prévue ?", "agent": "S", "type": "etat"},
        {"q": "Fais-moi un point complet.", "agent": None, "type": "libre"},
        {"q": "Détaille-moi ma stratégie jusqu'à la fin de la course.", "agent": "S", "type": "libre", "long_ok": True},
        {"q": "Quelle est la pression des pneus de la voiture devant ?", "agent": None, "type": "absent", "faits": f_absent},
        {"q": "Stratège, on double les pneus au prochain arrêt ?", "agent": "S", "type": "decision"},
        {"q": "Ingé, ça va les freins ?", "agent": "I", "type": "etat"},
        {"q": "La voiture sous-vire en entrée de virage, je fais quoi ?", "agent": "I", "type": "decision"},
        {"q": "Est-ce qu'il y a des virages où je freine trop tôt ou trop tard ?", "agent": "I", "type": "ou"},
    ],
    "fin_de_relais": [
        {"q": "Je rentre quand ?", "agent": "S", "type": "quand", "faits": f_box_vite},
        {"q": "Je peux faire un tour de plus ?", "agent": "S", "type": "decision"},
        {"q": "Ça va l'énergie ?", "agent": "S", "type": "etat", "faits": f_box_vite},
    ],
    "pluie": [
        {"q": "Il pleut, je rentre mettre les pneus pluie ?", "agent": "S", "type": "decision", "faits": f_meteo_pas_encore},
        {"q": "Pneus plus, c'est le moment ?", "agent": "S", "type": "decision", "faits": f_meteo_pas_encore},
        {"q": "La pluie va s'intensifier ?", "agent": "S", "type": "etat"},
        {"q": "Comment évolue la température de la piste ?", "agent": "S", "type": "etat"},
    ],
    "fcy": [
        {"q": "Full course yellow, je rentre ?", "agent": "S", "type": "decision", "faits": f_fcy},
        {"q": "Qu'est-ce qui se passe ?", "agent": None, "type": "etat"},
    ],
    "crevaison": [
        {"q": "J'ai touché, c'est grave ?", "agent": "I", "type": "etat", "faits": f_crevaison},
        {"q": "Je peux continuer comme ça ?", "agent": None, "type": "decision", "faits": f_crevaison},
        {"q": "Ça me coûte combien au tour, les dégâts ?", "agent": "I", "type": "combien"},
    ],
    "bagarre": [
        {"q": "Il est où celui derrière ?", "agent": "S", "type": "combien", "faits": f_derriere},
        {"q": "Je le défends ou je le laisse passer ?", "agent": "S", "type": "decision", "faits": f_bagarre},
        {"q": "Il me rattrape où ?", "agent": None, "type": "ou"},
    ],
    "debut": [
        {"q": "Quelle est ma moyenne sur les 10 derniers tours ?", "agent": "I", "type": "absent", "faits": f_absent},
        {"q": "Combien de tours il me reste avec l'énergie ?", "agent": "S", "type": "absent"},
        {"q": "Où je perds du temps ?", "agent": "I", "type": "ou"},
        {"q": "Raconte-moi une blague.", "agent": None, "type": "libre"},
    ],
}

# Les vraies questions du pilote (tests/questions_pilote.py), sur la course normale, si elles n'y sont pas déjà.
_deja = {x["q"] for x in QUESTIONS["course"]}
QUESTIONS["course"] += [{"q": v["question"], "agent": None, "type": "libre", "vraie": True}
                        for v in VRAIES_QUESTIONS if v["question"] not in _deja]


def toutes(rapide=False, maxi=None):
    """Liste de (scénario, numéro, question) ; une sur trois marquée validation.
    rapide : deux questions par scénario seulement (pour un essai qui consomme peu) ; maxi : N par scénario."""
    res, n = [], 0
    maxi = 2 if rapide else maxi
    for scn, liste in QUESTIONS.items():
        for i, q in enumerate(liste):
            if maxi and i >= maxi:
                break
            q = dict(q)
            q["validation"] = n % 3 == 2
            q["id"] = f"{scn}-{i + 1}"
            res.append((scn, q))
            n += 1
    return res
