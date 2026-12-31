"""Tests des annonces d'incidents (drapeaux jaunes, FCY, voitures arrêtées)."""

import copy
import unittest

from telemetrie.incidents import SurveillanceIncidents, nom_parle, numero


class CarteFactice:
    longueur = 13626

    def situer(self, d):
        return "dans Arnage" if 9000 <= d <= 9400 else "entre Mulsanne et Indianapolis" if 5000 <= d < 9000 else None

    def secteur_de(self, d):
        return 1 if d < 4500 else 2 if d < 9500 else 3


def voiture(i, nom, classe, pos_classe, d, v=250, joueur=False):
    return {"_id": i, "voiture": nom, "classe": classe, "position_classe": pos_classe, "distance_tour_m": d,
            "vitesse_kmh": v, "aux_stands": False, "au_garage": False, "statut": "en course",
            "secteur": 1 if d < 4500 else 2 if d < 9500 else 3, "est_joueur": joueur}


def etat(voitures, jaunes=(), fcy=False):
    moi = next(v for v in voitures if v["est_joueur"])
    return {"session": {"phase": "drapeau vert"},
            "joueur": {"classe": moi["classe"], "position_classe": moi["position_classe"],
                       "distance_tour_m": moi["distance_tour_m"], "secteur_actuel": moi["secteur"]},
            "classement": voitures,
            "drapeaux": {"full_course_yellow": fcy, "jaunes_par_secteur": {f"S{k}": k in jaunes for k in (1, 2, 3)}}}


def scenario(arretee, moi_d=1000, jaunes=(2,), fcy=False):
    """Une lecture normale, puis la voiture `arretee` reste lente 3 s, puis le drapeau tombe."""
    s, carte = SurveillanceIncidents(), CarteFactice()
    base = [voiture(0, "Alpine A424 #36", "Hypercar", 5, moi_d, joueur=True),
            voiture(1, "Porsche 963 #5", "Hypercar", 4, 9200),
            voiture(2, "BMW M4 GT3 #46", "LMGT3", 3, 9250)]
    avant = etat(base)
    lente = copy.deepcopy(base)
    next(v for v in lente if v["_id"] == arretee)["vitesse_kmh"] = 5
    annonces = []
    for t, e in ((0, etat(lente)), (3, etat(lente)), (4, etat(lente, jaunes, fcy))):
        annonces += s.observer(e, avant, 100 + t, carte)
        avant = e
    return annonces


class TestIncidents(unittest.TestCase):
    def test_noms(self):
        self.assertEqual(numero("Porsche 963 #5"), "5")
        self.assertEqual(nom_parle({"voiture": "Porsche 963 #5"}), "voiture")
        self.assertEqual(nom_parle({"voiture": "Lexus RCF LMGT3 #78", "classe": "LMGT3"}), "GT3")

    def test_ma_classe_details_et_lieu(self):
        a = [x for x in scenario(1) if x.texte]
        self.assertEqual(a[0].texte, "Hypercar arrêtée, dans Arnage.")      # ni modèle, ni numéro ; pas de « rival » en essais
        jaune = [x for x in a if x.cle[0] == "jaune"][0]
        self.assertIn("dans Arnage", jaune.texte)

    def test_jaune_qui_clignote(self):
        """31 déc. 2026 : « Jaune secteur 1. » dit deux fois en quelques secondes."""
        s, carte = SurveillanceIncidents(), CarteFactice()
        base = [voiture(0, "Alpine A424 #36", "Hypercar", 5, 1000, joueur=True)]
        dits, avant = [], etat(base)
        for t, jaunes in ((1, (1,)), (3, ()), (8, (1,)), (10, ()), (120, (1,))):
            e = etat(base, jaunes)
            dits += [(t, a.texte) for a in s.observer(e, avant, 100 + t, carte) if a.texte]
            avant = e
        self.assertEqual(dits, [(1, "Jaune secteur 1."), (120, "Jaune secteur 1.")])

    def test_autre_classe_juste_le_lieu(self):
        a = [x for x in scenario(2) if x.texte]
        self.assertEqual(len(a), 1)  # la GT3 arrêtée loin devant n'est pas annoncée, seulement le jaune
        self.assertEqual(a[0].texte, "Jaune dans Arnage.")
        # mais le journal du tableau de bord garde le détail
        self.assertTrue(any("BMW M4 GT3 #46" in (x.evenement or "") for x in scenario(2)))

    def test_autre_classe_juste_devant(self):
        a = [x for x in scenario(2, moi_d=8000) if x.texte]
        self.assertIn("juste devant toi", a[0].texte)
        self.assertNotIn("BMW", a[0].texte)
        self.assertEqual(a[0].priorite, 1)

    def test_fcy_avec_cause(self):
        a = [x for x in scenario(1, jaunes=(), fcy=True) if x.cle[0] == "fcy"][0]
        self.assertTrue(a.texte.startswith("Full course yellow"))
        self.assertIn("dans Arnage", a.texte)
        a = [x for x in scenario(2, jaunes=(), fcy=True) if x.cle[0] == "fcy"][0]
        self.assertIn("Incident dans Arnage", a.texte)
        self.assertNotIn("BMW", a.texte)

    def test_jaune_sans_incident_connu(self):
        s = SurveillanceIncidents()
        base = [voiture(0, "Alpine A424 #36", "Hypercar", 5, 1000, joueur=True)]
        a = s.observer(etat(base, (3,)), etat(base), 10, None, 13626)
        self.assertEqual(a[0].texte, "Jaune secteur 3.")

    def test_epingle_pas_un_incident(self):
        s, carte = SurveillanceIncidents(), CarteFactice()
        base = [voiture(0, "Alpine A424 #36", "Hypercar", 5, 1000, joueur=True),
                voiture(1, "Porsche 963 #5", "Hypercar", 4, 9200, v=35)]
        e = etat(base)
        self.assertEqual(s.observer(e, e, 1, carte) + s.observer(e, e, 1.5, carte), [])

    def test_simulateur(self):
        """Dans le simulateur, un jaune vient avec une voiture arrêtée, et l'annonce dit où."""
        from ingenieur.simulateur import SimulateurCourse
        sim = SimulateurCourse(graine=3, debut_s=300)
        sim.avance_rapide()
        s = SurveillanceIncidents()
        avant = sim.lire(avancer=False)
        sim._immobiliser(lambda v: True, sim.et + 60)
        arretee = next(v for v in sim.voitures if v.arretee_jusqua > sim.et)
        secteur = sim._secteur(arretee.d)
        sim.jaunes[secteur] = sim.et + 60
        annonces = []
        for _ in range(60):
            sim._pas(0.1)
            e = sim.lire(avancer=False)
            annonces += s.observer(e, avant, sim.et, None, 13626)
            avant = e
        jaune = [x for x in annonces if x.cle[0] == "jaune"]
        incident = [x for x in annonces if x.cle[0] == "incident"]
        self.assertTrue(incident)
        self.assertTrue(jaune)
        self.assertIn("jaune", (jaune[0].texte or jaune[0].evenement).lower())


if __name__ == "__main__":
    unittest.main()
