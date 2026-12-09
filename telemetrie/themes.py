"""
La télémétrie RANGÉE PAR THÈME.

Au lieu d'un gros bloc, l'état de la course est découpé en paquets, comme les écrans d'un
ingénieur sur le muret : session et enjeux, piste et météo, rythme, carburant et stratégie,
pneus et freins, rivaux, voiture et dégâts, événements.

Chaque paquet a :
  - un texte (les lignes du tableau de bord de ce thème, déjà calculées par le suivi) ;
  - une SIGNATURE : quelques valeurs arrondies qui ne changent que si quelque chose
    d'important change (un tour de plus, une place perdue, la pluie qui monte...).

Deux usages :
  - l'analyse continue par Claude (ingenieur/veille.py) n'envoie que les paquets dont la
    signature a changé depuis la dernière fois : beaucoup moins de jetons ;
  - l'onglet Télémétrie de l'application (lecture permanente) : resume_affichage(suivi).
"""

# (clé, titre affiché, rubriques du tableau de bord - voir ingenieur/contexte.sections)
THEMES = (
    ("session", "Session et enjeux", ("session", "pilote")),
    ("piste_meteo", "Piste et météo", ("meteo",)),
    ("rythme", "Rythme, secteurs et virages", ("rythme", "moyennes", "vitesses", "secteurs", "virages")),
    ("carburant", "Carburant et stratégie", ("carburant", "strategie")),
    ("pneus", "Pneus et freins", ("pneus",)),
    ("rivaux", "Rivaux et trafic", ("rivaux",)),
    ("voiture", "Voiture et dégâts", ("degats", "voiture")),
    ("evenements", "Événements", ("evenements", "annonces")),
    ("analyse", "Analyse continue de l'ingénieur", ("analyse",)),
)
TITRES = {cle: titre for cle, titre, _ in THEMES}


def _r(x, pas):
    """Arrondi grossier pour les signatures (None reste None)."""
    return None if x is None else round(x / pas)


def signatures(suivi):
    """{thème: signature}. Une signature change seulement quand le thème change vraiment."""
    e = suivi.instantane()
    if not e.get("joueur"):
        return {}
    a = suivi.analyse()
    j, dr = e["joueur"], e.get("drapeaux", {})
    tours = j.get("tours_completes")
    mt, cb, st = a.get("meteo", {}), a.get("carburant", {}), a.get("strategie", {})
    pn, rv, dg = a.get("pneus", {}), a.get("rivaux", {}), e.get("degats", {})
    se = a.get("session", {})
    voisins = tuple((f.get("voiture"), f.get("position_classe"), bool(f.get("aux_stands")))
                    for f in rv.get("classe", []))
    return {
        "session": (se.get("categorie"), se.get("phase"), dr.get("full_course_yellow"), dr.get("drapeau_rouge"),
                    tuple(k for k, v in dr.get("jaunes_par_secteur", {}).items() if v), j.get("position_classe"),
                    j.get("aux_stands"), j.get("penalites"), _r(se.get("temps_restant_s"), 900)),
        "piste_meteo": (_r(mt.get("pluie_pct"), 5), _r(mt.get("humidite_piste_moy_pct"), 2),
                        _r(mt.get("temp_piste_c"), 3), mt.get("pneus_pluie_conseilles"), mt.get("compose_monte"),
                        _r(mt.get("risque_pluie_max_pct"), 10)),
        "rythme": (tours, a.get("rythme", {}).get("meilleur")),
        "carburant": (tours, _r(cb.get("tours_restants"), 1), st.get("arrets_necessaires")),
        "pneus": (tours, pn.get("compose"),
                  tuple(bool(x.get("creve")) or abs(x.get("ecart_optimum") or 0) >= 8
                        for x in pn.get("roues", {}).values())),
        "rivaux": (tours, voisins),
        "voiture": (tuple(sorted(dg.get("carrosserie", {}).items())), _r(dg.get("aero_degats_pct"), 5),
                    tuple(dg.get("crevaisons", [])), dg.get("surchauffe_moteur"), dg.get("dernier_choc_temps_s")),
        "evenements": (len(a.get("evenements") or []), (a.get("evenements") or [{}])[-1].get("texte")),
        "analyse": len(a.get("notes_veille") or []),
    }


def paquets(suivi, themes=None):
    """{thème: texte} pour les thèmes demandés (tous par défaut). Vide si pas en piste."""
    from ingenieur.contexte import sections
    e = suivi.instantane()
    if not e.get("joueur"):
        return {}
    R = sections(suivi)
    res = {}
    for cle, _, rubriques in THEMES:
        if themes is not None and cle not in themes:
            continue
        textes = [txt for rub, txt in R.textes if rub in rubriques]
        manques = [txt for rub, txt in R.manques if rub in rubriques]
        if manques:
            textes.append("Non disponible : " + " ; ".join(manques) + ".")
        if textes:
            res[cle] = "\n".join(textes)
    return res


def _alertes(suivi):
    """Thèmes à mettre en évidence dans l'affichage (danger ou action à faire)."""
    e = suivi.instantane()
    a = suivi.analyse()
    dr, dg = e.get("drapeaux", {}), e.get("degats", {})
    mt, cb = a.get("meteo", {}), a.get("carburant", {})
    res = set()
    if dr.get("full_course_yellow") or dr.get("drapeau_rouge") or any(dr.get("jaunes_par_secteur", {}).values()) \
            or e.get("joueur", {}).get("penalites"):
        res.add("session")
    if mt.get("avis_pneus"):
        res.add("piste_meteo")
    if cb.get("tours_restants") is not None and cb["tours_restants"] < 2.5:
        res.add("carburant")
    if dg.get("crevaisons") or any(x.get("creve") or abs(x.get("ecart_optimum") or 0) >= 15
                                   for x in a.get("pneus", {}).get("roues", {}).values()):
        res.add("pneus")
    if dg.get("surchauffe_moteur") or any(n >= 2 for n in dg.get("carrosserie", {}).values()) \
            or (dg.get("aero_degats_pct") or 0) >= 10:
        res.add("voiture")
    return res


def resume_affichage(suivi):
    """Pour l'onglet Télémétrie (lecture permanente, à appeler 1 à 2 fois par seconde).

    Renvoie une liste ordonnée de {"theme", "titre", "lignes": [str], "alerte": bool}.
    """
    e = suivi.instantane()
    if not e.get("joueur"):
        message = getattr(suivi, "erreur", None) or e.get("message") or "En attente de la télémétrie (va en piste)."
        return [{"theme": "session", "titre": TITRES["session"], "lignes": [message], "alerte": False}]
    textes = paquets(suivi)
    alertes = _alertes(suivi)
    return [{"theme": cle, "titre": titre, "lignes": textes[cle].split("\n"), "alerte": cle in alertes}
            for cle, titre, _ in THEMES if cle in textes]


class Changements:
    """Retient la dernière signature envoyée de chaque thème, pour n'envoyer que les nouveautés."""

    def __init__(self):
        self.envoyees = {}

    def nouveaux(self, suivi, themes=None):
        """Les thèmes (parmi `themes`) dont la signature a changé depuis le dernier marquer()."""
        sig = signatures(suivi)
        return [t for t in sig if (themes is None or t in themes) and sig[t] != self.envoyees.get(t)], sig

    def marquer(self, sig, themes):
        for t in themes:
            if t in sig:
                self.envoyees[t] = sig[t]
