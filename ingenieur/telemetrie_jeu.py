"""La télémétrie que LMU enregistre lui-même (réglage du jeu « Automatically Record Telemetry »), mise à côté de la nôtre.

LMU écrit un fichier DuckDB par session dans UserData/Telemetry : c'est la seule source qui donne les températures des pneus
et la météo sans passer par notre lecture. Le fichier pèse des dizaines de Mo : on n'en garde qu'une valeur toutes les 5 s.

Le format, décrit par ceux qui lisent déjà ces fichiers : `channelsList(channelName, frequency, unit)`, une table par canal
(`value`, ou `value1` à `value4` pour les roues), sans heure : la ligne i est à t0 + i / fréquence, t0 étant le premier « GPS Time »
(temps de session). `eventsList` et une table `(ts, value)` par événement, écrite à chaque changement. Les noms et les fréquences
se règlent dans le jeu : on lit la liste, rien n'est supposé. LMU garde le fichier fermé aux autres tant qu'il enregistre.
"""

import csv
import io
import re
import statistics

PAS_S = 5.0
HORLOGE = "GPS Time"
VITESSE = "groundspeed"
PAS_GARDES = {"gpslatitude", "gpslongitude"}
METADONNEES = ("TrackName", "TrackLayout", "CarName", "CarClass", "SessionType", "RecordingTime", "WeatherConditions")   # pas DriverName
ROUES = ("AVG", "AVD", "ARG", "ARD")
MEME_SESSION_KMH = 8       # à la même seconde, deux sessions différentes n'ont pas la même vitesse
POINTS_MINI = 20


def dossier(resultats):
    """UserData/Telemetry, à partir du dossier des résultats (UserData/Log/Results)."""
    d = resultats.parents[1] / "Telemetry" if resultats else None
    return d if d and d.is_dir() else None


def _cle(nom):
    return re.sub(r"[^a-z0-9]", "", nom.lower())


def _q(nom):
    return '"' + nom.replace('"', '""') + '"'


