"""
Coach par virage (V0.8) : 100 % local, aucun appel à une IA.

Il écoute la télémétrie RAPIDE de ta voiture (SourceLMU.lire_rapide() ou
SimulateurCourse.lire_rapide(), 50 fois par seconde ; marche aussi à 10 Hz) et, à chaque tour
terminé, découpe chaque virage en 4 PHASES pour trouver où tu perds du temps. Sa sortie est
faite pour être LUE À LA RADIO par l'ingénieur (aucun visuel) : des phrases courtes, des virages
nommés (« virage 10, Mulsanne »), jamais de kilomètres.

Idées reprises (les idées seulement, pas le code) :
  - Coach Dave Delta « Auto Insights » : chaque virage en 4 phases (freinage, entrée, corde,
    sortie), on dit quelle phase coûte du temps ; une mauvaise sortie coûte du temps « jusqu'au
    prochain freinage » (effet en chaîne) ; on suit les HABITUDES qui se répètent tour après tour
    et d'une session à l'autre ; comparaison « à conditions égales » (essence, température) :
    https://coachdaveacademy.com/documentation/how-to-use-auto-insights-ai-coaching-in-delta/
    https://coachdaveacademy.com/announcements/auto-insights-2-ai-driving-coach-delta/
  - Track Titan « Coaching Flows / Timekiller » : UNE seule priorité à la fois, la cause qui coûte
    le plus, chiffrée en dixièmes :
    https://www.tracktitan.io/post/december-2025-track-titan-update-faster-coaching-flows-social-leaderboards-bigger-team
  - LMU Engineer : le coach ne parle que si l'erreur se RÉPÈTE, et les annonces attendent les
    LIGNES DROITES (gaz à fond, volant droit).
  - TinyPedal : glissement par roue = |rotation| x rayon / vitesse - 1 (blocage < 0, patinage > 0)
    https://github.com/TinyPedal/TinyPedal (tinypedal/calculation.py, slip_ratio)

COMMENT ÇA MARCHE
  1. Le tour en cours est rangé dans des « cases » de 5 m (vitesse, pédales, volant, blocages...).
  2. À chaque nouveau tour, on repère les virages (carte du circuit si elle est recalée, sinon
     les creux de vitesse) et, pour chaque virage, des FENÊTRES COMMUNES à tous les tours :
       freinage = du plus tôt des débuts de freinage récents jusqu'au relâchement du frein ;
       entrée   = du relâchement jusqu'à la zone de vitesse mini ;
       corde    = ± 10 m autour du point le plus lent ;
       sortie   = de la corde jusqu'au gaz à fond + 150 m (borné avant le freinage suivant) ;
       puis la ligne droite jusqu'au freinage du virage suivant (pour l'effet en chaîne).
     Mêmes fenêtres pour tous les tours = comparaison juste (freiner tôt se voit dans la
     fenêtre de freinage au lieu de « raccourcir » la phase).
  3. Le temps passé dans chaque fenêtre vient de l'intégration distance / vitesse.
  4. RÉFÉRENCE = le MEILLEUR temps de chaque fenêtre sur les 10 derniers tours PROPRES (hors
     stands, tour invalidé, tour lent > 107 % du meilleur). Comme ces tours sont récents, essence
     et température de piste sont à peu près les mêmes (l'idée « à conditions égales » de Delta).
     La somme de ces meilleurs temps donne le TOUR THÉORIQUE.
  5. Pour chaque tour et chaque virage, on cherche des ERREURS (freinage trop tôt, blocage,
     roue libre, patinage, sous-virage...) et on leur attribue la perte de la phase concernée.
  6. Une erreur n'est « parlable » que si elle revient au moins 3 tours sur les 5 derniers tours
     propres. priorite() donne LA cause qui coûte le plus en moyenne par tour.

FORMAT D'UN ÉCHANTILLON (lire_rapide, ta voiture seulement)
  {t (s), tour (n° du tour en cours), d (m dans le tour), longueur (m), vitesse_kmh,
   gaz, frein, embrayage (0..1), volant (-1..1), volant_pct, rapport, regime, abs_actif, tc_actif,
   accel_lat_g, accel_long_g, lacet (rad/s), limites_points,
   roues: {AVG/AVD/ARG/ARD: {glisse_long (<0 blocage, >0 patinage), glisse_lat, surface
   (asphalte, asphalte mouillé, herbe, terre, gravier, vibreur, spéciale), terrain, charge_n}},
   aux_stands, tour_invalide}

LIMITE CONNUE : la référence vient de TES tours propres. Une erreur commise à CHAQUE tour propre
(10 sur 10) n'a pas de « bon » tour pour comparaison : elle reste invisible (pas de faux conseil,
mais pas de conseil non plus).
"""

import math
import statistics

PAS_M = 5.0                 # taille d'une case de distance
ROUES = ("AVG", "AVD", "ARG", "ARD")
NOMS_ROUES = {"AVG": "l'avant gauche", "AVD": "l'avant droit", "ARG": "l'arrière gauche", "ARD": "l'arrière droit"}
HORS_PISTE = {"herbe", "terre", "gravier"}   # l'asphalte (même mouillé) et le vibreur sont « sur la piste »

# --- seuils (mêmes unités que lire_rapide : pédales et volant 0..1)
SEUIL_FREIN = 0.10          # frein « appuyé »
SEUIL_GAZ_FOND = 0.95       # gaz « à fond »
SEUIL_ROUE_LIBRE = 0.05     # gaz < 5 % ET frein < 5 % = roue libre
SEUIL_TRAIL_FREIN, SEUIL_TRAIL_VOLANT = 0.10, 0.15   # trail braking : frein > 10 % en tournant > 15 %
SEUIL_BLOCAGE = -0.15       # glissement longitudinal < -0,15 au freinage = roue bloquée
SEUIL_PATINAGE = 0.15       # glissement longitudinal > +0,15 aux gaz = roue qui patine
SEUIL_PERTE_S = 0.05        # en dessous, c'est du bruit
SEUIL_CHAINE_S = 0.03       # effet en chaîne (en plus, la vitesse de sortie doit être plus basse)
RECURRENCE_MIN, FENETRE_RECURRENCE = 3, 5    # 3 tours sur les 5 derniers tours propres
TOURS_REFERENCE = 10        # référence = meilleur temps par phase sur les 10 derniers tours propres
TOUR_LENT = 1.07            # tour > 107 % du meilleur = pas représentatif (trafic, jaune...)
LIGNE_DROITE_GAZ, LIGNE_DROITE_VOLANT, LIGNE_DROITE_S = 0.90, 0.10, 1.5   # à la façon de LMU Engineer

PHASES = ("freinage", "entree", "corde", "sortie")
MOTS = {1: "un", 2: "deux", 3: "trois", 4: "quatre", 5: "cinq", 6: "six", 7: "sept", 8: "huit", 9: "neuf"}

# Erreurs qui se disputent la perte d'un même groupe de phases (la première présente la prend :
# c'est la CAUSE ; les suivantes sont des conséquences et ne comptent pas deux fois la même perte).
ORDRE_ENTREE = ("sortie_piste_entree", "blocage_AVG", "blocage_AVD", "blocage_ARG", "blocage_ARD", "roue_libre",
                "freinage_tot", "freinage_tard", "abs", "survirage_entree", "sous_virage", "vitesse_mini")
ORDRE_SORTIE = ("sortie_piste", "patinage_ar", "patinage_av", "tc", "survirage", "sous_virage_sortie", "gaz_tard",
                "sortie_lente", "limites")
