"""Ce que prépare un rival : les indices qu'on donne à l'IA, et le carnet qui note si elle a vu juste.

Le jeu montre l'énergie, les pneus et les arrêts d'un rival, jamais son intention. Le calcul range les indices ; l'IA les
croise et parie. Chaque pari se vérifie tout seul quelques tours plus tard, avec une règle écrite ici, pas avec son avis."""

from statistics import median

from . import arrets, face_a_face
from .muret import conso_voiture

VERIF_TOURS = 3          # un pari sur le rythme se juge sur les trois tours suivants
NET = 0.002              # 0,2 % : 0,2 s sur un tour de 1:35
LENT = 1.04
TITRES = {
    "economise": "Elle économise pour s'arrêter plus tard",
    "arret": "Elle s'arrête dans les 3 tours",
    "attaque": "Elle va accélérer",
    "baisse": "Elle va perdre du rythme",
    "garde": "Elle gardera ses pneus à l'arrêt",
    "normal": "Elle suit son plan",
}
REGLES = {
    "economise": "elle s'arrêtera plus tard que le tour prévu",
    "arret": "elle rentrera aux stands dans les 3 tours",
    "attaque": "ses 3 prochains tours seront plus rapides que ses 3 derniers, plus que le reste de la classe",
    "baisse": "ses 3 prochains tours seront plus lents que ses 3 derniers, plus que le reste de la classe",
    "garde": "elle ne changera pas ses pneus à son prochain arrêt",
    "normal": "rien de spécial, elle suit son plan",
}


def _s(x, n=1):
    return f"{x:.{n}f}".replace(".", ",")


def chrono(s):
    """95.42 → « 1:35,4 », comme à l'écran : l'IA recopie ce qu'elle lit."""
    d = round(s * 10)
    return f"{d // 600}:{d % 600 // 10:02d},{d % 10}"


def _propres(v, apres=-1e12, avant=1e12):
    t = [x for x in v.tours if x.get("temps") and not x["stands"] and x["num"] > 1 and apres < (x.get("fin_et") or 0) <= avant]
    m = median(x["temps"] for x in t) * LENT if t else 0
    return [x["temps"] for x in t if x["temps"] <= m]


def _classe(suivi, v):
    return [x for x in suivi.voitures.values() if x is not v and x.classe == v.classe]


def _evolution(v, et, debut, fin=1e12):
    """Rythme après « et » comparé au rythme juste avant, en part du temps au tour. None s'il manque des tours."""
    a, b = _propres(v, debut, et)[-VERIF_TOURS:], _propres(v, et, fin)[:VERIF_TOURS]
    return median(b) / median(a) - 1 if len(a) >= 2 and len(b) >= 2 else None


def codes(suivi, v, prevu):
    """Les paris permis pour cette voiture : seulement ceux qu'on saura vérifier et qui ne sont pas joués d'avance."""
    if not suivi.dernier["session"].get("est_course"):
        return ["attaque", "baisse", "normal"]
    tours = v.tours_vus
    res = []
    if prevu.get("tour"):
        if prevu["tour"] - tours >= 2:
            res.append("economise")
        if (prevu.get("tard") or prevu["tour"]) - tours > VERIF_TOURS + 1:
            res.append("arret")
        res.append("garde")
    return [*res, "attaque", "baisse", "normal"]


def indices(suivi, l, prevu, ecart=None):
    """Les faits mesurés sur ce rival, une phrase chacun. L'IA ne reçoit rien d'autre, et ne doit rien citer d'autre."""
    v = suivi.voitures[l["_id"]]
    res = [f"P{l['position_classe']}, {v.voiture}, {v.tours_vus} tours faits"
           + (f", {_s(abs(ecart))} s {'derrière' if ecart > 0 else 'devant'} le pilote" if ecart is not None else "")]
    P = _propres(v)
    if len(P) >= 6:
        a, b = median(P[-6:-3]), median(P[-3:])
        eux = [median(q[-3:]) / median(q[-6:-3]) - 1 for q in (_propres(x) for x in _classe(suivi, v)) if len(q) >= 6]
        res.append(f"rythme : {chrono(b)} sur ses 3 derniers tours, {chrono(a)} sur les 3 d'avant ({b - a:+.2f} s".replace(".", ",")
                   + (f" ; le reste de la classe {median(eux) * a:+.2f} s)".replace(".", ",") if len(eux) >= 3 else ")"))
    elif P:
        res.append(f"rythme : {chrono(median(P))} sur ses {len(P)} tours propres")
    e = suivi.dernier["session"].get("est_course")
    cle, reste, nom = ("conso_ve", l.get("energie_virtuelle_pct"), "énergie")
    if not any(c.get(cle) for c in v.conso):
        cle, reste, nom = "conso_pct", l.get("carburant_pct"), "essence"
    C = [c[cle] for c in v.conso if c.get(cle)]
    if len(C) >= 6:
        x, y = median(C[-3:]), median(C[:-3][-8:])
        res.append(f"{nom} : {_s(x, 2)} % par tour sur ses 3 derniers tours, {_s(y, 2)} % avant ({(x / y - 1) * 100:+.0f} %)")
    moyenne = conso_voiture(v).get(cle)
    if reste is not None and moyenne:
        res.append(f"il lui reste {_s(reste)} % d'{nom}, soit {_s(reste / moyenne)} tours")
    if e:
        reels = [a for a in v.arrets_mesures if not a.get("garage") and a["duree_arret_s"] > 0]
        res.append("arrêts : aucun pour l'instant" if not reels else "arrêts : " + ", ".join(
            f"tour {a.get('rentree', a['tour'] + 1)} ({round(a['duree_arret_s'])} s, pneus "
            + {True: "changés", False: "gardés", None: "inconnus"}[arrets.pneus_changes(a)[0]] + ")" for a in reels[-3:]))
        if prevu.get("tour"):
            res.append(f"prochain arrêt prévu par le calcul : tour {prevu['tour']}, entre {prevu['tot']} et {prevu['tard']}")
        elif prevu.get("restants") == 0:
            res.append("elle peut aller au bout sans arrêt")
    if v.tour_pneus_neufs is not None:
        u = l.get("usure_pneus_pct")
        res.append(f"pneus de {v.tours_vus - v.tour_pneus_neufs} tours" + (f", {round(sum(u) / len(u))} % de gomme" if u and v.usure_vue else ""))
    vm = [t["vmax"] for t in v.tours if t.get("vmax") and not t["stands"]]
    if len(vm) >= 6:
        res.append(f"vitesse de pointe : {round(median(vm[-3:]))} km/h sur 3 tours, {round(median(vm[:-3][-6:]))} avant")
    z = face_a_face.contre_soi(suivi, v)
    if z:
        res.append("par rapport à ses tours d'avant, elle " + " ; ".join(
            f"{'gagne' if g > 0 else 'perd'} {_s(abs(g), 2)} s {face_a_face.lieux([x])}" for g, x in z[:3]))
    if l.get("degats_carrosserie"):
        res.append("carrosserie abîmée")
    if l.get("penalites"):
        res.append(f"{l['penalites']} pénalité(s) à purger")
    if l.get("aux_stands"):
        res.append("elle est aux stands en ce moment")
    return res


