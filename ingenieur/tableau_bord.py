"""Tout ce que le dashboard affiche, en texte pour l'IA : ses tours, le classement, les voitures autour de lui en piste, et la
voiture dont il parle.

Essai du 31 déc. 2026 : « le tour optimal si j'aligne mes meilleurs secteurs ? », « il fait quoi comme tours, Berry ? » → « je n'ai
pas ça », alors que tout était à l'écran. L'IA ne recevait que les sujets reconnus dans la question, et parmi les voitures que
ses voisins au classement. Ce bloc part maintenant avec chaque question.
"""

import difflib
import re
import statistics

from ingenieur.contexte import _sans_accents, t

CLASSES = {"hyper": "Hypercar", "lmh": "Hypercar", "lmdh": "Hypercar"}
# Il conteste, ou renvoie à l'écran : la réponse est là, à lui de la trouver
CONTESTE = re.compile(r"\bsi,? (si|tu|t.as|t.es)\b|tu les? as\b|t.as ces?\b|normalement|dans (nos|les|le|mes|ton) (data|donnees|tableaux?)|dashboard|"
                      r"tableau de bord|c.est (affiche|ecrit|indique)|va (piocher|chercher|voir)|regarde (dans|sur) (le|les|nos)")
# « et lui ? », « il fait quoi ? » : la voiture dont on parlait
REPRISE = re.compile(r"\b(il|lui|elle|sa|son|ses|leurs?)\b")
# Des mots courants qui ressemblent à un nom de pilote
COURANTS = set("moi toi lui elle nous vous devant derriere tours tour temps chrono chronos secteur secteurs virage virages pneu pneus piste pluie "
               "essence energie voiture voitures meilleur meilleurs dernier derniers combien comment quand pourquoi moyenne position course arret "
               "arrete arretes stand stands encore toujours vraiment normalement alors donc mais avec dans pour contre compare comparer rapport "
               "parle parler faire fais fait roule rouler regarde donne donner veux peux dois information infos merci bonjour avance retard gagne "
               "perds perdre gants grand grande marre barre serre terre verre autre autres cette cinq trois quatre deux dix moins plus tres bien "
               "mieux juste reste rester rentre rentrer reparer hypercar porsche ferrari lexus aston martin corvette mustang".split())


def nom_classe(classe):
    """« Hyper » → « Hypercar » : le mot qu'il emploie."""
    return CLASSES.get((classe or "").lower(), classe or "voiture")


def _s(x, signe=True):
    return "?" if x is None else f"{x:+.2f}" if signe else f"{x:.2f}"


def _tours(suivi, l, n=None):
    v = suivi.voitures.get(l.get("_id"))
    bons = [x for x in (v.tours if v else ()) if x.get("temps") and not x.get("stands")]
    return bons[-n:] if n else bons


def _secteurs_moyens(tours):
    s = [x["secteurs"] for x in tours if x.get("secteurs") and all(x["secteurs"])]
    return [statistics.mean(c) for c in zip(*s)] if s else None


def _moyenne(tours):
    return statistics.mean(x["temps"] for x in tours) if tours else None


def nommee(question, classement):
    """La voiture dont le pilote est nommé, même déformé par la reconnaissance vocale (« Béry » → Berry), ou None."""
    mots = [m for m in re.findall(r"[a-z]{4,}", _sans_accents(question or "")) if m not in COURANTS]
    meilleur, note = None, 0.0
    for l in classement:
        if l.get("est_joueur"):
            continue
        for nom in re.findall(r"[a-z]{4,}", _sans_accents(l.get("pilote") or "")):
            for m in mots:
                r = difflib.SequenceMatcher(None, m, nom).ratio()
                if m[0] == nom[0] and r >= 0.8 and r > note:
                    meilleur, note = l, r
    return meilleur


def en_piste(suivi, cote, classe=None):
    """(voiture, secondes) : la première devant ou derrière lui SUR LA PISTE, tours de retard ou non ; None si personne."""
    e = suivi.instantane()
    j, longueur = e.get("joueur") or {}, (e.get("session") or {}).get("longueur_circuit_m")
    moi = j.get("distance_tour_m")
    if not longueur or moi is None or j.get("aux_stands"):
        return None
    tour = j.get("meilleur_tour_s") or longueur / 45
    res = []
    for l in e.get("classement") or []:
        if l.get("est_joueur") or l.get("aux_stands") or l.get("au_garage") or l.get("distance_tour_m") is None:
            continue
        if classe and l.get("classe") != classe:
            continue
        m = l["distance_tour_m"] - moi
        res.append(((m if cote == "devant" else -m) % longueur / longueur * tour, l))
    s, l = min(res, key=lambda x: x[0], default=(None, None))
    return (l, s) if l is not None and s < tour / 2 else None


