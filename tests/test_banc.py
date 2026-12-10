"""Le banc d'essai de l'IA (banc/) : règles, juge, optimiseur et passage complet, avec une FAUSSE IA (gratuit).

Lancement : python -m unittest tests.test_banc
"""

import configparser
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur import agents, config  # noqa: E402
from banc import banc, juge, optimiser, questions, rapport, regles  # noqa: E402
from banc.questions import nb  # noqa: E402


class FausseIA:
    """Répond toujours la même chose, comme un cerveau de l'application."""

    def __init__(self, texte):
        self.texte, self.echanges, self.premier_mot_s = texte, [], 0.5

    def oublier(self):
        self.echanges.clear()

    def repondre(self, question, telemetrie, afficher=print, au_fil=None):
        assert "SESSION" in telemetrie
        return self.texte


def faux_appeler(systeme, message, modele):
    """Faux Claude : juge (note tout 6/10) ou optimiseur (une retouche du style radio)."""
    if "<echanges>" in message:
        ids = [l[1:l.index("]")] for l in message.splitlines() if l.startswith("[")]
        return json.dumps([{"id": i, "notes": {c: 6 for c in juge.CRITERES}, "critique": "Trop vague.",
                            "ideale": "Quatre tours.", "ignore": ""} for i in ids])
    return json.dumps([{"bloc": "STYLE_RADIO", "ancien": "Ton calme, sûr, factuel", "nouveau": "Ton calme et sûr",
                        "raison": "plus court"}])


def cfg_defaut():
    c = configparser.ConfigParser(interpolation=None)
    c.read_dict(config.DEFAUTS)
    return c


class TestRegles(unittest.TestCase):
    def test_bonne_reponse(self):
        f = regles.verifier_forme("Quatre tours. Box au tour 13.", {"type": "combien"}, "S")
        self.assertEqual(f, [])

    def test_mauvaise_reponse(self):
        r = ("Alors, d'après les données de télémétrie, il te reste 4.25 tours, AVG à 83 %. "
             "N'hésite pas si tu as d'autres questions !")
        codes = {c for c, _, _ in regles.verifier_forme(r, {"type": "combien"}, "S")}
        for attendu in ("debut_inutile", "mot_interdit", "abreviation", "chiffre_difficile", "formule"):
            self.assertIn(attendu, codes)
        self.assertLess(regles.note_forme(regles.verifier_forme(r, {"type": "combien"}, "S")), 60)

    def test_hors_role(self):
        codes = {c for c, _, _ in regles.verifier_forme("Box ce tour, retarde ton freinage au virage 10.", {}, "S")}
        self.assertIn("hors_role", codes)

    def test_trop_long(self):
        r = " ".join(["mot"] * 30)
        self.assertIn("trop_long", {c for c, _, _ in regles.verifier_forme(r, {"type": "combien"})})
        self.assertNotIn("trop_long", {c for c, _, _ in regles.verifier_forme(r, {"type": "libre", "long_ok": True})})

    def test_nombres_a_l_oral(self):
        n = regles.nombres("3 minutes 31 et 2, tu perds 6 dixièmes, quatre tours")
        for x in (31.2, 0.6, 4):
            self.assertIn(x, n)

    def test_faits(self):
        self.assertEqual(regles.verifier_faits([[nb(4, 0.6)]], "Quatre tours.")[:2], (1, 1))
        self.assertEqual(regles.verifier_faits([[nb(4, 0.1)]], "Sept tours.")[:2], (0, 1))


class TestJugeOptimiseur(unittest.TestCase):
    def test_lire_notes(self):
        notes = juge.lire_notes('```json\n[{"id": "a-1", "notes": {"justesse": 8, "concision": 12}}]\n```')
        self.assertEqual(notes[0]["notes"]["concision"], 10)  # borné à 10
        total, fond, forme = juge.note_sur_100({c: 10 for c in juge.CRITERES})
        self.assertEqual((total, fond, forme), (100, 50, 50))

    def test_retouches(self):
        blocs, gardees, refusees = optimiser.appliquer([
            {"bloc": "STYLE_RADIO", "ancien": "Ton calme, sûr, factuel", "nouveau": "Ton calme"},
            {"bloc": "ROLE_STRATEGE", "ancien": "texte qui n'existe pas", "nouveau": "x"}])
        self.assertEqual((len(gardees), len(refusees)), (1, 1))
        self.assertIn("Ton calme ;", blocs["STYLE_RADIO"])
        self.assertEqual(agents.STYLE_RADIO.count("Ton calme, sûr, factuel"), 1)  # l'original n'a pas bougé

    def test_ecrire_dans_agents(self):
        with tempfile.TemporaryDirectory() as d:
            copie = Path(d) / "agents.py"
            copie.write_text(optimiser.AGENTS_PY.read_text(encoding="utf-8"), encoding="utf-8")
            blocs, _, _ = optimiser.appliquer([{"bloc": "STYLE_RADIO", "ancien": "Ton calme, sûr, factuel",
                                                "nouveau": "Ton calme et posé"}])
            optimiser.ecrire_dans_agents(blocs, copie)
            self.assertIn("Ton calme et posé", copie.read_text(encoding="utf-8"))


class TestPassage(unittest.TestCase):
    def test_questions(self):
        liste = questions.toutes()
        self.assertGreaterEqual(len(liste), 50)
        self.assertEqual(len({q["id"] for _, q in liste}), len(liste))
        self.assertTrue(any(q["validation"] for _, q in liste))

    def test_passage_complet_avec_fausse_ia(self):
        cfg = cfg_defaut()
        cerveaux = {agents.STRATEGIE: FausseIA("Quatre tours, box au tour 13."),
                    agents.INGENIEUR: FausseIA("Virage 10, Mulsanne, 3 dixièmes : retarde un peu le freinage.")}
        res = banc.passer(cfg, appeler=faux_appeler, cerveaux=cerveaux, journal=lambda *a: None, seulement=["course"])
        notees = [r for r in res["resultats"] if r.get("note") is not None]
        self.assertTrue(notees)
        self.assertTrue(all(r.get("juge_total") == 60 for r in notees))
        self.assertIsNotNone(res["resume"]["note_validation"])
        with tempfile.TemporaryDirectory() as d:
            chemin = rapport.enregistrer(res, d)
            texte = chemin.read_text(encoding="utf-8")
            self.assertIn("Note globale", texte)
            self.assertIn("Couverture de la télémétrie", texte)

        def passer(candidat=None):
            return banc.passer(cfg, appeler=faux_appeler, cerveaux=cerveaux, journal=lambda *a: None,
                               seulement=["course"], candidat=candidat)
        meilleur, historique, _, _ = optimiser.boucle(cfg, faux_appeler, passer, tours=1, journal=lambda *a: None,
                                                      depart=res)
        self.assertEqual(len(historique), 1)
        self.assertFalse(historique[0]["garde"])  # même réponses : aucun gain, retouche abandonnée
        self.assertIsNone(meilleur)

    def test_mode_sec(self):
        res = banc.passer(cfg_defaut(), sec=True, journal=lambda *a: None, seulement=["fin_de_relais"])
        self.assertTrue(res["annonces"])
        self.assertTrue(all(r["source"] in ("locale", "non_testee") for r in res["resultats"]))


if __name__ == "__main__":
    unittest.main()
