"""Les tableaux LUS PAR L'IA : ce que prépare un rival, ta situation et le choix à faire, le bilan du dernier relais.

Le calcul donne les chiffres, l'IA les croise et juge. Elle ne parle jamais à la radio : elle écrit à l'écran, et l'ingénieur
relit ces lectures quand le pilote pose une question. Une phrase qui cite un chiffre absent des données est retirée.

Une seule lecture remplit les trois tableaux. Elle part du bouton « Actualiser », ou toute seule si le pilote l'a choisi
(réglage [tableaux_ia] auto). Sans IA reliée, les tableaux le disent et le reste de l'appli marche pareil."""

import re
import threading
import time

from telemetrie import arrets, depassements, ecart_prevu, face_a_face, paris, temoins
from telemetrie.ecarts import classe_a_energie

AUTO_S = 60              # au plus une lecture automatique par minute, et seulement s'il y a un tour de plus
ECHEC_S = 300            # une IA en panne n'est pas rappelée toutes les minutes
POINTS, MOTS = 3, 26

CONSIGNES = """Tu lis la télémétrie d'une course d'endurance sur Le Mans Ultimate pour un pilote. Tu écris dans les tableaux de son écran, il lit d'un coup d'œil. Le calcul a déjà fait les chiffres : toi, tu les croises et tu juges.

Réponds UNIQUEMENT avec les lignes demandées, dans ce format exact, sans rien d'autre :

Si [SITUATION] est fourni :
S|titre|<ta lecture de sa situation, 12 mots maximum>
S|point|<ce qui compte le plus, 20 mots maximum>   (1 à 3 lignes)
S|choix|<une option, 6 mots maximum>|<ce qu'elle rapporte>|<ce qu'elle coûte>   (2 ou 3 lignes, seulement s'il y a un vrai choix à faire)
S|conseil|<numéro de l'option que tu prendrais>|<pourquoi, 15 mots maximum>

Pour chaque [RIVAL A], [RIVAL B]... :
R|<lettre>|<code>|<chance en %>|<l'indice qui te fait dire ça, 20 mots maximum>   (1 à 3 lignes par rival, la plus probable d'abord, total 100 au plus)
Codes : seulement ceux listés pour ce rival. Ton premier code est un PARI : il sera vérifié et compté juste ou faux. Si les indices ne montrent rien, le bon code est normal.

Si [RELAIS] est fourni :
B|titre|<le relais en 12 mots maximum>
B|bien|<ce qui a marché>
B|perdu|<où le temps est parti>
B|suite|<une seule chose à changer au prochain relais>

Règles :
- Uniquement les chiffres fournis, recopiés tels quels. Ne calcule rien, n'arrondis pas autrement, n'invente aucun nom. Une phrase avec un chiffre absent des données est effacée.
- Une donnée absente est inconnue, jamais zéro.
- Dis le pourquoi, pas ce qu'il voit déjà ailleurs sur son écran. Français simple, sans jargon, sans émoji, tutoie-le.
- Une décision déjà calculée (box, réglage d'énergie, pneus) prime : n'en propose pas une autre sans dire ce que ça coûte."""

QUESTION = "Remplis les tableaux demandés."
TA_LECTURE = "TA DERNIÈRE LECTURE"


def estimer_jetons(texte):
    return round(len(texte or "") / 3.2)


# ---------------------------------------------------------------------- les chiffres cités doivent exister
_NOMBRE = re.compile(r"\d+(?:[.,:]\d+)*")


def _valeurs(texte):
    res = []
    for m in _NOMBRE.findall(re.sub(r"(\d)\s*h\s*(\d)", r"\1:\2", texte)):
        m = m.replace(",", ".")
        if ":" in m:                        # 1:35.4 : un temps au tour se compare en entier, ou en secondes
            res.append(m)
            continue
        if m.count(".") <= 1:
            res.append(m)
    return res