class Enregistrement:
    """Un fichier de LMU, ouvert en lecture seule. À utiliser avec « with »."""

    def __init__(self, fichier):
        import duckdb       # seulement quand il y a un fichier à lire
        self.nom = fichier.stem
        self._c = duckdb.connect(str(fichier), read_only=True, config={"threads": 1, "memory_limit": "400MB"})
        try:
            self._ouvrir()
        except Exception:
            self._c.close()
            raise

    def _ouvrir(self):
        self.tables = {}
        for table, colonne in self._sql("select table_name, column_name from information_schema.columns order by table_name, ordinal_position"):
            self.tables.setdefault(table, []).append(colonne)
        self.canaux = [x for x in self._sql('select channelName, frequency, unit from channelsList') if x[0] in self.tables]
        self.evenements = [x for x in self._sql('select eventName, unit from eventsList') if x[0] in self.tables] if "eventsList" in self.tables else []
        infos = dict(self._sql("select key, value from metadata")) if "metadata" in self.tables else {}
        self.infos = {k: infos[k] for k in METADONNEES if infos.get(k)}
        self.t0, self.n = self._sql(f"select min(value), count(*) from {_q(HORLOGE)}")[0]
        if not self.n:
            raise ValueError("enregistrement vide")
        frequence = next(f for n, f, _ in self.canaux if n == HORLOGE)
        self.duree = self.n / frequence

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._c.close()

    def _sql(self, requete, valeurs=None):
        return self._c.execute(requete, valeurs or []).fetchall()

    def lire(self, nom, instants):
        """Les valeurs d'un canal ou d'un événement aux instants donnés (temps de session, croissants) : [[v] ou [v1, v2, v3, v4] ou None]."""
        colonnes = [c for c in self.tables[nom] if c.startswith("value")]
        champs = ", ".join(_q(c) for c in colonnes)
        if "ts" in self.tables[nom]:
            res, i, lignes = [], 0, self._sql(f"select ts, {champs} from {_q(nom)} order by ts")
            for t in instants:
                while i < len(lignes) and lignes[i][0] <= t:
                    i += 1
                res.append(list(lignes[i - 1][1:]) if i else None)
            return res
        n = self._sql(f"select count(*) from {_q(nom)}")[0][0]
        rangs = [int((t - self.t0) / self.duree * n) for t in instants]     # la fréquence écrite est arrondie : on prend la vraie
        utiles = sorted({r for r in rangs if 0 <= r < n})
        lues = {x[0]: list(x[1:]) for x in self._sql(
            f"select rowid, {champs} from {_q(nom)} where rowid in (select unnest(?::bigint[]))", [utiles])} if utiles else {}
        return [lues.get(r) for r in rangs]

    def instants(self, pas=PAS_S):
        return [self.t0 + k * pas for k in range(int(self.duree / pas) + 1)]

    def en_csv(self):
        """Tout ce que LMU a enregistré, une ligne toutes les 5 s, avec les noms et les unités du jeu."""
        t = self.instants()
        entete, colonnes = ["temps de session (s)"], [[round(x, 2) for x in t]]
        for nom, unite in [(n, u) for n, _, u in self.canaux] + list(self.evenements):
            if _cle(nom) in PAS_GARDES or nom == HORLOGE:
                continue
            valeurs = self.lire(nom, t)
            largeur = max((len(v) for v in valeurs if v), default=0)
            for k in range(largeur):
                entete.append(nom + (f" {ROUES[k]}" if largeur == 4 else f" {k + 1}" if largeur > 1 else "") + (f" ({unite})" if unite else ""))
                colonnes.append([round(v[k], 4) if v and isinstance(v[k], float) else v[k] if v else None for v in valeurs])
        sortie = io.StringIO()
        w = csv.writer(sortie, delimiter=";")
        w.writerows([[f"{k} : {v}"] for k, v in self.infos.items()])
        w.writerow(entete)
        w.writerows(zip(*colonnes))
        return sortie.getvalue()

    def canal(self, cle):
        """(nom, unité) du canal ou de l'événement dont le nom, sans espaces ni majuscules, est celui-là."""
        return next(((n, u) for n, u in [(n, u) for n, _, u in self.canaux] + list(self.evenements) if _cle(n) == cle), (None, None))


# ====================================================================== face à nos lectures
def _pneus(champ):
    def lire(e):
        p = e.get("pneus") or {}
        v = [(p.get(r) or {}).get(champ) for r in ROUES]
        return [x[1] if isinstance(x, list) else x for x in v]      # la surface a trois points : on prend le centre
    return lire


def _meteo(champ):
    return lambda e: [(e.get("meteo") or {}).get(champ)]


# (ce que c'est, notre lecture, le canal de LMU, décimales)
COMPARES = (
    ("Vitesse (km/h)", lambda e: [(e.get("joueur") or {}).get("vitesse_kmh")], VITESSE, 0),
    ("Pneus, surface au centre (°C)", _pneus("temp_surface_c"), "tyrestempcentre", 1),
    ("Pneus, cœur (°C)", _pneus("temp_interne_c"), "tyresrubbertemp", 1),
    ("Pneus, carcasse (°C)", _pneus("temp_carcasse_c"), "tyrescarcasstemp", 1),
    ("Pneus, pression (kPa)", _pneus("pression_kpa"), "tyrespressure", 1),
    ("Air (°C)", _meteo("temp_air_c"), "ambienttemperature", 1),
    ("Piste (°C)", _meteo("temp_piste_c"), "tracktemperature", 1),
    ("Eau sur la trajectoire, au plus sec (%)", _meteo("humidite_piste_min_pct"), "minimumpathwetness", 1),
)


