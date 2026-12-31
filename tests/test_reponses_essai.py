"""Les mauvaises réponses du premier essai dans le jeu (30 déc. 2026) : chacune a son test."""

import unittest
from unittest import mock

from banc import scenarios
from ingenieur import besoin, reponses_rapides
from ingenieur.contexte import temps_de_reference
from ingenieur.discipline import REPETE, Discipline, tenir
from ingenieur.memoire_pilote import sujets_refuses
from telemetrie.force_majeure import Urgence


def dit(question, reponse, volume="normal"):
    return tenir(reponse, besoin.comprendre(question, None, volume).coupure, question=question)


class TestReponses(unittest.TestCase):
    def test_nature(self):
        for q, attendu in (("Tu dis mal le mot attaque.", "remarque"), ("Tes réponses sont trop vagues.", "remarque"),
                           ("Il faudrait vérifier mes tours pour voir si je perds du temps ou pas.", "remarque"),
                           ("Quel temps je devrais faire pour être bien ?", "reference"), ("Comment va la température des pneus ?", "mesure"),
                           ("Virage ou pas ?", "reponse"), ("Est-ce que tu m'entends ?", "reponse"), ("On est dans quel type de session ?", "reponse"),
                           ("Ça va les pneus ?", "avis"), ("Tu me dis l'écart devant ?", "chiffre"), ("Tu peux me donner l'écart ?", "chiffre")):
            with self.subTest(q=q):
                self.assertEqual(besoin.nature(q), attendu)

    def test_la_partie_utile_n_est_plus_coupee(self):
        r = "Virage 12, c'est là que tu perds. Tu passes à 80 au lieu de 88 : freine moins fort."
        self.assertEqual(dit("À quel virage je perds par rapport aux autres ?", r), r)
        self.assertLess(besoin.comprendre("Où je perds ?", None, "moins").coupure, besoin.comprendre("Où je perds ?").coupure)

    def test_ordre_vide_jamais_dit(self):
        self.assertEqual(dit("Quel temps je dois viser ?", "Vise 1 minute 24 et 6. Attaque !"), "Vise 1 minute 24 et 6.")
        self.assertEqual(dit("On est en quelle session ?", "Essais libres. Il reste cinq heures : attaque."), "Essais libres. Il reste cinq heures.")
        self.assertEqual(dit("Tu dis mal ce mot.", "Reçu ! Attaque, et franchement !"), REPETE)
        self.assertEqual(dit("Je peux attaquer ?", "Vas-y, attaque !"), "Vas-y, attaque !")
        self.assertEqual(dit("Ça va les pneus ?", "Attaque au virage 9, l'arrière tient."), "Attaque au virage 9, l'arrière tient.")

    def test_ordre_vide_au_fil_de_l_eau(self):
        """Mot par mot, comme l'IA écrit : même résultat qu'en un bloc, et une vraie réponse part avant son point."""
        for r in ("Tout est bon, attaque ! Tes pneus sont à 85 degrés.", "Tes pneus sont à 85 degrés. Attaque !", "Attaque !"):
            dits = []
            d = Discipline(dits.append, 40, question="La température ?")
            for mot in r.split(" "):
                d(mot + " ")
            d.terminer()
            self.assertEqual(d.dit, tenir(r, 40, question="La température ?"))
            self.assertNotIn("ttaque", "".join(dits))
        dits = []
        Discipline(dits.append, 40, question="Où je perds ?")("Tu perds deux dixièmes au virage dix")
        self.assertTrue(dits)

    def test_plusieurs_questions(self):
        q = "On est dans quelle session ? Il me reste combien de temps ? Qu'est-ce qui se passe ?"
        s, _ = scenarios.construire("bagarre")
        self.assertIsNone(reponses_rapides.repondre(q, s))
        b = besoin.comprendre(q)
        self.assertEqual(b.questions, 3)
        self.assertIn("3 QUESTIONS", b.texte())

    def test_sujet_coupe_seulement_s_il_le_demande(self):
        self.assertEqual(sujets_refuses("Vérifie mes tours avant de parler de dégâts.", ["degats"]), [])
        self.assertEqual(sujets_refuses("Pas besoin de me dire attaque.", ["pilotage"]), [])
        self.assertEqual(sujets_refuses("Arrête de me parler de la météo.", ["meteo"]), ["meteo"])

    def test_temps_de_reference(self):
        class S:
            tours_joueur = [{"temps": 85.7, "compose": "medium"}, {"temps": 93.0, "compose": "pluie"}]
            pluie = False

            def piste_mouillee(self):
                return self.pluie

            def instantane(self):
                autres = [{"classe": "GT3", "meilleur_tour_s": x} for x in (84.6, 85.0, 85.4, 85.8, None)]
                return {"joueur": {"classe": "GT3", "meilleur_tour_s": 85.7},
                        "classement": autres + [{"classe": "Hyper", "meilleur_tour_s": 75.0}, {"classe": "GT3", "meilleur_tour_s": 85.7, "est_joueur": True}]}
        txt = temps_de_reference(S())
        self.assertIn("4 voitures", txt)
        self.assertIn("1:24.6", txt)
        self.assertIn("1:25.2", txt)
        self.assertIn("0.5 s plus lent que le milieu", txt)
        self.assertNotIn("mouillée", txt)
        s = S()
        s.pluie = True
        self.assertIn("ne pas les viser tant que la piste est mouillée", temps_de_reference(s))

    def test_transcription(self):
        try:
            from ingenieur import ecoute
        except ImportError:     # faster-whisper absent (Linux du banc) : seules les corrections sont testées
            with mock.patch.dict("sys.modules", {"faster_whisper": mock.MagicMock(), "numpy": mock.MagicMock()}):
                from ingenieur import ecoute
        self.assertEqual(ecoute.corriger("Pas de moins, ton référence à faire."), "Pas de moins, temps de référence à faire.")

    def test_jamais_attaque_dans_ce_que_l_ia_recoit(self):
        from ingenieur import agents, cerveau, lecture
        s, _ = scenarios.construire("bagarre")
        self.assertNotIn("il peut attaquer", lecture.bloc(s))
        self.assertNotIn("tu peux attaquer", agents.STYLE_RADIO)
        self.assertNotIn("moment d'attaquer", cerveau.TONS["energique"])