def chiffres_connus(phrase, donnees):
    """Tous les nombres de la phrase sont-ils dans les données, au même arrondi ou à un arrondi plus grossier ?"""
    sus = _valeurs(donnees)
    exacts, nombres = set(sus), [float(x) for x in sus if ":" not in x]
    for x in _valeurs(phrase):
        if x in exacts:
            continue
        if ":" in x:
            if not any(y.startswith(x + ".") for y in exacts):
                return False
            continue
        n = len(x.split(".")[1]) if "." in x else 0
        if not any(abs(float(x) - y) <= 0.5 * 10 ** -n + 1e-9 for y in nombres):
            return False
    return True


# ---------------------------------------------------------------------- ce qu'on donne à lire
def rivaux_a_lire(suivi, choisi=None):
    """[(ligne du classement, écart en s ou None)] : devant, derrière, et la voiture choisie à l'écran."""
    e = suivi.dernier
    lignes = [l for l in e.get("classement", []) if l.get("classe") == e["joueur"].get("classe")]
    i = next((k for k, l in enumerate(lignes) if l.get("est_joueur")), None)
    if i is None:
        return []
    res = [l for l in ([lignes[i - 1]] if i else []) + lignes[i + 1:i + 2]]
    res += [l for l in lignes if str(l["_id"]) == str(choisi) and l is not lignes[i] and l not in res]
    prevu = ecart_prevu.prevoir(suivi) or {"v": {}}
    return [(l, (prevu["v"].get(str(l["_id"])) or {"l": [[0, None]]})["l"][-1][1]) for l in res if l["_id"] in suivi.voitures]


def texte_situation(suivi):
    from ingenieur.contexte import briefing
    from telemetrie.themes import paquets
    p = paquets(suivi, {"session", "piste_meteo", "carburant", "pneus"})
    t = [l for l in briefing(suivi, agent="strategie").splitlines() if not l.startswith(TA_LECTURE)]   # pas sa propre lecture d'avant
    t += p.values()
    x = temoins.analyser(suivi)
    if x and x["moi"] is not None:
        t.append("TOI OU LA PISTE : " + x["dit"])
    y = ecart_prevu.prevoir(suivi)
    if y:
        t += [f"{'DEVANT' if (v['l'][-1][1] or 0) < 0 else 'DERRIÈRE'} : {v['dit']}" for l, _ in rivaux_a_lire(suivi)
              if (v := y["v"].get(str(l["_id"]))) and v["dit"]]
    z = depassements.carte(suivi, face_a_face.morceaux(suivi.carte))
    if z and z["n"] >= 5:
        t.append("DÉPASSEMENTS DE LA CLASSE : " + z["dit"])
    return "\n".join(t)


def relais_fini(suivi):
    """Numéro du dernier relais terminé (au moins trois tours chronométrés), ou None."""
    en_cours = suivi.relais[-1]["num"] if suivi.relais else 0
    if (suivi.dernier.get("joueur") or {}).get("aux_stands"):
        en_cours += 1                       # il est rentré : le relais en cours est bouclé
    n = {}
    for t in suivi.tours_joueur:
        if t.get("temps") and t["relais"] < en_cours:
            n[t["relais"]] = n.get(t["relais"], 0) + 1
    return max((r for r, k in n.items() if k >= 3), default=None)


