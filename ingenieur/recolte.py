"""La récolte : ce qui servira un jour à améliorer l'IA pour tout le monde. Aujourd'hui, tout reste sur le PC.

Ce module n'envoie RIEN et ne contient aucun code réseau. Il relit ce que l'appli garde déjà (dossiers « courses »
et « radio ») et en tire des fiches propres, dans le dossier « recolte » des réglages :

  piste/<id>.json      les données de course : tours, énergie, pneus, arrêts, vitesse. Sans nom de pilote ni d'équipe.
  reactions/<id>.json  comment le pilote réagit à l'IA : annonces coupées, consignes (« parle moins »), sujets
                       redemandés. Des faits et des comptes, aucune phrase.
  textes/<id>.json     les phrases échangées à la radio, à part : elles demandent un accord à part.
  bilan.txt            le résumé lisible, pour décider ensemble de ce qu'il faut changer.

Règles, à garder le jour où d'autres utilisateurs participeront :
- une fiche se construit par liste blanche : un champ ajouté ailleurs dans l'appli n'y entre jamais tout seul ;
- « accord » vaut null : personne n'a accepté d'envoyer cette fiche. Un futur envoi ne prendra que les fiches
  roulées APRÈS un accord, chaque dossier ayant le sien ;
- la voix n'est jamais gardée ; les noms connus sont masqués dans les textes, mais une phrase peut toujours en
  contenir un autre ;
- même sans nom, un temps au tour peut se recouper avec un classement public : ce sont des données personnelles.
"""

import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from collections import Counter
from pathlib import Path

from ingenieur import apprentissage
from ingenieur.memoire_pilote import THEMES, MemoirePilote, themes_dans
from telemetrie import archive
from telemetrie.memoire_longue import cle_circuit
from telemetrie.muret import modele_voiture

FORMAT = 1
DOSSIER = "recolte"
FICHES = ("piste", "reactions", "textes")
REDEMANDE_S = 120       # même sujet redemandé dans les deux minutes : la première réponse n'a pas suffi

_SESSION = ("type", "est_course", "simulation", "longueur_m", "ecoule_s", "terminee", "classe", "position_depart",
            "position_classe", "capacite_l", "cout_arret", "virages", "bornes_secteurs", "trace", "vitesses")
_TOUR = ("num", "temps", "secteurs", "conso_l", "conso_ve_pct", "carbu_fin_l", "ve_fin_pct", "usure_pct",
         "usure_restante", "temp_pneus_moy", "sortie_stands", "entree_stands", "jaune", "secteur_jaune", "invalide",
         "complet", "propre", "position", "position_classe", "temp_piste_c", "pluie_pct", "humidite_piste_pct", "relais",
         "vmax", "frein_av_max_c", "frein_ar_max_c", "compose", "age_pneus", "trafic_s", "aero_degats_pct", "passages")
_ARRET = ("tour", "duree_voie_s", "duree_arret_s", "pneus", "essence_ajoutee_pct", "plein_ajoute_pct", "compose")
_SITUATION = ("tour", "position_classe", "ecart_devant_s", "ecart_derriere_s", "vitesse_kmh", "aux_stands", "jaune")

_verrou = threading.RLock()


# ====================================================================== noté pendant la course
def situation(suivi):
    """Où en est la course quand une phrase est dite. Sert à comprendre une réaction (« tais-toi » en pleine bagarre
    ne veut pas dire la même chose que seul en piste). Vide si rien n'est lisible : jamais bloquant pour la radio."""
    try:
        e = suivi.dernier
        s, j = e["session"], e["joueur"]
        return {"debut": suivi.debut_reel, "circuit": s.get("circuit"), "type": s.get("type"),
                "tour": j.get("tours_completes", 0) + 1, "position_classe": j.get("position_classe"),
                "ecart_devant_s": j.get("ecart_voiture_devant_s"), "ecart_derriere_s": j.get("ecart_voiture_derriere_s"),
                "vitesse_kmh": j.get("vitesse_kmh"), "aux_stands": bool(j.get("aux_stands")),
                "jaune": any((e.get("drapeaux") or {}).get("jaunes_par_secteur") or [])}
    except Exception:
        return {}


# ====================================================================== fichiers
def _ecrire(chemin, contenu):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_suffix(".tmp")
    texte = contenu if isinstance(contenu, str) else json.dumps(contenu, ensure_ascii=False, separators=(",", ":"))
    provisoire.write_text(texte, encoding="utf-8")
    os.replace(provisoire, chemin)