PHASE_ERREUR = {"freinage_tot": "freinage", "freinage_tard": "entree", "abs": "freinage", "roue_libre": "entree",
                "vitesse_mini": "corde", "patinage_ar": "sortie", "patinage_av": "sortie", "tc": "sortie",
                "survirage": "sortie", "gaz_tard": "sortie", "sortie_lente": "sortie", "sortie_piste": "sortie",
                "sortie_piste_entree": "entree", "limites": "sortie"}
for _r in ROUES:
    PHASE_ERREUR[f"blocage_{_r}"] = "freinage"


def dixiemes(s):
    """0.25 -> « deux dixièmes », 1.2 -> « 1,2 seconde » (pour la radio)."""
    n = int(round((s or 0) * 10))
    if n <= 0:
        return "moins d'un dixième"
    if n == 1:
        return "un dixième"
    if n < 10:
        return f"{MOTS[n]} dixièmes"
    return f"{n / 10:.1f} seconde".replace(".", ",")


def _metres(x):
    """Arrondi à 5 m (au moins 5) : « 10 mètres »."""
    return max(5, int(round(abs(x) / 5.0)) * 5)


def _mediane(valeurs):
    v = [x for x in valeurs if x is not None]
    return statistics.median(v) if v else None


def _moyenne(valeurs):
    v = [x for x in valeurs if x is not None]
    return sum(v) / len(v) if v else None


def _r(x, n=2):
    return round(x, n) if x is not None else None


def _majuscule(texte):
    return texte[:1].upper() + texte[1:] if texte else texte


class _TourEnCours:
    """Les cases de 5 m du tour en train d'être roulé."""

    def __init__(self, num, nb):
        self.num = num
        self.nb = nb
        # sommes et nombre d'échantillons par case (on en fait des MOYENNES en fin de tour)
        self.n = [0] * nb
        self.v = [0.0] * nb
        self.gaz = [0.0] * nb
        self.frein = [0.0] * nb
        self.vol = [0.0] * nb
        self.vmin = [None] * nb         # vitesse la plus basse vue dans la case
        self.gav = [None] * nb          # glisse latérale moyenne des roues avant
        self.gar = [None] * nb          # ... des roues arrière
        self.bloc = [0] * nb            # bits : roues bloquées (bit 0 = AVG ... bit 3 = ARD)
        self.pat = [0] * nb             # bits : roues qui patinent
        self.abs = [0] * nb
        self.tc = [0] * nb
        self.hors = [0] * nb            # nombre maxi de roues hors piste dans la case
        self.lim = [None] * nb          # points de limites de piste
        self.premier_d = None
        self.dernier_d = None
        self.stands = False
        self.invalide = False


