"""Annonces d'incidents intelligentes : drapeaux jaunes, full course yellow, voitures arrêtées, abandons.

Règles demandées par le pilote :
- toujours dire OÙ (« dans Arnage », « entre Mulsanne et Indianapolis », sinon « secteur 2 ») ;
- si c'est sa classe ou si ça le concerne (rival direct, juste devant lui sur la piste) : les détails,
  c'est-à-dire les voitures concernées ;
- sinon : juste « attention, drapeau jaune » et le lieu.

Indépendant du fournisseur d'IA : tout est calculé ici, en local, sans jeton. Le suivi de course
(suivi.py) appelle observer() à chaque lecture et transforme le résultat en alertes radio.
"""

import re
from dataclasses import dataclass

SEUIL_LENT_KMH = 40       # en dessous, hors stands : voiture arrêtée ou en perdition
DUREE_LENT_S = 2.0        # pendant au moins ce temps (pas une simple épingle)
REDITE_S = 45               # même phrase : pas deux fois dans ce délai
MEMOIRE_S = 120           # un drapeau jaune est relié à un incident de moins de 2 minutes
REGROUPER_M = 300         # deux voitures arrêtées à moins de 300 m et 15 s d'écart : un accrochage
REGROUPER_S = 15
JUSTE_DEVANT_M = 2500     # incident à moins de 2,5 km devant le pilote : il arrive dessus
REANNONCE_S = 60          # une même voiture n'est pas réannoncée avant 1 minute


@dataclass
class Annonce:
    cle: tuple
    priorite: int          # 1 critique, 2 importante, 3 information
    texte: str | None      # ce que dit l'ingénieur (None : rien à dire)
    evenement: str | None  # ce qui part dans le journal « RÉCENT » du tableau de bord (toujours détaillé)


def numero(voiture):
    m = re.search(r"#\s*(\d+)", voiture or "")
    return m.group(1) if m else None


def nom_parle(ligne):
    """« GT3 » : la catégorie seule, ni modèle, ni numéro, ni pilote (demandé pendant l'essai du 31 déc. 2026 : « juste GT3
    arrêtée »). Le modèle et le numéro restent écrits dans le journal du dashboard."""
    classe = (ligne.get("classe") or "").strip()
    return {"hyper": "Hypercar", "lmgt3": "GT3"}.get(classe.lower(), classe) or "voiture"



