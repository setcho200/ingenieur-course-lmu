"""L'assistant écrit de chaque page d'endurance : il répond avec les chiffres que la page affiche.

Le même abonnement (ou la même clé) que la voix, mais des réponses à lire et non à entendre. Il ne modifie jamais
rien tout seul : sur la page Préparer il peut proposer un changement, et c'est l'utilisateur qui l'applique.
"""

import json
import re

CONSIGNES = """Tu es le stratège d'une équipe d'endurance sur Le Mans Ultimate. Un membre de l'équipe regarde un tableau
de bord et t'écrit. Ses chiffres te sont donnés à chaque question.

- Réponds en français simple, en 2 à 4 phrases, la décision d'abord, puis le chiffre qui la justifie.
- N'utilise que les chiffres fournis. S'il manque une donnée pour répondre, dis laquelle, sans l'inventer.
- « n.c. » ou une valeur absente veut dire inconnu, jamais zéro.
- Une hypothèse réglée à la main n'est pas une mesure : dis-le quand ta réponse en dépend.
- Pas de liste, pas de titre, pas de gras, pas d'émoji."""

ACTIONS = """Si, et seulement si, la question appelle un changement du planning ou des hypothèses, ajoute une toute dernière
ligne qui commence par PLAN: suivie d'un objet JSON avec une seule de ces clés :
{"echange": [2, 5]} échange les pilotes des relais 2 et 5 (numéros affichés, à partir de 1)
{"pilote": [3, "Léo"]} met Léo sur le relais 3
{"hypothese": {"tour": 124.8}} change une hypothèse : tour (secondes), conso (par tour), usure (s perdues par tour de pneu)
Vérifie avant que le changement respecte bien la demande. L'utilisateur verra un bouton Appliquer."""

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
    if cle == "hypothese":
        return isinstance(v, dict) and bool(v) and set(v) <= {"tour", "conso", "usure"} \
            and all(type(x) in (int, float) and x > 0 for x in v.values())
    return False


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


def contexte(page, suivi=None, question="", session=None, texte="", relais=None):
    """Les chiffres de la page, en texte. Préparer se calcule dans la page : c'est elle qui envoie son résumé.
    relais : le texte de la course préparé par le PC d'un équipier, quand c'est lui qui conduit."""
    if page == "direct" and relais:
        return PAGES[page] + "\n" + relais + ("\n\nCE QUE LA PAGE AFFICHE EN PLUS :\n" + texte[:20000] if texte else "")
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
    return PAGES[page] + "\n" + corps + ("\n" + ACTIONS if page == "preparer" else "")
