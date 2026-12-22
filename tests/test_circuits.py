"""Tous les circuits et tracés de LMU 1.5, et ceux que l'appli ne connaît pas encore."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ingenieur import tableau  # noqa: E402
from telemetrie.circuits import CIRCUITS, CarteCircuit, identifiant, longueur_circuit, trouver_circuit  # noqa: E402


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

    def test_les_sessions_de_deux_traces_ne_se_melangent_pas(self):
        for cle in CIRCUITS:
            self.assertEqual(identifiant(cle), cle)
        archives = [(str(m), {"circuit": "Bahrain International Circuit", "longueur_m": m, "tours": [], "voiture": f"V{m}"}) for m in (5412, 3543)]
        self.assertEqual(tableau.preparer(archives, "bahrain")["voitures"], ["V5412"])
        self.assertEqual(longueur_circuit("fuji_classic"), 4563)


if __name__ == "__main__":
    unittest.main()
