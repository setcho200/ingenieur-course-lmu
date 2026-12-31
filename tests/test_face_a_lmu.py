"""Nos lectures face aux fichiers que LMU écrit lui-même : résultats officiels et télémétrie enregistrée."""

import tempfile
import unittest
from pathlib import Path

import duckdb

from ingenieur import affichage, contre_jeu, telemetrie_jeu
from telemetrie import ecarts
from telemetrie.suivi import SuiviCourse
from tests.test_dossier import AvecDossier, rouler

XML = """<?xml version="1.0"?><rFactorXML><RaceResults><TrackCourse>Indy</TrackCourse><TrackLength>3905.0</TrackLength>
<Practice1><DateTime>1</DateTime><TimeString>2026/12/30 13:27:17</TimeString>
<Driver><Name>Autre</Name><isPlayer>0</isPlayer><Lap num="2" s1="1">99.0</Lap></Driver>
<Driver><Name>Moi</Name><isPlayer>1</isPlayer>
<Lap num="2" p="7" s1="29.149" s2="32.472" s3="24.943" topspeed="259.56" fuel="0.478" ve="0.482" twfl="0.988" twfr="0.992" twrl="0.988" twrr="0.988">86.5646</Lap>
</Driver></Practice1></RaceResults></rFactorXML>"""


def session(**plus):
    return {"debut": "2026-12-30 13:27:19", "circuit": "Indy", "type": "essais 1", "est_course": False, "longueur_m": 3905.0,
            "capacite_l": 120.0, "tours": [{"num": 2, "temps": 86.565, "secteurs": [29.149, 32.473, 24.943], "vmax": 260.0,
                                            "carbu_fin_l": 57.28, "ve_fin_pct": 48.28,
                                            "usure_restante": {"AVG": 98.7, "AVD": 99.0, "ARG": 98.8, "ARD": 98.8}}], **plus}


class Resultats(unittest.TestCase):
    def lire(self, nom="2026_12_30_13_47_55-90P1.xml"):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / nom
            f.write_text(XML, encoding="utf-8")
            (Path(d) / "casse.xml").write_text("<", encoding="utf-8")
            return contre_jeu.lire_resultats([f, Path(d) / "casse.xml"])

    def test_vraies_valeurs_du_premier_essai(self):
        r = contre_jeu.comparer(session(), self.lire())
        self.assertEqual(set(r), set(contre_jeu.MARGES) - {"Écarts avec les rivaux"})       # seulement en course
        self.assertEqual([m for m, x in r.items() if x["faux"]], [])

    def test_une_mauvaise_unite_se_voit(self):
        s = session()
        s["tours"][0]["ve_fin_pct"] = 0.4828
        self.assertEqual(contre_jeu.comparer(s, self.lire())["Énergie en fin de tour"]["faux"], [(2, 0.4828, 48.2)])
        self.assertIn("Tour 2, Énergie en fin de tour : nous 0,5, LMU 48,2", "\n".join(contre_jeu.en_francais([], [s], self.lire())))

    def test_jamais_le_fichier_d_une_autre_session(self):
        for s, nom in ((session(longueur_m=7004.0), "2026_12_30_13_47_55-90P1.xml"), (session(est_course=True), "2026_12_30_13_47_55-90P1.xml"),
                       (session(debut="2026-12-30 12:00:00"), "2026_12_30_13_47_55-90P1.xml"), (session(), "2026_12_30_13_20_00-90P1.xml")):
            self.assertIsNone(contre_jeu.comparer(s, self.lire(nom)))

    def test_en_ligne_tous_les_humains_sont_joueurs(self):
        """31 déc. 2026 : isPlayer valait 1 pour les 14 voitures, et mes tours étaient comparés à ceux d'une Hypercar."""
        r = {"voitures": [{"pilote": p, "numero": n, "joueur": True, "tours": []} for p, n in (("A", "12"), ("Moi", "397"), ("B", "397"))]}
        moi = {"id": 66, "voitures": {"66": {"nom": "Huracan #397"}}, "tours": [{"pilote": "Moi"}]}
        self.assertEqual(contre_jeu._moi(moi, r)["pilote"], "Moi")
        moi["tours"] = [{"pilote": "Coéquipier"}]
        self.assertIsNone(contre_jeu._moi(moi, r))                    # deux voitures 397 : on ne devine pas
        r["voitures"].pop()
        self.assertEqual(contre_jeu._moi(moi, r)["pilote"], "Moi")

    def test_ecarts_avec_les_rivaux(self):
        """Premier essai en course : 8,3 s annoncées au premier tour, 1,49 s d'après LMU."""
        def voiture(num, joueur, debut):
            return {"numero": num, "joueur": joueur, "tours": [
                {"num": 1, "debut_s": 107.0, "temps_s": None, "vitesse_max": None, "energie_pct": None, "carburant_pct": None,
                 "s1": None, "s2": None, "s3": None, "usure_pneus": None}, {"num": 2, "debut_s": debut}]}
        s = session(est_course=True, voitures={"0": {"nom": "Moi #397"}, "7": {"nom": "Corvette #81"}}, tours=[{"num": 1, "ecarts": {"7": 8.3}}])
        resultat = {"voitures": [voiture("397", True, 214.53), voiture("81", False, 216.02)]}
        (mesure, tour, nous, lmu), = contre_jeu._paires(s, resultat)
        self.assertEqual((mesure, tour, nous, round(lmu, 2)), ("Écarts avec les rivaux", 1, 8.3, 1.49))

    def test_previsions_face_a_la_pluie_recue(self):
        def photo(dans, pluie, risque, fini=False):
            return {"meteo": {"pluie_pct": pluie, "humidite_piste_max_pct": pluie * 2, "previsions": [
                {"moment": "de 20 à 40 %", "dans_s": dans, "en_cours": dans <= 0 and not fini, "fini": fini, "risque_pluie_pct": risque}]}}
        r, = contre_jeu.previsions_et_pluie([photo(900, 0, 10), photo(100, 0, 60), photo(-10, 5, 60), photo(-500, 30, 60), photo(-2000, 70, 60, True)])
        self.assertEqual(r, {"moment": "de 20 à 40 %", "prevu_debut": 10, "prevu_dernier": 60, "pluie": 30, "eau": 60})


