"""Tous les circuits et tracés de LMU 1.5, et ceux que l'appli ne connaît pas encore."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ingenieur import tableau  # noqa: E402
from telemetrie.circuits import CIRCUITS, CarteCircuit, identifiant, longueur_circuit, trouver_circuit  # noqa: E402
from telemetrie.suivi import zones_mesurees  # noqa: E402


class Circuits(unittest.TestCase):
    def test_tous_les_circuits_de_lmu(self):
        for nom, longueur, cle in (
                ("Circuit de la Sarthe", 13626, "le_mans"), ("Circuit de Barcelona-Catalunya", 4657, "barcelone"),
                ("Daytona International Speedway Road Course", 5729, "daytona"), ("Laguna Seca", 3602, "laguna_seca"),
                ("Road Atlanta", 4088, "road_atlanta"), ("Long Beach GP", 3167, "long_beach"),
                ("Watkins Glen International", 5435, "watkins_glen"), ("Indianapolis Road Course", 3925, "indianapolis"),
                ("Autodromo Enzo e Dino Ferrari", 4909, "imola"), ("Autódromo José Carlos Pace", 4309, "interlagos")):
            self.assertEqual(trouver_circuit(nom, longueur), cle, nom)

    def test_trace_d_apres_le_nom_ou_la_longueur(self):
        for nom, longueur, cle in (
                ("Bahrain International Circuit", 5412, "bahrain"), ("Bahrain International Circuit", 3543, "bahrain_outer"),
                ("Bahrain Paddock Circuit", None, "bahrain_paddock"), ("Silverstone International", 2979, "silverstone_international"),
                ("Fuji Speedway Classic", 4526, "fuji_classic"), ("Monza Curva Grande", 5760, "monza_curva_grande"),
                ("Sebring International Raceway", 3219, "sebring_school"), ("Watkins Glen International", 3943, "watkins_glen_short")):
            self.assertEqual(trouver_circuit(nom, longueur), cle, nom)

    def test_circuit_ou_trace_inconnu(self):
        self.assertIsNone(trouver_circuit("Circuit de Barcelona, Spain", 3000))   # ni Spa, ni le grand tracé
        for nom, longueur, cle in (("Sebring International Raceway", 2736, "sebring_2736m"), ("Nordschleife", 20832, "nordschleife")):
            self.assertEqual(identifiant(nom, longueur), cle)
            self.assertEqual(identifiant(cle), cle)
        archives = [("s", {"circuit": "Nordschleife", "longueur_m": 20832, "tours": []})]
        self.assertIn(["nordschleife", "Nordschleife", 20832], tableau.liste_circuits(archives))
        self.assertEqual(tableau.preparer(archives, "nordschleife")["nom"], "Nordschleife")

    def test_pas_de_nom_de_virage_invente(self):
        c = CarteCircuit("Bahrain International Circuit", 3543)
        c.recaler([(100, 700, 600, 90), (700, 2000, 1400, 120)])
        self.assertEqual([v["court"] for v in c.virages], ["1er freinage", "2e freinage"])
        self.assertEqual(c.situer(600), "dans le 1er freinage")
        noms = [v["nom"] for v in CarteCircuit("Circuit de la Sarthe Mulsanne", 13500).virages]
        self.assertIn("Arnage", noms)
        self.assertNotIn("première chicane des Hunaudières", noms)

    def test_indianapolis_mesure_dans_le_jeu(self):
        """Points lents relevés dans LMU (30 déc. 2026) : chaque virage a son propre numéro, même collé au suivant."""
        c = CarteCircuit("Indianapolis Road Course", 3905)
        self.assertTrue(c.recale)       # connus dès le premier tour
        self.assertEqual([v["court"] for v in c.virages], [f"virage {n}" for n in (1, 2, 4, 7, 9, 10, 12, 13)])
        for d, ou in ((648, 1), (775, 2), (1048, 4), (2070, 7), (2294, 9), (2412, 10), (3088, 12), (3247, 13)):
            self.assertEqual(c.situer(d), f"dans le virage {ou}")
        trace = [(d, 85 if 3230 < d < 3260 else 200) for d in range(0, 3905, 5)]
        zones = zones_mesurees(trace, c.zones_fixes())
        c.recaler(zones)
        self.assertEqual([v["numero"] for v in c.virages if v["vitesse_mini"] == 85], [13])

    def test_indianapolis_ancienne_carte_remplacee(self):
        with tempfile.TemporaryDirectory() as d:
            c = CarteCircuit("Indianapolis Road Course", 3905, d)
            c.virages = [c._fiche(0, 3233, 2952, 3533, "virages 12 et 13", 12, True, 84)]
            c._enregistrer()
            self.assertEqual(len(CarteCircuit("Indianapolis Road Course", 3905, d).virages), 8)

    def test_indianapolis_autre_longueur(self):
        """Tracé d'une autre longueur : retour à la détection, avec les numéros officiels."""
        c = CarteCircuit("Indianapolis Motor Speedway", 3925)
        c.recaler([(a - 200, a + 100, a, 90) for a in (688, 1073, 2115, 2439, 3259)])
        self.assertEqual([v["numero"] for v in c.virages], [1, 4, 7, 10, 13])

    def test_sebring_et_austin_sur_de_vrais_tours(self):
        for nom, longueur, freinages, numeros in (
                ("Sebring International Raceway", 6019, (500, 980, 2050, 2860, 3360, 4390, 5540), [1, 3, 7, 10, 13, 16, 17]),
                ("Circuit of the Americas", 5513, (370, 1240, 1590, 2280, 3730, 4000, 4760, 5060), [1, 6, 8, 11, 12, 15, 19, 20])):
            c = CarteCircuit(nom, longueur)
            c.recaler([(a - 100, a + 100, a, 90) for a in freinages])
            self.assertEqual([v["numero"] for v in c.virages], numeros, nom)

    def test_toutes_les_variantes_du_jeu(self):
        """Les 21 circuits et leurs tracés, tels que les listes de LMU 1.5 les nomment (décembre 2026)."""
        for nom, cle in (
                ("Algarve International Circuit ELMS", "portimao"), ("Autódromo Internacional do Algarve", "portimao"),
                ("Imola ELMS", "imola"), ("Circuit de Spa-Francorchamps Endurance", "spa"), ("Silverstone GP (WEC)", "silverstone"),
                ("Silverstone National", "silverstone_national"), ("Circuit of the Americas National", "cota_national"),
                ("Lusail International Circuit Short", "lusail_short"), ("Paul Ricard 1a-V2-Short", "paul_ricard_1a_v2_short"),
                ("Paul Ricard 1a-V2", "paul_ricard_1a_v2"), ("Paul Ricard 1a", "paul_ricard_1a"), ("Paul Ricard 3a", "paul_ricard_3a"),
                ("Circuit de la Sarthe Mulsanne", "le_mans_sans_chicanes"), ("Sebring School Circuit", "sebring_school"),
                ("Bahrain Endurance Circuit", "bahrain_endurance"), ("Fuji International Speedway", "fuji"),
                ("Barcelona-Catalunya ELMS", "barcelone"), ("Watkins Glen Short", "watkins_glen_short")):
            self.assertEqual(trouver_circuit(nom), cle, nom)
        self.assertEqual(trouver_circuit("Circuit Paul Ricard", 5842), "paul_ricard")
        self.assertEqual(trouver_circuit("Circuit Paul Ricard", 5770), "paul_ricard_1a_v2")
        for cle, c in CIRCUITS.items():
            if "famille" not in c:
                positions = [v[0] for v in c["virages"]]
                self.assertTrue(positions and positions == sorted(positions) and positions[-1] < c["longueur"], cle)
                self.assertTrue(set(c["celebres"]) <= {v[1] for v in c["virages"]}, cle)
                self.assertEqual(trouver_circuit(c["nom"], c["longueur"] * 1.04), cle)

    def test_une_carte_apprise_sans_noms_les_recoit(self):
        with tempfile.TemporaryDirectory() as d:
            c = CarteCircuit("Indianapolis Road Course", 3925, d)
            c.virages = [c._fiche(i, a, a - 100, a + 100, f"virage {i + 1}", None, True, 90)
                         for i, a in enumerate((688, 1073, 2115, 2439, 3259))]
            c.recale = True
            c._enregistrer()
            self.assertEqual([v["numero"] for v in CarteCircuit("Indianapolis Road Course", 3925, d).virages], [1, 4, 7, 10, 13])

    def test_les_sessions_de_deux_traces_ne_se_melangent_pas(self):
        for cle in CIRCUITS:
            self.assertEqual(identifiant(cle), cle)
        archives = [(str(m), {"circuit": "Bahrain International Circuit", "longueur_m": m, "tours": [], "voiture": f"V{m}"}) for m in (5412, 3543)]
        self.assertEqual(tableau.preparer(archives, "bahrain")["voitures"], ["V5412"])
        self.assertEqual(longueur_circuit("fuji_classic"), 4563)



