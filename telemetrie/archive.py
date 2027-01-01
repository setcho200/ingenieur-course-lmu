"""Ce qu'on garde d'une session pour la revoir ou préparer la suivante : un fichier par session, dossier « courses ».

- chaque tour du pilote (temps, secteurs, énergie, pneus, qui conduisait, écart avec chaque voiture de la classe,
  heure de passage tout au long du tour) ;
- les arrêts mesurés, le tracé du circuit, la courbe de vitesse du meilleur tour de chaque relais.

Le fichier est réécrit à chaque tour, en entier et d'un coup : une coupure de courant ne perd qu'un tour.
"""

import json
import os

from telemetrie import ecarts, plan_course, tours
from telemetrie.memoire_longue import mouille, tour_mouille  # noqa: F401  (relus par le suivi et les tableaux)

DOSSIER = "courses"
PASSAGES = 150        # points de passage gardés par tour, pour retrouver le temps perdu virage par virage
POINTS = 400          # points gardés par tour pour le tracé et les courbes de vitesse
TROU_MAX = 0.05       # part du tour sans mesure au-delà de laquelle un tour ne sert pas de modèle


def reechantillonner(points, longueur, n=POINTS):
    """[(distance, a, b...)] -> n valeurs à distances régulières, ou None si le tour n'est pas complet."""
    p = []
    for x in points:
        if None not in x and (not p or x[0] > p[-1][0]):
            p.append(x)
    if len(p) < 50 or longueur <= 0 or p[0][0] > TROU_MAX * longueur or p[-1][0] < (1 - TROU_MAX) * longueur:
        return None
    if max(b[0] - a[0] for a, b in zip(p, p[1:])) > TROU_MAX * longueur:
        return None
    res, i = [], 0
    for k in range(n):
        d = k * longueur / n
        while i < len(p) - 2 and p[i + 1][0] < d:
            i += 1
        a, b = p[i], p[i + 1]
        f = min(1.0, max(0.0, (d - a[0]) / (b[0] - a[0])))
        res.append([round(u + f * (v - u), 1) for u, v in zip(a[1:], b[1:])])
    return res


def courbe(num, temps, points, longueur, eau=False):
    """{tour, temps, v : vitesses à distances régulières, mouille}, ou None si le tour n'a pas été vu en entier."""
    v = reechantillonner(points, longueur)
    return {"tour": num, "temps": temps, "v": [x[0] for x in v], "mouille": eau} if v and temps else None


def comparaison(suivi):
    """Mon dernier tour, et ce à quoi on le compare : mon meilleur autre tour, et le meilleur tour de chaque voiture
    de ma classe, faits sur la même piste : sec avec sec, pluie avec pluie. None tant que je n'ai pas fait un tour complet hors des stands."""
    d = suivi.courbe_derniere
    if d is None:
        return None
    e = suivi.dernier
    lignes = sorted((l for l in e.get("classement", []) if l.get("classe") == e["joueur"].get("classe") and not l.get("est_joueur")),
                    key=lambda l: l.get("position_classe") or 999)
    rivaux = [{**v.meilleures_courbes[d["mouille"]], "nom": v.voiture, "place": l.get("position_classe")} for l in lignes
              if (v := suivi.voitures.get(l["_id"])) and d["mouille"] in v.meilleures_courbes]    # il choisit la voiture à l'écran
    return {"dernier": d, "meilleur": next((c for c in suivi.mes_meilleures if c["tour"] != d["tour"] and c["mouille"] == d["mouille"]), None),
            "rivaux": rivaux}


