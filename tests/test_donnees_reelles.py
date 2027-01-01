"""Rien d'inventé à l'écran : données manquantes, valeurs données à la main ou à l'assistant, fausse course retirée."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ingenieur import assistant, config
from telemetrie import archive, plan_course, stock_pneus

FENETRE = Path(__file__).parents[1] / "fenetre"


def page(code):
    """Exécute du code avec les calculs de la page, sans navigateur."""
    outils = "const window = {}, document = {}, page = 'preparer', RL = {}, maintenantPlan = () => null, figes = () => 0; let etat = null;\n"
    source = "\n".join((FENETRE / f).read_text(encoding="utf-8") for f in ("outils.js", "endurance.js", "pneus.js", "arret.js", "courses.js", "tours.js"))
    r = subprocess.run(["node", "-"], input=outils + source + code, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout)


PREPA = """
E.prep = { circuit: 'x', essais: [], essais_pluie: [], usure: { pente: null, k: 0.03, g: [] }, usure_pluie: { pente: null, k: 0.03, g: [] }, froid_defaut: 1.5, chauffe: {},
  cout: { voie_s: 25, fixe_s: 2, plein_s: 40, pneus_s: 12, arrets_mesures: 0, voie_connue: false }, pneus: { jeu: null, regle: {} },
  durees: { energie_s: 0.4, essence_fixe: 2, essence_s: 0.294, ratio: 1.18, marge: 0.3, reserve: 0.5, carrosserie: 30, suspension: 15 } };
