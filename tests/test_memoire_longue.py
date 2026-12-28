"""Tests de la mémoire longue (base SQLite) : import XML, références, habitudes, notes, briefing.

Lancement : python -m unittest discover tests
"""

import random
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from telemetrie.memoire_longue import (  # noqa: E402
    EFFET_CARBURANT_DEFAUT, HORS_GARAGE, MemoireLongue, cle_circuit, cle_conditions, cle_voiture, rythme_corrige_carburant)

EXEMPLE = Path(__file__).parent / "donnees" / "resultats_exemple_R1.xml"
CTX = {"circuit": "Circuit de la Sarthe", "voiture": "Ferrari 499P", "classe": "Hypercar",
       "type_session": "essais", "capacite_l": 90}


def tours_synthetiques(degradation=0.06, effet=0.035, conso=3.0, double_relais=True, graine=2, base=210.0):
    """Tours comme suivi.py les produit. Pneus et essence suivent un modèle connu, plus un peu de bruit.

    Relais 1 : pneus neufs, 60 L. Relais 2 : ravitaillement SANS changer les pneus (double relais) si
    double_relais, sinon pneus neufs. Relais 3 : pneus neufs, ravitaillement partiel (40 L) en double
    relais ; sinon 60 L : pneus et essence varient alors toujours ensemble (cas « inséparable »).
    """
    rnd = random.Random(graine)
    tours, num = [], 0
    relais = [(60, True), (60, not double_relais), (40 if double_relais else 60, True)]
    age = 0
    for r, (carbu, neufs) in enumerate(relais, start=1):
        if neufs:
            age = 0
            gomme = 100.0
        for i in range(12):
            num += 1
            age += 1
            carbu -= conso
            gomme -= 1.2
            temps = base + degradation * age + effet * carbu + rnd.gauss(0, 0.05)
            sortie, entree = i == 0 and r > 1, i == 11 and r < 3
            if sortie or entree:
                temps += 30
            tours.append({
                "num": num, "temps": round(temps, 3), "secteurs": [round(temps * 0.3, 3), round(temps * 0.4, 3),
                                                                   round(temps * 0.3, 3)],
                "conso_l": round(conso + rnd.gauss(0, 0.05), 3), "conso_ve_pct": 9.5, "carbu_fin_l": round(carbu, 2),
                "usure_pct": {k: 1.2 for k in ("AVG", "AVD", "ARG", "ARD")},
                "usure_restante": {k: round(gomme, 2) for k in ("AVG", "AVD", "ARG", "ARD")},
                "temp_piste_c": 27.0, "humidite_piste_pct": 0.0, "sortie_stands": sortie, "entree_stands": entree,
                "propre": not (sortie or entree), "relais": r, "compose": "Medium",
            })
    return tours


class TestCles(unittest.TestCase):
    def test_cles(self):
        self.assertEqual(cle_circuit("Circuit de la Sarthe"), "le_mans")
        self.assertEqual(cle_voiture("Ferrari AF Corse 2024 #50:LM"), cle_voiture("Ferrari AF Corse"))
        self.assertEqual(cle_conditions(0, 27.4), "sec_25")
        self.assertEqual(cle_conditions(12, 18), "humide_15")
        self.assertEqual(cle_conditions(None, None), "sec_na")


