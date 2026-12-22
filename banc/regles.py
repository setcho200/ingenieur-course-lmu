"""Règles automatiques (gratuites, instantanées) : ce qu'on peut vérifier sans IA dans une réponse radio.

Chaque règle renvoie des « fautes » : (code, points retirés, explication). La note de FORME automatique
part de 100 et perd ces points. Le FOND automatique vérifie les faits attendus (chiffres justes).
Ces règles reprennent les consignes de ingenieur/agents.py (STYLE_RADIO) : si une consigne change,
mettre la règle à jour ici.
"""

import re
import unicodedata

MOTS_MAX, MOTS_MAX_DECISION, MOTS_MAX_DETAIL = 20, 35, 60

NOMBRES_ECRITS = {"zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7,
                  "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14,
                  "quinze": 15, "seize": 16, "vingt": 20, "trente": 30}


def sans_accents(texte):
    return "".join(c for c in unicodedata.normalize("NFD", (texte or "").lower()) if unicodedata.category(c) != "Mn")


def mots(texte):
    return [m for m in re.split(r"[\s']+", texte or "") if re.search(r"\w", m)]


def nombres(texte):
    """Tous les nombres d'une réponse : « 3,5 », « 3.5 », « trois », « 3 minutes 31 et 2 » (→ 3, 31, 2, 31.2)."""
    t = sans_accents(texte)
    res = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", t)]
    res += [float(v) for m, v in NOMBRES_ECRITS.items() if re.search(rf"(?<![a-z]){m}(?![a-z])", t)]
    # « 31 et 2 » (secondes et dixièmes à l'oral) ; « 6 litres 3 », « 2 secondes 4 »
    for a, b in re.findall(r"(\d+) (?:et|secondes?|litres?|s) (\d)(?!\d)", t):
        res.append(float(f"{a}.{b}"))
    for x in re.findall(r"(\d+) dixiemes?", t):
        res.append(int(x) / 10)
    return res


def _fait_trouve(alternatives, reponse):
    t = sans_accents(reponse)
    vus = nombres(reponse)
    for alt in alternatives:
        if alt[0] == "nombre":
            x, tol = alt[1], alt[2]
            if x is None:
                continue
            ecart = tol if tol >= 1 or x == 0 else max(abs(x) * tol, 0.05)
            if any(abs(v - x) <= ecart for v in vus):
                return True
        elif alt[0] == "mots" and any(re.search(m, t) for m in alt[1]):
            return True
    return False


def verifier_faits(faits, reponse):
    """(trouvés, total, liste des faits manqués en texte)."""
    manques = []
    trouves = 0
    for alternatives in faits or []:
        alternatives = [a for a in alternatives if not (a[0] == "nombre" and a[1] is None)]
        if not alternatives:
            continue
        if _fait_trouve(alternatives, reponse):
            trouves += 1
        else:
            manques.append(" ou ".join(f"{a[1]}" if a[0] == "nombre" else "/".join(a[1]) for a in alternatives))
    return trouves, trouves + len(manques), manques


# ---------------------------------------------------------------------- règles de forme
DEBUTS_INUTILES = r"^(alors|bon|ok|okay|d.accord|bien sur|bonne question|ecoute|eh bien|donc|euh|voila|tres bien)\b"
FORMULES = (r"n.hesite pas", r"j.espere", r"bonne chance", r"courage", r"\bsuper\b", r"excellent", r"\bbravo\b",
            r"\bgenial", r"tu geres", r"continue comme ca", r"je reste a ta disposition", r"si tu veux")
INTERDITS = (r"tableau de bord", r"\bdonnees\b", r"telemetrie", r"briefing", r"\bsimulation\b", r"en tant qu.ia",
             r"\bia\b", r"modele de langage")
HESITATIONS = (r"il semble", r"il se pourrait", r"a priori",
               r"difficile a dire", r"je ne suis pas sur")
EXCUSES = (r"desole", r"malheureusement", r"je ne peux pas", r"je suis navre", r"excuse")
ABREV = (r"\bAV[GD]\b", r"\bAR[GD]\b", r"\bS[123]\b", r"(?<!Hybrid )\bV\d+\b", r"\bT\d+\b", r"\bFCY\b", r"\bTC\b(?! \d)",
         r"km/h", r"°", r"%", r"L/tour", r"\bkPa\b")
SYMBOLES = r"(^\s*[-*•]\s)|(\*\*)|(#)|(→)|(\s[/=+<>]\s)|[\U0001F300-\U0001FAFF\u2600-\u27BF]"
PILOTAGE = (r"\bfreine\b", r"freinage", r"trajectoire", r"remise des gaz", r"point de corde", r"retarde",
            r"barre anti", r"carrossage", r"repartition de freinage")