def texte_relais(suivi, num):
    from ingenieur import tableau
    pilotes = tableau.pilotes_de(suivi.tours_joueur) or ["Pilote"]
    tous = [t for t in suivi.tours_joueur if t.get("temps")]
    faits = {r["num"]: r for r in tableau.relais_faits(tous, pilotes)}
    unite = "% d'énergie" if classe_a_energie(suivi.dernier["joueur"].get("classe")) else "L"
    r, avant, tours = faits[num], faits.get(num - 1), [t for t in tous if t["relais"] == num]

    def ligne(r):
        s = lambda x: "n.c." if x is None else f"{x:.2f}".replace(".", ",")
        c = lambda x: "n.c." if x is None else paris.chrono(x)
        return (f"tours {r['de']} à {r['a']}, moyenne {c(r['moyen'])}, meilleur {c(r['meilleur'])}, irrégularité {s(r['regularite'])} s, "
                f"conso {s(r['conso'])} {unite} par tour, gomme perdue {s(r['usure'])} % par tour, pneus {'neufs' if r['neufs'] else 'déjà roulés' if r['neufs'] is False else 'n.c.'}")
    t = [f"Relais {num} : {ligne(r)}."]
    if avant:
        t.append(f"Relais d'avant : {ligne(avant)}.")
    t.append("Tour par tour : " + " ; ".join(
        f"tour {x['num']} {paris.chrono(x['temps'])}" + "".join(f" ({m})" for k, m in (
            ("sortie_stands", "sortie des stands"), ("entree_stands", "rentrée"), ("jaune", "drapeau jaune"), ("invalide", "invalidé"), ("choc", "choc"))
            if x.get(k)) + (f" ({x['trafic_s']:.0f} s dans le trafic)" if (x.get("trafic_s") or 0) >= 5 else "") for x in tours[-40:]))
    places = [x["position_classe"] for x in tours if x.get("position_classe")]
    if places:
        t.append(f"Place en classe : P{places[0]} au début, P{places[-1]} à la fin.")
    pertes = _pertes_virages(suivi, tours)
    if pertes:
        t.append("Temps perdu en moyenne sur son meilleur passage : " + ", ".join(f"{n} {s:.2f} s".replace(".", ",") for n, s in pertes) + ".")
    faits = [x["texte"] for x in suivi.evenements if tours[0]["num"] <= (x.get("tour") or -1) <= tours[-1]["num"] + 1]
    if faits:
        t.append("Événements : " + " | ".join(faits[-8:]))
    return "\n".join(t)


def _pertes_virages(suivi, tours):
    from telemetrie.archive import temps_entre
    P, res = [t["passages"] for t in tours if t.get("passages")], []
    if len(P) < 3:
        return []
    for a, b, _, nom, _ in face_a_face.morceaux(suivi.carte):
        x = [y for y in (temps_entre(p, a / suivi.longueur, b / suivi.longueur) for p in P) if y is not None]
        if len(x) >= 3:
            res.append((nom, sum(x) / len(x) - min(x)))
    return sorted(res, key=lambda x: -x[1])[:4]


# ---------------------------------------------------------------------- ce qu'elle répond
def lire(reponse, donnees):
    """Réponse de l'IA -> {"situation", "rivaux": {lettre: [(code, pct, indice)]}, "relais", "retires"}.
    donnees : {"S": texte, "A": texte, ..., "B_": texte du relais, "codes": {lettre: [codes]}}."""
    sit, riv, bil, retires = {"titre": "", "points": [], "choix": [], "conseil": None}, {}, {}, 0

    def sain(t, cle):
        nonlocal retires
        t = " ".join(re.sub(r"[*_`#]+", "", t or "").split()).strip(" «»\"")
        if len(t.split()) > 2 * MOTS or not chiffres_connus(t, donnees.get(cle, "")):
            retires += 1
            return ""
        return t
    for l in (reponse or "").splitlines():
        c = [x.strip() for x in l.strip().strip("`").split("|")]
        if len(c) < 3:
            continue
        genre, quoi = c[0].upper(), c[1].lower()
        if genre == "S" and "S" in donnees:
            if quoi == "titre":
                sit["titre"] = sain(c[2], "S")
            elif quoi == "point" and len(sit["points"]) < POINTS:
                sit["points"] += [x for x in [sain(c[2], "S")] if x]
            elif quoi == "choix" and len(sit["choix"]) < POINTS:
                sit["choix"].append([sain(c[2], "S"), *(sain(x, "S") for x in (c[3:5] + ["", ""])[:2])])
            elif quoi == "conseil" and re.match(r"\d", c[2]):
                sit["conseil"] = [int(re.match(r"\d", c[2])[0]), sain(c[3] if len(c) > 3 else "", "S")]
        elif genre == "R" and len(c) >= 4:
            lettre, code, m = c[1].upper(), c[2].lower(), re.search(r"\d+", c[3])
            if code in donnees["codes"].get(lettre, ()) and m and len(riv.setdefault(lettre, [])) < POINTS and code not in [h[0] for h in riv[lettre]]:
                riv[lettre].append((code, min(95, max(5, int(m[0]))), sain("|".join(c[4:]), lettre)))
        elif genre == "B" and "relais" in donnees and quoi in ("titre", "bien", "perdu", "suite"):
            bil[quoi] = sain(c[2], "relais")
    options = [i for i, x in enumerate(sit["choix"]) if x[0]]
    if len(options) < 2:                                            # un seul choix n'en est pas un
        sit["choix"], sit["conseil"] = [], None
    elif sit["conseil"]:
        n = sit["conseil"][0] - 1
        sit["conseil"] = [options.index(n), sit["conseil"][1]] if n in options else None
    sit["choix"] = [sit["choix"][i] for i in options] if sit["choix"] else []
    for h in riv.values():
        h.sort(key=lambda x: -x[1])
    return {"situation": sit if sit["titre"] or sit["points"] else None, "rivaux": {k: h for k, h in riv.items() if h},
            "relais": {k: v for k, v in bil.items() if v} or None, "retires": retires}


