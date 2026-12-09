"""Tests de la lecture des résultats rF2 / LMU (fichier XML complet et flux en direct).

Lancement : python -m unittest discover tests
"""

import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from telemetrie.resultats_xml import FluxResultats, lire_fichier, lire_flux  # noqa: E402

EXEMPLE = Path(__file__).parent / "donnees" / "resultats_exemple_R1.xml"


class TestFichier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = lire_fichier(EXEMPLE)

    def test_entete(self):
        self.assertEqual(self.r["circuit"], "Circuit de la Sarthe")
        self.assertEqual(self.r["session"], "Race")
        self.assertEqual(self.r["type_session"], "course")
        self.assertAlmostEqual(self.r["longueur_m"], 13626.0)
        self.assertEqual(self.r["date"], 1765281620)

    def test_voitures_et_tours(self):
        v = self.r["voitures"]
        self.assertEqual(len(v), 3)
        moi = v[0]
        self.assertTrue(moi["joueur"])
        self.assertEqual((moi["voiture"], moi["classe"], moi["position"]), ("Ferrari 499P", "Hypercar", 1))
        self.assertEqual(len(moi["tours"]), 15)
        t = moi["tours"][1]
        self.assertAlmostEqual(t["s1"] + t["s2"] + t["s3"], t["temps_s"], delta=0.01)
        self.assertEqual(len(t["usure_pneus"]), 4)
        self.assertTrue(0 < t["carburant_pct"] <= 100)
        self.assertTrue(moi["tours"][7]["aux_stands"])
        # Dernier tour sans temps (« --.---- ») : tout à None, sans erreur
        self.assertIsNone(moi["tours"][-1]["temps_s"])
        self.assertIsNone(moi["tours"][-1]["usure_pneus"])
        self.assertEqual(moi["arrets"], 1)
        self.assertAlmostEqual(moi["meilleur_s"], min(x["temps_s"] for x in moi["tours"] if x["temps_s"]), places=3)
        # Entités XML décodées
        self.assertEqual(v[2]["pilote"], "Jean D'Arc & Co")

    def test_flux_du_fichier(self):
        r = self.r
        self.assertEqual(len(r["incidents"]), 2)
        contact = r["incidents"][0]
        self.assertEqual((contact["pilote"], contact["autre_pilote"], contact["contre"]),
                         ("Pilote Joueur", "Marco Rival", "voiture"))
        self.assertAlmostEqual(contact["force"], 1250.4)
        self.assertEqual(r["incidents"][1]["contre"], "Immovable")
        lim = r["limites_piste"][0]
        self.assertEqual((lim["pilote"], lim["points"], lim["points_ajoutes"], lim["avertissement"]),
                         ("Pilote Joueur", 0.5, 0.25, True))
        self.assertTrue(r["limites_piste"][1]["sans_suite"])
        pen, purgee = r["penalites"]
        self.assertEqual((pen["penalite"], pen["raison"], pen["purgee"]), ("Drive Thru", "Speeding In Pitlane", False))
        self.assertTrue(purgee["purgee"])
        self.assertEqual(purgee["pilote"], "Jean D'Arc & Co")
        self.assertEqual(r["degats"][0]["degats"], "front wing")

    def test_attributs_absents(self):
        import tempfile
        xml = ('<rFactorXML><RaceResults><TrackVenue>Spa</TrackVenue><Practice1><Driver><Name>X</Name>'
               '<Lap num="1">--.----</Lap><Lap num="2" et="10">130.5</Lap></Driver></Practice1></RaceResults></rFactorXML>')
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.xml"
            f.write_text(xml, encoding="utf-8")
            r = lire_fichier(f)
        self.assertEqual(r["type_session"], "essais")
        v = r["voitures"][0]
        self.assertEqual(v["tours"][1]["temps_s"], 130.5)
        self.assertIsNone(v["tours"][1]["carburant_pct"])
        self.assertEqual(v["meilleur_s"], 130.5)

    def test_pas_un_resultat(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "b.xml"
            f.write_text("<autre/>", encoding="utf-8")
            with self.assertRaises(ValueError):
                lire_fichier(f)


def flux_complet(n=40, graine=1):
    """Un faux flux de n événements variés (avec un doublon volontaire identique)."""
    rnd = random.Random(graine)
    lignes = []
    for i in range(n):
        et = 10.0 + i * 7.3
        k = i % 5
        if k == 0:
            lignes.append(f'<Incident et="{et:.1f}">Pilote {i}(3) reported contact ({rnd.uniform(500, 9000):.2f}) '
                          f'with another vehicle Rival {i}(4)</Incident>')
        elif k == 1:
            lignes.append(f'<TrackLimits et="{et:.1f}" Driver="Pilote {i}" ID="3" Lap="{i}" WarningPoints="0.25" '
                          f'CurrentPoints="{i * 0.25:.2f}" Resolution="1">\nWarning\n</TrackLimits>')
        elif k == 2:
            lignes.append(f'<Penalty et="{et:.1f}" Driver="Pilote {i}" Penalty="Drive Thru" Time="0" Laps="3" '
                          f'Reason="Track Limits">Pilote {i} received Drive Thru penalty</Penalty>')
        elif k == 3:
            lignes.append(f'<Sector et="{et:.1f}">Pilote {i}(2) reports new suspension damage</Sector>')
        else:
            lignes.append(f'<ChatMessage et="{et:.1f}">Race Director: message {i}</ChatMessage>')
    lignes.insert(20, lignes[19])   # le même événement deux fois, vraiment
    return lignes


class TestFlux(unittest.TestCase):
    def test_fragment_tronque(self):
        texte = ('ported contact (12.0) with Immovable</Incident>\n'          # coupé au début
                 '<TrackLimits et="50.0" Driver="Bob" Lap="2" CurrentPoints="1.5" WarningPoints="0.5">Warning'
                 '</TrackLimits>\n'
                 '<Penalty et="60.0" Driver="Bob" Penalty="Stop/Go" Time="10" Reason="Track Limits">Bob ...</Penalty>\n'
                 '<Incident et="70.0">Bob(1) reported contact (3000.0) with another vehicle Al')  # coupé à la fin
        ev = lire_flux(texte.encode("utf-8") + b"\x00\x00poubelle")
        self.assertEqual([e["type"] for e in ev], ["limites", "penalite"])
        self.assertEqual(ev[0]["points"], 1.5)
        self.assertTrue(ev[0]["avertissement"])
        self.assertEqual(ev[1]["duree_s"], 10.0)

    def test_coupe_dans_la_balise(self):
        for coupe in ('<Incident et="7', '<Incident', '<Incident et="7.0">Bob(1) rep', '<Incident et="7.0">x</Inci'):
            self.assertEqual(lire_flux(coupe), [], coupe)

    def test_ligne_sans_fermeture(self):
        # Certains flux n'écrivent pas la fermeture : accepté si une autre balise suit.
        ev = lire_flux('<TrackLimits et="10.0" Driver="O&apos;Neil" Action="Warning">\n<Score et="11">x</Score>')
        self.assertEqual(ev[0]["pilote"], "O'Neil")
        self.assertTrue(ev[0]["avertissement"])

    def test_dedoublonnage_dix_lectures(self):
        lignes = flux_complet()
        attendus = len(lignes)
        flux, rnd = FluxResultats(), random.Random(5)
        recus = []
        for passe in range(10):
            fin = int(attendus * (passe + 1) / 10)
            texte = "\n".join(lignes[:fin])
            if passe < 9:
                # le jeu n'a écrit qu'une partie de la balise suivante
                suivante = lignes[fin] if fin < attendus else ""
                texte += "\n" + suivante[:rnd.randint(1, max(1, len(suivante) - 2))]
            if passe in (4, 7):
                texte = texte[rnd.randint(50, 400):]   # la fenêtre du jeu a perdu le début
            for _ in range(2):                          # relu deux fois sans changement
                recus += flux.ajouter(texte)
        self.assertEqual(len(recus), attendus)                    # rien de perdu, rien de doublé
        cles = [(e["balise"], e["temps_s"], e["texte"]) for e in recus]
        self.assertEqual(len(set(cles)), attendus - 1)            # le doublon volontaire est bien rendu 2 fois

    def test_nouvelle_session(self):
        flux = FluxResultats()
        self.assertEqual(len(flux.ajouter('<Sector et="500.0">A(1) reports new front wing damage</Sector>\n')), 1)
        # Le temps repart de zéro : nouvelle session, le même texte à un autre temps est neuf
        self.assertEqual(len(flux.ajouter('<Sector et="5.0">A(1) reports new front wing damage</Sector>\n')), 1)


if __name__ == "__main__":
    unittest.main()