class TestImport(unittest.TestCase):
    def test_reimport_sans_doublon(self):
        m = MemoireLongue(":memory:")
        b = m.importer_resultats(EXEMPLE)
        self.assertTrue(b["importe"])
        self.assertEqual(b["tours"], 15)
        compte = {t: m._q(f"SELECT COUNT(*) n FROM {t}")[0]["n"] for t in ("sessions", "tours", "arrets", "rivaux")}
        self.assertFalse(m.importer_resultats(EXEMPLE)["importe"])
        # Une copie du même fichier sous un autre nom, modifiée d'un octet : même session, pas de doublon
        with tempfile.TemporaryDirectory() as d:
            copie = Path(d) / "copie.xml"
            copie.write_bytes(EXEMPLE.read_bytes() + b"\n")
            self.assertFalse(m.importer_resultats(copie)["importe"])
            bilan = m.importer_dossier(d)
            self.assertEqual((bilan["fichiers"], bilan["importes"]), (1, 0))
        apres = {t: m._q(f"SELECT COUNT(*) n FROM {t}")[0]["n"] for t in ("sessions", "tours", "arrets", "rivaux")}
        self.assertEqual(compte, apres)

    def test_contenu_importe(self):
        m = MemoireLongue(":memory:")
        m.importer_resultats(EXEMPLE)
        ref = m.references("Le Mans", "Ferrari 499P", "sec_25")
        self.assertEqual(ref["conditions_utilisees"], "meme_etat_piste")   # le XML n'a pas la température
        self.assertAlmostEqual(ref["conso_l_tour"], 7.9, delta=0.15)
        self.assertAlmostEqual(ref["conso_ve_tour"], 11.0, delta=0.2)
        self.assertAlmostEqual(ref["capacite_l"], 90, delta=3)
        self.assertAlmostEqual(ref["perte_arret_s"], 60, delta=3)
        self.assertIn("Porsche 963", ref["conso_rivaux"])
        self.assertAlmostEqual(ref["conso_rivaux"]["Porsche 963"], 8.3, delta=0.15)

    def test_session_deja_en_direct(self):
        m = MemoireLongue(":memory:")
        for t in tours_synthetiques()[:5]:
            m.enregistrer_tour(dict(CTX, date=1765281620 + 300), t)
        b = m.importer_resultats(EXEMPLE)
        self.assertEqual(b["tours"], 0)
        self.assertEqual(b["raison"], "tours déjà enregistrés en direct")

    def test_dossier_absent(self):
        m = MemoireLongue(":memory:")
        self.assertIsNone(m.importer_dossier("/chemin/qui/n/existe/pas")["dossier"])