const P = { id: 'p1', circuit: 'x', nom: 'Essai', T: 8, h0: 14, jour: '', voiture: '', pil: ['Ana', 'Bob'], blocs: [[0, 0, 4], [1, 4, 8]], hyp: {}, strat: 0 };
E.plans = [P]; E.mode = 'courses'; const R = {};
"""


class TestPage(unittest.TestCase):
    def test_sans_donnees_aucun_calcul(self):
        r = page(PREPA + """
        R.calcul = calcul(P); R.h = hypotheses(P); R.resume = resumePreparer(P); R.html = pagePreparer();
        P.piste = 'pluie'; P.hyp = { tour: 86, conso: 2.4 }; R.pluie = calcul(P);
        console.log(JSON.stringify(R));""")
        self.assertIsNone(r["calcul"])
        self.assertEqual([r["h"][k][0] for k in ("tour", "conso", "usure")], [None] * 3)
        self.assertIn("DONNÉES MANQUANTES : le temps au tour, l'énergie par tour", r["resume"])
        self.assertGreaterEqual(r["html"].count("Données manquantes"), 6)
        self.assertNotRegex(r["html"], "NaN|undefined|Infinity")
        self.assertIsNone(r["pluie"])           # le sec ne sert jamais à deviner la pluie

    def test_ce_qui_est_donne_se_calcule_et_l_usure_reste_manquante(self):
        r = page(PREPA + """
        P.hyp = { tour: 86.2, conso: 2.45 }; E.prep.pneus.regle = { total: 28, voie_s: 41 };
        let K = calcul(P); R.tours = K.NT; R.voie = K.c.voie_s; R.trains = K.R[K.strat].tr; R.maxi = K.R[K.strat].maxi; R.html = pagePreparer(); R.sans = K.sansUsure;
        P.hyp.usure = 0.05; R.avec = calcul(P).sansUsure; R.duree = durees(P);
        console.log(JSON.stringify(R));""")
        self.assertGreater(r["tours"], 300)
        self.assertEqual((r["voie"], r["sans"], r["avec"]), (41, True, False))
        self.assertEqual(r["trains"], 7)        # sans usure connue : les trains répartis, jamais un seul pour toute la course
        self.assertLess(r["maxi"], 80)
        self.assertIn("Données manquantes : l'usure des pneus", r["html"])
        self.assertNotRegex(r["html"], "NaN|undefined|Infinity")
        self.assertTrue(r["duree"]["voie_s"][2])
        self.assertFalse(r["duree"]["pneus_s"][2])
        self.assertIn("Supposé, jamais mesuré : quatre pneus 12 s", r["html"])


class TestAssistant(unittest.TestCase):
    def test_une_valeur_ecrite_par_lui_change_l_ecran(self):
        for q, d in (("on a 28 pneus", {"total": 28}), ("j'ai sept trains", {"total": 28}), ("je tourne en 1:25,7", {"tour": 85.7}),
                     ("une minute vingt-cinq virgule sept", {"tour": 85.7}), ("3 h 30 au volant maximum", {"max": 3.5}),
                     ("2,45 % par tour sous la pluie", {"conso": 2.45, "piste": "pluie"})):
            a = assistant.separer("Noté.\nPLAN: " + json.dumps({"donnees": d}))[1]
            self.assertEqual(a, {"donnees": d}, q)
            self.assertTrue(assistant.dite(q, a), q)

    def test_une_valeur_devinee_est_seulement_proposee(self):
        for q, d in (("mets un temps au tour", {"tour": 90}), ("et si on consomme 2,6", {"conso": 2.6}), ("28 pneus, ça suffit ?", {"total": 28}),
                     ("oublie mon nombre de pneus", {"total": None}), ("on a 28 pneus", {"total": 28, "voie_s": 25})):
            self.assertTrue(assistant.valide({"donnees": d}), q)
            self.assertFalse(assistant.dite(q, {"donnees": d}), q)

    def test_illisible_ou_hors_bornes(self):
        for d in ({}, {"piste": "sec"}, {"total": 28.5}, {"total": True}, {"tour": 5}, {"essence": 3}, {"tour": 90, "piste": "neige"}):
            self.assertFalse(assistant.valide({"donnees": d}), d)

    def test_ou_il_peut_changer_quoi(self):
        d, p = {"donnees": {"total": 28}}, {"echange": [1, 2]}
        self.assertEqual([assistant.permis(x, d) for x in ("preparer", "direct", "revoir")], [True, True, False])
        self.assertEqual([assistant.permis(x, p) for x in ("preparer", "direct", "revoir")], [True, False, False])
        self.assertIn("donnees", assistant.contexte("preparer", None, "?", texte="x"))


class TestReglages(unittest.TestCase):
    def test_bornes(self):
        self.assertIsNone(stock_pneus.refuser({"total": 28, "voie_s": 41.5, "change_s": None, "hyp": {"tour": 86.2}}))
        for v in ({"total": 28.5}, {"total": 300}, {"voie_s": 1}, {"voie_s": "41"}, {"x": 1}, {"hyp": {"tour": 2}}, {"hyp": {"max": 3}}):
            self.assertTrue(stock_pneus.refuser(v), v)

    def test_la_valeur_donnee_passe_avant_la_supposee_mais_n_est_pas_archivee(self):
        s = SimpleNamespace(dernier={"session": {"circuit": "Essai", "longueur_circuit_m": 4000}, "joueur": {"_id": 1}}, voitures={}, acquis={}, carte=None,
                            chauffe_pneus=lambda: None)
        s.pneus_regles = {stock_pneus.identifiant("Essai", 4000): {"voie_s": 41, "pneus_s": 13, "froid_s": 2}}
        c, brut = plan_course.cout_arret(s), plan_course.cout_arret(s, avec_main=False)
        self.assertEqual((c["voie_s"], c["pneus_s"], c["froid_s"]), (41, 13, 2))
        self.assertEqual((brut["voie_s"], brut["froid_s"], brut["regle"]), (plan_course.VOIE_STANDS_DEFAUT_S, plan_course.PNEUS_FROIDS_S, {}))
        self.assertFalse(brut["voie_connue"])


class TestFausseCourse(unittest.TestCase):
    def test_un_ancien_reglage_repasse_sur_le_jeu(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "FICHIER", Path(d) / "config.ini"):
            self.assertEqual(config.charger()["telemetrie"]["source"], "lmu")
            config.FICHIER.write_text("[telemetrie]\nsource = simulation\n", encoding="utf-8")
            self.assertEqual(config.charger()["telemetrie"]["source"], "lmu")

    def test_les_anciennes_fausses_courses_ne_s_affichent_plus(self):
        with tempfile.TemporaryDirectory() as d:
            for n, faux in (("a", True), ("b", False)):
                (Path(d) / f"{n}.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(archive, "lire", side_effect=lambda c: {"simulation": c.stem == "a", "tours": [1]}):
                self.assertEqual([n for n, _ in archive.Archives(Path(d), simulees=False).toutes()], ["b"])
                self.assertEqual(len(archive.Archives(Path(d)).toutes()), 2)


if __name__ == "__main__":
    unittest.main()
