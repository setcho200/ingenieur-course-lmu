"""Quand la radio a le droit de parler d'elle-même.

Par défaut, les annonces partent dès qu'elles arrivent (choix du pilote, déc. 2026). L'attente des
lignes droites (idée de LMU Engineer, « waits for straights ») reste disponible mais coupée :
[annonces] ligne_droite = oui la rallume ; elle deviendra une option visible dans les réglages.
Règles :
- priorité 1 (box ce tour, crevaison, gros choc, pénalité, drapeau sur ma trajectoire) : tout de suite ;
- si ligne_droite = oui, le reste attend une ligne droite (accélérateur à fond, pas de frein, vite,
  depuis 1,5 s) ;
- dans tous les cas, [annonces] max_par_tour messages par tour au plus (4 par défaut), et jamais deux à la suite :
  [annonces] espace_s secondes au moins entre deux (15 par défaut) ;
- pendant une urgence (telemetrie/force_majeure.py), seules les priorités 1 et ses propres annonces passent,
  et les siennes ne comptent ni avec la limite par tour ni avec l'espacement ;
- ce que le pilote a demandé de taire (ingenieur/memoire_pilote.py) n'est pas dit, sauf priorité 1 ;
- après « stop », une info qui change sa course attend le bon moment (ingenieur/silence.py) au lieu de se perdre ;
- au réglage d'origine (« critiques »), seules les alertes et « box » passent (essentielle), plus les sujets qu'il a
  demandés lui-même (« préviens-moi s'il pleut ») ; « parle plus » rouvre les annonces importantes ;
- une annonce qui a trop attendu n'a plus de sens : elle est oubliée (« voiture derrière » vieille
  de 40 s, par exemple).
Les réponses aux questions du pilote ne passent pas par ici : il a demandé, on répond tout de suite.
"""

import re
import time

from ingenieur.silence import PATIENCE_S
from telemetrie.force_majeure import CATEGORIES as URGENCE

ACCEL_MINI = 90        # % d'accélérateur
VITESSE_MINI = 150     # km/h
DUREE_MINI_S = 1.5     # en ligne droite depuis au moins...
PEREMPTION_S = {1: 60, 2: 40, 3: 20}  # au-delà, l'annonce n'est plus d'actualité


CRITIQUES, IMPORTANTES, TOUTES = 1, 2, 3        # moteur.NIVEAUX_ANNONCES
# Un drapeau ou un danger sur sa route. Le reste de la catégorie « drapeau » raconte (qui s'est accroché, plus loin).
_ALERTE_PISTE = re.compile(r"^(jaune|drapeau|full course yellow|attention)|devant toi", re.I)


def essentielle(priorite, categorie, texte):
    """Une alerte, ou « box » : ce que le pilote veut entendre sans l'avoir demandé (sa demande du 26 déc. 2026).
    Dégâts : la perte et le verdict restent, il attend cette réponse après un choc."""
    if categorie in ("coaching", "pilotage") or priorite > 2:
        return False
    if categorie == "drapeau":
        return bool(_ALERTE_PISTE.search(texte))
    if categorie in URGENCE:
        return texte != "Rien de cassé."
    return priorite <= 1


def en_ligne_droite_brut(joueur):
    """Instantané « on est en ligne droite » à partir des pédales et de la vitesse."""
    if not joueur:
        return False
    volant = joueur.get("volant_pct")
    return ((joueur.get("accelerateur_pct") or 0) >= ACCEL_MINI and (joueur.get("frein_pct") or 0) <= 2
            and (joueur.get("vitesse_kmh") or 0) >= VITESSE_MINI and (volant is None or abs(volant) <= 10))