class TestReferences(unittest.TestCase):
    def test_degradation_conso_perte(self):
        m = MemoireLongue(":memory:")
        for s in range(2):
            for t in tours_synthetiques(graine=s):
                m.enregistrer_tour(dict(CTX, session=f"s{s}"), t)
        for perte in (62, 65, 71):
            m.enregistrer_arret(dict(CTX, session="s0"), {"tour": perte, "perte_s": perte, "pneus": True,
                                                                "details": HORS_GARAGE})
        m.enregistrer_arret(dict(CTX, session="s0"), {"tour": 99, "perte_s": 240})      # un retour au garage
        ref = m.references("Le Mans", "Ferrari 499P", cle_conditions(0, 27))
        self.assertEqual(ref["conditions_utilisees"], "exactes")
        self.assertEqual(ref["sessions"], 2)
        self.assertAlmostEqual(ref["degradation_s_par_tour"], 0.06, delta=0.006)     # ± 10 %
        self.assertAlmostEqual(ref["effet_carburant_s_par_l"], 0.035, delta=0.01)
        self.assertEqual(ref["degradation_methode"], "regression")
        self.assertAlmostEqual(ref["conso_l_tour"], 3.0, delta=0.05)
        self.assertAlmostEqual(ref["usure_pct_par_tour"], 1.2, delta=0.01)
        self.assertEqual(ref["perte_arret_s"], 65)
        self.assertEqual(ref["relais_max_tours"], 10)        # 100 % / 9,5 % d'énergie par tour
        self.assertEqual(ref["tours_propres"], 2 * (36 - 4))

    def test_degradation_sans_double_relais(self):
        # Pneus et essence toujours ensemble : on prend l'effet de l'essence par défaut
        m = MemoireLongue(":memory:")
        for t in tours_synthetiques(double_relais=False, effet=EFFET_CARBURANT_DEFAUT):
            m.enregistrer_tour(CTX, t)
        ref = m.references("Le Mans", "Ferrari 499P", "sec_25")
        self.assertAlmostEqual(ref["degradation_s_par_tour"], 0.06, delta=0.006)
        self.assertIn("défaut", ref["degradation_methode"])

    def test_elargissement_et_sans_donnees(self):
        m = MemoireLongue(":memory:")
        for t in tours_synthetiques():
            m.enregistrer_tour(CTX, t)
        self.assertEqual(m.references("Le Mans", "Ferrari 499P", "sec_30")["conditions_utilisees"], "voisines")
        self.assertEqual(m.references("Le Mans", "Ferrari 499P", "sec_45")["conditions_utilisees"], "meme_etat_piste")
        humide = m.references("Le Mans", "Ferrari 499P", "humide_25")
        self.assertEqual(humide["tours_propres"], 0)         # jamais de tours secs pour une piste humide
        self.assertIsNone(m.references("Spa", "Ferrari 499P")["meilleur_tour_s"])

    def test_rythme_corrige_carburant(self):
        tours = tours_synthetiques()
        lignes = [dict(t, age_pneus=None) for t in tours if t["propre"]]
        # avec l'âge des pneus connu : régression
        age, avec_age = 0, []
        for t in tours:
            age = 1 if t["usure_restante"]["AVG"] > 98 else age + 1
            if t["propre"]:
                avec_age.append(dict(t, age_pneus=age))
        r = rythme_corrige_carburant(avec_age)
        self.assertEqual(r["methode"], "regression")
        self.assertAlmostEqual(r["effet_s_par_l"], 0.035, delta=0.01)
        self.assertEqual(len(r["temps_corriges"]), len(avec_age))
        self.assertLess(r["temps_corriges"][0], avec_age[0]["temps"])
        self.assertEqual(rythme_corrige_carburant(lignes[:2])["methode"], "defaut")

    def test_conso_rivaux(self):
        m = MemoireLongue(":memory:")
        for l in (8.1, 8.3, 8.2):
            m.enregistrer_conso_rival("Le Mans", "Porsche 963", "Hypercar", l, 11.0)
        self.assertEqual(m.references("Le Mans")["conso_rivaux"]["Porsche 963"], 8.2)


HABITUDES = {"version": 1, "tours": 10, "virages": {
    "6": {"nom": "virage 6", "erreurs": {"blocage": {"tours": 4, "sur": 10, "perte_s": 0.2, "phase": "freinage",
                                                    "constat": "blocage avant au freinage"}}},
    "10": {"nom": "Mulsanne", "erreurs": {"patinage": {"tours": 1, "sur": 10, "perte_s": 0.05, "phase": "sortie",
                                                      "constat": "patinage en sortie"}}}}}