def _qui(l):
    return f"{nom_classe(l.get('classe'))} {l.get('voiture')} ({l.get('pilote') or 'pilote inconnu'}), P{l.get('position_classe')} de sa classe"


def _detail(suivi, titre, l, moi):
    """Ses cinq derniers tours et ses secteurs, à côté des miens."""
    siens, miens = _tours(suivi, l, 5), _tours(suivi, moi, 5)
    txt = f"{titre} : {_qui(l)}. "
    if not siens:
        return txt + "Aucun tour chronométré pour l'instant."
    txt += f"Ses {len(siens)} derniers tours : " + ", ".join(t(x["temps"]) for x in siens) + f" ; moyenne {t(_moyenne(siens))}"
    if len(siens) > 3:
        txt += f", sur 3 tours {t(_moyenne(siens[-3:]))}"
    txt += f", meilleur {t(l.get('meilleur_tour_s'))}."
    if miens:
        d = _moyenne(miens) - _moyenne(siens)
        txt += (f" Moi sur {len(miens)} tours : {t(_moyenne(miens))}, je suis {abs(d):.1f} s par tour plus {'lent' if d > 0 else 'rapide'} que lui."
                if abs(d) >= 0.05 else f" Moi sur {len(miens)} tours : {t(_moyenne(miens))}, même rythme.")
    a, b = _secteurs_moyens(siens), _secteurs_moyens(miens)
    if a and b:
        txt += " Secteurs, moi moins lui (négatif = je gagne) : " + ", ".join(f"S{i + 1} {_s(y - x)}" for i, (x, y) in enumerate(zip(a, b))) + "."
    return txt


def _mes_tours(suivi, moi):
    tours = _tours(suivi, moi)
    if not tours:
        return ""
    txt = "MES DERNIERS TOURS : " + " | ".join(
        f"T{x['num']} {t(x['temps'])}" + (" (" + " ".join(f"{s:.2f}" for s in x["secteurs"]) + ")" if x.get("secteurs") and all(x["secteurs"]) else "")
        for x in tours[-8:]) + "."
    from ingenieur import tableau
    records = tableau._records(suivi.tours_joueur, [])["tous"]      # la ligne « Tour idéal » de l'écran, le même calcul
    if records:
        ideal = sum(records["s"])
        gain = (moi.get("meilleur_tour_s") or 0) - ideal
        txt += ("\nMES MEILLEURS SECTEURS : " + ", ".join(f"S{i + 1} {s:.2f}" for i, s in enumerate(records["s"]))
                + f". TOUR IDÉAL, ou « tour optimal » (ces trois secteurs mis bout à bout) : {t(ideal)}"
                + (f", {gain:.1f} s de mieux que mon meilleur tour." if gain >= 0.05
                   else ", c'est déjà mon meilleur tour : mes trois meilleurs secteurs viennent du même tour."))
    return txt


def _classement(suivi, moi):
    e, a, lignes = suivi.instantane(), suivi.analyse(), []
    muret = {(v.get("voiture"), v.get("pilote")): v for v in (a.get("muret") or {}).get("voitures") or []}
    for l in [x for x in e.get("classement") or [] if x.get("classe") == moi.get("classe")][:25]:
        tours = _tours(suivi, l, 5)
        x = f"  P{l.get('position_classe')} " + ("MOI" if l.get("est_joueur") else f"{l.get('voiture')} ({l.get('pilote')})")
        x += f" : meilleur {t(l.get('meilleur_tour_s'))}, dernier {t(l.get('dernier_tour_s'))}"
        if tours:
            x += f", moyenne {len(tours)} tours {t(_moyenne(tours))}"
        m = muret.get((l.get("voiture"), l.get("pilote"))) or {}
        if m.get("ve_pct") is not None:
            x += f", énergie {m['ve_pct']:.0f} %"
        if m.get("autonomie_tours") is not None:
            x += f", autonomie {m['autonomie_tours']:.0f} tours"
        if m.get("tours_sur_pneus") is not None:
            x += f", pneus {m['tours_sur_pneus']} tours"
        if l.get("aux_stands"):
            x += ", aux stands"
        lignes.append(x)
    return f"CLASSEMENT {nom_classe(moi.get('classe'))} :\n" + "\n".join(lignes) if len(lignes) > 1 else ""


