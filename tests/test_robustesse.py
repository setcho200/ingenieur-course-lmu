"""Bugs trouvés pendant la revue complète du code (déc. 2026) : chaque test échouait avant la correction."""

import configparser
import copy
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from ingenieur import claude_code, config, debrief, pretraitement, reponses_rapides
from ingenieur.simulateur import DUREE_COURSE_S, SimulateurCourse
from telemetrie.memoire_longue import MemoireLongue
from telemetrie.suivi import SuiviCourse, detecter_virages

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
try:
    import sounddevice  # noqa: F401
except (ImportError, OSError):  # pas de carte son sur la machine de test
    sys.modules["sounddevice"] = types.ModuleType("sounddevice")


class TestAnnonces(unittest.TestCase):
    """Un état du simulateur, modifié à la main puis relu comme le ferait la boucle à 10 Hz."""

    def setUp(self):
        self.suivi = SuiviCourse(SimulateurCourse(graine=1))
        self.etat = self.suivi.source.lire()
        self.etat["session"]["phase"] = "drapeau vert"
        self.suivi.ingerer(copy.deepcopy(self.etat))
        self.suivi.alertes.clear()

    def lire(self, modifier, fois=1):
        for _ in range(fois):
            self.etat["session"]["temps_ecoule_s"] += 0.1
            e = copy.deepcopy(self.etat)
            modifier(e)
            self.suivi.ingerer(e)
        return [t for _, _, t in self.suivi.alertes]

    def test_crevaison_notee_une_seule_fois(self):
        def creve(e):
            e.setdefault("degats", {})["crevaisons"] = ["AVG"]
        textes = self.lire(creve, fois=50)
        self.assertEqual(sum("Crevaison" in x["texte"] for x in self.suivi.evenements), 1)
        self.assertEqual(sum("Crevaison" in t for t in textes), 1)

    def derriere(self, ecart, tours=3, phase="drapeau vert", tour_de_retard=0):
        def modifier(e):
            j = e["joueur"]
            j["tours_completes"], j["ecart_derriere_meme_classe_s"] = tours, ecart
            e["session"]["phase"] = phase
            meme = [l for l in e["classement"] if l["classe"] == j["classe"]]
            i = next(i for i, l in enumerate(meme) if l["est_joueur"])
            if i == len(meme) - 1:  # le simulateur m'a mis dernier : on échange avec la voiture devant
                a, b = e["classement"].index(meme[i]), e["classement"].index(meme[i - 1])
                e["classement"][a], e["classement"][b] = e["classement"][b], e["classement"][a]
                i, meme = i - 1, [l for l in e["classement"] if l["classe"] == j["classe"]]
            meme[i + 1].update(statut="en course", aux_stands=False,
                               tours_derriere_leader=j["tours_derriere_leader"] + tour_de_retard)
            if tour_de_retard:      # sans position précise, on se fie aux tours de retard
                meme[i + 1]["progres_tours"] = None
        self.suivi._deja_alerte.clear()
        self.suivi.alertes.clear()
        self.lire(modifier)
        return [t for _, categorie, t in self.suivi.alertes if categorie == "rivaux" and "stands" not in t]

    def test_vraie_menace_derriere(self):
        for ecart in (0.2, 0.98):
            textes = self.derriere(ecart)
            self.assertEqual(len(textes), 1)
            self.assertNotRegex(textes[0], r"\d")

    def test_pas_de_fausse_menace_derriere(self):
        self.assertEqual(self.derriere(0.0), [])                          # écart pas encore mesuré par le jeu
        self.assertEqual(self.derriere(0.4, tours=0), [])                 # premier tour : tout le monde est groupé
        self.assertEqual(self.derriere(0.4, tour_de_retard=1), [])        # elle a un tour de retard
        self.assertEqual(self.derriere(0.4, phase="full course yellow / safety car"), [])

    def carburant(self, tours, restant, distance_joueur=5000.0, distance_leader=9000.0):
        self.suivi._deja_alerte.clear()
        self.suivi.alertes.clear()
        faux = {"tours_restants": tours, "conso_moy": 6.0, "limitant": "essence", "fraction_tour": 0.4,
                "conso_ve_moy": None, "litres": 6.0 * tours, "ve_pct": None, "capacite_l": 90.0}

        def modifier(e):
            e["session"]["temps_restant_s"] = restant
            e["joueur"].update(distance_tour_m=distance_joueur, aux_stands=False)
            for l in e["classement"]:
                l["position"] = 2 if l["est_joueur"] else 3
            e["classement"][-1 if e["classement"][0]["est_joueur"] else 0].update(
                position=1, distance_tour_m=distance_leader)
        with mock.patch.object(self.suivi, "analyse_carburant", return_value=faux):
            return [t for t in self.lire(modifier) if "Box" in t]

    def test_annonce_carburant_sans_point_decimal(self):
        textes = self.carburant(1.1, 7200)
        self.assertEqual(len(textes), 1)
        self.assertNotRegex(textes[0], r"\d")

    def test_pas_de_box_dans_le_dernier_tour(self):
        self.assertEqual(self.carburant(0.8, 0.0), [])
        # Leader derrière moi sur la piste : il me restera un tour entier, l'essence manque vraiment.
        self.assertEqual(len(self.carburant(0.8, 0.0, distance_joueur=9000.0, distance_leader=2000.0)), 1)

    def test_temps_ecoule_vaut_zero(self):
        source = SimulateurCourse(graine=1)
        source.et = DUREE_COURSE_S + 10
        self.assertEqual(source.lire()["session"]["temps_restant_s"], 0.0)