class TestDeuxiemeEssai(unittest.TestCase):
    """Trouvé en rejouant sa course du 30 déc. 2026 avec les questions du premier essai."""

    def test_tours_de_course_ou_d_essence(self):
        r = reponses_rapides
        for q in ("Il reste combien de tours ?", "Combien de tours avant la fin ?", "Il me reste combien de tours avant la fin ?"):
            self.assertIs(r.trouver(q), r._tours_restants, q)
        for q in ("Il me reste combien de tours ?", "Il reste combien de tours d'essence ?"):
            self.assertIs(r.trouver(q), r._autonomie, q)

    def test_une_faute_ne_fait_pas_un_virage_a_travailler(self):
        from types import SimpleNamespace as N
        from telemetrie.suivi import PAS_CP_M, _tour_habituel
        zones = [(0, PAS_CP_M, 0, 0), (PAS_CP_M, 2 * PAS_CP_M, 0, 0)]
        tours = {1: [0, 5.0, 10.0], 2: [0, 5.1, 10.1], 3: [0, 6.6, 11.6]}     # une faute au premier virage, au dernier tour
        v = N(tours=[], tours_vus=4, cp=tours, cp_vitesse={}, vmin={1: [100, 80], 2: [98, 80], 3: [69, 80]}, freinage={})
        h = _tour_habituel(v, zones)
        self.assertEqual((h["tours"], h["num"]), (3, 3))
        self.assertAlmostEqual(h["zones"][0][0], 5.1)
        self.assertEqual(h["zones"][0][1], 98)
        self.assertIsNone(_tour_habituel(N(**{**v.__dict__, "tours_vus": 0}), zones))

    def test_le_volant_se_relit_apres_une_coupure(self):
        """« video system not initialized » dans son journal : le fil du volant mourait, et le bouton de la radio avec."""
        import os
        import time
        with mock.patch.dict(os.environ, {"SDL_VIDEODRIVER": "dummy"}):
            from ingenieur.manettes import SurveillanceManettes, pygame
            m = SurveillanceManettes()
            m.start()
            m.pret.wait(5)
            pygame.display.quit()
            time.sleep(1.5)
            self.assertTrue(m.is_alive())
            self.assertIsNone(m.erreur)
            self.assertTrue(pygame.display.get_init())


class TestDegats(unittest.TestCase):
    def urgence(self, perte=None, reference=True):
        suivi = mock.MagicMock()
        suivi.dernier = {"joueur": {"tours_completes": 5, "aux_stands": False}, "session": {"est_course": False}}
        u = Urgence(suivi)
        u.dommages = {"aero": 30}
        u._perte, u._reference = perte, object() if reference else None
        return u

    def test_reparer_seulement_sur_une_perte_mesuree(self):
        q = "Est-ce que je devrais réparer à mon prochain passage au stand ?"
        self.assertIn("Je ne sais pas encore", self.reponse(q))
        self.assertIn("pas de tour d'avant", self.reponse(q, reference=False))
        self.assertTrue(self.reponse(q, 0.1).startswith("Non"))
        self.assertTrue(self.reponse(q, 1.2).startswith("Oui, tu perds"))

    def reponse(self, q, perte=None, reference=True):
        from ingenieur.contexte import _sans_accents
        u = self.urgence(perte, reference)
        with mock.patch.object(Urgence, "active", True), mock.patch.object(Urgence, "en_course", False), \
                mock.patch.object(Urgence, "reparation_s", lambda self: 28.0):
            return u.entendre(_sans_accents(q)) or ""


if __name__ == "__main__":
    unittest.main()
