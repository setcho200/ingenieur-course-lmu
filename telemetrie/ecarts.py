"""Écarts entre voitures, calculés avec leur position sur la piste.

Pourquoi ne pas prendre ceux du jeu : mTimeBehindLeader vaut souvent 0 pour une voiture à un tour ou
plus du leader. En GT3 c'est le cas de presque tout le monde, et tous les écarts tombaient à zéro.
Et compter les tours de retard sur le leader trompe aussi : quand une Hypercar passe entre deux GT3
qui se battent à 3 secondes, l'une a « un tour de retard » de plus que l'autre.

Conventions : écart > 0 = l'autre est DERRIÈRE moi ; tours < 0 = l'autre a des tours d'avance.
"""

from bisect import bisect_left

CLASSES_A_ENERGIE = ("hyper", "gt3")   # règlement WEC : l'énergie virtuelle décide de leurs relais


def classe_a_energie(classe):
    """Hypercar et GT3 roulent à l'énergie virtuelle. LMU écrit « Hyper » et « GT3 »."""
    c = (classe or "").lower()
    return any(x in c for x in CLASSES_A_ENERGIE)


class Passages:
    """L'heure de passage de chaque voiture à chaque endroit du circuit.

    L'écart en secondes, c'est le temps écoulé depuis que la voiture de devant était là où est celle de derrière. Le premier
    essai en course (30 décembre) l'a montré : déduit des seuls chronos du tour, il se trompait de 1 à 14 s."""

    PAS = 0.001            # une note par millième de tour
    SAUT = 0.2             # voiture replacée, ou lecture coupée : on repart de zéro
    RECULS = 10            # le compteur de tours et la distance changent parfois à une lecture d'écart
    GARDE = 3000           # environ trois tours

    def __init__(self):
        self._voitures = {}        # id -> [progrès], [temps], reculs de suite
        self._et = None

    def noter(self, lignes, et):
        if self._et is not None and et < self._et:
            self._voitures = {}
        self._et = et
        for l in lignes:
            p, v = l["progres_tours"], self._voitures.setdefault(l["_id"], [[], [], 0])
            if v[0]:
                d = p - v[0][-1]
                if d < self.PAS:
                    v[2] = v[2] + 1 if d < -self.PAS else 0
                    if v[2] < self.RECULS:
                        continue
                if abs(d) >= self.SAUT or v[2]:
                    v[0], v[1] = [], []
            v[2] = 0
            v[0].append(p)
            v[1].append(et)
            if len(v[0]) > self.GARDE:
                del v[0][:self.GARDE // 3], v[1][:self.GARDE // 3]

    def depuis(self, l, progres):
        """Secondes écoulées depuis que cette voiture était à cet endroit, ou None si on ne l'y a pas vue."""
        ps, ts, _ = self._voitures.get(l["_id"], ((), (), 0))
        if not ps or progres < ps[0]:
            return None
        i = bisect_left(ps, progres)
        if i == len(ps):           # elle y arrive à l'instant
            return 0.0 if progres - ps[-1] < 2 * self.PAS else None
        if i == 0:
            return self._et - ts[0]
        part = (progres - ps[i - 1]) / (ps[i] - ps[i - 1])
        return self._et - (ts[i - 1] + part * (ts[i] - ts[i - 1]))


def _temps_ref(*lignes):
    for cle in ("dernier_tour_s", "meilleur_tour_s", "tour_estime_s"):
        for l in lignes:
            if l.get(cle):
                return l[cle]
    return None


def secondes_entre(devant, derriere):
    """Secondes entre deux voitures séparées de moins d'un tour, ou None."""
    d = devant["progres_tours"] - derriere["progres_tours"]
    if d < 0:
        return None
    ref = _temps_ref(derriere, devant)
    a, b = devant.get("temps_dans_tour_s"), derriere.get("temps_dans_tour_s")
    s = None
    if a and b and a > 0 and b > 0:
        s = a - b
        if s < 0 and ref:      # celle de devant a déjà recoupé la ligne : c'est SON dernier tour qui manque
            s += _temps_ref(devant, derriere)
    if ref and (s is None or s < 0 or abs(s - d * ref) > 0.25 * ref):
        s = d * ref   # chrono du tour absent ou incohérent : distance au rythme moyen
    return s if s is not None and s >= 0 else None


def ecart(moi, lui):
    """(secondes ou None, tours) de `lui` par rapport à `moi`."""
    tm, tl = moi.get("tours_derriere_leader") or 0, lui.get("tours_derriere_leader") or 0
    connu = moi.get("ecart_leader_s") is not None and lui.get("ecart_leader_s") is not None
    if tm == tl and connu and not moi.get("ecart_estime") and not lui.get("ecart_estime"):
        return lui["ecart_leader_s"] - moi["ecart_leader_s"], 0
    if moi.get("progres_tours") is None or lui.get("progres_tours") is None:
        return (None, tl - tm) if tl != tm else (None, 0)
    d = moi["progres_tours"] - lui["progres_tours"]
    if abs(d) >= 1:
        return None, int(d)
    if moi.get("est_joueur") and lui.get("ecart_joueur_s") is not None:
        return lui["ecart_joueur_s"], 0
    if lui.get("est_joueur") and moi.get("ecart_joueur_s") is not None:
        return -moi["ecart_joueur_s"], 0
    s = secondes_entre(moi, lui) if d >= 0 else secondes_entre(lui, moi)
    return (None if s is None else s if d >= 0 else -s), 0


def recaler(lignes, longueur, passages=None, et=None):
    """Course en vrai jeu : remplace les écarts au leader et à la voiture de devant par les nôtres.
    passages : les heures de passage vues jusqu'ici. Sans elles, l'écart est déduit des chronos du tour, moins juste."""
    if not lignes or not longueur or longueur <= 0:
        return
    leader = lignes[0]
    for l in lignes:
        l["progres_tours"] = l["tours"] + l["distance_tour_m"] / longueur
        # Au départ, une voiture encore derrière la ligne est « à la fin du tour 0 »
        if l["tours"] == 0 and leader["tours"] == 0 and l["distance_tour_m"] > 0.9 * longueur \
                and leader["distance_tour_m"] < 0.5 * longueur:
            l["progres_tours"] -= 1
    if passages is not None and et is not None:
        passages.noter(lignes, et)

    def secondes(devant, l):
        """Entre deux voitures, tours entiers retirés."""
        d = devant["progres_tours"] - l["progres_tours"]
        if passages is not None and et is not None and d >= 0:
            s = passages.depuis(devant, l["progres_tours"] + int(d))
            if s is not None:
                return s
        return secondes_entre({**devant, "progres_tours": l["progres_tours"] + max(0.0, d) % 1}, l)

    moi = next((l for l in lignes if l.get("est_joueur")), None)
    for i, l in enumerate(lignes):
        l["ecart_estime"] = True
        l["ecart_leader_jeu_s"] = l.get("ecart_leader_s")      # gardé pour le comparer un jour au nôtre
        for autre, cle_s, cle_t in ((leader, "ecart_leader_s", "tours_derriere_leader"),
                                    (lignes[i - 1] if i else l, "ecart_devant_s", "tours_derriere_devant")):
            s = secondes(autre, l) if autre is not l else 0.0
            l[cle_s], l[cle_t] = round(s or 0.0, 3), int(max(0.0, autre["progres_tours"] - l["progres_tours"]))
        if moi is not None and l is not moi:
            d = moi["progres_tours"] - l["progres_tours"]
            s = None if abs(d) >= 1 else secondes(moi, l) if d >= 0 else secondes(l, moi)
            l["ecart_joueur_s"] = None if s is None else round(s if d >= 0 else -s, 3)
