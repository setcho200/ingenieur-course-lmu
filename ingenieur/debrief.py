"""Débrief de relais ou de session, calculé en local (zéro jeton) et dit par l'ingénieur.

Idées reprises de LMU Engineer (débrief de session), Track Titan (une seule cause à la fois, chiffrée
en dixièmes) et Coach Dave Delta (tour théorique, où se perd le temps) :
- tour théorique (somme des meilleurs secteurs) contre meilleur tour et moyenne ;
- régularité (écart type des tours propres) ;
- les 3 virages où le pilote perd le plus, en moyenne sur la session, avec la cause probable ;
- UN objectif pour le prochain relais ;
- une note sur 100 (rythme, régularité, propreté, voiture intacte).

Déclenché quand le pilote dit « débrief » / « bilan », et tout seul à la fin de la session.
"""

import json
import re
import statistics
import time
from pathlib import Path

DEMANDE = re.compile(r"\b(d[ée]brief\w*|bilan|r[ée]sum[ée] (du|de mon|de la) (relais|session|course))\b", re.I)


def est_demande(question):
    return bool(DEMANDE.search(question or ""))


def _propres(tours):
    return [t for t in tours if t.get("temps") and t.get("complet", True) and not t.get("invalide")
            and not t.get("entree_stands") and not t.get("sortie_stands") and not t.get("jaune")
            and not t.get("secteur_jaune")]


def _dixiemes(s):
    """0.34 -> « 3 dixièmes », 1.2 -> « 1 seconde 2 »."""
    dixiemes = max(1, round(abs(s) * 10))
    if dixiemes < 10:
        return f"{dixiemes} dixième{'s' if dixiemes > 1 else ''}"
    entier, dec = divmod(dixiemes, 10)
    return f"{entier} seconde{'s' if entier > 1 else ''}" + (f" {dec}" if dec else "")


def _temps_tour(t):
    m, reste = divmod(round(t * 10), 600)
    s, dix = divmod(reste, 10)
    return f"{m} minute{'s' if m > 1 else ''} {s:02d} et {dix}" if m else f"{s} secondes {dix}"


