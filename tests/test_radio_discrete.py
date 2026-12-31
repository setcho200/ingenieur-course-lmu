"""La radio d'origine : alertes et « box », rien d'autre ; et « je mets quoi à l'arrêt ? »."""

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.modules.setdefault("sounddevice", types.ModuleType("sounddevice"))

from ingenieur import config, moteur, reponses_rapides  # noqa: E402
from ingenieur.cadence import Cadence, essentielle  # noqa: E402
from ingenieur.memoire_pilote import MemoirePilote  # noqa: E402
from telemetrie import arret_precis, plan_course  # noqa: E402
from tests.test_force_majeure import Course  # noqa: E402

DEMANDE = "Je dois mettre quoi comme paramètres pour mon passage au stand ?"
DITES = [(1, "strategie", "Box ce tour : plein."), (1, "carburant", "Box, box. Dernier tour d'essence."),
         (1, "strategie", "Box si c'est encore jaune : plein."), (2, "drapeau", "Jaune secteur 2."),
         (1, "drapeau", "Full course yellow, ralentis."), (2, "drapeau", "Drapeau bleu, voiture plus rapide derrière."),
         (1, "drapeau", "Attention, voiture lente virage 7, juste devant toi."), (1, "drapeau", "Drapeau vert."),
         (1, "penalite", "Pénalité."), (1, "voiture", "Moteur trop chaud, sors de l'aspiration."),
         (1, "degats", "Crevaison avant gauche. Roule doucement, box."), (2, "degats", "Tu perds 2 secondes au tour."),
         (1, "arret", "Piste trop mouillée. Box, pneus pluie.")]
TUES = [(2, "coaching", "Freine plus tôt au virage 7."), (1, "coaching", "Freine plus tôt au virage 7."),
        (2, "strategie", "Lève un peu, 3 pour cent à économiser."), (2, "limites", "Limites de piste."),
        (2, "meteo", "Il pleut, la piste tient encore."), (2, "carburant", "Encore deux tours d'essence."),
        (2, "course", "Encore 10 minutes."), (3, "position", "P4."), (3, "rivaux", "Ça revient derrière."),
        (3, "drapeau", "Jaune secteur 3."), (2, "degats", "Rien de cassé."), (2, "incident", "Accident de la 7."),
        (1, "drapeau", "La Porsche 5 est arrêtée, virage 12."),
        (2, "drapeau", "La full course yellow, c'est pour un incident virage 3.")]


class Suivi:
    def __init__(self, alertes):
        self.alertes = list(alertes)

    def prendre_alerte(self, niveau_max, details=False):
        while self.alertes:
            a = self.alertes.pop(0)
            if a[0] <= niveau_max:
                return a

    def instantane(self):
        return {}


def ecouter(alertes, niveau=1, pilote=None):
    """Tout ce qui serait dit, sans limite de nombre ni de temps."""
    c = Cadence(Suivi(alertes), max_par_tour=99, horloge=lambda: 0)
    c.pilote = pilote
    res = []
    while (a := c.prochaine(niveau)):
        res.append(a)
    return res


class TestAnnonces(unittest.TestCase):
    def test_alertes_et_box_seulement(self):
        for a in DITES:
            with self.subTest(a=a):
                self.assertEqual(ecouter([a]), [a])
        self.assertEqual(ecouter(TUES), [])

    def test_les_autres_niveaux_ne_changent_pas(self):
        textes = {t for _, c, t in TUES if c != "degats"}
        self.assertEqual({t for _, _, t in ecouter([a for a in TUES if a[1] != "degats"], 3)}, textes)
        self.assertEqual(ecouter(DITES, 0), [])

    def test_un_sujet_demande_est_dit(self):
        m = MemoirePilote()
        pluie = (2, "meteo", "Il pleut, la piste tient encore.")
        m.entendre("Préviens-moi quand il pleut.")
        self.assertEqual(ecouter(TUES, 1, m), [pluie])
        m.entendre("Pas besoin de me parler de la pluie.")
        self.assertEqual(ecouter([pluie], 1, m), [])
        m.entendre("Reparle-moi de la pluie.")
        self.assertEqual(ecouter([pluie], 1, m), [pluie])

    def test_parle_plus(self):
        m = MemoirePilote()
        self.assertEqual(ecouter([(2, "course", "Encore 10 minutes.")], 1, m), [])
        m.entendre("Parle plus.")
        self.assertEqual(len(ecouter([(2, "course", "Encore 10 minutes.")], 1, m)), 1)

    def test_une_course_entiere_sans_bavardage(self):
        c = Course(tours=2)
        c.avancer(2500)
        dites = [a for a in c.dit if essentielle(*a)]
        self.assertTrue(any("Box" in t for _, _, t in dites))
        self.assertLess(len(dites), len(c.dit))
        self.assertFalse([a for a in dites if a[1] in ("coaching", "position", "rivaux", "limites", "course")])


class TestReglage(unittest.TestCase):
    def charger(self, texte):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "FICHIER", Path(d) / "config.ini"):
            config.FICHIER.write_text(texte, encoding="utf-8")
            cfg = config.charger()
            config.enregistrer(cfg)
            self.assertEqual(config.charger()["annonces"]["niveau"], cfg["annonces"]["niveau"])
            return cfg["annonces"]["niveau"]

    def test_ancien_defaut_remplace_mais_pas_un_choix(self):
        self.assertEqual(self.charger("[annonces]\nniveau = importantes\n"), "critiques")
        self.assertEqual(self.charger("[annonces]\nniveau = importantes\nchoix = 2\n"), "importantes")
        self.assertEqual(self.charger("[annonces]\nniveau = toutes\n"), "toutes")
        self.assertEqual(self.charger("[annonces]\nniveau = aucune\n"), "aucune")
        self.assertEqual(moteur.NIVEAUX_ANNONCES[config.DEFAUTS["annonces"]["niveau"]], 1)