def _combler(cp, trou_max=3):
    """Un passage raté (le jeu a sauté une lecture) se déduit de ses voisins. Un vrai trou rend le tour inutilisable."""
    if not cp or len(cp) < 3:
        return None
    cp, vu = list(cp), 0
    if cp[0] is None:   # la ligne tombe entre deux repères : on prolonge depuis les deux suivants
        if cp[1] is None or cp[2] is None:
            return None
        cp[0] = 2 * cp[1] - cp[2]
    for i in range(1, len(cp)):
        if cp[i] is None:
            continue
        if i - vu - 1 > trou_max:
            return None
        for k in range(vu + 1, i):
            cp[k] = cp[vu] + (cp[i] - cp[vu]) * (k - vu) / (i - vu)
        vu = i
    return cp if len(cp) - 1 - vu <= 2 else None


def passages(cp, n=PASSAGES):
    """Temps depuis le début du tour à n endroits régulièrement espacés. On garde ça plutôt que le temps de chaque
    virage : leurs limites bougent quand le suivi affine la carte, et les tours ne seraient plus comparables."""
    cp = _combler(cp)
    if cp is None:
        return None
    res = []
    for k in range(n):
        i = k * (len(cp) - 1) / (n - 1)
        a, b = cp[int(i)], cp[min(int(i) + 1, len(cp) - 1)]
        res.append(None if a is None or b is None else round(a + (i % 1) * (b - a) - cp[0], 2))
    return res


def temps_entre(p, debut, fin):
    """Temps passé entre deux endroits du tour (fractions de 0 à 1), d'après passages()."""
    t = []
    for f in (debut, fin):
        i = min(1.0, max(0.0, f)) * (len(p) - 1)
        a, b = p[int(i)], p[min(int(i) + 1, len(p) - 1)]
        if a is None or b is None:
            return None
        t.append(a + (i % 1) * (b - a))
    return t[1] - t[0]


def ecarts_classe(etat):
    """{id: secondes} avec les voitures de ma classe, au passage de la ligne. Positif = derrière moi."""
    lignes = etat.get("classement") or []
    moi = next((l for l in lignes if l.get("est_joueur")), None)
    if moi is None:
        return {}
    ref, res = moi.get("dernier_tour_s") or moi.get("meilleur_tour_s"), {}
    for l in lignes:
        if l is moi or l.get("classe") != moi.get("classe"):
            continue
        s, _ = ecarts.ecart(moi, l)
        if s is None and ref and moi.get("progres_tours") is not None and l.get("progres_tours") is not None:
            s = (moi["progres_tours"] - l["progres_tours"]) * ref   # un tour d'écart ou plus : au rythme moyen
        if s is not None:
            res[str(l["_id"])] = round(s, 1)
    return res


def contenu(suivi):
    """Tout ce qu'on garde de la session en cours (dict prêt pour le fichier)."""
    e = suivi.dernier
    s, j = e["session"], e["joueur"]
    moi = suivi.voitures.get(j["_id"])
    lignes = [l for l in e.get("classement", []) if l.get("classe") == j.get("classe")]
    try:
        cout = plan_course.cout_arret(suivi, avec_main=False)
    except Exception:   # rien de mesuré : l'écran dira « n.c. »
        cout = None
    return {
        "v": 1, "debut": suivi.debut_reel, "circuit": s.get("circuit"), "type": s.get("type"),
        "est_course": bool(s.get("est_course")), "simulation": bool(e.get("simulation")),
        "longueur_m": suivi.longueur, "ecoule_s": s.get("temps_ecoule_s"), "restant_s": s.get("temps_restant_s"),
        "heure_du_jour": suivi.heure_fiable(), "vu_depuis_s": suivi.debut_et,
        "terminee": bool(suivi.drapeau_a_damier), "voiture": j.get("voiture"), "classe": j.get("classe"),
        "id": str(j["_id"]), "position_classe": j.get("position_classe"), "position_depart": suivi.position_depart,
        "tours": [{k: v for k, v in t.items() if not k.startswith("_")} for t in suivi.tours_joueur if t.get("temps")],
        "arrets": list(moi.arrets_mesures) if moi else [], "cout_arret": cout,
        "voitures": {str(l["_id"]): {"nom": l.get("voiture"), "position": l.get("position_classe")} for l in lignes},
        "pneus_total": e.get("pneus_total"), "pneus_inventaire": e.get("pneus_inventaire"), "pneus_montes": suivi.pneus_montes,
        "capacite_l": (e.get("carburant") or {}).get("capacite_l"),
        "virages": [{"nom": suivi.nom_virage(i + 1), "d": round(z[2]), "debut": round(z[0]), "fin": round(z[1])} for i, z in enumerate(suivi.zones)],
        "numeros": suivi.carte.numeros() if suivi.carte else [],
        "bornes_secteurs": list(suivi.carte.bornes_secteurs) if suivi.carte else [None, None],
        "trace": suivi.plan_circuit, "vitesses": suivi.vitesses_relais, "courbes": suivi.courbes_tours, "comparaison": comparaison(suivi),
    }


