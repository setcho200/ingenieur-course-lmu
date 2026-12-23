"""« Stop » : comprendre ce que le pilote veut faire taire, et jusqu'à quand.

Le même mot ne veut pas toujours dire la même chose. On regarde ce que la radio disait et ce qui se passe en piste :
- phrase  : il a coupé ce qu'on était en train de dire. On lâche cette phrase, on le laisse respirer une minute, et le
            sujet d'une annonce coupée attend cinq minutes (toute la session s'il le coupe une deuxième fois) ;
- moment  : il est en pleine bagarre ou il veut se concentrer. On se tait jusqu'à ce que ça se calme ;
- duree   : il a dit combien de temps (« stop pendant deux tours », « jusqu'à l'arrêt ») ;
- radio   : « tais-toi », « stop » à froid, ou « stop » redit peu après. Jusqu'à « tu peux parler » ou la prochaine session.

Pendant un silence : une urgence mesurée passe toujours. Ce qui change sa course (essence, pluie, dégâts, drapeau, arrêt)
attend le bon moment, hors bagarre, une seule fois par sujet et une fois par tour au plus. Le reste n'est pas dit.
"""

import re
import time

RECENT_S = 4.0          # « stop » vise ce qu'on vient de finir de dire il y a moins de...
REDIT_S = 180.0         # un deuxième « stop » avant ce délai : c'est toute la radio qui le gêne
SOUFFLE_S = 60.0        # silence après une phrase coupée
SUJET_S = 300.0         # pause du sujet d'une annonce coupée
MINIMUM_S = 20.0        # juste après « stop », rien d'autre qu'une urgence
CALME_S = 20.0          # la bagarre est finie depuis au moins...
CONCENTRE_S = 120.0     # « laisse-moi me concentrer », sans bagarre
PATIENCE_S = 60.0       # une info utile attend jusque-là, après elle n'est plus juste
UTILES = ("carburant", "meteo", "degats", "voiture", "drapeau", "arret")    # ce qui peut changer sa course
REPETABLES = ("drapeau", "degats", "arret")     # chaque fois, c'est une nouvelle situation

_NOMBRES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "dix": 10}
_N = r"(\d+|" + "|".join(_NOMBRES) + r")"
_FERME = (r"tais.toi", r"\bferme(.la)?\b", r"\bsilence\b", r"plus un mot", r"parle plus", r"dis plus rien", r"arrete de (me )?parler",
          r"jusqu.a ce que je")
_MOMENT = (r"concentrer", r"laisse.moi", r"pas maintenant", r"pas le moment", r"pas la$")
_JUSQU_ARRET = r"jusqu.(a|au|aux) (l.|le |mon |notre |prochain )*(arret|stands?|box|ravitaillement|pit)"


def _nombre(mot):
    return _NOMBRES.get(mot) or int(mot)


def duree(q):
    """("tours", n), ("minutes", n), ("arret", 0) si la phrase dit jusqu'à quand se taire, sinon None. `q` : sans accents."""
    if re.search(_JUSQU_ARRET, q):
        return "arret", 0
    if re.search(r"(jusqu.a la|avant la) fin du tour|jusqu.au prochain tour|(pendant|pour) ce tour", q):
        return "tours", 1
    m = re.search(rf"(?:pendant|pour|encore) {_N} (tour|minute)s?\b", q)
    return (m[2] + "s", _nombre(m[1])) if m else None