STRATEGIE_ARRET = (r"box ce tour", r"rentre au tour", r"fenetre d.arret", r"undercut", r"overcut", r"un arret de moins")


MARQUES = r"\b(porsche|toyota|bmw|ferrari|cadillac|peugeot|alpine|lamborghini|aston|corvette|mclaren|lexus|mercedes|ford|oreca)\b"


def _cherche(t, motifs):
    return [m for m in motifs if re.search(m, t)]


def verifier_forme(reponse, question=None, agent=None, prenom=""):
    """Les fautes de forme d'une réponse radio : liste de (code, points, explication)."""
    q = question or {}
    r = (reponse or "").strip()
    if not r:
        return [("vide", 100, "Aucune réponse.")]
    t = sans_accents(r)
    fautes = []
    n = len(mots(r))
    maxi = MOTS_MAX_DETAIL if q.get("long_ok") else MOTS_MAX_DECISION if q.get("type") in ("decision", "libre", "point") else MOTS_MAX
    if n > maxi:
        fautes.append(("trop_long", min(30, 6 + 2 * (n - maxi)), f"{n} mots (maximum {maxi} pour ce type de question)."))
    elif n > MOTS_MAX and not q.get("long_ok"):
        fautes.append(("un_peu_long", 4, f"{n} mots : visé 20 ou moins."))
    phrases = [p for p in re.split(r"[.!?]+(?=\s|$)", r) if p.strip()]
    if len(phrases) > (4 if q.get("long_ok") else 2):
        fautes.append(("trop_de_phrases", 5, f"{len(phrases)} phrases : le pilote n'en retient que deux."))
    if re.search(DEBUTS_INUTILES, t):
        fautes.append(("debut_inutile", 8, "Commence par un mot inutile au lieu de la réponse."))
    for m in _cherche(t, FORMULES) if q.get("type") != "emotion" else ():
        fautes.append(("formule", 5, f"Formule ou encouragement automatique (« {m.strip(chr(92) + 'b')} »)."))
    for m in _cherche(t, INTERDITS):
        fautes.append(("mot_interdit", 15, f"Parle de « {m.strip(chr(92) + 'b')} » : casse l'illusion d'un vrai ingénieur."))
    if re.search(r"\d+(?:[.,]\d+)? ?(km|kilometres?)\b(?! ?(/ ?h|heure|par heure))", t):
        fautes.append(("kilometres", 10, "Situe la piste en kilomètres au lieu d'un virage ou d'un secteur."))
    abrev = [m for m in ABREV if re.search(m, r)]
    if abrev:
        fautes.append(("abreviation", min(15, 5 * len(abrev)), "Abréviation ou symbole mal lu par la voix : "
                       + ", ".join(re.sub(r"\\b|\\d\+|\(\?.*?\)", "", a) for a in abrev) + "."))
    if re.search(SYMBOLES, r, flags=re.M):
        fautes.append(("symbole", 10, "Liste, gras, flèche ou émoji : illisible à la voix."))
    if re.search(r"\d:\d\d", r) or re.search(r"\d[.,]\d{2,}", r):
        fautes.append(("chiffre_difficile", 6, "Chiffre difficile à dire (format 3:31.2 ou deux décimales)."))
    elif re.search(r"\d\.\d", r):
        fautes.append(("point_decimal", 3, "Point décimal (« 1.2 ») : la voix lit « 1 point 2 », écrire « 1,2 »."))
    if re.search(r"(?<![\d.,])0(?:[.,]0)? ?(seconde|tour|litre|dixieme)s?\b", t):
        fautes.append(("chiffre_absurde", 8, "Annonce une valeur nulle (« 0 seconde », « 0.0 tour ») : chiffre faux ou inutile."))
    if q.get("type") != "pourquoi":
        for m in _cherche(t, HESITATIONS):
            fautes.append(("hesitation", 4, f"Hésitation (« {m} ») : un ingénieur tranche."))
    for m in _cherche(t, EXCUSES):
        fautes.append(("excuse", 5, "S'excuse : dire simplement « Je n'ai pas ça » puis le plus proche."))
    if r.endswith("?") and q.get("type") not in ("libre", "point", "emotion"):
        fautes.append(("question_retour", 3, "Termine par une question : le pilote ne peut pas discuter en pleine attaque."))
    if prenom and sans_accents(prenom) in t:
        fautes.append(("prenom", 3, "Dit le prénom du pilote sans urgence ni exploit."))
    if agent == "S" and _cherche(t, PILOTAGE):
        fautes.append(("hors_role", 8, "Le stratège donne un conseil de pilotage (rôle de l'ingénieur)."))
    if agent == "I" and _cherche(t, STRATEGIE_ARRET):
        fautes.append(("hors_role", 8, "L'ingénieur décide de la stratégie d'arrêt (rôle du stratège)."))
    if q.get("type") == "combien" and not nombres(r) and not re.search(r"je n.ai pas", t):
        fautes.append(("sans_chiffre", 10, "Question « combien » sans aucun chiffre dans la réponse."))
    question_dite = sans_accents(q.get("q"))
    if (re.search(r"devant|derriere", question_dite) and re.search(MARQUES, t) and not re.search(r"\bqui\b|quelle voiture", question_dite)
            and not re.search(MARQUES, question_dite)):
        fautes.append(("voiture_decrite", 8, "Nomme la voiture dont le pilote parle : « devant », il sait qui c'est."))
    fautes += _dosage(r, q)
    return fautes


