"""Où ça passe : chaque dépassement en piste entre deux voitures de ma classe, et l'endroit où il s'est fait.

Le jeu donne l'ordre des voitures, pas l'endroit où il change. On note l'instant où une voiture passe devant l'autre, et on
ne garde le dépassement que s'il tient : repris aussitôt, il n'est pas réussi. Un arrêt, un jaune, un tête-à-queue ou le
paquet du premier tour ne disent rien de l'endroit où attaquer."""

TIENT_S = 15.0        # le dépassement doit tenir ce temps-là
COLLE_M = 200.0       # au-delà, ce n'est pas un duel : voiture téléportée ou retour des stands
STANDS_S = 20.0       # une voiture qui sort des stands n'a pas été attaquée
LENTE = 0.6           # la voiture dépassée roulait à moins de 60 % de l'autre : partie à la faute ou en panne


class Depassements:
    def __init__(self):
        self.faits = []          # dicts : et, tour, pos (m), devant, derriere (ids)
        self._ordre = None       # ids, de la première à la dernière
        self._attente = {}       # paire -> dépassement pas encore confirmé
        self._stands = {}        # id -> dernière fois vue aux stands

    def suivre(self, etat, et, longueur):
        s, moi = etat.get("session", {}), etat.get("joueur", {})
        if not s.get("est_course") or not longueur:
            return
        lignes = {l["_id"]: l for l in etat.get("classement", []) if l.get("classe") == moi.get("classe")}
        for i, l in lignes.items():
            if l.get("aux_stands") or l.get("au_garage"):
                self._stands[i] = et
        d = {i: l["tours"] * longueur + l["distance_tour_m"] for i, l in lignes.items()}
        ordre = sorted(d, key=lambda i: -d[i])
        dr = etat.get("drapeaux", {})
        gele = dr.get("full_course_yellow") or dr.get("drapeau_rouge")
        if self._ordre is not None and ordre != self._ordre and not gele:
            avant = {i: k for k, i in enumerate(self._ordre)}
            for k, a in enumerate(ordre):
                for b in ordre[k + 1:]:
                    if a in avant and b in avant and avant[a] > avant[b]:
                        self._echange(lignes[a], lignes[b], d[a] - d[b], et)
        self._ordre = ordre
        for paire, x in list(self._attente.items()):
            if not paire <= d.keys() or any(et - self._stands.get(i, -1e9) < 1 for i in paire):
                del self._attente[paire]             # l'une est rentrée : on ne saura pas
            elif et - x["et"] >= TIENT_S:
                self.faits.append(self._attente.pop(paire))

    def _echange(self, a, b, ecart, et):
        paire = frozenset((a["_id"], b["_id"]))
        if self._attente.pop(paire, None) is not None:       # repris aussitôt : personne n'est passé
            return
        if ecart > COLLE_M or b["tours"] < 1 or any(et - self._stands.get(i, -1e9) < STANDS_S for i in paire):
            return
        if (b.get("vitesse_kmh") or 0) < LENTE * (a.get("vitesse_kmh") or 0):
            return
        self._attente[paire] = {"et": et, "tour": a["tours"] + 1, "pos": round(a["distance_tour_m"]), "devant": a["_id"], "derriere": b["_id"]}


def carte(suivi, zones):
    """{"n": total, "p": [part du tour de chaque passage], "z": [nombre par morceau], "moi": [réussis, subis], "dit"} ou None.
    zones : face_a_face.morceaux()."""
    if not zones or not suivi.dernier["session"].get("est_course"):
        return None
    faits, moi = suivi.depassements.faits, suivi.dernier["joueur"]["_id"]
    par = [sum(a <= x["pos"] < b for x in faits) for a, b, *_ in zones]
    return {"n": len(faits), "p": [round(x["pos"] / suivi.longueur, 4) for x in faits[-150:]], "z": par,
            "moi": [sum(x["devant"] == moi for x in faits), sum(x["derriere"] == moi for x in faits)], "dit": phrase(zones, par)}


def phrase(zones, par):
    from .face_a_face import lieux
    n = sum(par)
    if not n:
        return "Aucun dépassement en piste pour l'instant."
    tri = sorted((i for i, x in enumerate(par) if x), key=lambda i: -par[i])[:2]
    if n < 5:
        return f"{n} dépassement{'s' if n > 1 else ''} seulement : trop peu pour dire où attaquer."
    if par[tri[0]] < 2:
        return "Ça passe un peu partout, aucun endroit ne ressort."
    tri = [i for i in tri if par[i] >= 2]
    return f"Ça passe surtout {lieux([zones[i] for i in tri])} : {sum(par[i] for i in tri)} dépassements sur {n}."
