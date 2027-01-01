"""Le planning des relais et le tableau « À chaque arrêt » sortent du même calcul : mêmes tours, mêmes heures."""
import json
import subprocess
import unittest
from pathlib import Path

FENETRE = Path(__file__).parents[1] / "fenetre"
ESSAI = """
const fs = require('fs'), vm = require('vm'), el = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => '' : el()), apply: () => el(), set: () => true });
const c = vm.createContext({ console, document: el(), window: {}, addEventListener() {}, requestAnimationFrame() {}, innerWidth: 1 });
vm.runInContext(['outils', 'endurance', 'pneus', 'arret', 'relais'].map((f) => fs.readFileSync(process.argv[1] + '/' + f + '.js', 'utf8').replace("'use strict';", '')).join('\\n') + `
{
  const durees = { energie_s: 0.4, essence_fixe: 2, essence_s: 0.294, marge: 0.3, reserve: 0.5, ratio: 1.18, carrosserie: 30, suspension: 15 };
  E.prep = { circuit: 'x', essais: [], essais_pluie: [], durees, cout: { voie_s: 39, pneus_s: 12, fixe_s: 0.7, plein_s: 40, arrets_mesures: 0 }, chauffe: {}, froid_defaut: 1.5, pneus: { jeu: null, regle: null }, usure: null, usure_pluie: null };
  const R = [];
  for (const T of [1, 2, 6, 8, 24]) for (const conso of [1.9, 2.44, 3.3]) for (const coupes of [[], [0.5], [0.21, 0.42, 0.6, 0.8], [0.07, 0.5, 0.93]]) for (const total of [null, 26]) {
    E.prep.pneus.regle = { total }; const B = [0, ...coupes, 1], P = { circuit: 'x', T, h0: 12, pil: ['A', 'B', 'C'], strat: 0, hyp: { tour: 85.7, conso, usure: 0.078 }, blocs: coupes.concat(1).map((_, i) => [i % 3, T * B[i], T * B[i + 1]]) };
    E.plans = [P]; E.i = 0; const K = calcul(P), Q = JSON.parse(JSON.stringify(P)), { m } = meilleurCale(P, K), cale = calerPleins(Q), V = calcul(Q);
    R.push({ T, NT: K.NT, aut: K.aut, L: K.F.map((f) => f.L), blocs: K.blocs, arrets: K.A.map((a) => [a.tour, a.h, a.change, a.e0]), voulu: P.blocs, promis: m && [m.K.A.length, m.gain], cale: cale !== false && [V.A.length, (V.course - K.course) * V.moyen], fin: K.R[K.strat].fin / 3600, moyen: K.moyen / 3600 });
  }
  console.log(JSON.stringify(R));
}`, c);
"""


class MemeCalcul(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "-e", ESSAI, str(FENETRE)], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr[-2000:]
        cls.cas = json.loads(r.stdout)

    def test_chaque_changement_de_pilote_tombe_sur_un_arret(self):
        self.assertEqual(len(self.cas), 120)
        for c in self.cas:
            heures = {a[0]: a[1] for a in c["arrets"]}
            for avant, apres in zip(c["blocs"], c["blocs"][1:]):
                self.assertEqual(avant["z"], apres["de"])
                self.assertAlmostEqual(avant["b"], apres["a"], 6)
                self.assertAlmostEqual(apres["a"], heures[apres["de"]], 6)
            self.assertEqual((c["blocs"][0]["a"], c["blocs"][-1]["b"]), (0, c["T"]))

    def test_heures_reelles(self):
        for c in self.cas:
            self.assertEqual([a[1] for a in c["arrets"]], sorted(a[1] for a in c["arrets"]))
            # le temps s'arrête pendant le dernier tour compté (à un tour près, le nombre de tours étant entier)
            self.assertLess(abs(c["fin"] - c["T"]), 2 * c["moyen"])
            for b, v in zip(c["blocs"], c["voulu"]):       # l'heure voulue est respectée à un tour et un arrêt près
                self.assertLess(abs(b["a"] - v[1]), 3 * c["moyen"])

    def test_un_tour_de_trop_ne_coute_pas_un_arret(self):
        source = (FENETRE / "endurance.js").read_text(encoding="utf-8")
        code = source[source.index("function ajuste("):source.index("function calcul(")]
        r = subprocess.run(["node", "-e", code + "console.log(JSON.stringify([ajuste([82, 122, 203, 244, 327], 41), ajuste([83, 165], 41), ajuste([41, 84], 41)]))"],
                           capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(r.stdout), [[82, 122, 204, 245, 327], [83, 165], [41, 84]])

    def test_jamais_plus_qu_un_plein(self):
        for c in self.cas:
            self.assertEqual(sum(c["L"]), c["NT"])
            self.assertLessEqual(max(c["L"]), c["aut"])
            self.assertTrue(all(a[3] > 0 for a in c["arrets"]))

    def test_le_bouton_tient_sa_promesse(self):
        self.assertTrue(any(c["promis"] for c in self.cas))
        for c in self.cas:
            self.assertEqual(bool(c["promis"]), bool(c["cale"]))
            if c["promis"]:
                self.assertEqual(c["promis"][0], c["cale"][0])
                self.assertAlmostEqual(c["promis"][1], c["cale"][1], 3)
                self.assertGreater(c["cale"][1], -15 if c["promis"][0] < len(c["arrets"]) else 30)


if __name__ == "__main__":
    unittest.main()