class SurveillanceIncidents:
    def __init__(self):
        self.lentes = {}        # _id -> début du ralentissement (temps de course)
        self.annoncees = {}     # _id -> dernier moment où la voiture a été signalée
        self.incidents = []     # incidents récents (dict)
        self._fcy_sans_cause = None  # moment d'une FCY annoncée sans cause connue
        self.course = False     # « rival direct » n'a de sens qu'en course
        self._dites = {}        # phrase -> dernier moment où elle a été dite

    # ------------------------------------------------------------------ outils
    @staticmethod
    def _lieu(d, ligne, carte):
        lieu = carte.situer(d) if carte is not None and d is not None else None
        secteur = carte.secteur_de(d) if carte is not None and d is not None else None
        secteur = secteur or ligne.get("secteur")
        return lieu or (f"secteur {secteur}" if secteur else "sur la piste"), secteur

    @staticmethod
    def _devant(d_moi, d, longueur):
        """Distance (m) entre le pilote et l'incident, en roulant vers l'avant."""
        if d_moi is None or d is None or not longueur:
            return None
        return (d - d_moi) % longueur

    def _pertinence(self, voitures, joueur):
        """(même classe que moi, rival direct) pour un groupe de voitures."""
        classe = joueur.get("classe")
        pos = joueur.get("position_classe")
        meme = [v for v in voitures if v.get("classe") == classe]
        rival = any(pos and v.get("position_classe") and abs(v["position_classe"] - pos) == 1 for v in meme)
        return bool(meme), rival

    # ------------------------------------------------------------------ détection
    def _detecter(self, etat, ancien, et, carte, forcer=None):
        """Nouvelles voitures arrêtées ou abandons depuis la dernière lecture.

        forcer(ligne) -> True : un drapeau vient de tomber là, une voiture lente y compte tout de suite."""
        phase = (etat.get("session", {}).get("phase") or "").lower()
        if any(m in phase for m in ("garage", "grille", "formation", "reconnaissance", "terminée", "fin")):
            self.lentes.clear()
            return []
        anciennes = {l["_id"]: l for l in ancien.get("classement", [])}
        nouveaux = []
        for l in etat.get("classement", []):
            if l.get("est_joueur"):
                continue
            a = anciennes.get(l["_id"])
            abandon = a is not None and a.get("statut") == "en course" and l.get("statut") == "abandon" \
                and not l.get("aux_stands") and not l.get("au_garage")
            if l.get("statut") != "en course" and not abandon:
                self.lentes.pop(l["_id"], None)
                continue
            lente = (l.get("vitesse_kmh") is not None and l["vitesse_kmh"] < SEUIL_LENT_KMH
                     and not l.get("aux_stands") and not l.get("au_garage"))
            if not lente and not abandon:
                self.lentes.pop(l["_id"], None)
                continue
            debut = self.lentes.setdefault(l["_id"], et)
            if not abandon and et - debut < DUREE_LENT_S and not (forcer and forcer(l)):
                continue
            if et - self.annoncees.get(l["_id"], -1e9) < REANNONCE_S:
                continue
            self.annoncees[l["_id"]] = et
            nouveaux.append((l, abandon))
        # regroupement : un accrochage = plusieurs voitures arrêtées au même endroit
        crees = []
        for l, abandon in nouveaux:
            d = l.get("distance_tour_m")
            groupe = next((i for i in self.incidents + crees
                           if et - i["et"] < REGROUPER_S and d is not None and i["d"] is not None
                           and min(abs(d - i["d"]), (carte.longueur if carte else 1e9) - abs(d - i["d"])) < REGROUPER_M),
                          None)
            if groupe:
                groupe["voitures"].append(l)
                groupe["abandon"] = groupe["abandon"] or abandon
                groupe["mis_a_jour"] = True
                continue
            lieu, secteur = self._lieu(d, l, carte)
            crees.append({"voitures": [l], "d": d, "et": et, "lieu": lieu, "secteur": secteur,
                          "abandon": abandon, "annonce": False, "mis_a_jour": False})
        self.incidents = [i for i in self.incidents if et - i["et"] < MEMOIRE_S] + crees
        return crees + [i for i in self.incidents if i.pop("mis_a_jour", False) and i not in crees]

    # ------------------------------------------------------------------ phrases
    def _details(self, inc, joueur):
        noms = list(dict.fromkeys(nom_parle(v) for v in inc["voitures"]))
        _, rival = self._pertinence(inc["voitures"], joueur)
        if len(inc["voitures"]) > 1:
            quoi = f"accrochage {' et '.join(noms)}"
        else:
            quoi = noms[0] + (" à l'abandon" if inc["abandon"] else " arrêtée")
        if rival and self.course:
            quoi += ", ton rival direct"
        return quoi

    def _phrase(self, inc, joueur):
        details = self._details(inc, joueur)
        return f"{details[0].upper()}{details[1:]}, {inc['lieu']}."

    def _pas_deux_fois(self, texte, et):
        """La même phrase à quelques secondes d'écart (le jaune clignote, deux voitures au même endroit) : une fois suffit."""
        if texte is None or 0 <= et - self._dites.get(texte, -1e9) < REDITE_S:
            return None
        self._dites[texte] = et
        return texte

    def _evenement(self, inc):
        noms = ", ".join(f"{v.get('voiture')} ({v.get('classe')}, P{v.get('position_classe')} en classe)"
                         for v in inc["voitures"])
        quoi = "Abandon" if inc["abandon"] else "Accrochage" if len(inc["voitures"]) > 1 else "Voiture arrêtée"
        return f"{quoi} {inc['lieu']} : {noms}."

    def _incident_pour(self, secteur, et):
        """L'incident récent le plus proche dans le temps, dans ce secteur (ou n'importe où si secteur None)."""
        candidats = [i for i in self.incidents if et - i["et"] < MEMOIRE_S
                     and (secteur is None or i["secteur"] in (None, secteur))]
        return max(candidats, key=lambda i: i["et"]) if candidats else None

    # ------------------------------------------------------------------ point d'entrée
    def observer(self, etat, ancien, et, carte=None, longueur=None):
        """Les annonces à faire après cette lecture (liste d'Annonce, souvent vide)."""
        if not ancien:
            return []
        res = []
        joueur = etat.get("joueur", {})
        self.course = bool(etat.get("session", {}).get("est_course"))
        longueur = (carte.longueur if carte is not None else None) or longueur
        d_moi = joueur.get("distance_tour_m")
        dr, adr = etat.get("drapeaux", {}), ancien.get("drapeaux", {})
        nouvelle_fcy = bool(dr.get("full_course_yellow") and not adr.get("full_course_yellow"))
        jaunes = {k for k, v in dr.get("jaunes_par_secteur", {}).items() if v}
        anciens = {k for k, v in adr.get("jaunes_par_secteur", {}).items() if v}
        nouveaux_jaunes = {int(k[1]) for k in jaunes - anciens}

        def secteur_ligne(l):
            d = l.get("distance_tour_m")
            return (carte.secteur_de(d) if carte is not None and d is not None else None) or l.get("secteur")

        def forcer(l):
            return nouvelle_fcy or secteur_ligne(l) in nouveaux_jaunes

        # 1) Voitures arrêtées, accrochages, abandons
        for inc in self._detecter(etat, ancien, et, carte, forcer):
            if nouvelle_fcy or inc["secteur"] in nouveaux_jaunes:
                # le drapeau qui tombe en même temps donnera les détails : une seule annonce
                res.append(Annonce(("incident", tuple(v["_id"] for v in inc["voitures"]), round(inc["et"])),
                                   3, None, self._evenement(inc)))
                continue
            meme, rival = self._pertinence(inc["voitures"], joueur)
            devant = self._devant(d_moi, inc["d"], longueur)
            proche = devant is not None and devant < JUSTE_DEVANT_M
            evenement = self._evenement(inc)
            if meme:
                texte = self._phrase(inc, joueur)
                if proche:
                    texte += " Juste devant toi."
                priorite = 1 if proche or rival else 2
            elif proche:
                texte, priorite = f"Attention, voiture lente {inc['lieu']}, juste devant toi.", 1
            else:
                texte, priorite = None, 3
            if self._fcy_sans_cause is not None and et - self._fcy_sans_cause < 30:
                # FCY annoncée sans cause connue : on la donne dès qu'on la voit
                if texte is None:
                    texte, priorite = f"La full course yellow, c'est pour un incident {inc['lieu']}.", 2
                else:
                    texte = "La full course yellow, c'est pour ça : " + texte
                self._fcy_sans_cause = None
            inc["annonce"] = inc["annonce"] or texte is not None
            res.append(Annonce(("incident", tuple(v["_id"] for v in inc["voitures"]), round(inc["et"])),
                               priorite, self._pas_deux_fois(texte, et), evenement))

        # 2) Full course yellow et drapeau rouge
        if nouvelle_fcy:
            inc = self._incident_pour(None, et)
            texte = "Full course yellow, ralentis."
            if inc:
                meme, _ = self._pertinence(inc["voitures"], joueur)
                texte += (f" {self._phrase(inc, joueur)}" if meme
                          else f" Incident {inc['lieu']}.")
                self._fcy_sans_cause = None
            else:
                self._fcy_sans_cause = et
            res.append(Annonce(("fcy", round(et)), 1, texte,
                               "Full course yellow" + (f" ({self._evenement(inc)})" if inc else ".")))
        if adr.get("full_course_yellow") and not dr.get("full_course_yellow"):
            res.append(Annonce(("fcy_fin", round(et)), 1, "Drapeau vert.", "Fin de la full course yellow."))
        if dr.get("drapeau_rouge") and not adr.get("drapeau_rouge"):
            inc = self._incident_pour(None, et)
            res.append(Annonce(("rouge", round(et)), 1,
                               "Drapeau rouge, rentre aux stands." + (f" Incident {inc['lieu']}." if inc else ""),
                               "Drapeau rouge."))

        # 3) Drapeaux jaunes par secteur (pas pendant une FCY : tout le circuit est déjà neutralisé)
        for s in sorted(jaunes - anciens):
            num = int(s[1])
            inc = self._incident_pour(num, et)
            mon_secteur = joueur.get("secteur_actuel")
            vers_lui = mon_secteur in (num, num - 1 if num > 1 else 3)
            if inc:
                meme, rival = self._pertinence(inc["voitures"], joueur)
                devant = self._devant(d_moi, inc["d"], longueur)
                proche = devant is not None and devant < JUSTE_DEVANT_M
                if meme:
                    texte = (f"Jaune {inc['lieu']}." if inc["annonce"]
                             else f"Jaune {inc['lieu']} : {self._details(inc, joueur)}.")
                else:
                    texte = f"Jaune {inc['lieu']}."
                priorite = 1 if proche else 2 if (vers_lui or rival) else 3
                evenement = f"Drapeau jaune en {s} ({self._evenement(inc)})"
            else:
                texte = f"Jaune secteur {num}."
                priorite = 2 if vers_lui else 3
                evenement = f"Drapeau jaune en {s}."
            if dr.get("full_course_yellow"):
                texte = None
            res.append(Annonce(("jaune", s, round(et)), priorite, self._pas_deux_fois(texte, et), evenement))

        if dr.get("drapeau_bleu") and not adr.get("drapeau_bleu"):
            res.append(Annonce(("bleu", round(et / 30)), 2, "Drapeau bleu, voiture plus rapide derrière.", None))
        return res