class TestHabitudesNotesBriefing(unittest.TestCase):
    def test_habitudes(self):
        m = MemoireLongue(":memory:")
        m.enregistrer_habitudes("Le Mans", "Ferrari 499P", HABITUDES, session="a")
        m.enregistrer_habitudes("Le Mans", "Ferrari 499P", HABITUDES, session="a")   # remplacé, pas additionné
        m.enregistrer_habitudes("Le Mans", "Ferrari 499P", {"version": 1, "tours": 8, "virages": {"6": {
            "nom": "virage 6", "erreurs": {"blocage": {"tours": 2, "sur": 8, "perte_s": 0.5}}}}}, session="b")
        h = m.habitudes("Circuit de la Sarthe", "Ferrari 499P")
        self.assertEqual((h["sessions"], h["tours"]), (2, 18))
        e = h["virages"]["6"]["erreurs"]["blocage"]
        self.assertEqual((e["tours"], e["sur"], e["sessions"]), (6, 18, 2))
        self.assertAlmostEqual(e["perte_s"], (0.2 * 4 + 0.5 * 2) / 6, places=3)
        self.assertEqual(e["constat"], "blocage avant au freinage")
        top = m.references("Le Mans", "Ferrari 499P")["habitudes"]
        self.assertEqual(top[0]["virage"], "6")
        self.assertLessEqual(len(top), 3)

    def test_notes(self):
        m = MemoireLongue(":memory:")
        a = m.ajouter_note("Le Mans", 2100, "Tertre Rouge : bosse au freinage", "pilote")
        self.assertEqual(m.ajouter_note("Le Mans", 2110, "tertre rouge : bosse au freinage"), a)  # doublon
        m.ajouter_note("Le Mans", 13600, "ligne : vibreur haut", "auto")
        self.assertEqual(len(m.notes("Circuit de la Sarthe")), 2)
        self.assertEqual(m.note_proche("Le Mans", 2000)["id"], a)
        self.assertIsNone(m.note_proche("Le Mans", 1500))
        self.assertIsNone(m.note_proche("Le Mans", 20))
        self.assertEqual(m.note_proche("Le Mans", 20, longueur_m=13626)["texte"], "ligne : vibreur haut")
        self.assertEqual(m.notes("Spa"), [])

    def test_briefing(self):
        m = MemoireLongue(":memory:")
        for t in tours_synthetiques():
            m.enregistrer_tour(CTX, t)
        m.enregistrer_arret(CTX, {"tour": 12, "perte_s": 64})
        m.enregistrer_habitudes("Le Mans", "Ferrari 499P", HABITUDES)
        b = m.briefing_avant_course("Le Mans", "Ferrari 499P", {"humidite_piste_pct": 0, "temp_piste_c": 26},
                                    duree_s=6 * 3600)
        lignes = b.splitlines()
        self.assertLessEqual(len(lignes), 8)
        self.assertNotIn("km", b)
        self.assertIn("virage 6", b)
        self.assertIn("arrêt", b)
        self.assertIn("6 heures", b)
        vide = MemoireLongue(":memory:").briefing_avant_course("Spa", "Ferrari 499P")
        self.assertEqual(len(vide.splitlines()), 1)


class TestPerformance(unittest.TestCase):
    def test_enregistrer_tour_rapide(self):
        d = tempfile.mkdtemp()
        try:
            m = MemoireLongue(Path(d) / "memoire.sqlite")
            tours = tours_synthetiques() * 6
            durees = []
            for i, t in enumerate(tours):
                debut = time.perf_counter()
                m.enregistrer_tour(dict(CTX, session="perf"), dict(t, num=i + 1))
                durees.append(time.perf_counter() - debut)
            m.fermer()
            moyenne = sum(durees) / len(durees)
            self.assertLess(moyenne, 0.005, f"moyenne {moyenne * 1000:.2f} ms")
            # Relu après fermeture : rien de perdu
            m2 = MemoireLongue(Path(d) / "memoire.sqlite")
            self.assertEqual(m2._q("SELECT COUNT(*) n FROM tours")[0]["n"], len(tours))
            m2.fermer()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_deux_suivis_ne_se_bloquent_pas(self):
        """Radio lancée pendant que l'enregistrement s'ouvre : deux bases ouvertes, aucune ne doit attendre l'autre."""
        d = tempfile.mkdtemp()
        try:
            a, b = (MemoireLongue(Path(d) / "memoire.sqlite") for _ in range(2))
            debut = time.perf_counter()
            for i, t in enumerate(tours_synthetiques()[:6]):
                a.enregistrer_tour(dict(CTX, session="a"), dict(t, num=i + 1))
                b.enregistrer_tour(dict(CTX, session="b"), dict(t, num=i + 1))
            self.assertLess(time.perf_counter() - debut, 2)
            a.fermer(), b.fermer()
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_plusieurs_fils(self):
        import threading
        m = MemoireLongue(":memory:")

        def ecrire(k):
            for t in tours_synthetiques(graine=k):
                m.enregistrer_tour(dict(CTX, session=f"fil{k}"), t)
                m.references("Le Mans", "Ferrari 499P")
        fils = [threading.Thread(target=ecrire, args=(k,)) for k in range(4)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        self.assertEqual(m._q("SELECT COUNT(*) n FROM tours")[0]["n"], 4 * 36)


if __name__ == "__main__":
    unittest.main()