class Bilan:
    """Accumule, tour après tour, le temps perdu dans chaque virage (l'analyse du suivi ne porte que sur
    le dernier tour). observer() est appelé souvent ; le travail n'est fait qu'une fois par tour."""

    def __init__(self):
        self._tours = None  # la liste des tours suivie : le suivi en crée une neuve à chaque session
        self._vider()

    def _vider(self):
        self._dernier_tour = None
        self.pertes = {}      # virage -> [pertes en s]
        self.noms = {}        # virage -> nom parlé
        self.diagnostics = {}  # virage -> {diagnostic: nombre}
        self.session_finie_annoncee = False
        self.historique = []   # par tour mesuré : {virage: perte}
        self.coaching_dit = {}  # virage -> n° de tour du dernier conseil
        self.conseils = []      # conseils de coaching à dire (pris par la radio)

    def observer(self, suivi):
        self._changer_session(suivi)
        tours = getattr(suivi, "tours_joueur", None) or []
        n = len(tours)
        if n == self._dernier_tour:
            return
        self._dernier_tour = n
        if not tours or any(tours[-1].get(k) for k in ("jaune", "entree_stands", "sortie_stands", "invalide")):
            return  # tour sous full course yellow, aux stands ou invalidé : lent sans que ce soit une faute
        try:
            vir = suivi.analyse_virages()
        except Exception:
            return
        if not vir.get("disponible"):
            return
        # Référence : mon meilleur tour si mesuré (erreurs de pilotage), sinon la voiture devant.
        comps = vir.get("comparaisons") or []
        ref = next((c for c in comps if c.get("contre") == "mon meilleur tour"), None) or (comps[0] if comps else None)
        if not ref:
            return
        ce_tour = {}
        for x in ref.get("plus_grosses_pertes") or []:
            if x.get("virage") is not None and (x.get("perte_s") or 0) > 0:
                ce_tour[x["virage"]] = x["perte_s"]
        self.historique.append(ce_tour)
        self._coaching(n)
        for x in ref.get("plus_grosses_pertes") or []:
            v = x.get("virage")
            if v is None or (x.get("perte_s") or 0) <= 0:
                continue
            self.pertes.setdefault(v, []).append(x["perte_s"])
            self.noms[v] = x.get("nom") or f"virage {v}"
            if x.get("diagnostic"):
                d = self.diagnostics.setdefault(v, {})
                d[x["diagnostic"]] = d.get(x["diagnostic"], 0) + 1

    def _changer_session(self, suivi):
        """Nouvelle session (ou relancée) : on repart de zéro, sinon les virages d'un autre circuit se mélangent
        et la fin de la 2e session n'est jamais débriefée."""
        tours = getattr(suivi, "tours_joueur", None)
        if tours is not self._tours:
            if self._tours is not None:
                self._vider()
            self._tours = tours

    def _coaching(self, tour):
        """Conseil seulement si la même erreur revient (3 tours sur les 4 derniers, au moins 15 centièmes),
        un seul virage à la fois, et pas deux fois de suite le même conseil avant 5 tours (méthode LMU Engineer)."""
        recents = self.historique[-4:]
        if len(recents) < 3:
            return
        candidats = []
        for v in set().union(*recents):
            pertes = [h[v] for h in recents if h.get(v, 0) >= PERTE_COACHING_S]
            if len(pertes) >= 3 and tour - self.coaching_dit.get(v, -99) >= 5:
                candidats.append((sum(pertes) / len(pertes), v))
        if not candidats:
            return
        perte, v = max(candidats)
        self.coaching_dit[v] = tour
        diag = max(self.diagnostics.get(v, {"": 0}).items(), key=lambda kv: kv[1])[0]
        self.conseils.append(f"{self.noms.get(v, f'virage {v}')} : tu y laisses {_dixiemes(perte)} à chaque tour, "
                             f"{_conseil(diag)}.")

    def prendre_conseil(self):
        return self.conseils.pop(0) if self.conseils else None

    def pires_virages(self, n=3, tours_mesures=None):
        """Les n virages où je perds le plus en moyenne sur la session (s par tour)."""
        tours_mesures = tours_mesures or max((len(p) for p in self.pertes.values()), default=1)
        res = []
        for v, pertes in self.pertes.items():
            moyenne = sum(pertes) / max(tours_mesures, len(pertes))  # un tour sans perte compte pour 0
            diag = max(self.diagnostics.get(v, {"": 0}).items(), key=lambda kv: kv[1])[0]
            res.append({"virage": v, "nom": self.noms.get(v, f"virage {v}"), "perte_moy_s": round(moyenne, 2),
                        "frequence": len(pertes), "diagnostic": diag})
        return sorted(res, key=lambda r: -r["perte_moy_s"])[:n]

    def session_terminee(self, suivi):
        """True une seule fois, quand la session passe à « terminée »."""
        phase = ((suivi.instantane() or {}).get("session") or {}).get("phase", "")
        if "termin" in (phase or "") and not self.session_finie_annoncee:
            self.session_finie_annoncee = True
            return True
        return False


PERTE_COACHING_S = 0.15
NOMS_PHASES = {"freinage": "au freinage", "entree": "à l'entrée", "corde": "à la corde", "sortie": "en sortie"}


def virages_coach(suivi, n=3):
    """Les n virages où je perds le plus selon le coach du suivi (perte moyenne et phase), ou []."""
    coach = getattr(suivi, "coach", None)
    if coach is None:
        return []
    try:
        par_virage = (suivi.analyse().get("coach") or {}).get("par_virage") or {}
    except Exception:
        return []
    res = []
    for v, x in par_virage.items():
        perte = x.get("perte_moy_s") or 0
        if perte < 0.03:
            continue
        ph = x.get("phases") or {}
        pire = max(ph, key=lambda k: ph[k] or 0) if ph else None
        diag = f"temps perdu surtout {NOMS_PHASES.get(pire, pire)}" if pire else ""
        res.append({"virage": v, "nom": x.get("nom") or f"virage {v}", "perte_moy_s": round(perte, 2),
                    "frequence": None, "diagnostic": diag, "phase": pire})
    return sorted(res, key=lambda r: -r["perte_moy_s"])[:n]


def _conseil(diag):
    diag = diag or ""
    if "au freinage" in diag:
        return "freine fort tout de suite puis relâche en tournant, sans freiner plus tard"
    if "à l'entrée" in diag:
        return "relâche le frein plus progressivement en tournant pour aider l'avant"
    if "à la corde" in diag:
        return "porte plus de vitesse au point de corde, freinage un peu plus court"
    if "en sortie" in diag:
        return "remets les gaz plus tôt et progressivement, trajectoire ouverte en sortie"
    return ("freine un peu plus tôt et garde de la vitesse au point de corde" if "mini plus basse" in diag
            else "remets les gaz plus tôt, sortie propre" if "sortie" in diag or "remise" in diag
            else "freine plus tard, en dégressif" if "tôt" in diag
            else "même point de freinage à chaque tour")