class Lecteur:
    """Fait les lectures et les range dans suivi.lectures_ia. ouvrir() rend l'IA choisie dans les réglages, avec CONSIGNES."""

    def __init__(self, ouvrir):
        self._ouvrir = ouvrir
        self._verrou = threading.Lock()
        self._ia = None
        self._essai = -1e9
        self._repere = None          # (session, tours) de la dernière lecture : rien de neuf, aucune lecture
        self.en_cours = False
        self.erreur = ""
        self.jetons = self.lectures = 0
        self.envoye = self.recu = ""   # le dernier échange, gardé dans le carnet pour pouvoir le relire

    def fermer(self):
        ia, self._ia = self._ia, None
        if hasattr(ia, "fermer"):
            try:
                ia.fermer()
            except Exception:
                pass

    def etat(self):
        return {"lit": self.en_cours, "erreur": self.erreur}

    def a_lire(self, suivi):
        """Lecture automatique : il y a un tour de plus qu'à la dernière, et au moins une minute a passé."""
        if self.en_cours or suivi is None or not suivi.pret():
            return False
        if time.monotonic() - self._essai < (ECHEC_S if self.erreur else AUTO_S):
            return False
        j = suivi.dernier["joueur"]
        return bool(j.get("tours_completes")) and self._repere != self._cle(suivi)

    @staticmethod
    def _cle(suivi):
        return (id(suivi.lectures_ia), suivi.dernier["joueur"].get("tours_completes"), relais_fini(suivi))

    def preparer(self, suivi, choisi=None):
        """(texte à envoyer, données par partie, [(lettre, id, prévision d'arrêt)], numéro du relais ou None)"""
        with suivi._verrou:
            donnees, codes, qui, parties = {"S": texte_situation(suivi)}, {}, [], []
            parties.append("[SITUATION]\n" + donnees["S"])
            prevus = arrets.prevoir(suivi) if suivi.dernier["session"].get("est_course") else {}
            for lettre, (l, ecart) in zip("ABC", rivaux_a_lire(suivi, choisi)):
                v, prevu = suivi.voitures[l["_id"]], prevus.get(l["_id"]) or {}
                codes[lettre] = paris.codes(suivi, v, prevu)
                donnees[lettre] = "\n".join("- " + x for x in paris.indices(suivi, l, prevu, ecart))
                parties.append(f"[RIVAL {lettre}]\n{donnees[lettre]}\nCodes permis : " + " ; ".join(f"{c} = {paris.REGLES[c]}" for c in codes[lettre]))
                qui.append((lettre, l["_id"], prevu))
            num = relais_fini(suivi)
            if num is not None and suivi.lectures_ia.get("relais", {}).get("num") != num:
                donnees["relais"] = texte_relais(suivi, num)
                parties.append("[RELAIS]\n" + donnees["relais"])
            else:
                num = None
            donnees["codes"] = codes
        return "\n\n".join(parties), donnees, qui, num

    def actualiser(self, suivi, choisi=None):
        """Une lecture complète. Renvoie "" ou la raison de l'échec, déjà écrite pour l'écran."""
        if not self._verrou.acquire(blocking=False):
            return "Une lecture est déjà en cours."
        self.en_cours, self._essai, self.envoye, self.recu = True, time.monotonic(), "", ""
        try:
            if suivi is None or not suivi.pret() or not suivi.dernier.get("joueur"):
                self.erreur = "Rien à lire : prends la piste d'abord."
                return self.erreur
            lectures = suivi.lectures_ia
            cle = self._cle(suivi)
            texte, donnees, qui, num = self.preparer(suivi, choisi)
            if self._ia is None:
                self._ia = self._ouvrir()
            reponse = self._ia.repondre(QUESTION, texte, afficher=lambda *a, **k: None, au_fil=lambda x: None)
            self.envoye, self.recu = texte, reponse
            self._compter(texte, reponse)
            if hasattr(self._ia, "oublier"):
                self._ia.oublier()               # chaque lecture repart de zéro : les vieux chiffres ne servent qu'à se tromper
            lu = lire(reponse, donnees)
            if not lu["situation"] and not lu["rivaux"] and not lu["relais"]:
                self.erreur = "L'IA a répondu, mais rien n'était utilisable. Réessaie dans un instant."
                return self.erreur
            with suivi._verrou:
                if suivi.lectures_ia is not lectures:
                    return ""                    # la session a changé pendant la lecture : elle ne vaut plus rien
                quand = {"heure": time.strftime("%H:%M"), "et": suivi.dernier_et, "tour": suivi.dernier["joueur"].get("tours_completes", 0) + 1}
                if lu["situation"]:
                    lectures["situation"] = {**quand, **lu["situation"]}
                for lettre, id_, prevu in qui:
                    if lu["rivaux"].get(lettre) and id_ in suivi.voitures:
                        suivi.paris.noter(suivi, id_, lu["rivaux"][lettre], prevu)
                        lectures["rivaux"] = quand
                if lu["relais"] and num is not None:
                    lectures["relais"] = {**quand, "num": num, **lu["relais"]}
                lectures["retires"] = lu["retires"]
                suivi._memo = {}
            self._repere, self.erreur = cle, ""
            return ""
        except Exception as err:
            self.erreur = str(err) or "L'IA ne répond pas."
            self.fermer()
            return self.erreur
        finally:
            self.en_cours = False
            self._verrou.release()

    def _compter(self, texte, reponse):
        u = getattr(self._ia, "dernier_usage", None) or {}
        entree = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        self.jetons += (entree + (u.get("output_tokens") or 0)) or estimer_jetons(CONSIGNES + texte + (reponse or ""))
        self.lectures += 1


