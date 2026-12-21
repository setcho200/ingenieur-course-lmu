"""Tests de la radio à deux agents : routage, scénarios du stratège, cadence des annonces, débrief.

Lancement : python -m unittest discover tests
"""

import configparser
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingenieur import agents, debrief, scenarios  # noqa: E402
from ingenieur.cadence import Cadence, en_ligne_droite_brut  # noqa: E402
from ingenieur.connaissances import savoir_pour  # noqa: E402
from ingenieur.simulateur import SimulateurCourse  # noqa: E402
from telemetrie.suivi import SuiviCourse  # noqa: E402


class TestRoutage(unittest.TestCase):
    def test_sujets(self):
        attendus = {
            "combien de tours avec l'essence ?": agents.STRATEGIE,
            "on fait un undercut sur la Porsche ?": agents.STRATEGIE,
            "il pleut, je passe en pneus pluie ?": agents.STRATEGIE,
            "on double les pneus ?": agents.STRATEGIE,
            "la voiture sous-vire au virage 3": agents.INGENIEUR,
            "où je perds du temps ?": agents.INGENIEUR,
            "je bloque l'avant au freinage": agents.INGENIEUR,
            "mes pneus sont trop chauds ?": agents.INGENIEUR,
            # trouvés par le banc d'essai (banc/) : mal routés en v0.8.0
            "je suis combientième dans ma classe ?": agents.STRATEGIE,
            "pneus plus, c'est le moment ?": agents.STRATEGIE,
            "comment évolue la température de la piste ?": agents.STRATEGIE,
            "les pneus plus chauds à l'avant ?": agents.INGENIEUR,
        }
        for q, agent in attendus.items():
            with self.subTest(question=q):
                self.assertEqual(agents.choisir_agent(q), agent)

    def test_appel_explicite_et_relance(self):
        self.assertEqual(agents.choisir_agent("stratège, où je perds du temps ?"), agents.STRATEGIE)
        self.assertEqual(agents.choisir_agent("ingé, combien d'essence ?"), agents.INGENIEUR)
        self.assertEqual(agents.choisir_agent("et pourquoi ?", agents.STRATEGIE), agents.STRATEGIE)
        self.assertNotIn("strat", agents.sans_appel("Stratège, on rentre quand ?").lower())

    def test_annonces(self):
        self.assertEqual(agents.agent_annonce("carburant"), agents.STRATEGIE)
        self.assertEqual(agents.agent_annonce("analyse_strategie"), agents.STRATEGIE)
        self.assertEqual(agents.agent_annonce("drapeau"), agents.INGENIEUR)
        self.assertEqual(agents.agent_annonce("inconnue"), agents.INGENIEUR)

    def test_consignes_distinctes(self):
        s, i = agents.consignes_agent(agents.STRATEGIE), agents.consignes_agent(agents.INGENIEUR)
        self.assertIn("STRATÈGE", s)
        self.assertIn("INGÉNIEUR DE COURSE", i)
        self.assertNotEqual(s, i)

    def test_fiches_par_agent(self):
        self.assertIn("SYMPTÔME", savoir_pour("ça sous-vire à l'entrée", "AGENT : ingénieur"))
        self.assertNotIn("SYMPTÔME", savoir_pour("ça sous-vire à l'entrée", "AGENT : stratège"))
        self.assertIn("PILOTAGE ET COACHING", savoir_pour("je bloque au freinage", ""))


class _Suivi:
    """Faux suivi : alertes en file, instantané réglable."""

    def __init__(self):
        self.alertes = []
        self.joueur = {"vitesse_kmh": 250, "accelerateur_pct": 100, "frein_pct": 0, "tours_completes": 3}

    def instantane(self):
        return {"joueur": self.joueur}

    def prendre_alerte(self, niveau_max, details=False):
        self.alertes = [a for a in self.alertes if a[0] <= niveau_max]
        if not self.alertes:
            return None
        a = min(self.alertes, key=lambda x: x[0])
        self.alertes.remove(a)
        return a if details else a[2]


class TestCadence(unittest.TestCase):
    def setUp(self):
        self.t = [0.0]
        self.suivi = _Suivi()
        self.c = Cadence(self.suivi, max_par_tour=2, horloge=lambda: self.t[0], ligne_droite_seule=True)

    def test_attend_la_ligne_droite(self):
        self.suivi.joueur.update(accelerateur_pct=40, frein_pct=80, vitesse_kmh=120)  # au freinage
        self.suivi.alertes.append((2, "rivaux", "Voiture derrière."))
        self.assertIsNone(self.c.prochaine(2))
        self.suivi.joueur.update(accelerateur_pct=100, frein_pct=0, vitesse_kmh=260)
        self.assertIsNone(self.c.prochaine(2))  # ligne droite depuis moins de 1,5 s
        self.t[0] = 2.0
        self.assertEqual(self.c.prochaine(2), (2, "rivaux", "Voiture derrière."))

    def test_urgence_tout_de_suite(self):
        self.suivi.joueur.update(accelerateur_pct=0, frein_pct=100, vitesse_kmh=150)
        self.suivi.alertes.append((1, "carburant", "Box ce tour."))
        self.assertEqual(self.c.prochaine(2)[2], "Box ce tour.")

    def test_limite_par_tour_et_peremption(self):
        for k in range(4):
            self.suivi.alertes.append((3, "rivaux", f"info {k}"))
        self.c.prochaine(3)
        self.t[0] = 2.0
        self.assertIsNotNone(self.c.prochaine(3))
        self.assertIsNotNone(self.c.prochaine(3))
        self.assertIsNone(self.c.prochaine(3))  # 2 par tour au plus
        self.suivi.joueur["tours_completes"] = 4
        self.t[0] = 60.0  # 58 s plus tard : les infos sont périmées
        self.assertIsNone(self.c.prochaine(3))
        self.assertEqual(self.c.attente, [])

    def test_detection_brute(self):
        self.assertTrue(en_ligne_droite_brut({"accelerateur_pct": 100, "frein_pct": 0, "vitesse_kmh": 280}))
        self.assertFalse(en_ligne_droite_brut({"accelerateur_pct": 100, "frein_pct": 0, "vitesse_kmh": 280,
                                               "volant_pct": 30}))


