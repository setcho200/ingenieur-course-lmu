"""L'assistant écrit de chaque page d'endurance : il répond avec les chiffres que la page affiche.

Le même abonnement (ou la même clé) que la voix, mais des réponses à lire et non à entendre. Une valeur que
l'utilisateur vient d'écrire (« on a 28 pneus ») change l'écran aussitôt, avec un bouton pour annuler. Tout le reste
(échanger des pilotes, essayer une hypothèse) est seulement proposé : c'est l'utilisateur qui l'applique.
"""

import json
import re

from ingenieur.nombres import entier
from telemetrie.stock_pneus import HYPOTHESES, LIMITES

CONSIGNES = """Tu es le stratège d'une équipe d'endurance sur Le Mans Ultimate. Un membre de l'équipe regarde un tableau
de bord et t'écrit. Ses chiffres te sont donnés à chaque question.

- Réponds en français simple, en 2 à 4 phrases, la décision d'abord, puis le chiffre qui la justifie.
- N'utilise que les chiffres fournis. S'il manque une donnée pour répondre, écris « Données manquantes », dis laquelle, et demande-lui de prendre la piste ou de te la donner. Ne l'invente jamais.
- « n.c. » ou une valeur absente veut dire inconnu, jamais zéro.
- Une hypothèse réglée à la main n'est pas une mesure : dis-le quand ta réponse en dépend.
- Pas de liste, pas de titre, pas de gras, pas d'émoji."""

ACTIONS = """Si, et seulement si, la question appelle un changement du planning ou des hypothèses, ajoute une toute dernière
ligne qui commence par PLAN: suivie d'un objet JSON avec une seule de ces clés :
{"echange": [2, 5]} échange les pilotes des relais 2 et 5 (numéros affichés, à partir de 1)
{"pilote": [3, "Léo"]} met Léo sur le relais 3
{"arrets": 8} refait le planning avec ce nombre d'arrêts, pleins égaux, même ordre de pilotes
{"strategie": 2} prend la stratégie de pneus de ce numéro
{"trains": 5} ne monte pas plus de trains neufs que ça
{"relais": [["Léo", 2.5], ["Tom", 1.5]]} refait tout le planning : pilote et durée en heures, dans l'ordre, pour toute la course
{"hypothese": {"tour": 124.8}} change une hypothèse : tour (secondes), conso (par tour), usure (s perdues par tour de pneu)
S'il refuse ce qui est affiché (« je ne veux pas faire ça »), propose tout de suite l'autre plan qui s'en rapproche, avec ce qu'il coûte ou rapporte
d'après les découpages donnés, au lieu de défendre le premier. Tous les tableaux suivent le changement. N'écris jamais un plan marqué impossible.
Vérifie avant que le changement respecte bien la demande. L'utilisateur verra un bouton Appliquer."""

DONNEES = """L'utilisateur peut aussi te DONNER une information. Quand il affirme une valeur, ajoute une toute dernière ligne qui commence par
PLAN: suivie de {"donnees": {...}}, avec seulement ce qu'il vient d'écrire dans ce message. L'écran change aussitôt. Les clés :
tour (temps au tour moyen, en secondes : 1:25,7 donne 85.7), conso (énergie en %, ou litres, par tour), usure (secondes perdues par tour d'âge des pneus),
max (volant maximum d'un pilote, en heures), total (PNEUS pour la course, un train = 4 pneus), avant (pneus déjà montés avant la course),
voie_s (voie des stands, sans l'arrêt), pneus_s (changer quatre pneus), froid_s (temps perdu avec un train neuf froid),
et "piste": "sec" ou "pluie" s'il précise pour quelle piste valent tour, conso ou usure.
Exemple : PLAN: {"donnees": {"tour": 85.7, "piste": "sec"}}. Une valeur null efface celle qu'il avait donnée, s'il le demande.
N'y mets jamais une valeur que tu as calculée, estimée ou lue ailleurs, ni une valeur citée dans une question ou un « et si ». Si tu hésites sur
ce que désigne son chiffre, demande-lui au lieu de changer. Une seule ligne PLAN par réponse. Dans ta phrase, dis ce que tu as noté."""

PAGES = {"preparer": "Page Préparer : le planning des relais avant la course.",
         "direct": "Page En direct : la course en cours, vue du muret.",
         "revoir": "Page Revoir : une session terminée."}


def separer(reponse):
    """(texte à afficher, changement proposé ou None). Un changement mal écrit est ignoré."""
    m = re.search(r"\n?\s*PLAN\s*:", reponse)
    if not m:
        return reponse.strip(), None
    texte, reste = reponse[:m.start()].strip(), reponse[m.end():]
    try:
        action = json.loads(reste[reste.index("{"):reste.rindex("}") + 1])
    except ValueError:
        return texte, None
    return texte, action if valide(action) else None