def ecrire_lmu(fichier, t0, duree, vitesse="100 + 100 * sin(t / 9)", coeur=85.0, unite="C"):
    """Un petit fichier au format de LMU. vitesse : formule en SQL, t étant le temps de session."""
    fichier.parent.mkdir(parents=True, exist_ok=True)
    c = duckdb.connect(str(fichier))
    c.execute("create table channelsList(channelName varchar, frequency integer, unit varchar)")
    c.execute("create table eventsList(eventName varchar, unit varchar)")
    c.execute("create table metadata(key varchar, value varchar)")
    c.execute("insert into metadata values ('TrackName', 'Indy'), ('DriverName', 'Nom Secret')")
    for nom, f, u, formules in (("GPS Time", 100, "s", ["t"]), ("Ground Speed", 100, "km/h", [vitesse]),
                                ("TyresRubberTemp", 10, unite, [f"{coeur} + {k}" for k in range(4)]),
                                ("Track Temperature", 1, "C", ["40.5"])):
        c.execute("insert into channelsList values (?, ?, ?)", [nom, f, u])
        noms = ["value"] if len(formules) == 1 else [f"value{k + 1}" for k in range(4)]
        c.execute(f'create table "{nom}" as select ' + ", ".join(f"({x})::double as {n}" for x, n in zip(formules, noms))
                  + f" from (select {t0} + i / {f}.0 as t from range({int(duree * f)}) r(i))")
    c.execute("insert into eventsList values ('Minimum Path Wetness', '')")
    c.execute('create table "Minimum Path Wetness" as select * from (values (0.0::double, 0.0::double), (300.0, 0.12)) v(ts, value)')
    c.close()
    return fichier


def etat(t, vitesse, coeur=85.0):
    return {"session": {"temps_ecoule_s": t}, "joueur": {"vitesse_kmh": vitesse},
            "meteo": {"temp_piste_c": 40.6, "humidite_piste_min_pct": 12 if t >= 300 else 0},
            "pneus": {r: {"temp_surface_c": [60.0, 61.0, 62.0], "temp_interne_c": coeur + k} for k, r in enumerate(telemetrie_jeu.ROUES)}}