class Coach:
    """Coach par virage. Utilisation : coach = Coach(carte); coach.ingerer(source.lire_rapide()) à 50 Hz."""

    def __init__(self, carte=None, longueur=None):
        self.carte = carte
        self.longueur = float(longueur or (carte.longueur if carte else 0) or 0) or None
        self._reinitialiser()
        self._habitudes_prec = {}
        self._annonces = {}          # clé -> {perte, constat, tours}
        self._progres = []

    def _reinitialiser(self):
        self._cours = None
        self.mouille = False         # la piste, tenue à jour par le suivi
        self._tours = []             # tours complets (dicts compacts), du plus ancien au plus récent
        self._zones = []             # [(n, nom, debut_case, fin_case, apex_case)]
        self._fenetres = []          # par virage : dict f0, r, c0, c1, x1, s1 (cases)
        self._resultat = None        # dernière analyse (calculée à chaque tour)
        self._dernier = None
        self._ld_debut = None        # début (temps) de la ligne droite en cours
        self._nb_cases = int(math.ceil(self.longueur / PAS_M)) if self.longueur else 0

    def changer_carte(self, carte):
        """Nouvelle carte (ou carte recalée) : les virages seront renommés à la prochaine analyse."""
        self.carte = carte
        if carte and carte.longueur and (not self.longueur or abs(carte.longueur - self.longueur) > 5):
            self.longueur = float(carte.longueur)
            self._reinitialiser()
        elif self._tours:
            self._analyser()

    # ================================================================== ingestion (50 Hz)
    def ingerer(self, ech):
        """Un instantané de lire_rapide(). Très rapide (quelques microsecondes) sauf en fin de tour."""
        if not ech:
            return
        longueur = ech.get("longueur") or self.longueur
        if not longueur or longueur < 100:
            return
        if not self.longueur or abs(longueur - self.longueur) > 5:
            self.longueur = float(longueur)
            self._reinitialiser()
        d = ech["d"]
        if d is None or d < 0:
            return
        tour = ech.get("tour")
        c = self._cours
        if c is None:
            c = self._cours = _TourEnCours(tour, self._nb_cases)
        elif tour != c.num or (c.dernier_d is not None and d < c.dernier_d - self.longueur / 2):
            self._finir_tour(c)
            c = self._cours = _TourEnCours(tour, self._nb_cases)
        i = int(d / PAS_M)
        if i >= c.nb:
            i = c.nb - 1
        if c.premier_d is None:
            c.premier_d = d
        c.dernier_d = d
        v = ech["vitesse_kmh"]
        gaz, frein, vol = ech["gaz"], ech["frein"], abs(ech["volant"])
        c.n[i] += 1
        c.v[i] += v
        c.gaz[i] += gaz
        c.frein[i] += frein
        c.vol[i] += vol
        if c.vmin[i] is None or v < c.vmin[i]:
            c.vmin[i] = v
        if ech.get("aux_stands"):
            c.stands = True
        if ech.get("tour_invalide"):
            c.invalide = True
        if ech.get("abs_actif"):
            c.abs[i] = 1
        if ech.get("tc_actif"):
            c.tc[i] = 1
        c.lim[i] = ech.get("limites_points")
        roues = ech.get("roues")
        if roues:
            bloc = pat = hors = 0
            gav = gar = 0.0
            for k, nom in enumerate(ROUES):
                r = roues.get(nom)
                if not r:
                    continue
                gl = r.get("glisse_long") or 0.0
                if gl < SEUIL_BLOCAGE and frein > 0.05 and v > 30:
                    bloc |= 1 << k
                elif gl > SEUIL_PATINAGE and gaz > 0.10 and v > 15:
                    pat |= 1 << k
                if r.get("surface") in HORS_PISTE:
                    hors += 1
                if k < 2:
                    gav += abs(r.get("glisse_lat") or 0.0)
                else:
                    gar += abs(r.get("glisse_lat") or 0.0)
            c.bloc[i] |= bloc
            c.pat[i] |= pat
            if hors > c.hors[i]:
                c.hors[i] = hors
            c.gav[i] = gav / 2
            c.gar[i] = gar / 2
        # ligne droite en direct
        if gaz >= LIGNE_DROITE_GAZ and vol <= LIGNE_DROITE_VOLANT and not ech.get("aux_stands"):
            if self._ld_debut is None:
                self._ld_debut = ech.get("t", 0.0)
        else:
            self._ld_debut = None
        self._dernier = ech

    # ================================================================== fin de tour
    def _finir_tour(self, c):
        nb = c.nb
        if c.premier_d is None or c.premier_d > 30 or c.dernier_d < self.longueur - 30:
            return                                   # tour incomplet (début de session, retour au garage...)
        # Combler les cases vides (à 10 Hz, une case sur deux est vide à haute vitesse).
        connus = [i for i in range(nb) if c.n[i]]
        if len(connus) < 10:
            return
        if max(b - a for a, b in zip(connus, connus[1:] + [connus[0] + nb])) > 12:
            return                                   # trou de plus de 60 m : données douteuses
        for tab in (c.v, c.gaz, c.frein, c.vol):
            for i in range(nb):
                tab[i] = tab[i] / c.n[i] if c.n[i] else None
        for tab in (c.v, c.gaz, c.frein, c.vol, c.gav, c.gar, c.vmin):
            _combler(tab, connus, nb)
        dernier = next((x for x in c.lim if x is not None), 0)
        for i in range(nb):
            if c.lim[i] is None:
                c.lim[i] = dernier
            else:
                dernier = c.lim[i]
        # temps cumulé à l'entrée de chaque case (intégration distance / vitesse)
        cum = [0.0] * (nb + 1)
        derniere_case = self.longueur - (nb - 1) * PAS_M
        for i in range(nb):
            v1 = c.v[i]
            v2 = c.v[i + 1] if i + 1 < nb else c.v[0]
            lg = PAS_M if i < nb - 1 else derniere_case
            cum[i + 1] = cum[i] + lg / (max(5.0, (v1 + v2) / 2) / 3.6)
        tour = {"num": c.num, "v": c.v, "vmin": c.vmin, "gaz": c.gaz, "frein": c.frein, "vol": c.vol, "gav": c.gav, "gar": c.gar,
                "bloc": c.bloc, "pat": c.pat, "abs": c.abs, "tc": c.tc, "hors": c.hors, "lim": c.lim,
                "cum": cum, "temps": cum[nb], "stands": c.stands, "invalide": c.invalide, "mouille": self.mouille}
        self._tours.append(tour)
        del self._tours[:-(TOURS_REFERENCE + 2)]
        self._analyser()

    def _propres(self, tours=None):
        """Tours propres : ni stands ni invalidé, et pas plus lent que 107 % du meilleur."""
        tours = self._tours if tours is None else tours
        eau = tours[-1].get("mouille") if tours else None   # un tour sous la pluie ne se compare pas à un tour au sec
        ok = [t for t in tours if not t["stands"] and not t["invalide"] and t.get("mouille") == eau]
        if not ok:
            return []
        meilleur = min(t["temps"] for t in ok)
        return [t for t in ok if t["temps"] <= meilleur * TOUR_LENT]

    # ================================================================== virages
    def _zones_virages(self, ref):
        """[(n, nom, début, fin, apex)] en cases. Carte recalée -> ses virages ; sinon creux de vitesse."""
        nb = self._nb_cases
        carte = self.carte
        if carte is not None and carte.recale and carte.virages:
            res = []
            for v in carte.virages:
                res.append((v["n"], v["court"], max(0, int(v["debut"] / PAS_M)), min(nb - 1, int(v["fin"] / PAS_M)),
                            min(nb - 1, max(0, int(v["apex"] / PAS_M)))))
            return sorted(res, key=lambda z: z[4])
        zones = detecter_zones(ref["v"])
        if not zones:
            return []
        noms = None
        from .circuits import aligner, rang
        if carte is not None and carte.virages:
            idx = aligner([z[2] * PAS_M for z in zones], [v["apex"] for v in carte.virages], self.longueur)
            noms = [carte.virages[j] if j is not None else None for j in idx]
        res = []
        precedent = None
        for i, (deb, fin, apex) in enumerate(zones):
            if noms is not None:
                v = noms[i]
                if v is not None:
                    n, nom = v["n"], v["court"]
                    precedent = nom
                else:
                    n = 100 + i
                    nom = f"petit virage après le {precedent}" if precedent else f"virage {i + 1}"
            else:
                n, nom = i + 1, rang(i + 1) if carte is not None else f"virage {i + 1}"
            res.append((n, nom, deb, fin, apex))
        return res

    def _mesurer(self, t, zone):
        """Mesures d'un virage sur un tour (cases) : freinage, relâchement, corde, gaz à fond..."""
        _, _, deb, fin, apex_z = zone
        v, gaz, frein, vol = t["v"], t["gaz"], t["frein"], t["vol"]
        nb = len(v)
        lo, hi = max(deb, apex_z - 30), min(fin, apex_z + 30)
        if hi <= lo:
            lo, hi = deb, max(deb + 1, fin)
        vmin = t["vmin"]
        ia = min(range(lo, hi + 1), key=lambda i: vmin[i % nb])
        # relâchement du frein = dernière case freinée avant la corde (au plus 300 m avant)
        rel = None
        for i in range(ia, max(deb, ia - 60) - 1, -1):
            if frein[i] >= SEUIL_FREIN:
                rel = i
                break
        if rel is not None:
            bs = rel
            trou = 0
            i = rel - 1
            while i >= deb:
                if frein[i] >= SEUIL_FREIN:
                    bs, trou = i, 0
                elif trou >= 2:
                    break
                else:
                    trou += 1
                i -= 1
            freine = True
        else:                                    # virage sans frein : on prend le lever de pied
            bs = ia
            for i in range(ia, max(deb, ia - 60) - 1, -1):
                if gaz[i] >= 0.9:
                    bs = i
                    break
            rel = bs
            freine = False
        ft = None
        for i in range(ia, min(nb, fin + 60)):
            if gaz[i] >= SEUIL_GAZ_FOND:
                ft = i
                break
        if ft is None:
            ft = min(nb - 1, fin)
        coast = 0.0
        for i in range(bs, ft + 1):
            if gaz[i] < SEUIL_ROUE_LIBRE and frein[i] < SEUIL_ROUE_LIBRE:
                coast += PAS_M / max(1.0, v[i] / 3.6)
        cases_frein = [i for i in range(bs, ia + 1) if frein[i] > SEUIL_TRAIL_FREIN]
        trail = sum(1 for i in cases_frein if vol[i] > SEUIL_TRAIL_VOLANT)
        return {"bs": bs, "rel": rel, "ia": ia, "ft": ft, "freine": freine, "vmin": vmin[ia],
                "freinage_m": (ia - bs) * PAS_M if freine else 0.0, "coast_s": coast,
                "trail_pct": 100.0 * trail / len(cases_frein) if cases_frein else 0.0,
                "remise_gaz_m": (ft - ia) * PAS_M}

    def _fenetres_communes(self, mesures_propres):
        """Fenêtres des 4 phases, les mêmes pour tous les tours (cases)."""
        nb = self._nb_cases
        fen = []
        for k, zone in enumerate(self._zones):
            ms = [m[k] for m in mesures_propres]
            f0 = min(m["bs"] for m in ms) - 2
            r = int(_mediane([m["rel"] for m in ms]))
            ia = int(_mediane([m["ia"] for m in ms]))
            ft = int(_mediane([m["ft"] for m in ms]))
            fen.append({"f0": max(zone[2], f0), "r": r, "c0": ia - 2, "c1": ia + 2, "x1": ft + 30, "ia": ia})
        for k, f in enumerate(fen):
            prec = fen[k - 1]["x1"] if k > 0 else 0
            f["f0"] = max(f["f0"], prec, 0)
            f["c0"] = max(f["c0"], f["f0"])
            f["r"] = min(max(f["r"], f["f0"]), f["c0"])
            f["c1"] = max(f["c1"], f["c0"] + 1)
            suivant = fen[k + 1]["f0"] if k + 1 < len(fen) else nb
            f["x1"] = max(min(f["x1"], suivant - 1), f["c1"] + 1)
            f["s1"] = max(suivant, f["x1"])            # fin de la ligne droite qui suit
        return fen

    # ================================================================== analyse d'un tour terminé
    def _analyser(self):
        tours = self._tours
        propres = self._propres()
        ref_zones = min(propres, key=lambda t: t["temps"]) if propres else tours[-1]
        self._zones = self._zones_virages(ref_zones)
        if not self._zones:
            self._resultat = None
            return
        recents = propres[-TOURS_REFERENCE:]
        mesures = {id(t): [self._mesurer(t, z) for z in self._zones] for t in tours}
        base = recents or tours[-3:]
        self._fenetres = fen = self._fenetres_communes([mesures[id(t)] for t in base])
        nz = len(self._zones)

        # temps de chaque fenêtre, pour chaque tour
        def temps(t, a, b):
            cum = t["cum"]
            return cum[min(b, len(cum) - 1)] - cum[min(a, len(cum) - 1)]

        segs = {}
        for t in tours:
            cum = t["cum"]
            lignes = []
            for f in fen:
                lignes.append({"freinage": temps(t, f["f0"], f["r"]), "entree": temps(t, f["r"], f["c0"]),
                               "corde": temps(t, f["c0"], f["c1"]), "sortie": temps(t, f["c1"], f["x1"]),
                               "ligne": temps(t, f["x1"], f["s1"])})
            segs[id(t)] = {"virages": lignes, "depart": cum[fen[0]["f0"]] if fen else 0.0}
        brut = segs
        # « À conditions égales » (idée de Delta) : un tour peut être un peu plus lent PARTOUT (pneus
        # usés, plus d'essence, piste plus chaude, trafic). On mesure ce rythme général = la MÉDIANE,
        # sur toutes les fenêtres du tour, du rapport « temps de ce tour / temps médian des tours ».
        # La médiane ignore les quelques virages ratés. Les temps sont divisés par ce rythme avant de
        # chercher les erreurs : il ne reste que ce qui est propre à un virage.
        groupe = recents or tours
        cles = [(k, p) for k in range(nz) for p in PHASES + ("ligne",)]
        mediane = {c: _mediane([brut[id(t)]["virages"][c[0]][c[1]] for t in groupe]) for c in cles}
        segs = {}
        for t in tours:
            rapports = [brut[id(t)]["virages"][k][p] / mediane[(k, p)] for k, p in cles if mediane[(k, p)] > 0.3]
            rythme = _mediane(rapports) or 1.0
            t["rythme"] = rythme
            segs[id(t)] = {"virages": [{p: x / rythme for p, x in ligne.items()} for ligne in brut[id(t)]["virages"]],
                           "depart": brut[id(t)]["depart"] / rythme}
        # référence : meilleur temps de chaque fenêtre sur les tours propres récents
        ref = []
        for k in range(nz):
            ref.append({p: min(segs[id(t)]["virages"][k][p] for t in recents) if recents else None
                        for p in PHASES + ("ligne",)})
        ref_depart = min(segs[id(t)]["depart"] for t in recents) if recents else None
        # tour théorique : somme des meilleurs temps RÉELS (non corrigés) de chaque fenêtre
        theorique = None
        if recents:
            theorique = min(brut[id(t)]["depart"] for t in recents) + sum(
                min(brut[id(t)]["virages"][k][p] for t in recents) for k, p in cles)
        # tour de référence de chaque virage (le plus rapide sur les 4 phases)
        tour_ref = []
        for k in range(nz):
            tour_ref.append(min(recents, key=lambda t: sum(segs[id(t)]["virages"][k][p] for p in PHASES))
                            if recents else None)
        # erreurs, tour par tour
        erreurs = {}
        for t in recents:
            erreurs[id(t)] = [self._erreurs(t, k, mesures, segs, ref, tour_ref) for k in range(nz)]
        self._resultat = {"propres": recents, "mesures": mesures, "segs": segs, "brut": brut, "ref": ref,
                          "ref_depart": ref_depart, "tour_ref": tour_ref, "erreurs": erreurs, "theorique": theorique}
        self._suivre_progres()

    def _erreurs(self, t, k, mesures, segs, ref, tour_ref):
        """{type: {"perte": s, "phase": ..., "valeur": ...}} pour un virage d'un tour propre."""
        f = self._fenetres[k]
        m = mesures[id(t)][k]
        mr = mesures[id(tour_ref[k])][k]
        s = segs[id(t)]["virages"][k]
        pr = {p: s[p] - ref[k][p] for p in s}
        perte_entree = pr["freinage"] + pr["entree"] + pr["corde"]   # (la corde peut passer à la sortie, voir plus bas)
        v = t["v"]
        x1 = min(f["x1"], len(v) - 1)
        # vitesses corrigées du rythme général du tour (un tour 0,5 % plus lent partout roule 0,5 % moins vite)
        vx, vx_ref = v[x1] * t["rythme"], tour_ref[k]["v"][x1] * tour_ref[k]["rythme"]
        # sortie lente : vitesse en fin de sortie plus basse que celle du tour de référence du virage
        # (seuil 1 km/h ou 0,6 % : au-dessus de la dispersion d'un tour à l'autre et de l'usure des pneus)
        sortie_lente = vx < vx_ref - max(1.0, 0.006 * vx_ref)
        perte_sortie = pr["sortie"] + (pr["ligne"] if sortie_lente else 0.0)
        trouve = {}
        # --- entrée
        hors_entree = any(t["hors"][i] >= 2 for i in range(f["f0"], f["c1"]))
        if hors_entree:
            trouve["sortie_piste_entree"] = {}
        for b, nom in enumerate(ROUES):
            n = sum(1 for i in range(max(0, m["bs"] - 2), min(len(v), m["ia"] + 5)) if t["bloc"][i] >> b & 1)
            if n >= 2:
                trouve[f"blocage_{nom}"] = {"valeur": n * PAS_M}
        if m["coast_s"] >= 0.3 and m["coast_s"] - mr["coast_s"] >= 0.25:
            trouve["roue_libre"] = {"valeur": m["coast_s"] - mr["coast_s"]}
        if m["freine"] and mr["freine"] and perte_entree >= SEUIL_PERTE_S:
            # écart de POINT de freinage : + = tu freines plus tôt (décalage de la courbe de vitesse)
            ecart = _decalage_freinage(t["v"], tour_ref[k]["v"], mr["bs"], mr["rel"])
            if ecart >= 6 and "roue_libre" not in trouve:
                trouve["freinage_tot"] = {"valeur": ecart}
            elif ecart <= -6:
                trouve["freinage_tard"] = {"valeur": -ecart}
        cases_frein = [i for i in range(m["bs"], m["rel"] + 1)]
        if m["freine"] and cases_frein:
            pct = sum(t["abs"][i] for i in cases_frein) / len(cases_frein)
            if pct >= 0.30:
                trouve["abs"] = {"valeur": pct * 100}
        equilibre = self._equilibre(t, f)
        phase_radio = {"entree": "entree", "milieu": "corde", "sortie": "sortie"}
        for zone_eq in ("entree", "milieu", "sortie"):
            sous, sur = equilibre[zone_eq]
            if sous:   # sous-virage en entrée / au milieu -> groupe entrée ; seulement en sortie -> groupe sortie
                cle = "sous_virage" if zone_eq != "sortie" else "sous_virage_sortie"
                if "sous_virage" not in trouve:
                    trouve.setdefault(cle, {"phase": phase_radio[zone_eq], "zone": zone_eq})
            if sur:    # survirage dès l'entrée -> « survirage_entree » ; au milieu / en sortie -> « survirage »
                cle = "survirage_entree" if zone_eq == "entree" else "survirage"
                if "survirage_entree" not in trouve:
                    trouve.setdefault(cle, {"phase": phase_radio[zone_eq], "zone": zone_eq})
        if m["vmin"] < mr["vmin"] - 3 and pr["entree"] + pr["corde"] >= SEUIL_PERTE_S:
            trouve["vitesse_mini"] = {"valeur": mr["vmin"] - m["vmin"]}
        # --- sortie
        if any(t["hors"][i] >= 2 for i in range(f["c1"], min(len(v), f["x1"] + 1))):
            trouve["sortie_piste"] = {}
        avant = sum(1 for i in range(m["ia"], min(len(v), m["ft"] + 20)) if t["pat"][i] & 0b1100)
        if avant >= 2:
            trouve["patinage_ar"] = {"valeur": avant * PAS_M,
                                     "roues": [nom for b, nom in enumerate(ROUES) if b >= 2 and any(
                                         t["pat"][i] >> b & 1 for i in range(m["ia"], min(len(v), m["ft"] + 20)))]}
        av = sum(1 for i in range(m["ia"], min(len(v), m["ft"] + 20)) if t["pat"][i] & 0b0011)
        if av >= 2:
            trouve["patinage_av"] = {"valeur": av * PAS_M}
        cases_sortie = list(range(m["ia"], min(len(v), m["ft"] + 10)))
        if cases_sortie:
            pct = sum(t["tc"][i] for i in cases_sortie) / len(cases_sortie)
            if pct >= 0.30:
                trouve["tc"] = {"valeur": pct * 100}
        if m["ft"] - mr["ft"] >= 3 and pr["sortie"] >= SEUIL_PERTE_S:
            trouve["gaz_tard"] = {"valeur": (m["ft"] - mr["ft"]) * PAS_M}
        if sortie_lente and pr["ligne"] >= SEUIL_PERTE_S:
            trouve["sortie_lente"] = {"valeur": vx_ref - vx, "chaine": pr["ligne"]}
        lim = t["lim"]
        if lim[min(len(lim) - 1, f["s1"] - 1)] > lim[max(0, f["f0"])]:
            trouve["limites"] = {"valeur": lim[min(len(lim) - 1, f["s1"] - 1)] - lim[max(0, f["f0"])]}
        # --- la perte va à la CAUSE (la première erreur présente de chaque groupe). La perte à la
        # corde va à l'entrée si l'entrée a une vraie cause (blocage, freinage...) ; sinon, si la
        # sortie en a une (patinage...), c'est elle qui a fait perdre du temps à la corde.
        cause_entree = any(x in trouve for x in ORDRE_ENTREE if x != "vitesse_mini")
        cause_sortie = any(x in trouve for x in ORDRE_SORTIE if x not in ("sortie_lente", "limites"))
        if not cause_entree and cause_sortie:
            perte_entree -= pr["corde"]
            perte_sortie += pr["corde"]
        for ordre, perte in ((ORDRE_ENTREE, perte_entree), (ORDRE_SORTIE, perte_sortie)):
            donne = False
            for typ in ordre:
                if typ in trouve:
                    trouve[typ]["perte"] = max(0.0, perte) if not donne else 0.0
                    donne = True
        for typ, e in trouve.items():
            e.setdefault("perte", 0.0)
            e.setdefault("phase", PHASE_ERREUR.get(typ, "sortie" if "sortie" in typ else "entree"))
        trouve["_pertes"] = pr
        trouve["_chaine"] = pr["ligne"] if sortie_lente else 0.0
        return trouve

    @staticmethod
    def _equilibre(t, f):
        """Sous-virage / survirage par zone (HEURISTIQUE) : on compare la glisse latérale moyenne des
        roues avant à celle des roues arrière, seulement quand on tourne (volant > 10 %) et qu'on roule.
          avant qui glisse nettement plus que l'arrière = SOUS-VIRAGE ;
          arrière qui glisse nettement plus que l'avant = SURVIRAGE.
        « Nettement » = écart > 0,03 (≈ 1,7° de dérive) ET rapport > 1,4."""
        res = {}
        nb = len(t["v"])
        for zone, (a, b) in (("entree", (f["f0"], f["c0"])), ("milieu", (f["c0"], f["c1"] + 1)),
                             ("sortie", (f["c1"], f["x1"]))):
            cases = [i for i in range(a, min(b, nb)) if t["vol"][i] > 0.10 and t["v"][i] > 40]
            if len(cases) < 2:
                res[zone] = (False, False)
                continue
            av = sum(t["gav"][i] for i in cases) / len(cases)
            ar = sum(t["gar"][i] for i in cases) / len(cases)
            res[zone] = (av - ar > 0.03 and av > 1.4 * ar, ar - av > 0.03 and ar > 1.4 * av)
        return res

    # ================================================================== récurrence et priorité
    def _recurrents(self):
        """Erreurs qui reviennent au moins 3 tours sur les 5 derniers tours propres, classées."""
        r = self._resultat
        if not r:
            return []
        fen = r["propres"][-FENETRE_RECURRENCE:]
        if len(fen) < RECURRENCE_MIN:
            return []
        res = []
        for k, zone in enumerate(self._zones):
            types = {}
            for t in fen:
                for typ, e in r["erreurs"][id(t)][k].items():
                    if not typ.startswith("_"):
                        types.setdefault(typ, []).append(e)
            for typ, liste in types.items():
                if len(liste) < RECURRENCE_MIN:
                    continue
                pertes = [e["perte"] for e in liste]
                valeurs = [e["valeur"] for e in liste if e.get("valeur") is not None]
                phases = [e["phase"] for e in liste]
                rec = {
                    "cle": f"{typ}@{zone[0]}", "type": typ, "virage": zone[0], "nom": zone[1],
                    "phase": max(set(phases), key=phases.count),
                    "perte_s": round(sum(pertes) / len(pertes), 2),
                    "perte_par_tour_s": round(sum(pertes) / len(fen), 3),
                    "nb_tours": len(liste), "sur": len(fen),
                    "recurrence": f"{len(liste)} tours sur {len(fen)}",
                    "valeur": _mediane(valeurs),
                }
                if typ == "sortie_lente":
                    rec["chaine_s"] = round(sum(e.get("chaine", 0.0) for e in liste) / len(liste), 2)
                if typ == "patinage_ar":
                    roues = sorted({x for e in liste for x in e.get("roues", [])})
                    rec["roues"] = roues
                rec["constat"], rec["conseil"] = self._phrases(rec, k)
                prec = self._habitude_precedente(zone, typ)
                if prec:
                    rec["deja_vu"] = True
                    rec["rappel"] = f"Comme la dernière fois, {rec['constat']} au {zone[1]}."
                bonus = 0.10 if typ in ("limites", "sortie_piste", "sortie_piste_entree") else 0.0
                rec["_score"] = rec["perte_par_tour_s"] + bonus
                res.append(rec)
        res.sort(key=lambda e: -e["_score"])
        return res

    def _phrases(self, e, k):
        """(constat, conseil radio ≤ 20 mots) pour une erreur récurrente. Jamais de kilomètres."""
        typ, nom, val = e["type"], e["nom"], e.get("valeur")
        nom_m = _majuscule(nom)
        perte = dixiemes(e["perte_s"])
        suivant = self._zones[k + 1][1] if k + 1 < len(self._zones) else self._zones[0][1]
        if typ == "freinage_tot":
            constat = f"tu freines {_metres(val)} mètres plus tôt"
            conseil = f"{nom_m}, freine {_metres(val)} mètres plus tard, tu y perds {perte}."
        elif typ == "freinage_tard":
            constat = f"tu freines {_metres(val)} mètres trop tard et tu rates la corde"
            conseil = f"{nom_m}, freine un peu plus tôt pour soigner la corde, tu y perds {perte}."
        elif typ.startswith("blocage_"):
            roue = NOMS_ROUES[typ[-3:]]
            constat = f"tu bloques {roue} au freinage"
            conseil = f"{nom_m}, tu bloques {roue}, relâche un peu la pédale en fin de freinage."
            if e["perte_s"] >= SEUIL_PERTE_S:
                conseil = f"{nom_m}, tu bloques {roue}, freine plus progressivement, tu y perds {perte}."
        elif typ == "roue_libre":
            constat = "trop de roue libre entre le frein et les gaz"
            conseil = f"{nom_m}, trop de roue libre avant la corde, enchaîne frein et gaz, {perte} à gagner."
        elif typ == "abs":
            constat = "l'ABS travaille beaucoup au freinage"
            conseil = f"{nom_m}, l'ABS travaille beaucoup, appuie un peu moins fort sur la pédale."
        elif typ == "sous_virage":
            constat = "la voiture sous-vire en entrée"
            conseil = f"{nom_m}, la voiture sous-vire, freine plus droit et tourne un peu plus tard."
        elif typ == "survirage_entree":
            constat = "l'arrière décroche en entrée"
            conseil = f"{nom_m}, l'arrière décroche en entrée, relâche le frein plus doucement."
        elif typ == "sous_virage_sortie":
            constat = "la voiture sous-vire en sortie"
            conseil = f"{nom_m}, la voiture élargit en sortie, attends la corde pour accélérer fort."
        elif typ == "vitesse_mini":
            constat = "tu passes trop lentement à la corde"
            conseil = f"{nom_m}, garde plus de vitesse à la corde, tu y perds {perte}."
        elif typ == "patinage_ar":
            constat = "tu patines de l'arrière en sortie"
            conseil = f"{nom_m}, tu patines en sortie, dose les gaz plus progressivement, tu y perds {perte}."
        elif typ == "patinage_av":
            constat = "les roues avant patinent en sortie"
            conseil = f"{nom_m}, les roues avant patinent en sortie, accélère plus progressivement."
        elif typ == "tc":
            constat = "l'antipatinage coupe souvent en sortie"
            conseil = f"{nom_m}, l'antipatinage coupe en sortie, sois plus progressif sur les gaz."
        elif typ == "survirage":
            ou = "à la corde" if e["phase"] == "corde" else "en sortie"
            constat = f"l'arrière décroche {ou}"
            conseil = f"{nom_m}, l'arrière décroche {ou}, redresse le volant avant d'accélérer."
        elif typ == "gaz_tard":
            constat = f"tu remets les gaz à fond {_metres(val)} mètres plus tard"
            conseil = f"{nom_m}, remets les gaz {_metres(val)} mètres plus tôt, tu y perds {perte}."
        elif typ == "sortie_lente":
            constat = f"ta sortie est lente et te coûte du temps jusqu'au {suivant}"
            conseil = f"{nom_m}, soigne la sortie, elle te coûte {dixiemes(e.get('chaine_s', e['perte_s']))} jusqu'au virage suivant."
        elif typ in ("sortie_piste", "sortie_piste_entree"):
            constat = "tu mets les roues hors de la piste"
            conseil = f"{nom_m}, tu sors des limites, garde un peu de marge."
        elif typ == "limites":
            constat = "tu prends des points de limites de piste"
            conseil = f"{nom_m}, attention aux limites de piste, tu prends des points."
        else:
            constat = typ.replace("_", " ")
            conseil = f"{nom_m}, {constat}."
        mots = conseil.split()
        if len(mots) > 20:                       # garde-fou : la radio veut des phrases courtes
            conseil = conseil.split(", tu y perds")[0].rstrip(".") + "."
            if len(conseil.split()) > 20:
                conseil = " ".join(conseil.split()[:20]).rstrip(",") + "."
        return constat, conseil

    def priorite(self):
        """LA cause principale à annoncer (une seule), ou None.

        Plus grosse perte moyenne par tour parmi les erreurs récurrentes (≥ 3 tours sur 5), en
        sautant celles déjà annoncées qui n'ont pas empiré (marquer_annonce). Les limites de piste
        récurrentes ont un bonus (risque de pénalité)."""
        for e in self._recurrents():
            if e["perte_par_tour_s"] < 0.02 and e["type"] not in (
                    "limites", "sortie_piste", "sortie_piste_entree", "blocage_AVG", "blocage_AVD",
                    "blocage_ARG", "blocage_ARD", "patinage_ar"):
                continue
            a = self._annonces.get(e["cle"])
            if a and e["perte_par_tour_s"] < a["perte"] * 1.5 + 0.05:
                continue
            return {k: v for k, v in e.items() if not k.startswith("_")}
        return None

    def marquer_annonce(self, cle):
        """L'ingénieur a dit cette erreur à la radio : ne pas la redire tant qu'elle ne change pas."""
        e = next((x for x in self._recurrents() if x["cle"] == cle), None)
        r = self._resultat
        self._annonces[cle] = {"perte": e["perte_par_tour_s"] if e else 0.0,
                               "nom": e["nom"] if e else cle.split("@")[-1],
                               "virage": e["virage"] if e else None,
                               "propres": len(r["propres"]) if r else 0,
                               "dernier_propre": r["propres"][-1]["num"] if r and r["propres"] else None}

    def _suivre_progres(self):
        """Une erreur annoncée absente des 2 derniers tours propres -> « c'est mieux au virage 6 »."""
        r = self._resultat
        if not r or not self._annonces:
            return
        propres = r["propres"]
        for cle, a in list(self._annonces.items()):
            nums = [t["num"] for t in propres]
            apres = nums[nums.index(a["dernier_propre"]) + 1:] if a["dernier_propre"] in nums else nums[-2:]
            if len(apres) < 2:
                continue
            typ, n = cle.split("@")
            k = next((i for i, z in enumerate(self._zones) if str(z[0]) == n), None)
            if k is None:
                continue
            derniers = propres[-2:]
            if all(typ not in r["erreurs"][id(t)][k] for t in derniers):
                self._progres.append({"cle": cle, "virage": a["virage"], "nom": a["nom"],
                                      "texte": f"C'est mieux au {a['nom']}."})
                del self._annonces[cle]

    def progres(self):
        """Les progrès à féliciter (une fois chacun) : [{cle, virage, nom, texte}]."""
        res, self._progres = self._progres, []
        return res

    # ================================================================== ligne droite (en direct)
    def ligne_droite(self, ech=None):
        """Es-tu dans une ligne droite (gaz ≥ 90 %, volant ≤ 10 %, depuis 1,5 s) ? Moment idéal pour parler.

        → {en_ligne_droite, depuis_s, reste_m (avant le prochain freinage connu ou le prochain virage),
           nom (nom de la ligne droite si la carte le connaît)}"""
        ech = ech or self._dernier
        if not ech:
            return {"en_ligne_droite": False, "depuis_s": 0.0, "reste_m": None, "nom": None}
        if ech is not self._dernier:
            dans = ech["gaz"] >= LIGNE_DROITE_GAZ and abs(ech["volant"]) <= LIGNE_DROITE_VOLANT
            depuis = (ech.get("t", 0.0) - self._ld_debut) if (dans and self._ld_debut is not None) else 0.0
        else:
            depuis = (ech.get("t", 0.0) - self._ld_debut) if self._ld_debut is not None else 0.0
        d = ech["d"]
        reste = self._reste_avant_virage(d)
        nom = self.carte.nom_ligne_droite(d) if self.carte is not None else None
        return {"en_ligne_droite": depuis >= LIGNE_DROITE_S, "depuis_s": round(max(0.0, depuis), 2),
                "reste_m": _r(reste, 0), "nom": nom}

    def _reste_avant_virage(self, d):
        L = self.longueur or 0
        if self._fenetres:
            debuts = [f["f0"] * PAS_M for f in self._fenetres]
        elif self.carte is not None and self.carte.virages:
            debuts = [self.carte.zone_virage(v)[0] for v in self.carte.virages]
        else:
            return None
        devant = [x for x in debuts if x > d]
        return (min(devant) - d) if devant else (min(debuts) + L - d)

    # ================================================================== sorties pour les autres modules
    def historique_virages(self, n=10):
        """{n° de tour: {virage: {temps_s, phases: {freinage, entree, corde, sortie}}}} des derniers tours propres."""
        r = self._resultat
        if not r:
            return {}
        res = {}
        for t in r["propres"][-n:]:
            lignes = r["brut"][id(t)]["virages"]          # temps réels (non corrigés du rythme)
            res[t["num"]] = {z[0]: {"temps_s": round(sum(lignes[k][p] for p in PHASES), 3),
                                   "phases": {p: round(lignes[k][p], 3) for p in PHASES}}
                             for k, z in enumerate(self._zones)}
        return res

    def tour_theorique(self):
        r = self._resultat
        if not r or r.get("theorique") is None:
            return None
        return round(r["theorique"], 3)

    def effets_chaine(self):
        """Sorties lentes qui coûtent du temps jusqu'au virage suivant (récurrentes)."""
        r = self._resultat
        if not r:
            return []
        fen = r["propres"][-FENETRE_RECURRENCE:]
        res = []
        if len(fen) < RECURRENCE_MIN:
            return res
        for k, z in enumerate(self._zones):
            chaines = [r["erreurs"][id(t)][k]["_chaine"] for t in fen]
            utiles = [c for c in chaines if c >= SEUIL_CHAINE_S]
            if len(utiles) < RECURRENCE_MIN:
                continue
            suivant = self._zones[k + 1] if k + 1 < len(self._zones) else self._zones[0]
            perte = sum(utiles) / len(utiles)
            res.append({"virage": z[0], "nom": z[1], "vers": suivant[0], "vers_nom": suivant[1],
                        "perte_s": round(perte, 2), "recurrence": f"{len(utiles)} tours sur {len(fen)}",
                        "texte": f"la sortie du {z[1]} te coûte {dixiemes(perte)} jusqu'au {suivant[1]}"})
        return sorted(res, key=lambda e: -e["perte_s"])

    def analyse(self):
        """Bilan complet, sérialisable en JSON (pour l'ingénieur et le débrief)."""
        r = self._resultat
        if not r or not r["propres"]:
            return {"tours_analyses": len(r["propres"]) if r else 0, "reference": None, "par_virage": {},
                    "priorite": None, "effets_chaine": [], "roues": {}, "tour_theorique_s": None, "conseils": []}
        propres = r["propres"]
        recurrents = self._recurrents()
        par_virage = {}
        roues = {nom: {"blocages": 0, "patinage": 0} for nom in ROUES}
        for k, z in enumerate(self._zones):
            ms = [r["mesures"][id(t)][k] for t in propres]
            errs = [r["erreurs"][id(t)][k] for t in propres]
            pertes = [e["_pertes"] for e in errs]
            phases = {p: round(_moyenne([x[p] for x in pertes]), 3) for p in PHASES}
            blocages = {nom: sum(1 for e in errs if f"blocage_{nom}" in e) for nom in ROUES}
            patinage = {nom: 0 for nom in ROUES}
            for e in errs:
                for nom in (e.get("patinage_ar") or {}).get("roues", []):
                    patinage[nom] += 1
                if "patinage_av" in e:
                    patinage["AVG"] += 1
                    patinage["AVD"] += 1
            for nom in ROUES:
                roues[nom]["blocages"] += blocages[nom]
                roues[nom]["patinage"] += patinage[nom]
            temps_virage = [sum(r["segs"][id(t)]["virages"][k][p] for p in PHASES) for t in propres[-5:]]
            f = self._fenetres[k]
            abs_pct = []
            tc_pct = []
            for t, m in zip(propres, ms):
                cf = list(range(m["bs"], m["rel"] + 1)) if m["freine"] else []
                abs_pct.append(100 * sum(t["abs"][i] for i in cf) / len(cf) if cf else 0.0)
                cs = list(range(m["ia"], min(len(t["v"]), m["ft"] + 10)))
                tc_pct.append(100 * sum(t["tc"][i] for i in cs) / len(cs) if cs else 0.0)
            par_virage[z[0]] = {
                "nom": z[1],
                "perte_moy_s": round(sum(phases.values()), 3),
                "phases": phases,
                "chaine_s": round(_moyenne([e["_chaine"] for e in errs]), 3),
                "freinage_m": _r(_mediane([m["freinage_m"] for m in ms]), 0),
                "trail_braking_pct": _r(_moyenne([m["trail_pct"] for m in ms]), 0),
                "vitesse_mini": _r(_mediane([m["vmin"] for m in ms]), 1),
                "roue_libre_s": _r(_moyenne([m["coast_s"] for m in ms]), 2),
                "remise_gaz_m": _r(_mediane([m["remise_gaz_m"] for m in ms]), 0),
                "blocages": blocages, "patinage": patinage,
                "abs_pct": _r(_moyenne(abs_pct), 0), "tc_pct": _r(_moyenne(tc_pct), 0),
                "sous_virage": sum(1 for e in errs if "sous_virage" in e or "sous_virage_sortie" in e),
                "survirage": sum(1 for e in errs if "survirage" in e or "survirage_entree" in e),
                "sorties": sum(1 for e in errs if "sortie_piste" in e or "sortie_piste_entree" in e),
                "limites": sum(e["limites"]["valeur"] for e in errs if "limites" in e),
                "regularite_s": round(statistics.pstdev(temps_virage), 3) if len(temps_virage) >= 2 else None,
                "debut_freinage_m": round(f["f0"] * PAS_M), "corde_m": round(f["ia"] * PAS_M),
                "recurrents": [{k2: v for k2, v in e.items() if not k2.startswith("_") and k2 not in ("virage", "nom")}
                               for e in recurrents if e["virage"] == z[0]],
            }
        meilleur = min(t["temps"] for t in propres)
        conseils = [e["conseil"] for e in recurrents if e["perte_par_tour_s"] >= 0.02 or e["_score"] > e["perte_par_tour_s"]][:3]
        return {
            "tours_analyses": len(propres),
            "reference": {"methode": f"meilleur temps de chaque phase sur les {TOURS_REFERENCE} derniers tours propres",
                          "tours_propres": len(propres), "meilleur_tour_s": round(meilleur, 3)},
            "par_virage": par_virage,
            "priorite": self.priorite(),
            "effets_chaine": self.effets_chaine(),
            "roues": roues,
            "tour_theorique_s": self.tour_theorique(),
            "conseils": conseils,
        }

    # ================================================================== habitudes (entre sessions)
    def habitudes(self):
        """Résumé compact des erreurs récurrentes par virage (à enregistrer entre les sessions)."""
        res = {"version": 1, "tours": len(self._resultat["propres"]) if self._resultat else 0, "virages": {}}
        for e in self._recurrents():
            v = res["virages"].setdefault(str(e["virage"]), {"nom": e["nom"], "erreurs": {}})
            v["erreurs"][e["type"]] = {"tours": e["nb_tours"], "sur": e["sur"], "perte_s": e["perte_s"],
                                       "phase": e["phase"], "constat": e["constat"]}
        return res

    def charger_habitudes(self, h):
        """Habitudes d'une session précédente (dict de habitudes()) : « comme la dernière fois... »."""
        self._habitudes_prec = h if isinstance(h, dict) else {}

    def _habitude_precedente(self, zone, typ):
        virages = self._habitudes_prec.get("virages") or {}
        v = virages.get(str(zone[0]))
        if v is None:                                  # même virage retrouvé par son nom
            v = next((x for x in virages.values() if x.get("nom") == zone[1]), None)
        return (v or {}).get("erreurs", {}).get(typ)

    def rappels_habitudes(self):
        """Phrases pour le début de session : « La dernière fois, tu bloquais l'avant gauche au virage 2 »."""
        res = []
        for v in (self._habitudes_prec.get("virages") or {}).values():
            for e in v.get("erreurs", {}).values():
                if e.get("constat"):
                    res.append((e.get("perte_s") or 0, f"La dernière fois, {e['constat']} au {v.get('nom')}."))
        return [t for _, t in sorted(res, key=lambda x: -x[0])]

    # ================================================================== fiche réglage
    def symptomes(self):
        """Symptômes pour une fiche « symptôme → réglage » :
        [{type, phase (entree|milieu|sortie|None), vitesse (lente|rapide|None), frequence 0..1, virages}]"""
        r = self._resultat
        if not r or not r["propres"]:
            return []
        propres = r["propres"]
        groupes = {}
        for k, z in enumerate(self._zones):
            vmin = _mediane([r["mesures"][id(t)][k]["vmin"] for t in propres])
            vitesse = "lente" if vmin is not None and vmin < 115 else "rapide" if vmin is not None and vmin >= 140 else None
            for t in propres:
                e = r["erreurs"][id(t)][k]
                trouves = set()
                if "sous_virage" in e:
                    trouves.add(("sous_virage", e["sous_virage"].get("zone", "entree")))
                if "sous_virage_sortie" in e:
                    trouves.add(("sous_virage", "sortie"))
                if "survirage" in e:
                    trouves.add(("survirage", e["survirage"].get("zone", "sortie")))
                if "survirage_entree" in e:
                    trouves.add(("survirage", e["survirage_entree"].get("zone", "entree")))
                if any(f"blocage_{x}" in e for x in ("AVG", "AVD")):
                    trouves.add(("blocage_av", "entree"))
                if any(f"blocage_{x}" in e for x in ("ARG", "ARD")):
                    trouves.add(("blocage_ar", "entree"))
                if "patinage_ar" in e:
                    trouves.add(("patinage_ar", "sortie"))
                for typ, phase in trouves:
                    g = groupes.setdefault((typ, phase, vitesse), {"tours": set(), "virages": {}})
                    g["tours"].add(id(t))
                    g["virages"][z[0]] = g["virages"].get(z[0], 0) + 1
        res = []
        for (typ, phase, vitesse), g in groupes.items():
            freq = len(g["tours"]) / len(propres)
            virages = sorted(n for n, c in g["virages"].items() if c / len(propres) >= 0.3)
            if freq >= 0.3 and virages:
                res.append({"type": typ, "phase": phase, "vitesse": vitesse, "frequence": round(freq, 2),
                            "virages": virages})
        return sorted(res, key=lambda s: -s["frequence"])


