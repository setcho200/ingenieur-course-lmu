"""Écarts entre voitures, calculés avec leur position sur la piste.

Pourquoi ne pas prendre ceux du jeu : mTimeBehindLeader vaut souvent 0 pour une voiture à un tour ou
plus du leader. En GT3 c'est le cas de presque tout le monde, et tous les écarts tombaient à zéro.
Et compter les tours de retard sur le leader trompe aussi : quand une Hypercar passe entre deux GT3
qui se battent à 3 secondes, l'une a « un tour de retard » de plus que l'autre.

Conventions : écart > 0 = l'autre est DERRIÈRE moi ; tours < 0 = l'autre a des tours d'avance.
"""

CLASSES_A_ENERGIE = ("hyper", "gt3")   # règlement WEC : l'énergie virtuelle décide de leurs relais


def classe_a_energie(classe):
    """Hypercar et GT3 roulent à l'énergie virtuelle. LMU écrit « Hyper » et « GT3 »."""
    c = (classe or "").lower()
    return any(x in c for x in CLASSES_A_ENERGIE)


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
        if s < 0 and ref:
            s += ref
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
    s = secondes_entre(moi, lui) if d >= 0 else secondes_entre(lui, moi)
    return (None if s is None else s if d >= 0 else -s), 0


def recaler(lignes, longueur):
    """Course en vrai jeu : remplace les écarts au leader et à la voiture de devant par les nôtres."""
    if not lignes or not longueur or longueur <= 0:
        return
    leader = lignes[0]
    for l in lignes:
        l["progres_tours"] = l["tours"] + l["distance_tour_m"] / longueur
        # Au départ, une voiture encore derrière la ligne est « à la fin du tour 0 »
        if l["tours"] == 0 and leader["tours"] == 0 and l["distance_tour_m"] > 0.9 * longueur \
                and leader["distance_tour_m"] < 0.5 * longueur:
            l["progres_tours"] -= 1
    for i, l in enumerate(lignes):
        l["ecart_estime"] = True
        for autre, cle_s, cle_t in ((leader, "ecart_leader_s", "tours_derriere_leader"),
                                    (lignes[i - 1] if i else l, "ecart_devant_s", "tours_derriere_devant")):
            d = max(0.0, autre["progres_tours"] - l["progres_tours"])
            fraction = {**autre, "progres_tours": l["progres_tours"] + d % 1}
            s = secondes_entre(fraction, l) if autre is not l else 0.0
            l[cle_s], l[cle_t] = round(s or 0.0, 3), int(d)
