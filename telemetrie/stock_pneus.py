"""
Combien de pneus il reste à monter.

LMU limite les pneus d'un week-end de course. Le jeu donne le total sur sa page web locale /rest/garage/UIScreen/TireManagement,
champ tireInventory.maxAvailableTires, compté EN PNEUS et non en trains (vu dans le code d'un autre outil, irdashies, licence MIT ;
pas encore lu sur son PC : la page entière part donc dans l'enregistrement pour le vérifier). Il ne dit pas, à notre connaissance,
combien il en reste : on compte ceux qu'on voit monter, départ compris. Les pneus montés en qualification comptent dans le même
total d'après les notes du jeu (février 2025) : ils passent tout seuls de la qualification à la course si l'appli est restée
ouverte, et un nombre écrit à la main passe avant.

Les pneus pluie ne sont pas comptés : rien ne dit qu'ils sont dans le même total.
"""
import json

from .circuits import identifiant

FICHIER = "pneus.json"          # {circuit: {total, avant, voie_s...}} : ce que le pilote a donné, dans le dossier des réglages
# Ce qu'il peut donner pour un circuit : (de, à, ce que c'est). Une valeur donnée passe avant la mesure, jusqu'à ce qu'il l'efface.
LIMITES = {"total": (0, 200, "un nombre de pneus"), "avant": (0, 200, "un nombre de pneus"),
           "voie_s": (5, 180, "la voie des stands, en secondes,"), "pneus_s": (1, 120, "le changement de pneus, en secondes,"),
           "froid_s": (0.1, 30, "les pneus froids, en secondes,")}
HYPOTHESES = {"tour": (40, 600), "conso": (0.3, 40), "usure": (0, 1)}     # celles de la préparation, gardées ici pour le mode Course
TRAIN = 4
REMONTE_PCT = 4                # une roue dont la gomme remonte d'autant est neuve
NEUF_PCT = 99


def reglages(dossier):
    try:
        r = json.loads((dossier / FICHIER).read_text(encoding="utf-8"))
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def refuser(valeur):
    """Pourquoi ces valeurs ne peuvent pas être gardées, ou None."""
    nombre = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    for k, v in valeur.items():
        if k in ("hyp", "hypEau"):
            if not (isinstance(v, dict) and all(x in HYPOTHESES and nombre(n) and HYPOTHESES[x][0] <= n <= HYPOTHESES[x][1] for x, n in v.items())):
                return "Hypothèse illisible."
        elif k not in LIMITES:
            return "Donnée inconnue."
        elif v is not None:
            a, b, quoi = LIMITES[k]
            if not nombre(v) or not a <= v <= b or (k in ("total", "avant") and v != int(v)):
                return f"Écris {quoi} entre {a} et {b}.".replace(".1", ",1")
    return None


def regle(suivi):
    """Ce que le pilote a donné à la main pour le circuit où il roule."""
    tous = getattr(suivi, "pneus_regles", None)
    s = (getattr(suivi, "dernier", None) or {}).get("session") or {}
    return tous.get(identifiant(s.get("circuit"), s.get("longueur_circuit_m"))) or {} if isinstance(tous, dict) and tous else {}


def reporter(suivi, circuit, type_):
    """À l'ouverture d'une session : les pneus déjà montés en qualification sur ce circuit. Des essais libres repartent de zéro."""
    ancien = suivi.cle_session
    if not ancien or ancien[0] != circuit or not type_.startswith(("qualif", "échauffement", "course")):
        return 0
    return suivi.pneus_avant + (suivi.pneus_montes if ancien[1].startswith("qualif") and ancien[1] != type_ else 0)


def compter(suivi, tours, compose, usure):
    """À chaque lecture : les pneus slick montés dans cette session. usure : gomme restante des quatre roues."""
    if not usure or any(u is None for u in usure) or max(usure) <= 0:
        return
    pluie = compose == "pluie"
    avant = suivi._gomme_vue
    roule = bool(avant) and (avant[2] or tours > 0 or any(b < a for a, b in zip(avant[1], usure)))
    suivi._gomme_vue = (pluie, list(usure), roule)
    if not roule:
        # Premières lectures, avant d'avoir roulé : le jeu montre d'abord les pneus de la session d'avant, puis les vrais (course du
        # 30 décembre 2026). Le dernier train vu compte seul. Pris en route, les trains d'avant sont inconnus.
        suivi.pneus_montes, suivi.pneus_comptes = 0 if pluie else TRAIN, tours < 2
    elif not pluie and avant[0]:                 # retour en slicks : neufs s'ils n'ont pas roulé
        suivi.pneus_montes += sum(u >= NEUF_PCT for u in usure)
    elif not pluie:
        suivi.pneus_montes += sum(b > a + REMONTE_PCT for a, b in zip(avant[1], usure))


def stock(suivi):
    """{total, source ('jeu', 'toi' ou None), montes, avant, restants, trains, complet} ; restants et trains à None sans total.
    En essais, rien n'est décompté : le total est celui de la course."""
    e = suivi.dernier or {}
    s = e.get("session") or {}
    circuit = identifiant(s.get("circuit"), s.get("longueur_circuit_m"))
    r, jeu = suivi.pneus_regles.get(circuit) or {}, e.get("pneus_total")
    total, avant, course = r.get("total") or jeu, r.get("avant"), bool(s.get("est_course"))
    vus = getattr(suivi, "pneus_avant", 0) + (suivi.pneus_montes if str(s.get("type")).startswith("qualif") else 0)
    a_la_main, avant = avant is not None, vus if avant is None else avant
    montes = suivi.pneus_montes if course else 0
    restants = None if not total else max(0, total - avant - montes)
    return {"circuit": circuit, "total": total, "source": "toi" if r.get("total") else "jeu" if jeu else None, "jeu": jeu, "montes": montes,
            "avant": avant, "avant_source": "toi" if a_la_main else "compté" if vus else None, "restants": restants, "trains": None if restants is None else restants // TRAIN,
            "complet": suivi.pneus_comptes or not course, "course": course}


def lignes(s):
    """Pour le tableau de bord de l'IA."""
    if not s or s["total"] is None:
        return "nombre de pneus disponibles pour la course : inconnu (ni donné par le jeu, ni réglé par le pilote)"
    t = f"pneus slick : {s['total']} pour la course ({'donné par le jeu' if s['source'] == 'jeu' else 'réglé à la main par le pilote'})"
    if s["avant"]:
        t += f", {s['avant']} montés avant la course"
    if not s["course"]:
        return t + f", soit {s['restants'] // TRAIN} trains à monter, celui du départ compris"
    n, seuls = s["trains"], s["restants"] % TRAIN
    return (t + f", {s['montes']} montés depuis le départ{'' if s['complet'] else ' (compte incomplet : appli lancée en cours de course)'}, "
            f"il en reste {s['restants']} : {n} train{'s' if n > 1 else ''} complet{'s' if n > 1 else ''}"
            + (f" et {seuls} pneu{'s' if seuls > 1 else ''}" if seuls else ""))