def calculer(suivi, bilan=None):
    """Le débrief chiffré (dict) ; None s'il n'y a pas encore assez de tours."""
    tours = [t for t in (getattr(suivi, "tours_joueur", None) or []) if t.get("temps")]
    propres = _propres(tours)
    if len(propres) < 2:
        return None
    temps = [t["temps"] for t in propres]
    meilleur = min(temps)
    moyenne = sum(temps) / len(temps)
    # Tour théorique : meilleurs secteurs (tous tours propres)
    secteurs = [t["secteurs"] for t in propres if t.get("secteurs") and len(t["secteurs"]) == 3
                and all(s for s in t["secteurs"])]
    meilleurs_s = [min(s[i] for s in secteurs) for i in range(3)] if secteurs else None
    theorique = round(sum(meilleurs_s), 3) if meilleurs_s else meilleur
    moy_s = [sum(s[i] for s in secteurs) / len(secteurs) for i in range(3)] if secteurs else None
    perte_secteurs = [round(moy_s[i] - meilleurs_s[i], 2) for i in range(3)] if secteurs else None
    # Régularité : écart type sans le pire tour (un trafic n'est pas une faute)
    serie = sorted(temps)[:-1] if len(temps) >= 5 else temps
    regularite = round(statistics.pstdev(serie), 2) if len(serie) >= 2 else 0.0
    invalides = sum(1 for t in tours if t.get("invalide"))
    incidents = 0
    try:
        a = suivi.analyse()
        # Mes chocs seulement : ni « Sortie des stands. », ni les accrochages des autres.
        evenements = list(getattr(suivi, "evenements", None) or a.get("evenements") or [])
        incidents = sum(1 for e in evenements if re.match(r"(gros )?choc\b", e.get("texte", ""), re.I))
        conso = (a.get("carburant") or {}).get("conso_moy")
    except Exception:
        conso = None
    virages = virages_coach(suivi)  # analyse fine du coach (4 phases par virage) si disponible
    if not virages and bilan:
        virages = bilan.pires_virages(3, len(propres))
    coach = getattr(suivi, "coach", None)
    try:
        t_coach = coach.tour_theorique() if coach is not None else None
    except Exception:
        t_coach = None
    if t_coach and t_coach < theorique:
        theorique = round(t_coach, 3)  # meilleurs virages mis bout à bout : plus fin que les 3 secteurs
    if not virages:
        try:
            vir = suivi.analyse_virages()
            for c in vir.get("comparaisons") or []:
                for x in c.get("plus_grosses_pertes") or []:
                    if not any(v["virage"] == x["virage"] for v in virages):
                        virages.append({"virage": x["virage"], "nom": x.get("nom") or f"virage {x['virage']}",
                                        "perte_moy_s": x.get("perte_s", 0), "frequence": 1,
                                        "diagnostic": x.get("diagnostic", "")})
            virages = sorted(virages, key=lambda r: -r["perte_moy_s"])[:3]
        except Exception:
            pass

    # Note sur 100
    ecart_rythme = moyenne - theorique
    p_rythme = max(0.0, 40 * (1 - ecart_rythme / 3.0))                    # 0 s -> 40 ; 3 s -> 0
    p_regul = max(0.0, 30 * (1 - max(0.0, regularite - 0.2) / 1.3))       # 0,2 s -> 30 ; 1,5 s -> 0
    p_propre = 20 * (1 - min(1.0, invalides / max(1, len(tours)) * 3))   # 1 tour invalide sur 3 -> 0
    p_voiture = max(0, 10 - 4 * incidents)
    note = round(p_rythme + p_regul + p_propre + p_voiture)

    d = {"tours": len(tours), "tours_propres": len(propres), "meilleur": round(meilleur, 3),
         "moyenne": round(moyenne, 3), "theorique": theorique, "ecart_meilleur_theorique": round(meilleur - theorique, 3),
         "regularite": regularite, "perte_secteurs": perte_secteurs, "invalides": invalides, "incidents": incidents,
         "conso_moy": conso, "virages": virages, "note": note,
         "detail_note": {"rythme": round(p_rythme), "regularite": round(p_regul), "proprete": round(p_propre),
                         "voiture": p_voiture}}
    d["objectif"] = objectif(d)
    return d


