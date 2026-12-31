"""Réponses immédiates, calculées en local, aux questions simples du pilote.

« Combien de tours d'essence ? », « quelle position ? », « écart devant ? », « temps restant ? »...
Une info demandée, une info donnée : pas de marque de voiture (« devant », il sait qui c'est), pas de commentaire.
La réponse est déjà dans les analyses du suivi de course : inutile d'attendre l'IA. La voix part en
moins d'une seconde, sans jeton, quel que soit le fournisseur (Claude, ChatGPT, Gemini).

Prudence : seules les questions SIMPLES et sans ambiguïté sont prises ici. Dès qu'il y a une
décision, une comparaison, un « pourquoi », un secteur ou un virage, ou deux questions à la fois,
on renvoie None et c'est l'IA qui répond.
"""

import re

from ingenieur import voisins
from ingenieur.besoin import nombre_questions
from ingenieur.contexte import _sans_accents

# Ce qui demande du raisonnement : on laisse l'IA répondre.
COMPLEXE = (r"pourquoi", r"comment", r"est-ce que je (dois|peux|devrais)", r"je (dois|peux|devrais)",
            r"vaut mieux", r"faut[- ]il", r"faudrait", r"compar", r"par rapport", r"contre", r"secteur",
            r"virage", r"si je", r"conseil", r"strateg", r"risque", r"meteo", r"pluie", r"pneu", r"degat",
            r"analyse", r"explique", r"detaill", r"tendance", r"rattrap", r"aux autres", r"les autres",
            r"interessant", r"lift", r"econom", r"un tour de plus", r"arret de moins")


def _mot(q, motif):
    return re.search(r"(?<![a-z0-9])" + motif, q) is not None


def _nombre(x, decimales=1):
    """6.9 -> « 6,9 » ; 7.0 -> « 7 » (lu correctement par la voix française)."""
    texte = f"{x:.{decimales}f}".rstrip("0").rstrip(".") if decimales else f"{round(x)}"
    return texte.replace(".", ",")


def _temps_tour(s):
    """210.87 -> « 3 minutes 30 et 9 »."""
    if not s:
        return None
    m, reste = divmod(round(s * 10), 600)  # tout en dixièmes entiers : pas d'arrondi faux
    sec, dix = divmod(reste, 10)
    return f"{m} minute{'s' if m > 1 else ''} {sec} et {dix}" if m else f"{sec} secondes {dix}"


def _ecart(s):
    """1.53 -> « 1 seconde 5 » ; 0.8 -> « 8 dixièmes »."""
    dixiemes = max(1, round(abs(s) * 10))
    if dixiemes < 10:
        return f"{dixiemes} dixième{'s' if dixiemes > 1 else ''}"
    sec, dix = divmod(dixiemes, 10)
    return f"{sec} seconde{'s' if sec > 1 else ''}" + (f" {dix}" if dix else "")