# ===================================================================== utilitaires
def _combler(tab, connus, nb):
    """Remplit les cases vides par interpolation linéaire entre les cases connues (tour circulaire)."""
    for a, b in zip(connus, connus[1:] + [connus[0] + nb]):
        if b - a <= 1:
            continue
        va, vb = tab[a], tab[b % nb]
        if va is None or vb is None:
            continue
        for j in range(a + 1, b):
            tab[j % nb] = va + (vb - va) * (j - a) / (b - a)
    for i in range(nb):
        if tab[i] is None:
            tab[i] = 0.0


def _decalage_freinage(v, v_ref, bs_ref, rel_ref):
    """De combien de mètres la courbe de freinage de ce tour est AVANCÉE par rapport à la référence.

    Plutôt que le moment exact où la pédale s'enfonce (imprécis à 10 Hz : 9 m entre deux mesures
    à 330 km/h), on compare les COURBES DE VITESSE, qui sont lisses : pour chaque vitesse atteinte
    par la référence pendant son freinage, on cherche où ce tour atteint la même vitesse. La médiane
    des écarts donne le décalage (+ = tu freines plus tôt, - = plus tard)."""
    ecarts = []
    nb = len(v)
    for i in range(bs_ref + 2, rel_ref):
        cible = v_ref[i]
        for j in range(max(1, i - 12), min(nb - 1, i + 12)):
            if v[j - 1] >= cible > v[j] or v[j - 1] > cible >= v[j]:
                p = (j - 1) + (v[j - 1] - cible) / (v[j - 1] - v[j])
                ecarts.append((i - p) * PAS_M)
                break
    return _mediane(ecarts) or 0.0