def _caches(suivi, moi, visee):
    """Ce que le jeu ne dit pas et que l'écran montre : toi ou la piste, où ça passe, l'écart dans trois tours, virage par virage."""
    from ingenieur.tableau import _sans_risque
    from telemetrie import depassements, ecart_prevu, face_a_face, temoins
    e, L = suivi.instantane(), []
    course = (e.get("session") or {}).get("est_course")
    x = _sans_risque(temoins.analyser, suivi)
    if x and x["moi"] is not None:
        L.append("TOI OU LA PISTE (mon rythme face à celui des autres, depuis le début du relais) : " + x["dit"])
    x = course and _sans_risque(lambda: depassements.carte(suivi, face_a_face.morceaux(suivi.carte)))
    if x and x["n"]:
        L.append("OÙ ÇA PASSE (dépassements vus dans ma classe) : " + x["dit"])
    lignes = [l for l in e["classement"] if l.get("classe") == moi.get("classe")]
    i = next((k for k, l in enumerate(lignes) if l.get("est_joueur")), 0)
    voisins = lignes[max(0, i - 1):i] + lignes[i + 1:i + 2]
    voisins += [visee] if visee and visee in lignes and visee not in voisins else []
    face = _sans_risque(face_a_face.classe, suivi, lignes[:i][::-1], lignes[i + 1:], course) or {"v": {}}
    x = course and _sans_risque(ecart_prevu.prevoir, suivi) or {"v": {}}
    for l in voisins:
        f, e = face["v"].get(l["_id"]) or face["v"].get(str(l["_id"])) or {}, x["v"].get(str(l["_id"])) or {}
        dit = [y for y in (f.get("dit") if f.get("g") else None, e.get("dit") if e.get("b") else None) if y]
        if dit:
            L.append(f"FACE À {l.get('voiture')} (P{l.get('position_classe')}) : " + " ".join(dit))
    return "\n".join(L)


def voiture_visee(question, precedents, classement):
    """La voiture qu'il nomme, ou celle dont on parlait s'il dit « lui », « il »."""
    l = nommee(question, classement)
    if l is None and (REPRISE.search(_sans_accents(question or "")) or conteste(question)):
        l = next((x for x in (nommee(p, classement) for p in reversed(list(precedents or ()))) if x), None)
    return l


def conteste(question):
    return bool(CONTESTE.search(_sans_accents(question or "").replace("’", "'")))


def bloc(suivi, question=None, precedents=()):
    """Le texte du dashboard, ou "" hors piste."""
    e = suivi.instantane()
    classement = e.get("classement") or []
    moi = next((l for l in classement if l.get("est_joueur")), None)
    if moi is None:
        return ""
    L = [_mes_tours(suivi, moi)]
    vus = []
    visee = voiture_visee(question, precedents, classement)
    if visee:
        L.append(_detail(suivi, "LA VOITURE DONT IL PARLE", visee, moi))
        vus.append(visee.get("_id"))
    for cote in ("devant", "derriere"):
        nom = "DEVANT" if cote == "devant" else "DERRIÈRE"
        x, y = en_piste(suivi, cote), en_piste(suivi, cote, moi.get("classe"))
        if y:
            if y[0].get("_id") in vus:
                L.append(f"{nom} MOI EN PISTE, ma classe : la même voiture, à {y[1]:.1f} s.")
            else:
                L.append(_detail(suivi, f"{nom} MOI EN PISTE, ma classe, à {y[1]:.1f} s", y[0], moi))
                vus.append(y[0].get("_id"))
        if x and (not y or x[0].get("_id") != y[0].get("_id")):
            L.append(f"{nom} MOI EN PISTE, autre classe, plus près : {_qui(x[0])}, à {x[1]:.1f} s.")
    L.append(_classement(suivi, moi))
    L.append(_caches(suivi, moi, visee))
    L = [x for x in L if x]
    return "DASHBOARD (ce qu'il voit à l'écran ; les écarts en piste ne disent pas qui est devant au classement) :\n" + "\n".join(L) if L else ""