class Silence:
    def __init__(self, horloge=time.monotonic):
        self.horloge = horloge
        self.suivi = None
        self.portee = None          # None = la radio parle ; sinon phrase, moment, duree ou radio
        self._debut = self._fin = None
        self._tour_fin = None       # duree : numéro du tour où reparler
        self._arret = None          # duree : nombre d'arrêts au moment de « stop »
        self._dernier_stop = None
        self._parole = None         # (catégorie, priorité, fin)
        self._bagarre = None        # dernière fois qu'il était en bagarre
        self._mesure = None
        self.pauses = {}            # sujet -> heure où il redevient possible
        self._coupes = {}           # sujet -> nombre de fois où il l'a coupé
        self._dits, self._tour_dit = set(), None

    # ------------------------------------------------------------------ ce que la radio vient de dire
    def parole(self, categorie="", priorite=3):
        """À appeler dès que la voix se tait. Catégorie vide : une réponse à sa question."""
        self._parole = (categorie or "", priorite, self.horloge())

    def ecoute(self):
        """Il appuie pour parler : ce qui compte est ce qu'on disait à cet instant, pas le temps de la transcription."""
        p, maintenant = self._parole, self.horloge()
        if p and maintenant - p[2] > RECENT_S:
            self._parole = None

    # ------------------------------------------------------------------ la piste
    def _joueur(self):
        try:
            return (self.suivi.instantane() or {}).get("joueur") or {}
        except Exception:
            return {}

    def observer(self):
        """Une mesure par seconde au plus : sait-on qu'il se bat encore ?"""
        maintenant = self.horloge()
        if self.suivi is None or (self._mesure is not None and maintenant - self._mesure < 1):
            return
        self._mesure = maintenant
        from ingenieur import besoin
        if besoin.moment(self.suivi) == "bagarre":
            self._bagarre = maintenant

    def en_bagarre(self):
        self.observer()
        return self._bagarre is not None and self.horloge() - self._bagarre < CALME_S

    # ------------------------------------------------------------------ « stop »
    def commencer(self, q, sujet_de=lambda categorie: None):
        """Il a dit stop. Renvoie (ce qu'on a compris, pour le journal ; sujet à taire toute la session, ou None)."""
        maintenant = self.horloge()
        redit = self._dernier_stop is not None and maintenant - self._dernier_stop < REDIT_S
        parole, self._parole, self._dernier_stop = self._parole, None, maintenant
        deja = self.portee
        self._debut, self._fin, self._tour_fin, self._arret = maintenant, None, None, None
        self._dits, self._tour_dit = set(), None
        sujet = None
        d = duree(q)
        if d:
            return self._pour(d), None
        if any(re.search(m, q) for m in _FERME) or redit or deja == "radio":
            self.portee = "radio"
        elif any(re.search(m, q) for m in _MOMENT):
            self.portee, self._fin = "moment", maintenant + CONCENTRE_S
        elif parole:
            self.portee, self._fin = "phrase", maintenant + SOUFFLE_S
        elif self.en_bagarre():
            self.portee, self._fin = "moment", maintenant + MINIMUM_S
        else:
            self.portee = "radio"
        if parole and parole[1] > 1 and (theme := sujet_de(parole[0])):     # une urgence n'est jamais mise de côté
            self._coupes[theme] = self._coupes.get(theme, 0) + 1
            self.pauses[theme] = maintenant + SUJET_S
            sujet = theme if self._coupes[theme] >= 2 else None
        return {"radio": "silence jusqu'à « tu peux parler » ou la prochaine session",
                "moment": "silence jusqu'à ce que ça se calme",
                "phrase": "j'arrête là-dessus, et je te laisse une minute"}[self.portee], sujet

    def _pour(self, d):
        self.portee, (quoi, n) = "duree", d
        j = self._joueur()
        if quoi == "minutes":
            self._fin = self._debut + 60 * n
            return f"silence pendant {n} min"
        if quoi == "arret" and j.get("arrets") is not None:
            self._arret = j["arrets"]
            return "silence jusqu'à l'arrêt"
        if quoi == "tours" and j.get("tours_completes") is not None:
            self._tour_fin = j["tours_completes"] + n
            return f"silence pendant {n} tour{'s' if n > 1 else ''}"
        self.portee = "radio"       # rien pour mesurer la fin : il le dira lui-même
        return "silence jusqu'à « tu peux parler » ou la prochaine session"

    def finir(self):
        self.portee = None

    def nouvelle_session(self):
        suivi = self.suivi
        self.__init__(self.horloge)
        self.suivi = suivi

    def actif(self):
        """Encore en silence ? Il se termine tout seul quand sa raison a disparu."""
        if self.portee is None:
            return False
        self.observer()
        fini, j = False, None
        if self.portee == "phrase":
            fini = self.horloge() >= self._fin
        elif self.portee == "moment":
            fini = self.horloge() >= self._fin and not self.en_bagarre()
        elif self.portee == "duree":
            j = self._joueur()
            if self._fin is not None:
                fini = self.horloge() >= self._fin
            elif self._arret is not None:
                fini = bool(j.get("aux_stands")) or (j.get("arrets") or 0) > self._arret
            else:
                fini = (j.get("tours_completes") or 0) >= self._tour_fin
        if fini:
            self.portee = None
        return not fini

    # ------------------------------------------------------------------ ce qui mérite d'être dit
    def verdict(self, priorite, categorie, theme=None):
        """« oui », « non » ou « attendre » pour une annonce que la radio voudrait faire d'elle-même."""
        categorie = categorie or ""
        actif = self.actif()
        if actif and categorie.startswith("analyse"):
            return "non"        # l'IA ne décide pas seule que c'est urgent : seules les alertes mesurées passent
        if priorite <= 1:
            return "oui"
        if theme and self.horloge() < self.pauses.get(theme, 0):
            return "non"
        if not actif:
            return "oui"
        if priorite > 2 or categorie not in UTILES or (categorie in self._dits and categorie not in REPETABLES):
            return "non"
        if (self.portee == "phrase" or self.horloge() - self._debut < MINIMUM_S or self.en_bagarre()
                or (self._tour_dit is not None and self._tour_dit == self._joueur().get("tours_completes"))):
            return "attendre"
        return "oui"

    def dite(self, priorite, categorie):
        """L'annonce part à la voix."""
        if self.portee is not None and priorite > 1:
            self._dits.add(categorie or "")
            self._tour_dit = self._joueur().get("tours_completes")