def pour_ecran(suivi):
    """Ce que les trois tableaux montrent. Il part aussi chez les équipiers : ils voient la lecture du pilote au volant."""
    suivi.paris.verifier(suivi)
    x = suivi.lectures_ia
    return {"situation": x.get("situation"), "relais": x.get("relais"), "retires": x.get("retires", 0),
            "rivaux": {**x["rivaux"], **suivi.paris.pour_ecran()} if x.get("rivaux") else None, "fini": relais_fini(suivi)}


def pour_ia(suivi):
    """Une ligne pour l'ingénieur à la radio : ce qu'il a déjà lu, donné comme un avis et non comme un fait."""
    suivi.paris.verifier(suivi)
    x, res = suivi.lectures_ia, []
    if x.get("situation") and x["situation"]["titre"]:
        res.append(f"situation (tour {x['situation']['tour']}) : {x['situation']['titre']}")
    for id_, l in suivi.paris.lectures.items():
        v = suivi.voitures.get(id_)
        if v:
            c, n, t = l["h"][0]
            res.append(f"{v.voiture} (à son tour {l['tour']}) : {paris.TITRES[c].lower()}, {n} %" + (f", car {t[0].lower()}{t[1:].rstrip('.')}" if t else ""))
    if not res:
        return ""
    j, f, _ = suivi.paris.score()
    return (TA_LECTURE + " (un avis, pas une mesure ; les chiffres du moment passent avant) : " + " | ".join(res)
            + (f" | tes paris vérifiés : {j} justes, {f} faux" if j + f else ""))
