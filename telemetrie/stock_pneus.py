"""
Combien de pneus il reste à monter.

LMU limite les pneus d'un week-end de course. Le jeu donne le total sur sa page web locale /rest/garage/UIScreen/TireManagement,
champ tireInventory.maxAvailableTires, compté EN PNEUS et non en trains (vu dans le code d'un autre outil, irdashies, licence MIT ;
pas encore lu sur son PC : la page entière part donc dans l'enregistrement pour le vérifier). Il ne dit pas, à notre connaissance,
combien il en reste : on compte ceux qu'on voit monter, départ compris. Les pneus montés en qualification comptent dans le même
total d'après les notes du jeu (février 2025), mais on ne les voit pas depuis la course : le pilote les ajoute à la main.

Les pneus pluie ne sont pas comptés : rien ne dit qu'ils sont dans le même total.
"""
import json

from .circuits import identifiant

FICHIER = "pneus.json"          # {circuit: {total, avant}} : ce que le pilote a réglé, dans le dossier des réglages
TRAIN = 4
REMONTE_PCT = 4                # une roue dont la gomme remonte d'autant est neuve
NEUF_PCT = 99


def reglages(dossier):
    try:
        r = json.loads((dossier / FICHIER).read_text(encoding="utf-8"))
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def compter(suivi, tours, compose, usure):
    """À chaque lecture : les pneus slick montés dans cette session. usure : gomme restante des quatre roues."""
    if not usure or any(u is None for u in usure) or max(usure) <= 0:
        return
    pluie = compose == "pluie"
    avant, suivi._gomme_vue = suivi._gomme_vue, (pluie, list(usure))
    if avant is None:
        # pris en route : les trains d'avant sont inconnus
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
    total, avant, course = r.get("total") or jeu, r.get("avant") or 0, bool(s.get("est_course"))
    montes = suivi.pneus_montes if course else 0
    restants = None if not total else max(0, total - avant - montes)
    return {"circuit": circuit, "total": total, "source": "toi" if r.get("total") else "jeu" if jeu else None, "jeu": jeu, "montes": montes,
            "avant": avant, "restants": restants, "trains": None if restants is None else restants // TRAIN,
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
