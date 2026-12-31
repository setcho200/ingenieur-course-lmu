"""
FORCE MAJEURE : la course ne se passe plus comme prévu (dégâts, crevaison, pluie au seuil, arrêt anticipé).

Deux situations, celles que le pilote a décrites :
  - il reste en piste : on mesure ce que le dégât lui coûte VRAIMENT (ses temps de passage tous les 50 m, avant et
    après le choc), puis on compare en secondes, jusqu'à l'arrivée, réparer maintenant, au prochain arrêt, ou jamais ;
  - il demande un arrêt (bouton du jeu, lu dans mPitState, ou « box » dit à la radio) : tout de suite ce qu'on
    remplace, le temps perdu et la place à la sortie.

Règles de parole : une phrase courte par étape, rien si le dégât ne coûte rien, priorité 1 seulement pour un danger ou
un arrêt à faire maintenant. Pendant l'urgence, les annonces secondaires se taisent (autorise). Un message dépassé
est remplacé par le suivant, jamais empilé.

Tout est calculé en local, sans IA. Une donnée qui manque n'est jamais inventée, et une erreur ici ne coupe
jamais le suivi de course.

Pas vérifié dans le vrai jeu : durée de réparation (API web du jeu, « damage »), nom de la ligne « DAMAGE » du menu.
"""

import re
import statistics

from . import plan_course
from .arret_precis import reparations

FORCE_CHOC = 3000              # HYPOTHÈSE : en dessous, simple vibreur / contact léger
FORCE_GROS_CHOC = 12000
NOMS_ROUES = {"AVG": "avant gauche", "AVD": "avant droit", "ARG": "arrière gauche", "ARD": "arrière droit"}
CATEGORIES = ("degats", "arret")   # nos annonces : une nouvelle remplace celle qui attend encore

BILAN_APRES_S = 4.0            # l'API web du jeu est relue toutes les 2 s : on laisse arriver les dégâts détaillés
MESURE_APRES_S = 15.0          # tête-à-queue, remise en vitesse : ce temps perdu ne reviendra pas, on ne le compte pas
CONFIRMATION_S = 0.4           # une pression peut lire 0 une image : une crevaison dure
AERO_NOTABLE_PCT = 10
SUSPENSION_NOTABLE_PCT = 10
PERTE_MINI_S = 0.3             # par tour : en dessous, c'est la régularité normale d'un pilote
PERTE_FORTE_S = 4.0            # par tour : inutile d'attendre un tour entier pour conclure
TOURS_MESURE = 5               # au-delà, pneus et essence ont trop changé depuis les tours de référence
MARGE_CHANGER_AVIS_S = 10.0    # une fois l'avis donné, on n'en change pas pour quelques secondes
MARGE_DECISION_S = 3.0         # on ne fait rentrer que si le gain dépasse le bruit des mesures
REPARATION_DEFAUT_S = 30.0     # HYPOTHÈSE (guide trophi.ai : « au moins 30 s »), si le jeu ne donne pas la durée
REDITE_S = 60.0                # plusieurs chocs de suite : le même bilan n'est pas redit
TROP_TARD = 0.93               # au-delà de cette part du tour, l'entrée des stands est trop proche
PAS_CP_M = 50.0
PLUIE_TENUE_S, SEC_TENU_S = 20.0, 60.0


def _roues(noms):
    noms = [NOMS_ROUES.get(r, r) for r in noms]
    return " et ".join(noms)


def duree_orale(s):
    """0.83 -> « 8 dixièmes » ; 1.4 -> « 1 seconde et demie » ; 3.2 -> « 3 secondes »."""
    if s < 0.95:
        n = max(1, round(s * 10))
        return f"{n} dixième{'s' if n > 1 else ''}"
    demi = round(s * 2) / 2 if s < 3 else round(s)
    n = int(demi)
    return f"{n} seconde{'s' if n > 1 else ''}" + (" et demie" if demi > n else "")