class TestPhrases(unittest.TestCase):
    def test_ecarts_arrondis_juste(self):
        for s, attendu in ((0.04, "1 dixième"), (0.43, "4 dixièmes"), (0.96, "1 seconde"), (1.97, "2 secondes"),
                           (2.5, "2 secondes 5"), (-1.23, "1 seconde 2")):
            self.assertEqual(reponses_rapides._ecart(s), attendu)
            self.assertEqual(debrief._dixiemes(s), attendu)

    def test_temps_au_tour(self):
        self.assertEqual(reponses_rapides._temps_tour(105.0), "1 minute 45 et 0")
        self.assertEqual(reponses_rapides._temps_tour(119.97), "2 minutes 0 et 0")
        self.assertEqual(debrief._temps_tour(105.32), "1 minute 45 et 3")
        self.assertEqual(debrief._temps_tour(119.97), "2 minutes 00 et 0")

    def test_intention_ou_sur_la_piste(self):
        motifs = dict(pretraitement.INTENTIONS)["position_piste"]
        self.assertFalse(any("\x08" in m for _, ms in pretraitement.INTENTIONS for m in ms))
        self.assertRegex("je suis ou sur la piste", motifs[0])


class TestDebrief(unittest.TestCase):
    def suivi(self, tours, phase="drapeau vert", evenements=()):
        pertes = [{"virage": 4, "nom": "virage 4", "perte_s": 0.4, "diagnostic": ""}]
        return types.SimpleNamespace(
            tours_joueur=tours, coach=None, evenements=[{"texte": t} for t in evenements], analyse=lambda: {},
            instantane=lambda: {"session": {"phase": phase}},
            analyse_virages=lambda: {"disponible": True, "comparaisons": [
                {"contre": "mon meilleur tour", "plus_grosses_pertes": pertes}]})

    @staticmethod
    def tour(n, **k):
        return {"num": n, "temps": 100.0 + n / 10, "secteurs": [30.0, 35.0, 35.0 + n / 10], "complet": True, **k}

    def test_tour_sous_fcy_ignore(self):
        bilan, tours = debrief.Bilan(), []
        suivi = self.suivi(tours)
        for n in range(1, 5):
            tours.append(self.tour(n, jaune=n >= 3))
            bilan.observer(suivi)
        self.assertEqual(len(bilan.pertes[4]), 2)

    def test_chaque_session_a_son_debrief(self):
        bilan = debrief.Bilan()
        premiere = self.suivi([self.tour(1), self.tour(2)], "session terminée")
        bilan.observer(premiere)
        self.assertTrue(bilan.session_terminee(premiere))
        self.assertFalse(bilan.session_terminee(premiere))
        deuxieme = self.suivi([], "session terminée")
        bilan.observer(deuxieme)
        self.assertEqual(bilan.pertes, {})
        self.assertTrue(bilan.session_terminee(deuxieme))

    def test_sortie_des_stands_n_est_pas_un_incident(self):
        tours = [self.tour(n) for n in range(1, 5)]
        propre = debrief.calculer(self.suivi(tours, evenements=["Sortie des stands.", "Drapeau jaune (sortie de piste)."]))
        self.assertEqual(propre["incidents"], 0)
        self.assertEqual(debrief.calculer(self.suivi(tours, evenements=["Gros choc (force 900)."]))["incidents"], 1)