def objectif(d):
    """UN objectif pour le prochain relais, sur le point le plus coûteux (méthode Track Titan)."""
    if d["invalides"] >= 2:
        return "zéro tour invalide : garde de la marge sur les vibreurs."
    v = d["virages"][0] if d["virages"] else None
    gain_virage = v["perte_moy_s"] if v else 0
    gain_regul = max(0.0, d["regularite"] - 0.3)
    if v and gain_virage >= gain_regul:
        conseil = _conseil(v.get("diagnostic"))
        return f"{v['nom']} : {conseil}, il y a {_dixiemes(gain_virage)} à prendre."
    if gain_regul > 0.2:
        return f"régularité : tous tes tours dans 3 dixièmes (écart actuel {_dixiemes(d['regularite'])})."
    return "garde ce rythme et gère les pneus, c'est propre."


def texte_radio(d):
    """Version courte, dite à la radio : une impression, un repère, une chose à travailler. La note sur 100 et les
    trois virages restent à l'écran (texte_complet) : on ne lit pas un rapport au pilote."""
    if not d:
        return "Pas encore assez de tours propres pour un débrief."
    ouverture = ("Très beau relais" if d["note"] >= 85 else "Bon relais" if d["note"] >= 65 else
                 "Relais correct, il y a de quoi progresser" if d["note"] >= 45 else "Relais compliqué, on va simplifier")
    if d["regularite"] <= 0.3:
        ouverture += ", très régulier"
    elif d["regularite"] > 0.8:
        ouverture += ", mais les tours bougent beaucoup"
    parties = [ouverture + f". Ton meilleur : {_temps_tour(d['meilleur'])}"
               + (f", et il en reste {_dixiemes(d['ecart_meilleur_theorique'])} dans la voiture."
                  if d["ecart_meilleur_theorique"] >= 0.05 else ", et c'est ce que la voiture peut faire.")]
    if d["virages"] and not d["objectif"].startswith(d["virages"][0]["nom"]):
        parties.append(f"Ça se joue surtout au {d['virages'][0]['nom'].replace(', ', ' ')}.")
    parties.append(f"Pour la suite, une seule chose : {d['objectif']}")
    return " ".join(parties)


def texte_complet(d):
    """Version écrite (journal de la fenêtre, fichier)."""
    if not d:
        return "Pas encore assez de tours propres pour un débrief."
    l = [f"DÉBRIEF — note {d['note']}/100 (rythme {d['detail_note']['rythme']}/40, régularité "
         f"{d['detail_note']['regularite']}/30, propreté {d['detail_note']['proprete']}/20, voiture {d['detail_note']['voiture']}/10)",
         f"{d['tours']} tours dont {d['tours_propres']} propres ; meilleur {d['meilleur']:.3f} s, moyenne {d['moyenne']:.3f} s, "
         f"théorique {d['theorique']:.3f} s ; régularité ± {d['regularite']:.2f} s"]
    if d["perte_secteurs"]:
        l.append("Perte moyenne par secteur (contre ton meilleur) : " +
                 ", ".join(f"S{i + 1} {p:.2f} s" for i, p in enumerate(d["perte_secteurs"])))
    for v in d["virages"]:
        l.append(f"- {v['nom']} : {v['perte_moy_s']:.2f} s par tour ({v['diagnostic'] or 'cause inconnue'})")
    if d["invalides"]:
        l.append(f"Tours invalidés (limites de piste) : {d['invalides']}")
    if d["incidents"]:
        l.append(f"Incidents (chocs, sorties) : {d['incidents']}")
    if d.get("conso_moy"):
        l.append(f"Consommation moyenne : {d['conso_moy']} L par tour")
    l.append(f"OBJECTIF : {d['objectif']}")
    return "\n".join(l)


def enregistrer(d, dossier):
    """Garde le débrief dans le dossier historique (débriefs_*.json), pour suivre ses progrès."""
    if not d or not dossier:
        return None
    try:
        dossier = Path(dossier)
        dossier.mkdir(parents=True, exist_ok=True)
        f = dossier / f"debrief_{time.strftime('%Y-%m-%d_%Hh%M')}.json"
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        return f
    except OSError:
        return None