def _duree(s):
    h, m = divmod(int(s // 60), 60)
    if h:
        return f"{h} heure{'s' if h > 1 else ''} {m:02d}" if m else f"{h} heure{'s' if h > 1 else ''}"
    return f"{m} minute{'s' if m > 1 else ''}"


def _tours_entiers(x):
    """6,9 tours d'autonomie = 6 tours sûrs : on arrondit toujours vers le bas, comme un ingénieur prudent."""
    n = int(x)
    return "moins d'un tour" if n < 1 else f"{n} tour{'s' if n > 1 else ''}"


# ---------------------------------------------------------------------- les réponses
def _autonomie(a, e):
    cb, st = a.get("carburant", {}), a.get("strategie", {})
    reste = cb.get("tours_restants")
    if reste is None or cb.get("energie_inconnue"):
        return None
    if reste <= 1.2 and st.get("arrets_necessaires") != 0:
        return "C'est le dernier. Box à la fin de ce tour."
    texte = _tours_entiers(reste)
    texte = texte[0].upper() + texte[1:]
    return texte + (", ça va jusqu'au bout." if st.get("arrets_necessaires") == 0 else ".")


def _essence(a, e):
    cb = a.get("carburant", {})
    if cb.get("litres") is None:
        return None
    texte = f"{_nombre(cb['litres'], 0)} litres"
    if cb.get("tours_restants_essence") is not None:
        texte += f", {_tours_entiers(cb['tours_restants_essence'])}"
    return texte + "."


def _energie(a, e):
    cb = a.get("carburant", {})
    if cb.get("ve_pct") is None:
        return None
    texte = f"{_nombre(cb['ve_pct'], 0)} pour cent"
    if cb.get("tours_restants_ve") is not None:
        texte += f", {_tours_entiers(cb['tours_restants_ve'])}"
    return texte + "."


def _position(a, e):
    j = e.get("joueur", {})
    if not j.get("position_classe"):
        return None
    if j["position_classe"] == 1:
        return "T'es en tête !"
    return f"P{j['position_classe']}."


def _rival(a, role):
    return next((r for r in a.get("rivaux", {}).get("classe", []) if r.get("role", "").startswith(role)), None)


def _sans_rival(a, e, cote):
    """Personne dans sa catégorie ; mais une voiture d'une autre catégorie peut être juste là."""
    s = voisins.proche(a, e, cote)
    return "Personne." if s is None else f"{_ecart(s)}, autre catégorie."


def _ecart_devant(a, e):
    r = _rival(a, "devant")
    if not r or (r.get("ecart_s") is None and not r.get("ecart_tours")):
        return _sans_rival(a, e, "devant") if a.get("rivaux") and not r else None
    v = r.get("je_suis_plus_rapide_de_s_par_tour")
    if r.get("ecart_tours"):
        n = abs(r["ecart_tours"])
        return f"{n} tour{'s' if n > 1 else ''}."
    texte = _ecart(r["ecart_s"])
    if v is not None and abs(v) >= 0.1:
        texte += ", tu reviens" if v > 0 else ", ça s'éloigne"
    return texte + "."


def _ecart_derriere(a, e):
    r = _rival(a, "derri")
    if not r or (r.get("ecart_s") is None and not r.get("ecart_tours")):
        return _sans_rival(a, e, "derriere") if a.get("rivaux") and not r else None
    v = r.get("je_suis_plus_rapide_de_s_par_tour")
    if r.get("ecart_tours"):
        n = abs(r["ecart_tours"])
        return f"{n} tour{'s' if n > 1 else ''}."
    texte = _ecart(r["ecart_s"])
    if v is not None and abs(v) >= 0.1:
        texte += ", ça revient" if v < 0 else ", ça colle" if abs(r["ecart_s"]) < 0.7 else ", tu creuses"
    return texte + "."


def _temps_restant(a, e):
    s = a.get("session", {}).get("temps_restant_s") or e.get("session", {}).get("temps_restant_s")
    return f"{_duree(s)}." if s else None


def _tours_restants(a, e):
    st = a.get("strategie", {})
    if st.get("tours_avant_arrivee") is None:
        return None
    return f"À peu près {round(st['tours_avant_arrivee'])} avant la fin."      # « il reste » : dire de quoi on parle


def _arrets(a, e):
    st = a.get("strategie", {})
    n = st.get("arrets_necessaires")
    if n is None:
        return None
    if n == 0:
        return "Aucun, tu vas au bout."
    return f"Encore {n}." if n > 1 else "Plus qu'un."


def _quand_box(a, e):
    plan = (a.get("strategie_avancee") or {}).get("plan") or {}
    if plan and not plan["infaisable"]:
        if not plan["arrets"]:
            return "Plus d'arrêt, tu vas au bout."
        return f"Fin du tour {plan['arrets'][0]['tour']}."
    st, tour = a.get("strategie", {}), (e.get("joueur") or {}).get("tours_completes")
    dernier = st.get("dernier_tour_possible")
    if not dernier or st.get("arrets_necessaires") == 0:
        return None
    dans = dernier - (tour + 1) if tour is not None else None
    if dans is not None and dans <= 0:
        return "Maintenant, à la fin de ce tour."
    return f"Au tour {dernier} au plus tard" + (f", dans {dans} tour{'s' if dans > 1 else ''}." if dans else ".")


def _dernier_tour(a, e):
    r = a.get("rythme", {})
    t = _temps_tour(r.get("dernier"))
    return f"{t}." if t else None


def _meilleur_tour(a, e):
    r = a.get("rythme", {})
    t = _temps_tour(r.get("meilleur"))
    return f"{t}." if t else None


def _moyenne(n):
    def f(a, e):
        moy = a.get("moyennes") or {}
        m = moy.get(n) or moy.get(str(n)) or {}
        if not m.get("temps"):
            return None
        texte = _temps_tour(m["temps"])
        if m.get("nb") and m["nb"] < n:
            texte = f"Sur {m['nb']} tours : {texte}"
        return texte + "."
    return f


def _vitesse_pointe(a, e):
    v = (a.get("vitesses") or {}).get("moi") or {}
    x = v.get("dernier_tour") or v.get("meilleure")
    return f"{round(x)}." if x else None


MOYENNES = {n: _moyenne(n) for n in (3, 5, 10)}

# (motifs qui doivent tous être présents, fonction). Le premier qui correspond gagne.
INTENTIONS = [
    ((r"moyenne",), None),  # remplacé dynamiquement (nombre de tours)
    # « il ME reste combien de tours ? » = l'essence ; « il reste combien de tours ? » = la course
    ((r"^(?!.*(fin|arrivee))", r"combien de tours", r"(essence|carbu|energie|autonomie|me reste|je peux)"), _autonomie),
    ((r"autonomie",), _autonomie),
    ((r"^(?!.*tours)(?=.*(combien|reste|niveau)).*(essence|carbu|litre|fuel)",), _essence),
    ((r"^(?!.*tours)(?=.*(combien|reste|niveau)).*energie",), _energie),
    ((r"(quelle|ma) (position|place)|je suis (en )?(quelle|combien)|on est (en )?(quelle|combien)|"
      r"je suis ou au classement",), _position),
    ((r"ecart", r"devant"), _ecart_devant),
    ((r"ecart", r"derriere"), _ecart_derriere),
    ((r"(temps|combien de temps).*(reste|restant|fin)|reste combien de temps",), _temps_restant),
    ((r"^(?!.*(essence|carbu|energie|fuel|autonomie|je peux))(?=.*(combien de tours.*(fin|arrivee)|tours restants|"
      r"^(?!.*me reste).*(reste.*combien de tours|combien de tours.*reste)))",),
     _tours_restants),
    ((r"combien d.arrets",), _arrets),
    ((r"quand.*(box|stand|rentre|arret)",), _quand_box),
    ((r"(mon )?dernier tour",), _dernier_tour),
    ((r"(mon )?meilleur tour",), _meilleur_tour),
    ((r"vitesse de pointe|v ?max",), _vitesse_pointe),
]


def trouver(question):
    """La fonction de réponse locale pour cette question, ou None (c'est l'IA qui répondra)."""
    q = _sans_accents(question or "").strip()
    if not q or len(q.split()) > 18 or nombre_questions(question) > 1 or any(_mot(q, m) for m in COMPLEXE):
        return None
    trouvees = []
    for motifs, f in INTENTIONS:
        if all(re.search(m, q) for m in motifs):
            if f is None:
                m = re.search(r"(\d+|trois|cinq|dix) (derniers )?tours", q)
                n = 3 if not m else {"trois": 3, "cinq": 5, "dix": 10}.get(m.group(1)) or int(m.group(1))
                if n not in (3, 5, 10):
                    return None  # moyenne sur une autre fenêtre : l'IA dira ce qu'elle a de plus proche
                f = MOYENNES[n]
            if f not in trouvees:  # même fonction trouvée deux fois : une seule intention
                trouvees.append(f)
    # deux questions en une (« écart devant et derrière ») : l'IA fera mieux
    return trouvees[0] if len(trouvees) == 1 else None


# « Je dois mettre quoi comme paramètres pour mon passage au stand ? », « je mets combien d'essence à l'arrêt ? »
_REGLER = r"\b(met|mets|mettre|mette|remets?|remettre|remette|regle|regles|regler)\b"
_ARRET = r"\b(arrets?|stands?|box|pit ?stop|pit|ravitaill\w*)\b"
_AUTRE_SUJET = (r"\b(temps|secondes?|minutes?|places?|tours?|quand|pourquoi|si|voiture|aileron|barre|suspension|frein\w*|abs|"
                r"antipatinage|pression\w*|repar\w*)\b")


def reglages_arret(question):
    """{essence, energie, pneus} si le pilote demande quoi régler pour son arrêt, sinon None."""
    q = re.sub(r"[^a-z0-9]+", " ", _sans_accents(question or "")).strip()
    if not q or len(q.split()) > 22 or re.search(_AUTRE_SUJET, q) or not re.search(r"\b(quoi|quels?|quelles?|combien|que)\b", q):
        return None
    essence = bool(re.search(r"essence|carbu|litres?|fuel|ratio", q))
    energie = bool(re.search(r"energie", q))
    menu = re.search(r"parametres?|reglages?|\bmenu\b", q)
    if not ((menu or re.search(_REGLER, q)) and (re.search(_ARRET, q) or (essence or energie) and re.search(_REGLER, q))):
        return None
    pneus = bool(re.search(r"pneus?|gommes?", q))
    if pneus and not re.search(r"\b(et|avec|pour) (\w+ ){0,3}(pneus?|gommes?)", q):
        return None     # « je mets quels pneus à l'arrêt ? » : un choix à discuter
    if not essence and not energie or pneus:
        essence = energie = True
    return {"essence": essence, "energie": energie, "pneus": pneus}


def repondre(question, suivi):
    """La réponse immédiate en texte, ou None si la question demande l'IA."""
    urgence = getattr(suivi, "urgence", None)
    if urgence is not None:     # « je rentre », « je reste » : l'arrêt et les dégâts sont déjà chiffrés
        try:
            texte = urgence.entendre(_sans_accents(question or ""))
        except Exception:
            texte = None
        if texte:
            return texte
    demande = reglages_arret(question)
    if demande and urgence is not None:
        try:
            fige = (suivi.instantane().get("fige_depuis_s") or 0) >= 5
            return None if fige else urgence.reglages(**demande)
        except Exception:
            return None
    f = trouver(question)
    if f is None:
        return None
    try:
        if (suivi.instantane().get("fige_depuis_s") or 0) >= 5:
            return None     # pause ou jeu fermé : l'IA sait dire que ces chiffres datent
        return f(suivi.analyse(), suivi.instantane())
    except Exception:
        return None  # au moindre doute, l'IA répond