class TestQuestionArret(unittest.TestCase):
    def test_reconnue(self):
        tout = {"essence": True, "energie": True, "pneus": False}
        for q in (DEMANDE, "Je mets quoi à l'arrêt ?", "Quels réglages pour le stand ?", "je règle quoi dans le menu des stands",
                  "Qu'est-ce que je mets au prochain arrêt ?", "Stratège, je remets combien au stand ?",
                  "Combien d'essence et d'énergie je mets ?"):
            with self.subTest(q=q):
                self.assertEqual(reponses_rapides.reglages_arret(q), tout)
        self.assertEqual(reponses_rapides.reglages_arret("Je mets combien d'essence à l'arrêt ?"), {**tout, "energie": False})
        self.assertEqual(reponses_rapides.reglages_arret("Je mets combien d'énergie ?"), {**tout, "essence": False})
        self.assertEqual(reponses_rapides.reglages_arret("Je mets quoi à l'arrêt, et les pneus ?"), {**tout, "pneus": True})

    def test_pas_confondue(self):
        for q in ("Combien d'essence il me reste ?", "Je mets quels pneus à l'arrêt ?", "Quand est-ce que je rentre au stand ?",
                  "Combien de temps je perds au stand ?", "Je mets quoi comme réglage d'aileron ?", "Quels réglages pour la voiture ?",
                  "Si je m'arrête maintenant, je ressors où ?", "Combien d'arrêts ?", "Je dois changer les pneus à l'arrêt ?"):
            with self.subTest(q=q):
                self.assertIsNone(reponses_rapides.reglages_arret(q))

    def test_aucune_question_du_banc_detournee(self):
        from banc.questions import toutes
        prises = [q["q"] for _, q in toutes() if reponses_rapides.reglages_arret(q["q"])]
        self.assertEqual(prises, [])

    def test_energie_et_essence_et_c_est_tout(self):
        c = Course(tours=5)
        self.assertRegex(reponses_rapides.repondre(DEMANDE, c.suivi), r"^Énergie \d+ pour cent, ratio \d,\d\d\.$")
        self.assertRegex(reponses_rapides.repondre("Je mets quoi à l'arrêt, et les pneus ?", c.suivi),
                         r"^Énergie \d+ pour cent, ratio \d,\d\d, (pneus neufs|garde les pneus)\.$")
        self.assertRegex(reponses_rapides.repondre("Je mets combien d'essence à l'arrêt ?", c.suivi), r"^Ratio \d,\d\d, soit \d+ litres\.$")

    def test_aucun_train_neuf_chronometre(self):
        """L'écran et l'IA ont toujours un coût de pneus froids : supposé, jamais une case vide qui casse la page."""
        c = Course(tours=5)
        c.suivi.chauffe_pneus = lambda eau=None: {}
        c.suivi._memo.clear()
        f = plan_course.fiche_arret(c.suivi)
        self.assertEqual(f["froid"], {"cout_s": plan_course.PNEUS_FROIDS_S})
        self.assertTrue(arret_precis.lignes({**f, "pneus": True}))

    def test_pneus_evidents(self):
        c = Course(tours=5)
        c.retouche = lambda e: [e["pneus"][r].update(usure_restante_pct=30) for r in ("AVG", "AVD", "ARG", "ARD")]
        c.avancer(1)
        self.assertTrue(reponses_rapides.repondre(DEMANDE, c.suivi).endswith(", pneus neufs."))

    def test_seuil_et_fin_de_course(self):
        roue = {"usure_restante": 46, "usure_par_tour": 1.0}
        s = types.SimpleNamespace(analyse_pneus=lambda: {"roues": {"AVG": roue}})
        self.assertTrue(plan_course.pneus_uses(s, {"dans_tours": 6}, 40, 12))    # 40 % en arrivant au stand
        self.assertFalse(plan_course.pneus_uses(s, {"dans_tours": 5}, 40, 12))
        self.assertFalse(plan_course.pneus_uses(s, {"dans_tours": 6}, 10, 12))   # quatre tours à faire : on finit avec

    def test_plein_sans_essence_inutile(self):
        cb = {"conso_moy": 3.0, "conso_ve_moy": 5.0}
        a = {"plein": True, "niveau_energie_pct": 100, "niveau_essence_l": 90}
        self.assertEqual(plan_course.reglages(a, cb), "énergie 100 pour cent, essence 62 litres")
        self.assertEqual(plan_course.reglages({"plein": True, "niveau_essence_l": 75}, {"conso_moy": 3.0}), "essence 75 litres")
        self.assertIsNone(plan_course.reglages({"niveau_essence_l": 75}, {"energie_inconnue": True}))

    def test_dans_la_voie_des_stands(self):
        c = Course(tours=5)
        reponses_rapides.repondre(DEMANDE, c.suivi)
        c.retouche = lambda e: e["joueur"].update(aux_stands=True)
        c.avancer(0.2)
        self.assertRegex(reponses_rapides.repondre(DEMANDE, c.suivi) or "", r"^Énergie \d+ pour cent, ratio \d,\d\d")


if __name__ == "__main__":
    unittest.main()