class TestReglages(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.fichier = Path(d.name) / "config.ini"
        p = mock.patch.object(config, "FICHIER", self.fichier)
        p.start()
        self.addCleanup(p.stop)

    def test_fichier_abime(self):
        self.fichier.write_bytes(b"[volant\nbouton = 3\xff\xfe\n")
        self.assertEqual(config.charger().get("volant", "bouton"), "-1")
        self.assertTrue(self.fichier.with_name("config_abime.ini").exists())

    def test_marque_du_bloc_notes(self):
        self.fichier.write_text("[volant]\nbouton = 3\n", encoding="utf-8-sig")
        self.assertEqual(config.charger().get("volant", "bouton"), "3")

    def test_plantage_pendant_l_ecriture(self):
        config.modifier("volant", "bouton", 5)
        with mock.patch.object(configparser.ConfigParser, "write", side_effect=OSError("disque plein")):
            with self.assertRaises(OSError):
                config.modifier("volant", "bouton", 7)
        self.assertEqual(config.charger().get("volant", "bouton"), "5")

    def test_consignes_separees_par_agent(self):
        a = claude_code.fichier_consignes(self.fichier.parent, "tu es l'ingénieur")
        b = claude_code.fichier_consignes(self.fichier.parent, "tu es le stratège")
        self.assertEqual((a.read_text(encoding="utf-8"), b.read_text(encoding="utf-8")),
                         ("tu es l'ingénieur", "tu es le stratège"))


class TestClaudeCode(unittest.TestCase):
    def test_reponse_coupee_finit_de_s_ecrire(self):
        """Le pilote coupe et pose une autre question : la première session finit (sa ligne [RETENIR] compte)."""
        with mock.patch.object(claude_code, "trouver_claude", return_value="claude"):
            inge = claude_code.IngenieurClaudeCode()
        inge._nouveau = lambda: mock.Mock(questions=0, vivant=lambda: True)
        premiere = inge._obtenir()
        premiere.questions = 1
        inge._en_cours.add(premiere)
        self.assertIsNot(inge._obtenir(), premiere)
        premiere.fermer.assert_not_called()
        inge.fermer()  # la radio s'arrête : là, tout se ferme
        premiere.fermer.assert_called_once()
        with self.assertRaises(claude_code.ErreurClaudeCode):
            inge._obtenir()


class TestMemoire(unittest.TestCase):
    def test_conso_rival_une_ligne_par_session(self):
        with tempfile.TemporaryDirectory() as d:
            m = MemoireLongue(Path(d) / "m.sqlite")
            for i in range(20):
                m.enregistrer_conso_rival("Le Mans", "Porsche 963", "Hypercar", 6.0 + i / 10, session_cle="course")
            m.enregistrer_conso_rival("Le Mans", "Porsche 963", "Hypercar", 6.1, session_cle="autre course")
            lignes = m._q("SELECT l_tour FROM rivaux ORDER BY l_tour")
            m.fermer()
        self.assertEqual([round(l["l_tour"], 1) for l in lignes], [6.1, 7.9])


class TestVirages(unittest.TestCase):
    def test_rapide_sur_un_long_tour(self):
        d = np.linspace(0, 13600, 2400)
        v = 220 - 100 * np.cos(d / 13600 * 2 * np.pi * 12) ** 8
        debut = time.perf_counter()
        zones = detecter_virages(list(zip(d.tolist(), v.tolist())), 13600)
        self.assertGreater(len(zones), 10)
        self.assertLess(time.perf_counter() - debut, 0.3)  # 0,5 s et plus avant, verrou du suivi tenu


class TestMicro(unittest.TestCase):
    def test_casque_rebranche(self):
        """La liste des appareils est relue, et le micro choisi est retrouvé sous son nouveau numéro."""
        from ingenieur import micro
        sd = mock.Mock(PortAudioError=type("PortAudioError", (Exception,), {}))
        sd.query_devices.return_value = {"default_samplerate": 48000}
        ouverts = []

        def ouvrir(device=None, **k):
            if device == 3:
                raise sd.PortAudioError("appareil disparu")
            ouverts.append(device)
            return mock.Mock()
        sd.InputStream = ouvrir
        with mock.patch.object(micro, "sd", sd), mock.patch.object(micro, "trouver_micro", return_value=7):
            m = micro.Enregistreur(3, nom="HyperX")
            m.demarrer()
            self.assertEqual(ouverts, [7])
            m.flux.stop.side_effect = sd.PortAudioError("débranché pendant la phrase")
            m._recevoir(np.ones((160, 1), dtype=np.float32), 160, None, None)
            self.assertEqual(len(m.arreter()), 160)


class TestVoix(unittest.TestCase):
    """La lecture des phrases, sans carte son : fabriquer et jouer sont remplacés."""

    def voix(self, fabrication_s=0.0, erreur=None):
        from ingenieur.voix import Voix
        v = Voix.__new__(Voix)
        v.joues = []

        def synthetiser(texte):
            time.sleep(fabrication_s)
            if erreur:
                raise erreur
            return texte
        v.synthetiser = synthetiser
        v.jouer = lambda son, interrompre=None: v.joues.append(son) or False
        return v

    def test_dire_phrase_par_phrase(self):
        v = self.voix()
        self.assertFalse(v.dire("Radio OK, je t'écoute. Tout va bien."))
        self.assertEqual(v.joues, ["Radio OK, je t'écoute.", "Tout va bien."])

    def test_le_bouton_coupe_pendant_la_fabrication(self):
        v = self.voix(fabrication_s=1.0)
        debut = time.monotonic()
        self.assertTrue(v.dire("Une longue phrase.", interrompre=lambda: time.monotonic() - debut > 0.1))
        self.assertLess(time.monotonic() - debut, 0.6)
        self.assertEqual(v.joues, [])

    def test_aucune_voix(self):
        with self.assertRaises(RuntimeError):
            self.voix(erreur=RuntimeError("aucune voix disponible")).dire("Bonjour.")

    def test_coupure_sans_attendre_l_ia(self):
        from ingenieur import moteur
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read_dict(config.DEFAUTS)
        journal, fin_ia = [], threading.Event()
        radio = moteur.Radio(cfg, manettes=None, journal=lambda t, g: journal.append((g, t)))
        cerveau = mock.Mock(premier_mot_s=0.1, abonnement=True, echanges=[])

        def repondre(question, etat, au_fil=None):
            fin_ia.wait(5)
            return "Réponse complète."
        cerveau.repondre = repondre
        debut = time.monotonic()
        radio.appuye = lambda: time.monotonic() - debut > 0.1
        self.assertTrue(radio._repondre("question", "tableau", self.voix(), cerveau, "ingenieur"))
        self.assertLess(time.monotonic() - debut, 1)
        fin_ia.set()
        for _ in range(100):
            if journal:
                break
            time.sleep(0.02)
        self.assertIn("Réponse complète.", journal[0][1])

    def test_la_radio_survit_a_une_panne(self):
        """Micro débranché : la radio le dit et reprend au lieu de s'arrêter."""
        from ingenieur import moteur
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read_dict(config.DEFAUTS)
        cfg.set("agents", "mode", "ingenieur_seul")
        journal, appels = [], []
        radio = moteur.Radio(cfg, manettes=None, journal=lambda t, g: journal.append((g, t)))

        def servir(*a):
            appels.append(1)
            if len(appels) == 3:
                radio.arreter()
                return
            raise RuntimeError("micro débranché")
        radio._servir = servir
        radio.ouvrir_memoire = radio.relire_radio = lambda *a: None
        voix = mock.Mock(dernier_moteur="edge", moteur="edge", sortie_trouvee=True)
        with mock.patch.object(moteur, "creer_ingenieur", return_value=mock.Mock()), \
                mock.patch.object(moteur, "charger_ecoute"), mock.patch.object(moteur, "Enregistreur"), \
                mock.patch.object(moteur, "ouvrir_suivi"), \
                mock.patch("ingenieur.voix.Voix.depuis_config", return_value=voix), \
                mock.patch.object(radio.arret, "wait"):
            radio.run()
        self.assertEqual(len(appels), 3)
        self.assertEqual(sum("micro débranché" in t for _, t in journal), 1)


if __name__ == "__main__":
    unittest.main()