class TelemetrieDuJeu(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.f = Path(tmp.name) / "Indy_P_2026-12-30T12_27_17Z.duckdb"
        from math import sin
        self.etats = [etat(t, 100 + 100 * sin(t / 9)) for t in range(60, 560, 5)]

    def lire(self, etats=None):
        with telemetrie_jeu.Enregistrement(self.f) as enr:
            r = telemetrie_jeu.comparer(enr, etats or self.etats)
            return {x["nom"]: x for x in r} if r else None

    def test_meme_instant_meme_valeur(self):
        ecrire_lmu(self.f, 50.0, 600)
        r = self.lire()
        self.assertLess(r["Vitesse (km/h)"]["maxi"], 0.2)
        self.assertEqual((r["Pneus, cœur (°C)"]["ecart"], r["Pneus, cœur (°C)"]["n"] % 4), (0, 0))
        self.assertAlmostEqual(r["Piste (°C)"]["ecart"], 0.1)
        self.assertEqual(r["Eau sur la trajectoire, au plus sec (%)"]["maxi"], 0)
        self.assertIsNone(r["Air (°C)"]["canal"])

    def test_surface_prise_pour_le_coeur(self):
        ecrire_lmu(self.f, 50.0, 600, coeur=85.0 + 273.15, unite="K")
        r = self.lire([etat(e["session"]["temps_ecoule_s"], e["joueur"]["vitesse_kmh"], coeur=70.0) for e in self.etats])
        self.assertAlmostEqual(r["Pneus, cœur (°C)"]["ecart"], 15.0)

    def test_une_autre_session_n_est_pas_comparee(self):
        ecrire_lmu(self.f, 50.0, 600, vitesse="100 + 100 * cos(t / 7)")
        self.assertIsNone(self.lire())

    def test_csv_sans_nom_de_pilote(self):
        ecrire_lmu(self.f, 50.0, 600)
        lignes, joints = telemetrie_jeu.en_francais([self.f], {("Indy", "essais 1", "x"): self.etats})
        (nom, texte), = joints.items()
        self.assertEqual(nom, f"telemetrie_lmu/{self.f.stem}.csv")
        self.assertNotIn("Secret", texte)
        self.assertIn("TyresRubberTemp ARD (C)", texte)
        self.assertEqual(len(texte.splitlines()), 2 + 121)
        self.assertIn("| Pneus, cœur (°C) | TyresRubberTemp |", "\n".join(lignes))

    def test_fichier_illisible_signale(self):
        self.f.write_bytes(b"pas un fichier duckdb")
        lignes, joints = telemetrie_jeu.en_francais([self.f], {})
        self.assertEqual(joints, {})
        self.assertIn("Pas lisible", lignes[-1])
        self.assertIn("Automatically Record", telemetrie_jeu.en_francais([], {})[0][-1])


class Dossier(AvecDossier):
    def test_la_telemetrie_de_lmu_est_dans_le_dossier_sauf_en_roulant(self):
        _, _, livre = rouler(self.reglages, 0.3)
        livre.fermer()
        resultats = self.racine / "UserData" / "Log" / "Results"
        resultats.mkdir(parents=True)
        (self.reglages / "config.ini").write_text(f"[memoire]\ndossier_resultats = {resultats}\n", encoding="utf-8")
        ecrire_lmu(self.racine / "UserData" / "Telemetry" / "Indy_P.duckdb", 50.0, 600)
        _, f = self.preparer()
        self.assertIn("telemetrie_lmu/Indy_P.csv", f)
        self.assertIn("## La télémétrie enregistrée par LMU", f["bilan.md"].decode())
        self.assertIn("## Nos lectures face à LMU", f["bilan.md"].decode())
        _, f = self.preparer(en_course=True)
        self.assertNotIn("telemetrie_lmu/Indy_P.csv", f)


class Ecarts(unittest.TestCase):
    """Deux voitures à 5 s l'une de l'autre, sur un circuit où l'on va lentement avant la ligne."""

    @staticmethod
    def progres(t):
        """Un tour en 100 s : le dernier dixième du circuit prend 40 s."""
        tours, r = divmod(t, 100)
        return tours + (0.9 * r / 60 if r < 60 else 0.9 + 0.1 * (r - 60) / 40)

    def lignes(self, t):
        res = []
        for i, retard, dernier in ((0, 0, 100.0), (1, 5, 114.0)):
            p = self.progres(max(0, t - retard))
            res.append({"_id": i, "est_joueur": i == 0, "tours": int(p), "distance_tour_m": p % 1 * 4000, "dernier_tour_s": dernier if p >= 1 else None,
                        "temps_dans_tour_s": max(0, t - retard) % 100, "ecart_leader_s": 0.0})
        return res

    def test_toujours_cinq_secondes(self):
        passages, faux = ecarts.Passages(), []
        for k in range(50, 2000):
            l = self.lignes(k / 5)
            ecarts.recaler(l, 4000.0, passages, k / 5)
            faux += [(k / 5, v) for v in (l[1]["ecart_joueur_s"], l[1]["ecart_leader_s"], l[1]["ecart_devant_s"], ecarts.ecart(l[0], l[1])[0],
                                          -ecarts.ecart(l[1], l[0])[0]) if k > 80 and abs(v - 5) > 0.3]
        self.assertEqual(faux, [])

    def test_sans_passages_le_dernier_tour_est_celui_de_devant(self):
        l = self.lignes(301.0)
        ecarts.recaler(l, 4000.0)
        self.assertAlmostEqual(ecarts.ecart(l[0], l[1])[0], 5.0)       # et pas 19 : 5 + les 14 s de son tour plus lent

    def test_voiture_replacee_et_nouvelle_session(self):
        p = ecarts.Passages()
        for k in range(100):
            p.noter([{"_id": 1, "progres_tours": 1 + k / 100}], k)
        self.assertAlmostEqual(p.depuis({"_id": 1}, 1.5), 49.0)
        p.noter([{"_id": 1, "progres_tours": 2.5}], 100)                # un saut : les passages d'avant ne valent plus rien
        self.assertIsNone(p.depuis({"_id": 1}, 1.5))
        p.noter([{"_id": 1, "progres_tours": 0.1}], 0)
        self.assertEqual(p.depuis({"_id": 1}, 0.1), 0)


class TuilePneus(unittest.TestCase):
    def test_la_temperature_du_coeur_est_verifiee(self):
        """Le pilote voyait 60 °C, LMU affichait 75 : l'écran montrait la surface."""
        def ecran(avant_gauche):
            pneus = "".join(f"\n{n}\n95 %25,1 psi\n{v} °C, frein 500" for n, v in (("Avant gauche", avant_gauche), ("Avant droit", 75), ("Arrière gauche", 84), ("Arrière droit", 80)))
            return {"genre": "affiche", "quand": "x", "tuiles": {"Pneus": "Pneus\n5 tours, medium" + pneus}, "lu": {
                "position": 1, "tour": 1, "dernier": None, "meilleur": None, "energie_pct": 1, "essence_l": 1, "piste_c": 1, "course": False,
                "gomme_pct": [95] * 4, "coeur_c": [75.2, 75.0, 84.1, 79.9], "voitures": []}}
        self.assertEqual(affichage.verifier([ecran(75)])["Température des pneus"], {"n": 4, "faux": []})
        self.assertEqual(affichage.verifier([ecran(60)])["Température des pneus"]["faux"], [{"quand": "x", "affiche": 60.0, "jeu": 75.2}])


class Meteo(unittest.TestCase):
    def test_la_meteo_du_chargement_ne_fait_pas_de_tendance(self):
        """Vu le 30 décembre : piste à 20 °C pendant le chargement, puis 40,6 : l'appli annonçait + 20,6 °C en 10 min."""
        s = SuiviCourse(None)
        for et, piste in [(0.0, 20.0)] + [(float(t), 40.6) for t in range(5, 700, 30)]:
            s.ingerer({"connecte": True, "session": {"type": "essais 1", "circuit": "Indy", "temps_ecoule_s": et, "temps_restant_s": 9000},
                       "meteo": {"temp_piste_c": piste, "pluie_pct": 0, "humidite_piste_moy_pct": 0}, "classement": []})
        self.assertEqual(s.analyse_meteo().get("tendance_temp_piste_10min"), 0)


if __name__ == "__main__":
    unittest.main()