class Cadence:
    def __init__(self, suivi, max_par_tour=4, horloge=time.monotonic, ligne_droite_seule=False, espace_s=0):
        self.suivi = suivi
        self.ligne_droite_seule = bool(ligne_droite_seule)  # attendre une ligne droite (coupé par défaut)
        self.max_par_tour = max(1, int(max_par_tour))
        self.horloge = horloge
        self.espace_s = espace_s
        self._derniere = None      # heure de la dernière annonce dite
        self.attente = []          # [priorité, catégorie, texte, arrivée]
        self.reserve = []          # (annonce, arrivée) : utiles, mais il vient de dire « stop » ou il se bat
        self._vues = []            # celles qui viennent de quitter la réserve, avec leur vraie heure d'arrivée
        self._depuis = None        # début de la ligne droite en cours
        self._tour = None
        self.dits_ce_tour = 0
        self.temoin = None         # temoin(priorité, catégorie, texte, permise) : toutes les alertes, même celles qu'on ne dira pas
        self.pilote = None         # MemoirePilote : ce qu'il a demandé de taire, et « parle moins »

    @classmethod
    def depuis_config(cls, cfg, suivi):
        try:
            n = cfg.getint("annonces", "max_par_tour", fallback=4)
        except (ValueError, AttributeError):
            n = 4
        try:
            espace = max(0.0, cfg.getfloat("annonces", "espace_s", fallback=15))
        except (ValueError, AttributeError):
            espace = 15
        try:
            ld = cfg.get("annonces", "ligne_droite", fallback="non").strip().lower() in ("oui", "yes", "true", "1")
        except AttributeError:
            ld = False
        return cls(suivi, n, ligne_droite_seule=ld, espace_s=espace)

    # ------------------------------------------------------------ ligne droite
    def ligne_droite(self):
        """True si on peut parler sans gêner : ligne droite établie, ou voiture arrêtée / aux stands."""
        maintenant = self.horloge()
        f = getattr(self.suivi, "ligne_droite", None)
        if callable(f):  # détection du suivi (carte du circuit) quand elle existe
            try:
                ld = f()
                if isinstance(ld, dict):
                    return bool(ld.get("en_ligne_droite"))
            except Exception:
                pass
        j = (self.suivi.instantane() or {}).get("joueur") or {}
        if j.get("aux_stands") or (j.get("vitesse_kmh") or 0) < 5:
            self._depuis = None
            return True  # au garage, à l'arrêt ou dans la voie des stands : rien à gêner
        if en_ligne_droite_brut(j):
            if self._depuis is None:
                self._depuis = maintenant
            return maintenant - self._depuis >= DUREE_MINI_S
        self._depuis = None
        return False

    def _compter_tour(self):
        j = (self.suivi.instantane() or {}).get("joueur") or {}
        tour = j.get("tours_completes")
        if tour != self._tour:
            self._tour, self.dits_ce_tour = tour, 0

    # ------------------------------------------------------------ annonces
    def niveau(self, reglage):
        """Le niveau du moment : « parle plus » rouvre les annonces importantes, sans toucher au réglage."""
        if reglage == CRITIQUES and getattr(self.pilote, "volume", None) == "plus":
            return IMPORTANTES
        return reglage

    def _permise(self, niveau, prio, cat, texte):
        return niveau > CRITIQUES or essentielle(prio, cat, texte) or (self.pilote is not None and self.pilote.veut(cat))

    def _ramasser(self, niveau_max):
        while True:
            # Au niveau « critiques », c'est essentielle() qui trie : un jaune sur sa route n'est que de priorité 2
            a = self.suivi.prendre_alerte(TOUTES if niveau_max == CRITIQUES else niveau_max, details=True)
            if not a:
                break
            if isinstance(a, str):  # ancien suivi : texte seul
                a = (2, "", a)
            prio, cat, texte = a
            permise = self._permise(niveau_max, prio, cat, texte)
            if self.temoin:
                self.temoin(prio, cat, texte, permise)
            if not permise:
                continue
            if any(x[2] == texte for x in self.attente):
                continue
            if cat in URGENCE:      # une urgence évolue vite : la dernière annonce remplace la précédente
                self.attente = [x for x in self.attente if x[1] not in URGENCE]
            self.attente.append([prio, cat, texte, self.horloge()])

    def ajouter(self, priorite, categorie, texte):
        """Annonce venue d'ailleurs que le suivi (coaching du débrief...)."""
        if texte and not any(x[2] == texte for x in self.attente):
            self.attente.append([priorite, categorie, texte, self.horloge()])

    def _mettre_en_reserve(self):
        if self.pilote is None:
            return
        gardees = [a for a in self.attente if self.pilote.plus_tard(a[0], a[1])]
        if gardees:
            self.attente = [a for a in self.attente if a not in gardees]
            connues = {id(a): arrivee for a, arrivee in self._vues}
            self.reserve = [(a, connues.get(id(a), a[3])) for a in gardees]

    def _reprendre_reserve(self):
        """Le bon moment est peut-être venu : ces annonces repartent, sauf celles qui ne sont plus justes."""
        maintenant = self.horloge()
        self._vues = [(a, arrivee) for a, arrivee in self.reserve if maintenant - arrivee <= PATIENCE_S]
        self.reserve = []
        for a, _ in self._vues:
            a[3] = maintenant       # elle n'a pas trop attendu par sa faute
            self.attente.append(a)

    def prochaine(self, niveau_max):
        """(priorité, catégorie, texte) de l'annonce à dire maintenant, ou None (attendre)."""
        if not niveau_max:
            return None
        niveau_max = self.niveau(niveau_max)
        self._reprendre_reserve()
        self._ramasser(niveau_max)
        self._mettre_en_reserve()
        maintenant = self.horloge()
        urgence = getattr(self.suivi, "urgence", None)     # dégâts, arrêt demandé : le reste se tait
        self.attente = [a for a in self.attente if (urgence is None or urgence.autorise(a[0], a[1])) and maintenant - a[3] <= PEREMPTION_S.get(a[0], 30)
                        and (self.pilote is None or self.pilote.autorise(a[0], a[1]))]
        if not self.attente:
            return None
        self.attente.sort(key=lambda a: (a[0], a[1] not in URGENCE, a[3]))
        self._compter_tour()
        prio = self.attente[0][0]
        maxi = self.pilote.max_par_tour(self.max_par_tour) if self.pilote is not None else self.max_par_tour
        # Dégâts, arrêt demandé : ni la limite par tour ni l'espacement ne doivent les faire oublier
        trop = self.attente[0][1] not in URGENCE and (
            self.dits_ce_tour >= maxi or (self._derniere is not None and maintenant - self._derniere < self.espace_s))
        if prio > 1 and (trop or (self.ligne_droite_seule and not self.ligne_droite())):
            return None
        a = self.attente.pop(0)
        if self.pilote is not None:
            self.pilote.silence.dite(a[0], a[1])
        self.dits_ce_tour += 1
        self._derniere = maintenant
        return a[0], a[1], a[2]