class VoieDesStands(unittest.TestCase):
    def test_mesuree_seulement_sur_ce_trace(self):
        self.assertEqual(CarteCircuit("Indianapolis Road Course", 3905).voie_s(), 39.0)
        self.assertIsNone(CarteCircuit("Spa-Francorchamps", 7004).voie_s())


class Numeros(unittest.TestCase):
    """Les numéros écrits sur le plan du circuit."""

    def test_indianapolis_a_ses_quatorze_virages(self):
        c = CarteCircuit("Indianapolis Road Course", 3905.0)
        self.assertEqual([n for n, _ in c.numeros()], [str(k) for k in range(1, 15)])
        d = [x for _, x in c.numeros()]
        self.assertEqual(d, sorted(d))
        for v in c.virages:         # le nom dit à la voix et le numéro du plan désignent le même endroit
            self.assertLess(abs(dict(c.numeros())[str(v["numero"])] - v["apex"]), 40)

    def test_les_autres_circuits(self):
        for cle, c in CIRCUITS.items():
            if c["virages"] and c["longueur"] and "famille" not in c:
                n = CarteCircuit(c["cles"][0], c["longueur"]).numeros()
                self.assertTrue(n, cle)
                self.assertTrue(all(re.fullmatch(r"\d+(-\d+)?", x) for x, _ in n), (cle, n))
        self.assertEqual(CarteCircuit("Circuit inconnu", 4000.0).numeros(), [])


if __name__ == "__main__":
    unittest.main()