def valide(a):
    if not isinstance(a, dict) or len(a) != 1:
        return False
    cle, v = next(iter(a.items()))
    if cle == "echange":
        return isinstance(v, list) and len(v) == 2 and all(type(x) is int and x > 0 for x in v) and v[0] != v[1]
    if cle == "pilote":
        return isinstance(v, list) and len(v) == 2 and type(v[0]) is int and v[0] > 0 and isinstance(v[1], str)
    if cle in ("arrets", "strategie", "trains"):
        return type(v) is int and (0 if cle == "arrets" else 1) <= v <= {"arrets": 80, "strategie": 4, "trains": 50}[cle]
    if cle == "relais":
        return isinstance(v, list) and 0 < len(v) <= 60 and all(isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and type(x[1]) in (int, float)
                                                                 and 0.1 <= x[1] <= 24 for x in v)
    if cle == "hypothese":
        return isinstance(v, dict) and bool(v) and set(v) <= {"tour", "conso", "usure"} \
            and all(type(x) in (int, float) and x > 0 for x in v.values())
    if cle == "donnees":
        bornes = {**HYPOTHESES, "max": (0.5, 24), **LIMITES}
        return isinstance(v, dict) and bool(set(v) - {"piste"}) and v.get("piste", "sec") in ("sec", "pluie") and all(
            k in bornes and (x is None or type(x) in (int, float) and bornes[k][0] <= x <= bornes[k][1] and (k not in ("total", "avant") or x == int(x)))
            for k, x in v.items() if k != "piste")
    return False


def permis(page, action):
    """Le planning ne se change que sur Préparer ; une donnée se donne aussi en direct ; une session finie ne change plus."""
    return bool(action) and (page == "preparer" or page == "direct" and "donnees" in action)


_MOTS = sorted(((entier(n), n) for n in range(2, 201)), key=lambda x: -len(x[0]))
_N = r"(\d+(?:\.\d+)?)"


def nombres_dits(texte):
    """Toutes les valeurs que ce message peut vouloir dire : « 1:25,7 » donne aussi 85,7 et « 7 trains » aussi 28."""
    t = " " + texte.lower().replace("’", "'") + " "
    for mot, n in _MOTS:
        t = re.sub(r"(?<![\w-])" + mot.replace("-", "[- ]") + r"(?![\w-])", str(n), t)
    t = re.sub(r"\bune?\b", "1", t)
    t = re.sub(r"(\d)\s*virgule\s*(\d)", r"\1.\2", t)
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    f = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)]
    f += [int(m) * 60 + float(s or 0) for m, s in re.findall(r"(\d+)\s*(?::|'|mn|min(?:utes?)?|m(?=\s*\d))\s*" + _N + "?", t)]
    f += [int(h) + float(m or 0) / 60 for h, m in re.findall(r"(\d+)\s*h(?:eures?)?\s*" + _N + "?", t)]
    f += [4 * int(n) for n in re.findall(r"(\d+)\s*(?:trains?|jeux)\b", t)]
    return f


def dite(question, action):
    """L'utilisateur a-t-il vraiment écrit chacune de ces valeurs ? Sinon l'écran ne change pas tout seul : c'est proposé."""
    d = (action or {}).get("donnees")
    if not d or re.search(r"\bet si\b|\?\s*$", question.lower()):
        return False
    vus = nombres_dits(question)
    return all(x is not None and any(abs(x - n) <= 0.0005 * max(1, n) for n in vus) for k, x in d.items() if k != "piste")


def resume_revoir(r):
    """La session affichée sur Revoir, sans les courbes, pour l'IA."""
    sans = ("trace", "numeros", "tours", "ecart", "meilleurs", "h0", "virages", "noms_virages", "pilotes")
    c = {k: v for k, v in r.items() if k not in sans and v is not None}
    for liste in ("pertes", "relais", "arrets"):   # le prénom plutôt que son numéro de couleur
        c[liste] = [{**{k: v for k, v in x.items() if k != "d"}, "pilote": None if x.get("d") is None else r["pil"][x["d"]]}
                    for x in c.get(liste) or []]
    c["pilotes"] = [{"nom": n, **{k: v for k, v in p.items() if k != "v"}} for n, p in zip(r["pil"], r["pilotes"])]
    c["perte_par_virage_s"] = {n: dict(zip(r["noms_virages"], v)) for n, v in zip(r["pil"], r["virages"])}
    c["ecart_avec_la_voiture_comparee_s"] = [[n, round(s)] for n, s in r["ecart"][::5]]
    return json.dumps(c, ensure_ascii=False)


def consigne_donnees(page):
    return "" if page == "revoir" else "\n\n" + DONNEES


def contexte(page, suivi=None, question="", session=None, texte="", relais=None):
    """Les chiffres de la page, en texte. Préparer se calcule dans la page : c'est elle qui envoie son résumé.
    relais : le texte de la course préparé par le PC d'un équipier, quand c'est lui qui conduit."""
    if page == "direct" and relais:
        return PAGES[page] + "\n" + relais + ("\n\nCE QUE LA PAGE AFFICHE EN PLUS :\n" + texte[:20000] if texte else "") + consigne_donnees(page)
    if page == "direct" and suivi is not None and suivi.pret():
        from ingenieur.contexte import construire_contexte
        corps = construire_contexte(suivi, question, agent="strategie")
        if texte:
            corps += "\n\nCE QUE LA PAGE AFFICHE EN PLUS :\n" + texte[:20000]
    elif page == "revoir" and session:
        corps = resume_revoir(session)
    else:
        corps = texte[:20000] or "Aucune donnée affichée pour le moment."
        if page == "preparer" and suivi is not None and suivi.pret():
            from ingenieur.contexte import construire_contexte
            corps += "\n\nEN PISTE EN CE MOMENT (la session en cours, pas forcément la course préparée) :\n" + construire_contexte(suivi, question, agent="strategie")
    return PAGES[page] + "\n" + corps + ("\n" + ACTIONS if page == "preparer" else "") + consigne_donnees(page)