class Urgence:
    def __init__(self, suivi):
        self.suivi = suivi
        self.erreur = None
        self.arret_demande = False     # le jeu dit que l'arrêt est demandé (bouton box)
        self.box_conseille = None      # tours complets quand on lui a dit « box » : le plan ne le répète pas ce tour-là
        self.quoi_dit = None           # (tours complets, « plein, pneus neufs ») : déjà dit, inutile de répéter
        self.immediat = []             # causes qui imposent de rentrer
        self.dommages = {}             # {"aero", "suspension", "carrosserie"} : valeurs actuelles
        self.decision = None           # dernière décision calculée
        self._vus = {}                 # causes immédiates en attente de confirmation
        self._choc = None              # {"et", "force", "avant"} : choc dont on attend le bilan
        self._critique_jusqua = None
        self._box_dit = None
        self._pluie = None
        self._decide_vu = None
        self._annonce = None           # (choix, perte) de la dernière décision dite
        self._reparation_promise = False
        self._dernier_bilan = None     # (texte, et) : deux chocs à la suite, un seul bilan
        self._avant_choc = None        # sa moyenne sur ses derniers tours propres d'avant le choc
        self._raz_mesure(None)
        self._reference = None         # ses temps d'avant le choc, gardés pendant toute la mesure
        self._saine, self._saine_tour = None, None

    # ================================================================== appelé à chaque lecture
    def observer(self, etat, ancien, et):
        """Ne lève jamais : une urgence mal lue ne doit pas priver le pilote du reste."""
        try:
            self._observer(etat, ancien or {}, et)
            self.erreur = None
        except Exception as err:
            self.erreur = f"force majeure : {type(err).__name__} {err}"

    def _observer(self, etat, ancien, et):
        j, aj = etat["joueur"], ancien.get("joueur") or {}
        stands = bool(j.get("aux_stands"))
        if aj.get("aux_stands") and not stands:
            self._sortie_des_stands(etat, et)
        self._garder_reference()
        self._suivre_dommages(etat, ancien, et, stands)
        if not stands:
            self._causes_immediates(etat, et)
            self._bilan_du_choc(etat, et)
            self._mesurer(etat, et)
            self._pneus_et_pluie(etat, et)
        self._suivre_bouton(j, aj, et)
        if not stands and not self.arret_demande:
            self._aviser(etat, et)

    # ------------------------------------------------------------------ parler
    @property
    def en_course(self):
        return bool(self.suivi.dernier.get("session", {}).get("est_course"))

    def _dire(self, cle, priorite, categorie, texte):
        s = self.suivi
        if ("fm",) + cle in s._deja_alerte:
            return
        for a in [a for a in s.alertes if a[1] in CATEGORIES]:
            s.alertes.remove(a)
        s._alerte(("fm",) + cle, priorite, categorie, texte)

    def _noter(self, etat, et, texte):
        self.suivi._evenement(et, etat["joueur"]["tours_completes"] + 1, texte)

    def autorise(self, priorite, categorie):
        """Le reste de la radio peut-il parler ? Pendant une urgence ou un arrêt demandé : l'essentiel seulement."""
        if priorite <= 1 or categorie in CATEGORIES:
            return True
        et = self.suivi.dernier_et or 0
        if self.arret_demande or (self._critique_jusqua is not None and et < self._critique_jusqua):
            return False
        # Voiture abîmée : ses temps ne disent plus rien de son pilotage
        return not (categorie in ("coaching", "pilotage") and (self.immediat or (self._perte or 0) >= PERTE_MINI_S))

    @property
    def active(self):
        return bool(self.immediat or self._choc or self.degats_notables() or (self._perte or 0) >= PERTE_MINI_S)

    # ------------------------------------------------------------------ dégâts
    @staticmethod
    def _lire_dommages(dg):
        susp = [x for x in dg.get("suspension_degats_pct") or [] if x is not None]
        zones = [x for x in (dg.get("carrosserie") or {}).values() if x]
        return {"aero": dg.get("aero_degats_pct"), "suspension": max(susp) if susp else None,
                "carrosserie": sum(zones), "zone_max": max(zones) if zones else 0}

    def _suivre_dommages(self, etat, ancien, et, stands):
        dg, adg = etat.get("degats") or {}, ancien.get("degats") or {}
        avant, lu = self.dommages, self._lire_dommages(dg)
        for cle in ("aero", "suspension"):      # l'API du jeu se tait un instant : on garde la dernière valeur
            if lu[cle] is None:
                lu[cle] = avant.get(cle)
        self.dommages = lu
        if not ancien.get("joueur") or stands:
            return
        for zone, n in (dg.get("carrosserie") or {}).items():
            if n > (adg.get("carrosserie") or {}).get(zone, 0):
                self._noter(etat, et, f"Dégâts carrosserie {zone} ({'importants' if n >= 2 else 'légers'}).")
        choc = dg.get("dernier_choc_temps_s")
        force = (dg.get("dernier_choc_force") or 0) if choc and choc != adg.get("dernier_choc_temps_s") else 0
        if force >= FORCE_CHOC:
            self._noter(etat, et, f"{'Gros choc' if force >= FORCE_GROS_CHOC else 'Choc'} (force {force}).")
        aggrave = any((lu[c] or 0) >= (avant.get(c) or 0) + seuil and avant.get(c) is not None
                      for c, seuil in (("aero", 3), ("suspension", 5), ("carrosserie", 1)))
        if force >= FORCE_CHOC or aggrave:
            if self._choc is None:
                self._choc = {"et": et, "force": force, "avant": avant}
                if self._reference is None:
                    self._reference = self._saine
                    propres = [t["temps"] for t in self.suivi.tours_joueur if t.get("propre") and t.get("temps")][-3:]
                    self._avant_choc = (sum(propres) / len(propres), len(propres), etat["joueur"]["tours_completes"]) if propres else None
            else:
                self._choc["force"] = max(force, self._choc["force"])
            self._raz_mesure(et + MESURE_APRES_S)

    def degats_notables(self, avant=None):
        d, a = self.dommages, avant or {}
        return ((d.get("aero") or 0) >= AERO_NOTABLE_PCT and (d.get("aero") or 0) > (a.get("aero") or 0)
                or (d.get("suspension") or 0) >= SUSPENSION_NOTABLE_PCT and (d.get("suspension") or 0) > (a.get("suspension") or 0)
                or (d.get("zone_max") or 0) >= 2 and d["carrosserie"] > (a.get("carrosserie") or 0))

    @property
    def abimee(self):
        d = self.dommages
        return bool(d.get("aero") or d.get("suspension") or d.get("carrosserie"))

    def _quoi_touche(self):
        d = self.dommages
        if (d.get("suspension") or 0) >= SUSPENSION_NOTABLE_PCT:
            return "Suspension touchée"
        return "Aéro touché" if (d.get("aero") or 0) >= AERO_NOTABLE_PCT else "Carrosserie touchée"

    def _causes_immediates(self, etat, et):
        dg = etat.get("degats") or {}
        causes = [("roue", tuple(dg.get("roues_detachees") or ())), ("crevaison", tuple(dg.get("crevaisons") or ())),
                  ("aileron", ("arrière",) if dg.get("pieces_detachees") else ())]
        presentes = [c for c in causes if c[1]]
        self._vus = {c: self._vus.get(c, et) for c in presentes}
        confirmees = [c for c in presentes if et - self._vus[c] >= CONFIRMATION_S]
        nouvelles = [c for c in confirmees if c not in self.immediat]
        self.immediat = confirmees
        if not nouvelles:
            return
        self._critique_jusqua = et + 20
        genre, quoi = nouvelles[0]
        texte = {"roue": "Roue perdue", "crevaison": f"Crevaison {_roues(quoi)}", "aileron": "Aileron arraché"}[genre]
        for g, q in nouvelles:
            self._noter(etat, et, {"roue": f"Roue perdue {', '.join(q)}.", "crevaison": f"Crevaison {', '.join(q)}.",
                                   "aileron": "Aileron arrière arraché."}[g])
        suite = ". Roule doucement." if self.arret_demande else ". Roule doucement, box."
        self._dire((genre, quoi, etat["joueur"].get("arrets")), 1, "degats", texte + suite)

    def _bilan_du_choc(self, etat, et):
        c = self._choc
        if c is None or et - c["et"] < BILAN_APRES_S:
            return
        self._choc = None
        notable = self.degats_notables(c["avant"])
        if not self.abimee:
            self._raz_mesure(None)
            self._reference = None
        if self.immediat or self.arret_demande:
            return      # l'essentiel est déjà dit
        if notable:
            self._critique_jusqua = et + 10
            suite = "Reste en piste, je mesure la perte." if self._reference else "Dis-moi si elle reste conduisible."
            texte = f"{self._quoi_touche()}. {suite}"
            deja, self._dernier_bilan = self._dernier_bilan, (texte, et)
            if deja is None or deja[0] != texte or et - deja[1] > REDITE_S:
                self._dire(("bilan", c["et"]), 2, "degats", texte)
        elif c["force"] >= FORCE_GROS_CHOC and not self.abimee:
            self._dire(("bilan", c["et"]), 2, "degats", "Rien de cassé.")

    # ------------------------------------------------------------------ mesurer ce que ça coûte
    def _raz_mesure(self, debut):
        self._mesure_des = debut            # None : rien à mesurer
        self._segments = []                 # (écart, temps de référence) de chaque tranche de 50 m mesurée
        self._dernier_k = None
        self._perte = None                  # s par tour, une fois la mesure sûre
        self._trafic_vu = 0.0
        self._controle = 0.0

    def _garder_reference(self):
        """Voiture saine : on retient son rythme à chaque tour propre. Le chercher au moment du choc ne suffit pas,
        après un arrêt ou un full course yellow il n'y a plus de tour propre récent. Voiture abîmée : on n'y touche plus."""
        if self._choc or self._mesure_des is not None or self.degats_notables() or (self._perte or 0) >= PERTE_MINI_S:
            return
        num = next((t["num"] for t in reversed(self.suivi.tours_joueur[-3:]) if t.get("propre")), None)
        if num is not None and num != self._saine_tour:
            self._saine_tour = num
            self._saine = self._temps_de_reference() or self._saine

    def _temps_de_reference(self):
        """Temps habituel (médiane des derniers tours propres) sur chaque tranche de 50 m."""
        s = self.suivi
        moi = s.voitures.get(s.dernier["joueur"]["_id"])
        propres = {t["num"] - 1 for t in s.tours_joueur if t.get("propre")}
        listes = [cp for n, cp in moi.cp.items() if n in propres] if moi else []
        if not listes:
            return None
        ref = [None]
        for k in range(1, len(listes[0])):
            x = [cp[k] - cp[k - 1] for cp in listes if len(cp) > k and cp[k] is not None and cp[k - 1] is not None]
            ref.append(statistics.median(x) if x else None)
        return ref if sum(x is not None for x in ref) > 0.8 * len(ref) else None

    def _mesurer(self, etat, et):
        if self._mesure_des is None or et < self._mesure_des or not self._reference or et - self._controle < 1:
            return
        self._controle = et
        s, ref = self.suivi, self._reference
        j = etat["joueur"]
        moi = s.voitures.get(j["_id"])
        n = len(ref)
        fin = j["tours_completes"] * n + min(n - 1, int((j.get("distance_tour_m") or 0) // PAS_CP_M))
        debut, self._dernier_k = self._dernier_k, fin
        dr = etat.get("drapeaux") or {}
        trafic = (s.tour_en_cours or {}).get("trafic_s", 0.0)
        gene, self._trafic_vu = trafic > self._trafic_vu, trafic
        if debut is None or fin <= debut or gene or dr.get("full_course_yellow") or dr.get("drapeau_rouge") \
                or (dr.get("jaunes_par_secteur") or {}).get(f"S{j.get('secteur_actuel')}"):
            return      # ralenti par la course, pas par le dégât
        for x in range(debut + 1, fin + 1):
            cp, k = moi.cp.get(x // n), x % n
            if not k or not cp or ref[k] is None or cp[k] is None or cp[k - 1] is None:
                continue
            ecart = cp[k] - cp[k - 1] - ref[k]
            self._segments.append((max(-0.5 * ref[k], min(0.5 * ref[k], ecart)), ref[k]))     # une faute ne pèse pas tout
        tour = sum(x for x in ref if x is not None)
        vu = sum(r for _, r in self._segments)
        if vu <= 0:
            return
        perte = sum(d for d, _ in self._segments) / vu * tour
        if vu >= TOURS_MESURE * tour:
            self._mesure_des = None     # assez vu : plus tard, l'usure et l'essence fausseraient la comparaison
        if vu >= 0.9 * tour or (vu >= 0.4 * tour and perte >= PERTE_FORTE_S):
            self._perte = max(0.0, perte)

    @property
    def perte_par_tour(self):
        return None if self._perte is None else round(self._perte, 2)

    # ------------------------------------------------------------------ décider
    def reparation_s(self):
        """Durée de réparation donnée par le jeu, ou None. 0 alors que la voiture est abîmée : réparation décochée."""
        r = (self.suivi.dernier.get("degats") or {}).get("reparation_estimee_s")
        if r is None or r != r or r < 0 or (r < 1 and (self.degats_notables() or (self._perte or 0) >= PERTE_MINI_S)):
            return None
        return r

    def _reparation_decochee(self):
        menu = (self.suivi.dernier.get("carburant") or {}).get("menu_stands") or {}
        return any("damage" in str(k).lower() and re.search(r"\bnot?\b|\bnone\b|n't", str(v).lower())
                   for k, v in menu.items())

    def calculer(self):
        """Compare réparer maintenant, au prochain arrêt, ou jamais, en secondes jusqu'à l'arrivée. {} si on ne sait pas."""
        s = self.suivi
        if not self.en_course or not s.dernier.get("joueur"):
            return {}
        p = plan_course.analyse(s)
        restant = s.analyse_strategie().get("tours_avant_arrivee")
        if not p or p.get("infaisable") or restant is None:
            return {}
        cb = s.analyse_carburant()
        ici = max(0.0, restant - max(0.0, 0.95 - cb["fraction_tour"]))    # à compter de la prochaine entrée des stands
        perte = self._perte or 0.0
        reparation = self.reparation_s()
        r = reparation
        if r is None:       # réparation décochée dans le menu : la somme des pièces abîmées, telles que relevées dans le jeu
            r = sum(p["duree_s"] for p in reparations(s.dernier.get("degats"))) or REPARATION_DEFAUT_S
        cout_fcy = plan_course.cout_sous_fcy(s) if p.get("fcy") else 1.0
        obligatoire = p["rester_s"] >= plan_course.IMPOSSIBLE / 2
        options = {"maintenant": p["arret_s"] - (0.0 if obligatoire else p["rester_s"]) + r * cout_fcy}
        prochain = None
        if not obligatoire:
            options["jamais"] = perte * ici
            suivants = [a for a in p["arrets"] if a["dans_tours"] >= 1]
            if not p["box"] and suivants:
                prochain = suivants[0]["dans_tours"]
                options["prochain_arret"] = perte * min(prochain, ici) + r
            elif p["box"]:      # il s'arrête de toute façon : la seule question est de réparer ou non
                options["maintenant"] = r * cout_fcy
        choix = min(options, key=options.get)
        if self.immediat or obligatoire:
            choix = "maintenant"
        elif choix == "maintenant" and not p["box"]:
            autre = min((k for k in options if k != "maintenant"), key=options.get)
            if options[autre] - options["maintenant"] < MARGE_DECISION_S:
                choix = autre
        return {"choix": choix, "options": {k: round(v, 1) for k, v in options.items()}, "perte_par_tour_s": self.perte_par_tour,
                "reparation_s": reparation, "prochain_arret_dans": prochain, "tours_restants": ici, "plan": p,
                "fcy": bool(p.get("fcy")), "obligatoire": obligatoire,
                # arrêt décidé : réparer rapporte-t-il d'ici l'arrivée ?
                "reparer": bool(self.immediat) or (perte * ici > r * cout_fcy if self._perte is not None
                                                   else self.degats_notables())}

    def _aviser(self, etat, et):
        """Le verdict, une fois la perte mesurée ; puis seulement si la décision change."""
        if self._perte is None or self.immediat:
            return
        j = etat["joueur"]
        fraction = (j.get("distance_tour_m") or 0) / (self.suivi.longueur or 1)
        fcy = bool((etat.get("drapeaux") or {}).get("full_course_yellow"))
        # une fois par demi-tour, et toutes les 10 s sous full course yellow (l'arrêt coûte moins cher)
        cle = ("fcy", int(et / 10)) if fcy else (j["tours_completes"], fraction >= 0.5)
        if cle == self._decide_vu:
            return
        self._decide_vu = cle
        self.decision = d = self.calculer()
        perte, choix = self._perte, d.get("choix")
        relais = self.suivi.relais[-1]["num"] if self.suivi.relais else 0
        if ("plan", relais) in self.suivi._deja_alerte:
            return      # « box » vient d'être dit, réparation comprise : rien à ajouter
        deja, pire = self._annonce is not None, False
        if not deja:
            self._annonce = (choix, perte, fcy)
            if perte < PERTE_MINI_S:
                if self.degats_notables():      # on lui avait promis une réponse
                    self._dire(("verdict", et), 2, "degats", "Tu ne perds rien. On continue.")
                return
        else:
            c0, p0, fcy0 = self._annonce
            pire = perte >= PERTE_MINI_S and perte - p0 >= max(1.0, 0.5 * p0)
            o = d.get("options") or {}
            gain = min([v for k, v in o.items() if k != "maintenant"], default=0) - o.get("maintenant", 0)
            change = choix == "maintenant" and (gain >= MARGE_CHANGER_AVIS_S if c0 != "maintenant" else fcy and not fcy0)
            if not pire and not change:
                return
            self._annonce = (choix, perte, fcy)
        if choix == "maintenant" and not d["reparer"]:
            return      # c'est l'arrêt normal : le plan de course l'annonce
        if choix == "maintenant":
            self.box_conseille = j["tours_completes"]
        texte = self.phrase_decision(d, fraction)
        if deja and not pire:
            texte = texte.split(" au tour. ", 1)[-1]      # la perte n'a pas bougé : seulement le nouvel avis
        self._dire(("verdict", et), 1 if choix == "maintenant" else 2, "arret" if choix == "maintenant" else "degats", texte)

    def phrase_decision(self, d=None, fraction=None):
        d = d if d is not None else self.decision or {}
        if self.immediat:
            return "Box maintenant."
        if self._perte is None:
            return "Reste en piste, je mesure encore."
        if self._perte < PERTE_MINI_S:
            return "Tu ne perds rien. On continue."
        t = f"Tu perds {duree_orale(self._perte)} au tour."
        choix = d.get("choix")
        if choix == "maintenant":
            if fraction is None:
                fraction = (self.suivi.dernier["joueur"].get("distance_tour_m") or 0) / (self.suivi.longueur or 1)
            quand = "au prochain tour" if fraction > TROP_TARD else "ce tour"
            return f"{t} Box {quand}, on répare{' sous jaune' if d.get('fcy') else ''}."
        if choix == "prochain_arret":
            n = d["prochain_arret_dans"]
            return f"{t} On répare à l'arrêt, dans {n} tour{'s' if n > 1 else ''}."
        if choix == "jamais":
            return f"{t} Réparer coûterait plus, on continue."
        return t

    # ------------------------------------------------------------------ « box »
    def _suivre_bouton(self, j, aj, et):
        demande = j.get("etat_stands") == "demandé" and not j.get("aux_stands")
        avant, self.arret_demande = self.arret_demande, demande
        if demande and not avant and aj:
            relais = self.suivi.relais[-1]["num"] if self.suivi.relais else 0
            cle = (relais, j["tours_completes"])
            if self._box_dit != cle:        # bouton appuyé deux fois dans le tour : dit une seule fois
                self._box_dit = cle
                self._dire(("box", et), 1, "arret", self.reponse_box())
        elif avant and not demande and not j.get("aux_stands"):
            self._box_dit = None
            for a in [a for a in self.suivi.alertes if a[1] == "arret"]:    # annulé : la réponse n'a plus de sens
                self.suivi.alertes.remove(a)

    def _pneus_meteo(self):
        """« pneus pluie », « slicks », ou None si la monte actuelle convient."""
        mt = self.suivi.analyse_meteo()
        if not mt.get("avis_pneus"):
            return None
        return "pneus pluie" if mt.get("pneus_pluie_conseilles") else "slicks"

    def quoi_faire(self, a, reparer=None, pneus=True):
        """Ce que l'arrêt comprend, réparation et pneus de circonstance compris.
        pneus=False : n'en parler que si c'est évident (usés, crevaison, piste mouillée), il n'a rien demandé."""
        meteo = self._pneus_meteo()
        force = bool(meteo or any(c in ("crevaison", "roue") for c, _ in self.immediat))
        a = dict(a, pneus=bool(a.get("pneus") or force))
        quoi = plan_course.quoi_faire(a)
        if meteo:
            quoi = quoi.replace("pneus neufs", meteo)
        if not pneus and not force and not a.get("pneus_uses"):
            quoi = quoi.replace(", pneus neufs", "").replace(", garde les pneus", "")
        if reparer is None:
            reparer = self.abimee and bool((self.calculer() or {}).get("reparer"))
        if reparer:
            quoi += ", on répare"
        elif self.degats_notables():
            quoi += ", sans réparer"
        return quoi

    def reglages(self, essence=True, energie=True, pneus=False):
        """« Je mets quoi à l'arrêt ? » : l'énergie et l'essence du prochain arrêt, puis seulement ce qui est évident
        (pneus usés, crevés ou de la mauvaise gomme, dégâts à réparer). None : pas encore de quoi répondre."""
        with self.suivi._verrou:
            s, j = self.suivi, self.suivi.dernier.get("joueur") or {}
            if not self.en_course or not j:
                return None
            if j.get("aux_stands"):
                tour, a = getattr(s, "arret_prevu", None) or (-9, None)
                if a is None or not 0 <= j["tours_completes"] - tour <= 1:
                    return None
            else:
                p = plan_course.analyse(s)
                if not p or p["infaisable"]:
                    return None
                if not p["arrets"] and not self.arret_demande and not self.immediat:
                    return "Plus d'arrêt, tu vas au bout."
                a = p["arret"] if self.arret_demande or self.immediat or not p["arrets"] else p["arrets"][0]
            texte = plan_course.reglages(a, s.analyse_carburant(), essence, energie)
            if texte is None:
                return None
            if essence and energie:
                suite = self.quoi_faire(a, pneus=pneus).split(", ")[1:]
                texte = ", ".join([texte] + [x for x in suite if x != "sans réparer"])
            return texte[0].upper() + texte[1:] + "."

    def arret_maintenant(self):
        """L'arrêt s'il rentre à la fin de ce tour : {quoi, perte_s, position, reparer, surcout_s}. {} hors course."""
        s = self.suivi
        if not self.en_course or not s.dernier.get("joueur"):
            return {}
        d = self.calculer()
        p = d.get("plan")
        reparer = bool(d.get("reparer")) if d else bool(self.immediat) or self.degats_notables()
        reparer = reparer and (self.abimee or any(c != "crevaison" for c, _ in self.immediat))
        a = p["arret"] if p else {"plein": True, "pneus": True}
        quoi = self.quoi_faire(a, reparer)
        res = {"quoi": quoi, "reparer": reparer, "reparation_s": self.reparation_s(), "choix": d.get("choix")}
        if p:
            c = p["cout_arret"]
            relais = s.analyse_strategie().get("tours_par_relais_plein") or 1
            perte = c["voie_s"] + c["fixe_s"] + c["plein_s"] * min(1.0, a["remettre_tours"] / relais) \
                + (c["pneus_s"] if "garde les pneus" not in quoi else 0.0)
            facteur = plan_course.cout_sous_fcy(s) if p.get("fcy") else 1.0
        else:
            perte, _ = s.perte_arret()
            perte = None if perte is None else perte - (res["reparation_s"] or 0.0 if not s.perte_arret()[1] else 0.0)
            facteur = 1.0
        if perte is None:
            return res
        res["reparation_inconnue"] = reparer and res["reparation_s"] is None
        if reparer:
            perte += res["reparation_s"] or 0.0
        res["perte_s"] = round(perte * facteur)
        if not res["reparation_inconnue"]:      # sans la durée de réparation, la place serait inventée
            sortie = s._cout_arret(perte * facteur) or {}
            res["position"] = sortie.get("position_classe_apres")
            res["places_perdues"] = sortie.get("places_perdues")
        o = d.get("options") or {}
        inconnu = self._perte is None and self.degats_notables()     # perte pas encore mesurée : rien à comparer
        if d and not inconnu and not d["obligatoire"] and not self.immediat and not p["box"] and d["choix"] != "maintenant":
            res["surcout_s"] = round(p["arret_s"] - p["rester_s"] if not self.abimee
                                     else o["maintenant"] - o[d["choix"]])
        return res

    def reponse_box(self):
        """« Reçu. Plein, pneus neufs, on répare. 75 secondes, tu ressors P8. »"""
        a = self.arret_maintenant()
        if not a:
            return "Reçu."
        s = self.suivi
        tours = s.dernier["joueur"]["tours_completes"]
        t = "Reçu."
        if self.quoi_dit != (tours, a["quoi"]):
            t += f" {a['quoi'][:1].upper() + a['quoi'][1:]}."
            self.quoi_dit = (tours, a["quoi"])
        if a["reparer"]:
            self._reparation_promise = True
            if self._reparation_decochee():
                t += " Coche la réparation."
        if a.get("perte_s"):
            t += f" {5 * round(a['perte_s'] / 5)} secondes"
            t += " plus la réparation" if a.get("reparation_inconnue") else ""
            t += f", tu ressors P{a['position']}." if a.get("position") else "."
        if 10 <= (a.get("surcout_s") or 0) < 300 and not self._pneus_meteo():
            t += f" Attendre ferait gagner {5 * round(a['surcout_s'] / 5)} secondes."
        return t

    def _sortie_des_stands(self, etat, et):
        """Réparée ou non ? On ne le dit que si le travail promis n'est pas fait."""
        self.arret_demande = False
        self._box_dit = self._annonce = self._choc = self._critique_jusqua = self._decide_vu = None
        lu = self._lire_dommages(etat.get("degats") or {})
        reste = (lu["aero"] or 0) >= AERO_NOTABLE_PCT or (lu["suspension"] or 0) >= SUSPENSION_NOTABLE_PCT or lu["zone_max"] >= 2
        if reste and self._reparation_promise:
            self._dire(("pas_repare", et), 2, "degats", "Dégâts pas réparés.")
        self._reparation_promise = False
        self.decision = None
        if reste:       # la perte déjà mesurée reste vraie ; sinon on mesure après le tour de sortie, pneus froids
            if self._perte is None:
                self._raz_mesure(et + 60)
            self._mesure_des = self._mesure_des if self._perte is None else None
        else:
            self._raz_mesure(None)
            self._reference = None

    # ------------------------------------------------------------------ mauvais pneus pour la piste
    def _pneus_et_pluie(self, etat, et):
        quoi = self._pneus_meteo() if self.en_course else None
        if quoi is None:
            self._pluie = None
            return
        if self._pluie is None or self._pluie[0] != quoi:
            self._pluie = (quoi, et)
        tenue = PLUIE_TENUE_S if quoi == "pneus pluie" else SEC_TENU_S
        if self.arret_demande or et - self._pluie[1] < tenue:
            return
        restant = self.suivi.analyse_strategie().get("tours_avant_arrivee")
        if restant is not None and restant < 3:
            return      # l'arrêt coûterait plus que les derniers tours
        self._dire(("meteo", quoi, etat["joueur"].get("arrets")), 1, "arret",
                   "Piste trop mouillée. Box, pneus pluie." if quoi == "pneus pluie" else "Piste sèche. Box, slicks.")

    # ================================================================== quand il parle
    ORDRE_BOX = (r"^((ok|bon|allez|alors|stratege|inge) )*(box( box)*|je (vais )?(rentre|rentrer|box|m.arrete)( je m.arrete)?"
                 r"|je (vais|passe) aux? stands?)( (box|maintenant|ce tour( ci)?|aux? stands?|a la fin (de ce|du) tour))*$")
    ORDRE_RESTE = r"^((ok|bon|allez|alors|non|stratege|inge) )*(je|on) reste( dehors| en piste)?$"
    DEMANDE = (r"je (rentre|reste)( maintenant| aux stands| dehors| ou| en piste)*( je (rentre|reste)( dehors| en piste)*)?$",
               r"(on|je) fais? quoi( maintenant)?$", r"(je dois|il faut que je|faut que je|faut il que je) (rentre|rentrer|m.arrete|m.arreter)")
    PERTE = r"(combien (je|on|ca|j.en) .{0,4}(perds?|coute)|(je|on) perds? combien)( au tour| par tour| a cause.*| avec.*)?$"

    REPARER = r"(je|on) (dois |devrais |peux |vais )?(repar\w*|fais? repar\w*)|(faut|vaut|besoin|interet|utile|la peine) .{0,20}repar"

    def _faut_il_reparer(self):
        """Seul le temps perdu, mesuré contre ses tours d'avant, décide. Pas encore mesuré : on le dit, on n'invente pas."""
        if self.immediat:
            return "Oui, box maintenant."
        if self._perte is None:
            return ("Je ne sais pas encore : je compare avec tes tours d'avant le choc, réponse au prochain tour." if self._reference
                    else "Je n'ai pas de tour d'avant le choc pour comparer. Si elle reste conduisible, attends.")
        if self._perte < PERTE_MINI_S:
            return "Non, tu ne perds pas de temps par rapport à tes tours d'avant."
        if self.en_course and self.calculer():
            return self.phrase_decision(self.calculer())
        duree = self.reparation_s()
        return (f"Oui, tu perds {duree_orale(self._perte)} au tour"
                + (f", et réparer prend environ {5 * round(duree / 5)} secondes." if duree else "."))

    def entendre(self, phrase):
        with self.suivi._verrou:        # la radio parle depuis un autre fil que la télémétrie
            return self._entendre(phrase)

    def _entendre(self, phrase):
        """Réponse immédiate, sans IA, à « je rentre », « je reste », « je rentre ? », « je perds combien ? », ou None."""
        question = "?" in (phrase or "")
        q = re.sub(r"\s+", " ", re.sub(r"[?!.,;:'’-]+", " ", phrase or "")).strip()
        if not q or not self.suivi.dernier.get("joueur") or self.suivi.dernier["joueur"].get("aux_stands"):
            return None
        if not question and re.search(self.ORDRE_BOX, q):
            j = self.suivi.dernier["joueur"]
            self._box_dit = (self.suivi.relais[-1]["num"] if self.suivi.relais else 0, j["tours_completes"])
            return self.reponse_box()
        if not self.active:
            return None     # rien d'anormal : l'IA et le plan de course répondent
        if not question and re.search(self.ORDRE_RESTE, q):
            if self.immediat:
                return "OK. Roule doucement."
            return "OK, je mesure la perte." if self._perte is None else "OK."
        if re.search(self.REPARER, q) and (self._perte is not None or self.degats_notables()):
            return self._faut_il_reparer()
        if any(re.search(m, q) for m in self.DEMANDE):
            return self.phrase_decision(self.calculer())
        if re.search(self.PERTE, q) and not self.immediat:
            return "Je mesure encore." if self._perte is None else \
                "Rien de mesurable." if self._perte < PERTE_MINI_S else f"{duree_orale(self._perte)} au tour."
        return None

    # ================================================================== pour l'IA
    def lignes(self):
        try:
            with self.suivi._verrou:
                return self._lignes()
        except Exception as err:        # le reste du tableau de bord doit partir quand même
            self.erreur = f"force majeure : {type(err).__name__} {err}"
            return []

    def _lignes(self):
        """L'état de l'urgence pour le tableau de bord de l'IA ([] si tout est normal)."""
        if not self.active and not self.arret_demande:
            return []
        res = []
        if self.immediat:
            res.append("DÉCISION : BOX TOUT DE SUITE (" + ", ".join(f"{g} {_roues(q)}" for g, q in self.immediat) + ")")
        if self._avant_choc:
            moy, n, tour = self._avant_choc
            apres = [t for t in self.suivi.tours_joueur if t["num"] > tour and t.get("propre") and t.get("temps")]
            m = f"{int(moy // 60)}:{moy % 60:04.1f}"
            res.append(f"avant le choc : {m} de moyenne sur {n} tour{'s' if n > 1 else ''} ; depuis : "
                       + (", ".join(f"{int(t['temps'] // 60)}:{t['temps'] % 60:04.1f}" for t in apres[-3:]) if apres
                          else "aucun tour complet, on ne peut pas encore dire s'il perd du temps"))
        if not self.immediat and self._perte is not None:
            res.append(f"perte mesurée : {self._perte:.1f} s par tour depuis le choc (comparé à ses tours d'avant)")
        elif self._mesure_des is not None and self._reference:
            res.append("perte en cours de mesure, pas encore de chiffre : ne pas en inventer")
        d = self.calculer() if self.abimee and self._perte is not None else {}
        if d and not self.immediat:
            noms = {"maintenant": "rentrer réparer maintenant", "prochain_arret": "réparer au prochain arrêt", "jamais": "ne pas réparer"}
            res.append(f"DÉCISION : {noms[d['choix']]} ; coût d'ici l'arrivée : "
                       + ", ".join(f"{noms[k]} {v:.0f} s" for k, v in sorted(d["options"].items(), key=lambda x: x[1]))
                       + ("" if d["reparation_s"] is not None else " (durée de réparation inconnue, 30 s supposées)"))
        a = self.arret_maintenant()
        if a.get("perte_s"):
            res.append(f"s'il rentre à la fin de ce tour : {a['quoi']}, {a['perte_s']} s perdues"
                       + (" sans compter la réparation (durée inconnue)" if a.get("reparation_inconnue") else "")
                       + (f", il ressort P{a['position']} en classe" if a.get("position") else ""))
        if self.arret_demande:
            res.append("ARRÊT DÉJÀ DEMANDÉ : il rentre à la fin de ce tour")
        return res