class TestCourse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sim = SimulateurCourse(graine=4)
        cls.suivi = SuiviCourse(sim)
        cls.bilan = debrief.Bilan()

        def ingerer(e):
            cls.suivi.ingerer(e)
            cls.bilan.observer(cls.suivi)
        sim.avance_rapide(ingerer)
        for _ in range(int(8 * 60 / 0.1)):
            sim._pas(0.1)
            ingerer(sim.lire(avancer=False))

    def test_scenarios(self):
        b = scenarios.bloc(self.suivi)
        self.assertTrue(b.startswith("SCÉNARIOS"))
        for mot in ("BOX CE TOUR", "SI FULL COURSE YELLOW"):
            self.assertIn(mot, b)
        # Doubler les pneus : déjà chiffré par le stratège avancé du suivi, pas répété ici
        if (self.suivi.analyse().get("strategie_avancee") or {}).get("doubler_pneus"):
            self.assertNotIn("DOUBLER LES PNEUS", b)
        else:
            self.assertIn("DOUBLER LES PNEUS", b)

    def test_debrief(self):
        d = debrief.calculer(self.suivi, self.bilan)
        self.assertIsNotNone(d)
        self.assertTrue(0 <= d["note"] <= 100)
        self.assertLessEqual(d["theorique"], d["meilleur"] + 0.01)
        self.assertLessEqual(len(d["virages"]), 3)
        self.assertTrue(d["objectif"])
        radio = debrief.texte_radio(d)
        self.assertNotIn("sur 100", radio)  # la note reste à l'écran, on ne lit pas un bulletin au pilote
        self.assertIn("/100", debrief.texte_complet(d))
        self.assertLess(len(radio.split()), 70)
        self.assertTrue(debrief.est_demande("fais-moi le débrief"))
        self.assertFalse(debrief.est_demande("combien d'essence ?"))


class TestRadioDeuxAgents(unittest.TestCase):
    """Le tableau envoyé à chaque agent (sans micro ni carte son : modules audio simulés)."""

    @classmethod
    def setUpClass(cls):
        for nom in ("sounddevice",):
            sys.modules.setdefault(nom, types.ModuleType(nom))
        try:
            from ingenieur import moteur
        except Exception as err:  # pragma: no cover
            raise unittest.SkipTest(f"moteur non importable ici : {err}")
        cls.moteur = moteur
        sim = SimulateurCourse(graine=4)
        cls.suivi = SuiviCourse(sim)
        sim.avance_rapide(cls.suivi.ingerer)

    def radio(self):
        cfg = configparser.ConfigParser()
        cfg.read_dict({"agents": {"mode": "deux"}, "radio": {"bouton_strategie": "-1"}})
        r = self.moteur.Radio(cfg, manettes=None, journal=lambda *a: None)
        r.cerveaux = {agents.STRATEGIE: object(), agents.INGENIEUR: object()}
        return r

    def test_tableau_strategie(self):
        r = self.radio()
        r.derniers[agents.INGENIEUR] = ("je sous-vire ?", "Oui, au virage 3.")
        t = r.tableau(self.suivi, "on rentre quand ?", agents.STRATEGIE)
        self.assertIn("AGENT : stratège", t)
        self.assertIn("SCÉNARIOS", t)
        self.assertIn("DERNIER ÉCHANGE DU PILOTE AVEC INGÉ", t)

    def test_tableau_ingenieur_et_choix(self):
        r = self.radio()
        t = r.tableau(self.suivi, "où je perds du temps ?", agents.INGENIEUR)
        self.assertIn("AGENT : ingénieur", t)
        self.assertNotIn("SCÉNARIOS", t)
        self.assertEqual(r.choisir_agent("combien d'essence ?"), agents.STRATEGIE)
        r.bouton_strategie_utilise = True
        self.assertEqual(r.choisir_agent("où je perds du temps ?"), agents.STRATEGIE)
        self.assertEqual(self.moteur.mode_agents(configparser.ConfigParser()), "deux")

    def test_coach_du_suivi(self):
        r = self.radio()
        marques = []

        class Coach:
            def priorite(self):
                return {"cle": "freinage@6", "conseil": "Tertre Rouge : relâche le frein plus tôt.", "perte_s": 0.4}

            def progres(self):
                return [{"texte": "C'est mieux au virage 10."}]

            def marquer_annonce(self, cle):
                marques.append(cle)

        suivi = types.SimpleNamespace(coach=Coach())
        c = Cadence(_Suivi(), max_par_tour=10)
        r.coaching(suivi, c)
        textes = [a[2] for a in c.attente]
        self.assertIn("Tertre Rouge : relâche le frein plus tôt.", textes)
        self.assertIn("C'est mieux au virage 10.", textes)
        self.assertEqual([a[0] for a in c.attente if a[2].startswith("Tertre")], [2])  # 4 dixièmes : importante
        r.coaching_dit(suivi, "Tertre Rouge : relâche le frein plus tôt.")
        self.assertEqual(marques, ["freinage@6"])


if __name__ == "__main__":
    unittest.main()