def _lire(chemin):
    try:
        d = json.loads(chemin.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _etat(racine):
    """installation : numéro tiré au hasard, pour regrouper les fiches d'un même PC sans savoir à qui il est.
    depuis : rien de ce qui a commencé avant n'est repris (données effacées, ou récolte arrêtée puis remise)."""
    e = _lire(racine / "etat.json")
    if not e.get("installation"):
        e = {"installation": uuid.uuid4().hex, "depuis": e.get("depuis", ""), "format": FORMAT}
        _ecrire(racine / "etat.json", e)
    return e


def _id(installation, *morceaux):
    """Même session = même fiche, mais le nom du fichier ne dit ni la date ni l'heure."""
    return hashlib.sha256("|".join([installation, *map(str, morceaux)]).encode("utf-8")).hexdigest()[:16]


def _garder(source, champs):
    return {c: source[c] for c in champs if source.get(c) is not None}


# ====================================================================== les fiches
def _entete(genre, installation, id_, debut):
    return {"format": FORMAT, "genre": genre, "installation": installation, "id": id_, "mois": debut[:7], "accord": None}


def fiche_piste(c, installation):
    """Une session de telemetrie/archive.py, sans rien qui nomme quelqu'un."""
    pilotes = {}     # course en équipe : chacun devient un numéro, dans l'ordre où il a roulé
    tours = []
    for t in c["tours"]:
        tours.append({**_garder(t, _TOUR), "pilote": pilotes.setdefault(t.get("pilote"), len(pilotes) + 1)})
    voiture = c.get("voiture") or ""
    return {**_entete("piste", installation, _id(installation, c.get("debut"), c.get("circuit"), c.get("type")), c.get("debut") or ""),
            "circuit": cle_circuit(c.get("circuit")),
            # sans numéro de course, on ne sait pas si le jeu a donné un modèle ou un nom d'équipe : on s'abstient
            "voiture": modele_voiture(voiture) if "#" in voiture else None,
            **_garder(c, _SESSION), "tours": tours, "arrets": [_garder(a, _ARRET) for a in c.get("arrets") or []]}


def consigne(phrase):
    """La consigne contenue dans une phrase du pilote, reconnue comme à la radio, ou None. Sur une mémoire vide :
    « parle moins » dit trois fois compte trois fois, et c'est justement ce qu'on veut savoir."""
    m = MemoirePilote()
    if m.entendre(phrase) is None:
        return None
    ajout = next(iter(m.lister()), None)
    if ajout is None:     # « reparle-moi », « oublie ça », « qu'est-ce que tu as retenu ? »
        return {"type": "autre"}
    if ajout["type"] == "objectif":
        return {"type": "objectif"}
    if ajout["texte"].startswith("Il a dit : «"):    # ses mots à lui : ils ne vont que dans les textes
        return {"type": "personnelle"}
    return {"type": "regle", "regle": ajout["texte"], "muets": ajout["muets"], "volume": ajout["volume"], "portee": ajout["portee"]}


def masquer(texte, noms=()):
    for n in noms:
        texte = re.sub(rf"\b{re.escape(n)}\b", "[nom]", texte, flags=re.I)
    texte = re.sub(r"\S+@\S+\.\w+", "[adresse]", texte)
    return re.sub(r"\d(?:[ .-]?\d){8,}", "[numéro]", texte)


def _secondes(h):
    try:
        a, b, c = map(int, h.split(":"))
        return a * 3600 + b * 60 + c
    except (ValueError, AttributeError):
        return None


def fiches_radio(lignes, installation, id_, debut, noms=(), consignes_ia=()):
    """(réactions, textes) d'un journal de radio. Le numéro « i » relie un fait à sa phrase, si on a les deux."""
    faits, textes, dernier_sujet = [], {}, {}
    depart = next((s for x in lignes if (s := _secondes(x.get("h"))) is not None), 0)
    for i, x in enumerate(lignes):
        texte, genre = str(x["texte"]), x.get("genre")
        s = _secondes(x.get("h"))
        s = None if s is None else (s - depart) % 86400     # une course peut passer minuit
        f = {"i": i, "s": s, "genre": genre, "mots": len(texte.split())}
        if x.get("categorie"):
            f["categorie"] = x["categorie"]
        if x.get("coupe"):
            f["coupe"] = True
        ou = x.get("situation") or {}
        if ou:
            f["session"] = _id(installation, ou.get("debut"), ou.get("circuit"), ou.get("type"))
            f["situation"] = _garder(ou, _SITUATION)
        if genre == "pilote":
            f["sujets"] = themes_dans(texte)
            if c := consigne(texte):
                f["consigne"] = c
            elif s is not None:
                f["redemande"] = [t for t in f["sujets"] if t in dernier_sujet and s - dernier_sujet[t] <= REDEMANDE_S]
                dernier_sujet.update(dict.fromkeys(f["sujets"], s))
        faits.append(f)
        textes[i] = masquer(texte, noms)
    ia = [{"muets": c.get("muets") or [], "volume": c.get("volume"), "portee": c.get("portee")} for c in consignes_ia]
    # quelle version de l'appli et quelle IA parlaient : sinon on ne saurait pas si un changement a servi
    appli = next((x["appli"] for x in reversed(lignes) if x.get("appli")), {})
    return ({**_entete("reactions", installation, id_, debut), "appli": _garder(appli, ("version", "ia")),
             "faits": faits, "consignes_comprises_par_l_ia": ia},
            {**_entete("textes", installation, id_, debut), "phrases": textes,
             "consignes_comprises_par_l_ia": [masquer(c["texte"], noms) for c in consignes_ia]})


# ====================================================================== récolter
def _debut_journal(fichier):
    """« 2026-12-22_21h05m12.lu.jsonl » -> « 2026-12-22 21:05:12 », ou None si ce n'est pas un journal."""
    m = re.match(r"(\d{4}-\d\d-\d\d)_(\d\d)h(\d\d)m(\d\d)", fichier.name)
    return f"{m[1]} {m[2]}:{m[3]}:{m[4]}" if m else None


def _noms(cfg, sessions):
    """Les noms à masquer dans les textes : le prénom des réglages et les pilotes de la voiture lus dans le jeu."""
    noms = {cfg.get("ingenieur", "prenom", fallback="").strip()}
    for _, c in sessions:
        for t in c["tours"]:
            noms |= set(re.findall(r"[^\W\d_]{3,}", t.get("pilote") or ""))
    return sorted(noms - {"", "Toi"}, key=len, reverse=True)


def _consignes_ia(dossier, debut, lignes):
    """Les consignes que l'IA a comprises toute seule pendant cette radio (dites autrement que prévu)."""
    d = _lire(dossier / "pilote.json")
    fin = f"{debut[:11]}{lignes[-1].get('h', '')}"
    if fin < debut:
        fin = f"{debut[:10]} 99"     # passé minuit
    connues = {c["texte"] for x in lignes if x.get("genre") == "pilote" for c in _ajoutees(x["texte"])}
    return [c for c in (d.get("consignes") or []) + (d.get("archives") or [])
            if isinstance(c, dict) and c.get("texte") and c.get("origine") == "dit"
            and debut[:16] <= c.get("cree", "") <= fin and c["texte"] not in connues]


def _ajoutees(phrase):
    m = MemoirePilote()
    m.entendre(phrase, veille_active=True)
    return m.lister()


def active(cfg):
    return cfg.get("donnees", "recolte", fallback="oui").strip().lower() in ("oui", "1", "true", "on")


def recolter(dossier, cfg):
    """Met les fiches à jour d'après les sessions et les radios gardées sur le PC. Peut être relancé sans risque :
    seules les sources qui ont changé sont relues. Renvoie le nombre de fiches écrites."""
    if not active(cfg):
        return 0
    with _verrou:
        racine = Path(dossier) / DOSSIER
        etat = _etat(racine)
        numero, depuis, ecrites = etat["installation"], etat.get("depuis", ""), 0
        tout_refaire = etat.get("format") != FORMAT

        def a_jour(genre, id_, source):
            fiche = racine / genre / f"{id_}.json"
            return not tout_refaire and fiche.exists() and fiche.stat().st_mtime >= source.stat().st_mtime

        courses = Path(dossier) / archive.DOSSIER
        sessions = archive.Archives(courses).toutes()
        for nom, c in sessions:
            id_ = _id(numero, c.get("debut"), c.get("circuit"), c.get("type"))
            if (c.get("debut") or "") < depuis or not c["tours"] or a_jour("piste", id_, courses / f"{nom}.json"):
                continue
            _ecrire(racine / "piste" / f"{id_}.json", fiche_piste(c, numero))
            ecrites += 1

        noms = _noms(cfg, sessions)
        for f in sorted((Path(dossier) / "radio").glob("*.jsonl")):
            debut = _debut_journal(f)
            id_ = _id(numero, "radio", f.name.removesuffix(".jsonl").removesuffix(".lu"))
            try:
                if debut is None or debut < depuis or a_jour("textes", id_, f):
                    continue
            except OSError:      # renommé à l'instant par la relecture d'après session : pris la prochaine fois
                continue
            lignes = apprentissage.lire_journal(f)
            if not lignes:
                continue
            reactions, textes = fiches_radio(lignes, numero, id_, debut, noms, _consignes_ia(Path(dossier), debut, lignes))
            _ecrire(racine / "reactions" / f"{id_}.json", reactions)
            _ecrire(racine / "textes" / f"{id_}.json", textes)
            ecrites += 1
        if tout_refaire:
            _ecrire(racine / "etat.json", {**etat, "format": FORMAT})
        if ecrites or not (racine / "bilan.txt").exists():
            _ecrire(racine / "bilan.txt", bilan(racine))
        return ecrites


def repartir(dossier):
    """La récolte vient d'être remise en marche : ce qui a été roulé pendant l'arrêt ne sera pas repris."""
    with _verrou:
        racine = Path(dossier) / DOSSIER
        _ecrire(racine / "etat.json", {**_etat(racine), "depuis": time.strftime("%Y-%m-%d %H:%M:%S")})


def effacer(dossier):
    """Efface toute la récolte, le carnet et les enregistrements complets, et change de numéro. Les sessions de la page
    Revoir ne sont pas touchées, et ce qui a commencé avant maintenant ne sera pas récolté de nouveau."""
    with _verrou:
        racine = Path(dossier) / DOSSIER
        for genre in FICHES:
            if (racine / genre).exists():
                shutil.rmtree(racine / genre)
        # le carnet et la boîte noire ne servent qu'à vérifier l'appli ; un fichier en cours d'écriture peut résister
        for nom in ("carnet", "boite_noire"):
            shutil.rmtree(Path(dossier) / nom, ignore_errors=True)
        for nom in ("bilan.txt", "etat.json"):
            (racine / nom).unlink(missing_ok=True)
        repartir(dossier)


# ====================================================================== le bilan
def _n(n, mot):
    return f"{n} {mot}{'s' if n > 1 else ''}"


def bilan(racine):
    """Ce que disent les fiches, en français. Sert de base aux points faits avec l'utilisateur : rien ne change dans
    l'IA à partir d'ici sans son accord."""
    fiches = {g: [f for x in sorted((Path(racine) / g).glob("*.json")) if (f := _lire(x))] for g in ("piste", "reactions")}
    vraies = [f for f in fiches["piste"] if not f.get("simulation")]
    essais = len(fiches["piste"]) - len(vraies)
    l = ["CE QUE L'APPLI GARDE DE TOI", "Tout est sur ce PC. Rien n'est envoyé.", "", "EN PISTE"]
    par_circuit = Counter()
    for f in vraies:
        par_circuit[f["circuit"].replace("_", " ")] += len(f["tours"])
    l.append(f"{_n(len(vraies), 'session')} dans le jeu, {_n(sum(par_circuit.values()), 'tour')}." if vraies else "Aucune session dans le jeu.")
    l += [f"  {c} : {_n(n, 'tour')}" for c, n in par_circuit.most_common()]
    if essais:
        l.append(f"À part, en fausse course : {_n(essais, 'session')}.")

    faits = [(k, x) for k, f in enumerate(fiches["reactions"]) for x in f["faits"]]
    phrases = [(k, x) for k, x in faits if x["genre"] == "pilote"]
    l += ["", "À LA RADIO", f"{_n(len(fiches['reactions']), 'radio')}, {_n(len(phrases), 'phrase')} de toi."]
    noms = {t: v[2] for t, v in THEMES.items()}

    regles, radios = Counter(), {}
    for k, x in phrases:
        c = x.get("consigne") or {}
        if c.get("type") == "regle":
            regles[c["regle"]] += 1
            radios.setdefault(c["regle"], set()).add(k)
    l += ["", "Ce que tu lui demandes de changer :"]
    l += [f"  {r} {n} fois, dans {_n(len(radios[r]), 'radio')}"
          for r, n in regles.most_common()] or ["  rien pour l'instant"]

    annonces = [x for _, x in faits if x["genre"] == "annonce"]
    dites, coupees = Counter(x.get("categorie") for x in annonces), Counter(x.get("categorie") for x in annonces if x.get("coupe"))
    l += ["", "Les annonces que tu coupes :"]
    l += [f"  {c} : {n} sur {dites[c]}" for c, n in coupees.most_common()] or ["  aucune"]

    sujets = Counter(t for _, x in phrases if not x.get("consigne") for t in x["sujets"])
    redits = Counter(t for _, x in phrases for t in x.get("redemande") or [])
    l += ["", "Ce que tu demandes le plus :"]
    l += [f"  {noms.get(t, t)} : {n} fois" + (f", dont {redits[t]} juste après une première réponse" if redits[t] else "")
          for t, n in sujets.most_common()] or ["  rien pour l'instant"]
    return "\n".join(l) + "\n"
