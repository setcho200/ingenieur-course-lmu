"""Garde-fou de sécurité : la radio ne dit jamais « personne derrière » alors qu'une voiture est là.

L'IA peut mal résumer une donnée juste (« il ne te rattrape plus » devenu « personne derrière »). En piste, le pilote
se rabattrait sur l'autre. Ici on regarde les vraies positions, toutes catégories et tours de retard compris, au
moment de parler, et on remplace la partie fausse de la phrase.
"""

import re

from ingenieur.contexte import _sans_accents

PROCHE_S = 1.5
COLLE_S = 0.7
VITESSE_DEFAUT_MS = 60.0    # sans temps au tour mesuré : environ 215 km/h de moyenne

_VIDE = r"(?:personne|rien|aucune? (?:voiture|menace|danger|rival|adversaire)|pas de (?:voiture|menace|danger)|pas (?:un chat|une voiture))"
_LIBRE = r"(?:libre|vide|degagee?|clair|claire|tranquille|seule?)"


def _motifs(cote):
    return [
        # « personne derrière », « il n'y a rien juste derrière », « personne ne te colle derrière »
        rf"(?:il n.y a |y a |tu n.as |t.as |c.est )?{_VIDE}(?: d.autre)?(?: ne te (?:menace|suit|colle|presse|gene))?(?: (?:juste|la|de|toi))* {cote}\b",
        rf"(?:tu es |t.es |c.est |la piste est )?(?:tout )?{_LIBRE} (?:juste )?{cote}\b",
        # « derrière, personne », « derrière c'est libre » ; mais « derrière, personne ne te double » reste vrai
        rf"{cote}(?: toi)?\s*[,:]?\s+(?:il n.y a |y a |tu n.as |t.as |c.est |tu es |t.es )?(?:tout )?"
        rf"(?:{_VIDE}(?: ne te (?:menace|suit|colle|presse|gene)\b|(?! ne | n.))|{_LIBRE})\b",
    ]


SEUL = [r"(?:tu es|t.es|tu roules) (?:tout |toute )?seule?\b(?: (?:en|sur la) piste)?", r"(?:la )?(?:piste|voie) (?:est )?(?:libre|degagee|claire)\b"]
MOTIFS = {"derriere": _motifs("derriere"), "devant": _motifs("devant")}
# Sans un de ces mots, la phrase n'a rien à vérifier : la voix part sans attendre le point.
DEBUT = re.compile(r"\b(derriere|devant|personne|rien|aucun|pas|piste|voie|libre|vide|degage|clair|tranquille|seul)")
AVANT = 4   # mots gardés en réserve devant : « il n'y a », « tu es tout »


def sur(texte):
    """Combien de caractères du début d'une phrase en cours peuvent déjà partir à la voix."""
    sans = _sans_accents(texte)
    if len(sans) != len(texte):
        return 0
    m = DEBUT.search(sans)
    mots = [x.start() for x in re.finditer(r"\S+", texte[:m.start()] if m else texte)]
    return mots[-AVANT] if len(mots) > AVANT else 0


def proche(a, e, cote):
    """Secondes jusqu'à la voiture la plus proche de ce côté, sur la piste ; None si personne à moins de PROCHE_S."""
    j, s, ecarts = e.get("joueur") or {}, e.get("session") or {}, []
    longueur, moi = s.get("longueur_circuit_m"), j.get("distance_tour_m")
    if j.get("aux_stands"):
        return None
    if longueur and moi is not None:
        tour = (a.get("rythme") or {}).get("moyenne_3") or j.get("meilleur_tour_s")
        vitesse = longueur / tour if tour else VITESSE_DEFAUT_MS
        for l in e.get("classement") or []:
            if l.get("est_joueur") or l.get("aux_stands") or l.get("au_garage") or l.get("distance_tour_m") is None:
                continue
            metres = (moi - l["distance_tour_m"]) if cote == "derriere" else (l["distance_tour_m"] - moi)
            ecarts.append((metres % longueur) / vitesse)
    for r in (a.get("rivaux") or {}).get("classe") or []:
        if (_sans_accents(r.get("role") or "").startswith(cote) and r.get("ecart_s") is not None
                and not r.get("ecart_tours") and not r.get("aux_stands")):
            ecarts.append(abs(r["ecart_s"]))
    plus_pres = min(ecarts, default=None)
    return plus_pres if plus_pres is not None and plus_pres <= PROCHE_S else None


def _alerte(cote, s):
    if cote == "devant":
        return "une voiture juste devant"
    return "ça colle derrière" if s < COLLE_S else "une voiture juste derrière"


def corriger(texte, suivi):
    """Le texte, sans aucun « personne derrière / devant » contredit par la piste."""
    sans = _sans_accents(texte or "").replace("’", "'")
    if len(sans) != len(texte or "") or not any(re.search(m, sans) for c in MOTIFS.values() for m in [*c, *SEUL]):
        return texte
    try:
        a, e = suivi.analyse() or {}, suivi.instantane() or {}
        pres = {c: proche(a, e, c) for c in MOTIFS}
    except Exception:
        return texte
    for cote in ("derriere", "devant"):
        if pres[cote] is None:
            continue
        for m in [*MOTIFS[cote], *SEUL]:
            sans = _sans_accents(texte).replace("’", "'")
            if len(sans) != len(texte):
                return texte
            trouve = re.search(m, sans)
            if trouve:
                mot = _alerte(cote, pres[cote])
                if texte[trouve.start()].isupper():
                    mot = mot[0].upper() + mot[1:]
                texte = texte[:trouve.start()] + mot + texte[trouve.end():]
    return texte