class Carnet:
    """Les lectures de l'IA et le compte des paris justes et faux. Il vit avec la session."""

    def __init__(self):
        self.lectures = {}      # id -> {"tour", "et", "h": [[code, chance %, indice]]}
        self.paris = []         # dicts : id, num, code, pct, et, tour, prevu, etat (None, True, False)

    def noter(self, suivi, id_, hypotheses, prevu):
        """hypotheses : [(code, pct, indice)], la plus probable d'abord. Seule la première est un pari."""
        v = suivi.voitures[id_]
        self.lectures[id_] = {"tour": v.tours_vus, "et": suivi.dernier_et, "h": [list(h) for h in hypotheses]}
        code, pct, _ = hypotheses[0]
        if code == "normal" or any(p["id"] == id_ and p["code"] == code and p["etat"] is None for p in self.paris):
            return          # « rien de spécial » gonflerait le score ; un pari déjà en cours ne compte pas deux fois
        self.paris.append({"id": id_, "code": code, "pct": pct, "et": suivi.dernier_et, "tour": v.tours_vus,
                           "arrets": len(v.arrets_mesures), "prevu": prevu.get("tour"), "etat": None})

    def verifier(self, suivi):
        for p in list(self.paris):
            if p["etat"] is None:
                v = suivi.voitures.get(p["id"])
                r = "annulé" if v is None or suivi.drapeau_a_damier else self._juger(suivi, v, p)
                if r == "annulé":
                    self.paris.remove(p)
                else:
                    p["etat"] = r

    def _juger(self, suivi, v, p):
        """True, False, None (trop tôt) ou « annulé » (on ne pourra jamais savoir)."""
        arret = next((a for a in v.arrets_mesures[p["arrets"]:] if not a.get("garage") and a["duree_arret_s"] > 0), None)
        rentree = arret and arret.get("rentree", arret["tour"] + 1)
        if p["code"] == "economise":
            return rentree > p["prevu"] if arret else True if v.tours_vus > p["prevu"] and not v.aux_stands else None
        if p["code"] == "arret":
            return rentree <= p["tour"] + VERIF_TOURS + 1 if arret else False if v.tours_vus > p["tour"] + VERIF_TOURS and not v.aux_stands else None
        if p["code"] == "garde":
            if not arret:
                return None
            change = arrets.pneus_changes(arret)[0]
            return "annulé" if change is None else not change
        if arret or v.aux_stands:
            return "annulé"             # il s'est arrêté avant la fin des trois tours : son rythme ne dit plus rien
        apres = [t for t in v.tours if (t.get("fin_et") or 0) > p["et"] and t.get("temps") and not t["stands"]]
        if v.tours_vus < p["tour"] + VERIF_TOURS + 1 or len(apres) < VERIF_TOURS:
            return "annulé" if v.tours_vus > p["tour"] + VERIF_TOURS + 3 else None
        apres = apres[1:]               # le tour en cours au moment du pari était déjà commencé
        fin = v.tours[-1]["fin_et"]
        debut = p["et"] - 6 * apres[0]["temps"]
        lui = _evolution(v, p["et"], debut, fin)
        eux = [x for x in (_evolution(y, p["et"], debut, fin) for y in _classe(suivi, v)) if x is not None]
        if lui is None:
            return "annulé"
        lui -= median(eux) if len(eux) >= 3 else 0
        return lui < -NET if p["code"] == "attaque" else lui > NET

    def score(self):
        return [sum(p["etat"] is True for p in self.paris), sum(p["etat"] is False for p in self.paris), sum(p["etat"] is None for p in self.paris)]

    def pour_ecran(self):
        return {"v": {str(i): {"tour": x["tour"], "h": [[c, TITRES[c], n, t] for c, n, t in x["h"]]} for i, x in self.lectures.items()},
                "score": self.score()}