def _en_nos_unites(cle, unite, v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return None
    if (unite or "").strip().lower() in ("k", "kelvin"):
        return v - 273.15
    if cle.endswith("wetness") and "%" not in (unite or ""):
        return v * 100
    return v


def comparer(enr, etats):
    """[{nom, canal, unite, n, ecart (médian), maxi, nous, lmu (médianes)}] ; None si ce n'est pas la même session.
    etats : nos lectures d'une session, dans l'ordre. Seuls les moments où la voiture roule comptent."""
    fin = enr.t0 + enr.duree
    etats = [e for e in etats if enr.t0 <= ((e.get("session") or {}).get("temps_ecoule_s") or -1) < fin
             and ((e.get("joueur") or {}).get("vitesse_kmh") or 0) > 30]
    if len(etats) < POINTS_MINI:
        return None
    instants, res = [e["session"]["temps_ecoule_s"] for e in etats], []
    for nom, notre, cle, _ in COMPARES:
        canal, unite = enr.canal(cle)
        if canal is None:
            res.append({"nom": nom, "canal": None})
            continue
        paires = []
        for e, v in zip(etats, enr.lire(canal, instants)):
            paires += [(a, _en_nos_unites(cle, unite, b)) for a, b in zip(notre(e), v or [])]
        paires = [(a, b) for a, b in paires if a is not None and b is not None]
        x = {"nom": nom, "canal": canal, "unite": unite, "n": len(paires)}
        if paires:
            ecarts = [abs(a - b) for a, b in paires]
            x.update(ecart=statistics.median(ecarts), maxi=max(ecarts), nous=statistics.median(a for a, _ in paires),
                     lmu=statistics.median(b for _, b in paires))
        if cle == VITESSE and x.get("ecart", 999) > MEME_SESSION_KMH:
            return None
        res.append(x)
    return res


def en_francais(enregistrements, etats_par_session):
    """La partie « La télémétrie enregistrée par LMU » de bilan.md, et les fichiers à joindre : (lignes, {nom: csv}).
    etats_par_session : {(circuit, type, début): [nos lectures]}"""
    l = ["## La télémétrie enregistrée par LMU"]
    joints = {}
    if not enregistrements:
        return l + ["Aucun enregistrement. Dans LMU, active « Automatically Record Telemetry » dans les réglages Gameplay : c'est la seule "
                    "façon de vérifier les températures des pneus et l'eau sur la piste."], joints
    l.append("Écrite par LMU, sans passer par notre lecture. Écart habituel et plus grand écart, au même instant, quand la voiture roule. "
             "La pluie qui tombe n'y est pas.")
    for f in enregistrements:
        l += ["", f"### {f.stem}"]
        try:
            with Enregistrement(f) as enr:
                joints[f"telemetrie_lmu/{f.stem}.csv"] = enr.en_csv()
                r = next((x for x in ((cle, comparer(enr, etats)) for cle, etats in etats_par_session.items()) if x[1]), None)
        except Exception as err:
            l.append(f"Pas lisible (LMU enregistre peut-être encore : le refaire une fois la session quittée). {type(err).__name__} : {str(err)[:200]}")
            continue
        if r is None:
            l.append("Aucune de nos lectures ne correspond à cet enregistrement.")
            continue
        l += [f"Comparé à : {', '.join(r[0])}.", "", "| Mesure | Canal de LMU | Comparaisons | Nous | LMU | Écart habituel | Plus grand écart |",
              "|---|---|---|---|---|---|---|"]
        for x, (_, _, _, d) in zip(r[1], COMPARES):
            if not x.get("n"):
                l.append(f"| {x['nom']} | {x['canal'] or 'absent'} | 0 | | | | |")
            else:
                chiffres = " | ".join(f"{x[k]:.{d}f}".replace(".", ",") for k in ("nous", "lmu", "ecart", "maxi"))
                l.append(f"| {x['nom']} | {x['canal']} | {x['n']} | {chiffres} |")
    return l, joints