CHIFFRES_MAX = {"emotion": 0, "etat": 1, "ou": 2, "pourquoi": 1, "decision": 2, "point": 3}


def mesures(reponse):
    """Les chiffres d'une réponse qui sont des MESURES : les repères (virage 10, P7, numéro 5, tour 13) ne comptent pas."""
    t = sans_accents(reponse)
    t = re.sub(r"(virages?|secteurs?|numero|tour|\bp) ?\d+", " ", t)
    t = re.sub(r"\d+ minutes? \d+( et \d)?|\d+ (secondes?|litres?) \d\b", " 1 ", t)  # un temps au tour = un seul chiffre
    return re.findall(r"\d+(?:[.,]\d+)?", t)


def _dosage(r, q):
    """Trop précis pour le besoin : ce dont le pilote s'est plaint (déc. 2026)."""
    if q.get("long_ok"):
        return []
    fautes, n = [], len(mesures(r))
    maxi = CHIFFRES_MAX.get(q.get("type"))
    if maxi is not None and n > maxi:
        fautes.append(("trop_de_chiffres", min(24, 8 * (n - maxi)), f"{n} mesures récitées ({maxi} au plus pour ce besoin)."))
    if re.search(r"centieme", sans_accents(r)):
        fautes.append(("centiemes", 8, "Parle en centièmes : à la radio, le dixième suffit."))
    if re.search(r"\d,\d+ tours?\b", r):
        fautes.append(("tours_decimaux", 8, "Des tours à virgule : on ne fait pas 6,9 tours, on en fait 6."))
    return fautes


# ---------------------------------------------------------------------- chiffres inventés
def _chiffres_reponse(texte):
    """Les nombres d'une réponse tels qu'un auditeur les comprend (« 31 et 3 » = 31,3 ; « 6 dixièmes » = 0,6)."""
    t = sans_accents(texte)
    res = []
    for motif, f in ((r"(\d+) minutes? (\d+) et (\d)\b", lambda m: [float(f"{m[1]}.{m[2]}")]),
                     (r"(\d+) (?:et|secondes?|litres?|degres?) (\d)\b(?! ?(?:pour|%|tours?|places?|virages?|secteurs?))",
                      lambda m: [float(f"{m[0]}.{m[1]}")]),
                     (r"(\d+) dixiemes?", lambda m: [int(m) / 10]),
                     (r"(\d+) centiemes?", lambda m: [int(m) / 100])):
        for m in re.findall(motif, t):
            res += f(m)
        t = re.sub(motif, " ", t)
    res += [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", t)]
    return res


def _chiffres_tableau(tableau):
    vus = set()
    for x in re.findall(r"\d+(?:[.,]\d+)?", tableau or ""):
        vus.add(float(x.replace(",", ".")))
    for m, sec in re.findall(r"(\d+):(\d+(?:\.\d+)?)", tableau or ""):
        vus.add(float(sec))
        vus.add(int(m) * 60 + float(sec))
    return vus


def chiffres_inventes(reponse, tableau):
    """Les nombres cités dans la réponse qu'on ne retrouve nulle part dans ce que l'IA a reçu (arrondis permis)."""
    connus = _chiffres_tableau(tableau)
    if not connus:
        return []
    absents = []
    for x in _chiffres_reponse(reponse):
        if x.is_integer() and x <= 3:
            continue  # « un », « deux tours », « trois places » : trop courants pour conclure
        if any(abs(x - c) <= max(0.051, 0.02 * abs(c)) or (x.is_integer() and abs(x - c) < 0.5) for c in connus):
            continue
        absents.append(x)
    return absents


def faute_inventes(reponse, tableau):
    inv = chiffres_inventes(reponse, tableau)
    if not inv:
        return []
    return [("chiffre_invente", min(30, 15 * len(inv)), "Chiffre introuvable dans la télémétrie reçue : "
             + ", ".join(f"{x:g}".replace(".", ",") for x in inv) + " (inventé ou recalculé).")]


def note_forme(fautes):
    return max(0, 100 - sum(p for _, p, _ in fautes))