def detecter_zones(v, fenetre=30, chute_kmh=20.0):
    """Virages repérés sur une courbe de vitesse en cases de 5 m (sans carte) : chaque creux marqué.

    Creux = minimum sur ± 150 m et au moins 20 km/h sous le maximum des 400 m précédents ; deux creux
    à moins de 250 m (chicane) n'en font qu'un (le plus lent). Renvoie [(début, fin, apex)] en cases,
    début / fin = point le plus rapide entre deux virages."""
    nb = len(v)
    if nb < 50:
        return []
    lisse = [sum(v[(i + j) % nb] for j in (-1, 0, 1)) / 3 for i in range(nb)]
    creux = []
    for i in range(nb):
        x = lisse[i]
        if any(lisse[(i + j) % nb] < x for j in range(-fenetre, fenetre + 1) if j):
            continue
        avant = max(lisse[(i - j) % nb] for j in range(1, 81))
        if avant - x < chute_kmh:
            continue
        if creux and i - creux[-1] < 50:
            if x < lisse[creux[-1]]:
                creux[-1] = i
            continue
        creux.append(i)
    if len(creux) < 2:
        return []
    limites = []
    for a, b in zip(creux, creux[1:]):
        limites.append(max(range(a + 1, b), key=lambda i: lisse[i]) if b - a > 1 else a)
    zones = []
    debut = max(range(0, creux[0] + 1), key=lambda i: lisse[i])
    for k, apex in enumerate(creux):
        fin = limites[k] if k < len(limites) else max(range(apex, nb), key=lambda i: lisse[i])
        zones.append((debut, max(fin, apex + 1), apex))
        debut = fin
    return zones