def enregistrer(suivi, dossier):
    """Écrit la session dans dossier/courses. Renvoie le chemin."""
    dossier.mkdir(parents=True, exist_ok=True)
    c = contenu(suivi)
    nom = f"{c['debut'].replace(':', 'h').replace(' ', '_')}_{c['circuit']}_{c['type']}".replace(" ", "_")
    chemin = dossier / ("".join(x for x in nom if x.isalnum() or x in "_-") + ".json")
    provisoire = chemin.with_suffix(".tmp")
    provisoire.write_text(json.dumps(c, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(provisoire, chemin)
    return chemin


def lire(chemin):
    """Le contenu d'un fichier, ou None s'il est abîmé ou d'un autre format."""
    try:
        c = json.loads(chemin.read_text(encoding="utf-8"))
        return c if c.get("v") == 1 and isinstance(c.get("tours"), list) else None
    except (OSError, ValueError, AttributeError):
        return None


def chauffes(dossier, etat, n=8):
    """Ce que les dernières sessions sur ce circuit, avec cette voiture, disent des pneus froids : {"sec": ..., "pluie": ...}."""
    s, j, sessions = etat.get("session") or {}, etat.get("joueur") or {}, []
    circuit = "".join(x for x in str(s.get("circuit")).replace(" ", "_") if x.isalnum() or x in "_-")
    for chemin in sorted(dossier.glob(f"*_{circuit}_*.json"), reverse=True) if dossier.is_dir() else []:
        c = lire(chemin)
        if c and str(c.get("voiture")).split("#")[0] == str(j.get("voiture")).split("#")[0] and bool(c.get("simulation")) == bool(etat.get("simulation")):
            sessions.append(c["tours"])
            if len(sessions) >= n:
                break
    return tours.par_piste(sessions) if sessions else {}


class Archives:
    """Les sessions enregistrées, de la plus récente à la plus ancienne. Un fichier n'est relu que s'il a changé."""

    def __init__(self, dossier, simulees=True):
        self.dossier, self.simulees = dossier, simulees     # l'appli ne montre plus les fausses courses roulées avant la 0.13.7
        self._lues = {}   # nom -> (date du fichier, contenu)

    def version(self):
        """Change dès qu'un tour est rangé : la page relit alors les essais."""
        try:
            return max((f"{x.stat().st_mtime_ns}" for x in self.dossier.glob("*.json")), default="")
        except OSError:                 # un fichier vient d'être remplacé : on relira dans 2 s
            return ""

    def toutes(self):
        res = []
        for chemin in sorted(self.dossier.glob("*.json"), reverse=True) if self.dossier.is_dir() else []:
            try:
                date = chemin.stat().st_mtime_ns
            except OSError:
                continue
            if self._lues.get(chemin.stem, (None,))[0] != date:
                self._lues[chemin.stem] = (date, lire(chemin))
            c = self._lues[chemin.stem][1]
            if c and (self.simulees or not c.get("simulation")):
                res.append((chemin.stem, c))
        return res

