"""Les tableaux d'endurance : sessions gardées sur le disque, chiffres des pages, assistant, et ce que la page demande."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from ingenieur import preparation, assistant, config, fenetre, simulateur, tableau
from telemetrie.circuits import identifiant
from telemetrie import arret_precis, plan_course, usure, archive
from telemetrie.suivi import SuiviCourse


def net(x):
    """Ce que la page reçoit vraiment : du JSON strict, sans NaN."""
    return json.loads(json.dumps(x, allow_nan=False))


class TestPassages(unittest.TestCase):
    def test_un_passage_rate_se_deduit_des_voisins(self):
        self.assertEqual(archive._combler([0.0, 1.0, None, 3.0, 4.0]), [0.0, 1.0, 2.0, 3.0, 4.0])

    def test_la_ligne_ratee_se_prolonge(self):
        self.assertEqual(archive._combler([None, 11.0, 12.0, 13.0])[0], 10.0)

    def test_un_vrai_trou_rend_le_tour_inutilisable(self):
        self.assertIsNone(archive.passages([0.0, None, None, None, None, 5.0, 6.0]))
        self.assertIsNone(archive.passages(None))

    def test_temps_dans_un_virage(self):
        p = archive.passages([float(i) for i in range(201)])
        self.assertAlmostEqual(archive.temps_entre(p, 0.25, 0.5), 50.0, delta=0.1)


class CourseRoulee(unittest.TestCase):
    """Une vraie (fausse) course : 1 h 15 roulée en accéléré, avec un arrêt."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.dossier = Path(cls.temp.name)
        with mock.patch.object(simulateur, "DUREE_COURSE_S", 14400):
            cls.suivi = SuiviCourse(simulateur.SimulateurCourse(graine=3, debut_s=4500), dossier_historique=cls.dossier / "historique")
            cls.suivi.source.avance_rapide(cls.suivi._ingerer_simulation, pas=0.25)
        cls.archives = archive.Archives(cls.dossier / "courses").toutes()


class TestToursComparables(unittest.TestCase):
    """31 déc. 2026 : une sortie de piste triplait la pente d'usure, et un tour sous la pluie se comparait à un tour au sec."""

    def test_une_sortie_de_piste_ne_deplace_pas_la_droite(self):
        bruit = [0.2, -0.1, 0.1, -0.2, 0, 0.15, -0.15]
        g = [(a, 85 + 0.06 * a + bruit[a % 7]) for a in range(1, 20)]
        sale = [*g[:-1], (19, 95.7)]
        for x in (g, sale):
            p, gardes = usure.pente([x])
            self.assertAlmostEqual(p, 0.06, delta=0.02)
        self.assertFalse(gardes[0][-1])
        self.assertGreater(sum(gardes[0]), 15)

    @staticmethod
    def session(debut, temps, eau, marque=True):
        def c(n, s):
            return {"tour": n, "temps": s, "v": [100.0] * 400, **({"mouille": eau} if marque else {})}
        tours = [{"num": i + 1, "temps": s, "complet": True, "compose": "pluie" if eau else "medium", "humidite_piste_pct": 40 if eau else 0,
                  "age_pneus": i + 1, "relais": 1} for i, s in enumerate(temps)]
        m = min(range(len(temps) - 1), key=lambda i: temps[i])
        return {"debut": debut, "voiture": "Lamborghini", "tours": tours, "longueur_m": 4000, "circuit": "Indianapolis", "vitesses": {"1": c(m + 1, temps[m])},
                "comparaison": {"dernier": c(len(temps), temps[-1]), "meilleur": c(m + 1, temps[m]), "premier": {**c(3, min(temps) - 1), "nom": "Lexus #397", "place": 1}}}

    def test_la_pluie_ne_se_compare_qu_a_la_pluie(self):
        for marque in (True, False):       # les sessions d'avant la 0.13.4 ne disent pas la piste sur la courbe
            pluie, sec = self.session("2026-12-31 11:00", [93.9, 92.9, 93.6], True, marque), self.session("2026-12-30 16:00", [85.4, 85.1, 85.3], False, marque)
            r = tableau.comparer([pluie, sec])
            self.assertTrue(r["mouille"])
            self.assertEqual((r["meilleur"]["temps"], r["meilleur"]["date"]), (92.9, None))
            self.assertEqual([x["num"] for x in r["rivaux"]], ["397"])
            self.assertEqual(tableau.comparer([self.session("2026-12-31 15:00", [86.4, 86.1], False, marque), pluie, sec])["meilleur"]["temps"], 85.1)
            pluie["comparaison"]["meilleur"] = None
            pluie["vitesses"] = {}
            self.assertIsNone(tableau.comparer([pluie, sec])["meilleur"])

    def test_dix_meilleurs_tours_sec_et_pluie_a_part(self):
        sec, pluie = tableau.meilleurs_tours([self.session("2026-12-31 11:00", [93.9, 92.9], True), self.session("2026-12-30 16:00", [85 + i / 10 for i in range(14)], False)])
        self.assertEqual([x["s"] for x in sec], [round(85 + i / 10, 3) for i in range(10)])
        self.assertEqual([x["s"] for x in pluie], [92.9, 93.9])
        jaune = self.session("2026-12-31 11:00", [93.9, 92.9, 92.0], True)["tours"]      # son record, avec un drapeau jaune ailleurs, puis un tour invalidé
        jaune[1]["secteur_jaune"] = 1
        jaune[2]["invalide"] = True
        self.assertEqual([x["s"] for x in tableau.tops(jaune)[1]], [92.9, 93.9])

    def test_l_ingenieur_ne_vise_pas_un_tour_au_sec_sous_la_pluie(self):
        s = SuiviCourse(None)
        s.tours_joueur = [{"num": n, "temps": t, "propre": True, "relais": 1, "compose": c, "humidite_piste_pct": e}
                          for n, (t, c, e) in enumerate([(85.1, "medium", 0), (85.4, "medium", 0), (90.2, "pluie", 30), (90.0, "pluie", 40)])]
        self.assertEqual([t["temps"] for t in s._propres()], [90.2, 90.0])
        x = s._meilleur_ailleurs(85.1)
        self.assertEqual(x, {"mouille": False, "comparable": 90.0})
        from ingenieur import contexte
        self.assertIn("à ne pas comparer", contexte._meilleur({"meilleur": 85.1, "meilleur_ailleurs": x}))


class TestTableaux(CourseRoulee):
    def test_la_session_est_gardee_sur_le_disque(self):
        self.assertEqual(len(self.archives), 1)
        c = self.archives[0][1]
        self.assertGreater(len(c["tours"]), 15)
        self.assertEqual(len(c["trace"]), 400)
        self.assertTrue(c["simulation"])
        self.assertFalse(list((self.dossier / "courses").glob("*.tmp")))

    def test_une_seule_pente_d_usure_pour_l_ecran_le_plan_et_l_ia(self):
        d, a = net(tableau.direct(self.suivi)), self.suivi.analyse()["strategie_avancee"]
        pente = d["age_pneus"]["pente"]
        self.assertEqual(d["age_pneus"]["source"], "course")
        self.assertGreater(pente, 0)
        self.assertAlmostEqual(pente, a["degradation"]["s_par_tour"], places=2)
        self.assertAlmostEqual(pente, a["plan"]["degradation_s_par_tour"], places=2)
        # les points affichés sont posés autour de la droite
        points = [p for g in d["age_pneus"]["g"] for p in g]
        self.assertEqual(len(points), d["age_pneus"]["tours"])
        ecarts = [t - d["age_pneus"]["k"] * (c or 0) - pente * a for a, t, c in points]
        self.assertLess(max(ecarts) - min(ecarts), 2.5)

    def test_une_fiche_par_voiture_et_l_equipe_dans_l_ordre_du_planning(self):
        d = net(tableau.direct(self.suivi, {"pil": ["Zoé", "Max"], "blocs": [[0, 0, 2], [1, 2, 4]], "T": 4}))
        self.assertEqual(d["pil"][:2], ["Zoé", "Max"])
        self.assertTrue(d["moi"])
        for v in d["classement"]:
            self.assertIn("pi", v["inf"])

    def test_dernier_tour_compare_tout_seul(self):
        c = self.archives[0][1]
        r = net(tableau.comparer([c]))
        self.assertTrue(r["dernier"]["v"] and r["meilleur"]["v"] and len(r["rivaux"]) > 1 and all(x["v"] and x["num"] for x in r["rivaux"]))
        self.assertNotEqual(r["dernier"]["tour"], r["meilleur"]["tour"])
        plus_vite = {**c, "debut": "2020-01-01T10:00:00", "vitesses": {"1": {**r["meilleur"], "temps": 100.0}}}
        self.assertEqual(tableau.comparer([c, plus_vite])["meilleur"]["date"], plus_vite["debut"])
        autre = {**plus_vite, "voiture": "Oreca 07 #1"}
        self.assertIsNone(tableau.comparer([c, autre])["meilleur"]["date"])
        self.assertIsNone(tableau.comparer([]))

    def test_essais_ecarts_au_chrono_et_relais_jusqu_a_la_panne(self):
        s = self.suivi.dernier["session"]
        with mock.patch.dict(s, est_course=False):
            d = tableau.direct(self.suivi)
        moi = next(v for v in d["classement"] if v["moi"])
        autres = [v for v in d["classement"] if v["m"] and not v["moi"]]
        self.assertTrue(autres)
        for v in autres:
            self.assertIsNone(v["g"])
            self.assertAlmostEqual(v["c"], v["m"] - moi["m"], places=2)
        self.assertEqual(d["devant"][3], d["classement"][d["classement"].index(moi) - 1]["c"])
        if d["carburant"]["autonomie"] > 1:
            self.assertGreater(d["blocs"][-1]["b"], d["ecoule_h"])
        self.assertEqual([b["etat"] for b in d["blocs"]].count("prévu"), 0)

    def test_un_fichier_abime_est_ignore(self):
        d = self.dossier / "abime"
        d.mkdir()
        (d / "x.json").write_text("{pas du json", encoding="utf-8")
        self.assertEqual(archive.Archives(d).toutes(), [])

    def test_revoir(self):
        r = net(tableau.revoir(self.archives[0][1]))
        self.assertEqual(sum(p["n"] for p in r["pilotes"]), len(r["tours"]))
        self.assertTrue(r["arrets"])
        for p in r["pertes"]:
            self.assertGreater(p["s"], 0)
            jaunes = [t["num"] for t in self.archives[0][1]["tours"] if t.get("jaune")]
            self.assertNotIn(p["n"], jaunes)   # un drapeau jaune n'est pas une erreur du pilote

    def test_direct(self):
        d = net(tableau.direct(self.suivi))
        moi = [v for v in d["classement"] if v["moi"]]
        self.assertEqual(len(moi), 1)
        self.assertEqual(moi[0]["p"], d["position"])
        self.assertEqual([b["etat"] for b in d["blocs"]].count("en piste"), 1)

    def test_direct_suit_le_planning_de_l_equipe(self):
        plan = {"circuit": "le_mans", "T": 4, "pil": ["Léo", "Zoé"], "blocs": [[0, 0, 2], [1, 2, 4]]}
        d = tableau.direct(self.suivi, plan)
        self.assertIn("Zoé", d["pil"])

    def test_le_nom_complet_du_jeu_retrouve_le_prenom_du_planning(self):
        equipe = {"pil": ["Zoé", "Léo", "Léo Martin"]}
        self.assertEqual(tableau.nom_equipe("ZOE Durand", equipe), "Zoé")
        self.assertEqual(tableau.nom_equipe("Léo Martin", equipe), "Léo Martin")   # deux possibles : on ne devine pas
        self.assertEqual(tableau.nom_equipe("Léonard", equipe), "Léonard")
        jeu = self.suivi.dernier["joueur"]["pilote"]
        plan = {"circuit": "le_mans", "T": 4, "pil": [jeu.split()[0], "Zoé"], "blocs": [[0, 0, 2], [1, 2, 4]]}
        d = tableau.direct(self.suivi, plan)
        self.assertEqual(len(d["pil"]), 2)
        self.assertEqual(d["equipe"], {"T": 4, "inconnu": False})

    def test_sous_la_pluie_les_tours_servent_quand_meme_de_reference(self):
        def tour(n, temps, pluie):
            return {"num": n, "temps": temps, "complet": True, "pluie": pluie}
        with mock.patch.object(tableau, "etiquette", lambda t: "Pluie" if t["pluie"] else ""):
            mouilles = [tour(1, 230, True), tour(2, 231, True)]
            self.assertEqual(tableau._bons(mouilles), mouilles)
            self.assertEqual([t["num"] for t in tableau._bons([*mouilles, tour(3, 210, False)])], [3])

    def test_chaque_arret_dit_ce_que_changer_les_pneus_rapporte(self):
        arrets = tableau.direct(self.suivi)["plan"]["arrets"]
        self.assertTrue(arrets)
        for a in arrets:   # le plan ne peut pas conseiller des pneus neufs qui font perdre du temps
            self.assertEqual(a["pneus"], a["pneus_ecart_s"] <= 0, a)

    def test_la_phrase_a_dire_suit_la_meteo(self):
        plan = {"arrets": [{"dans_tours": 3, "tour": 9, "pneus": True, "plein": True}]}
        self.assertIn("pneus neufs", tableau._a_dire(plan, {}, None, None)[0])
        self.assertIn("pneus pluie", tableau._a_dire(plan, {}, None, None, "pneus pluie")[0])

    def test_pluriels_du_journal(self):
        self.assertEqual(tableau._pluriel("Gagne 1 place(s), 5 point(s)."), "Gagne 1 place, 5 points.")

    def test_heure_du_jeu_acceleree_ignoree(self):
        def heure(texte, et):
            self.suivi.dernier = {**avant, "session": {**avant["session"], "heure_du_jour": texte, "temps_ecoule_s": et}}
            return self.suivi.heure_fiable()
        avant, depart = self.suivi.dernier, self.suivi._heure_depart
        try:
            self.suivi._heure_depart = None
            self.assertEqual(heure("14:00", 0), "14:00")
            self.assertEqual(heure("14:30", 1800), "14:30")
            self.assertIsNone(heure("16:00", 1800))   # la journée passe quatre fois plus vite
        finally:
            self.suivi.dernier, self.suivi._heure_depart = avant, depart

    def test_preparer(self):
        p = net(tableau.preparer(self.archives, "le_mans"))
        self.assertTrue(p["essais"])
        self.assertTrue(all(len(x) == 3 for e in p["essais"] for x in e["l"]))
        self.assertEqual(p["essais"][0]["plein"], 100)

    def test_preparer_sans_aucun_essai(self):
        p = net(tableau.preparer([], "le_mans"))
        self.assertEqual(p["essais"], [])
        self.assertEqual(p["cout"]["arrets_mesures"], 0)   # la page écrit « estimée »


class TestAssistant(unittest.TestCase):
    def test_proposition_separee_du_texte(self):
        t, a = assistant.separer('Échange-les.\nPLAN: {"echange": [1, 2]}')
        self.assertEqual((t, a), ("Échange-les.", {"echange": [1, 2]}))

    def test_proposition_absurde_ignoree(self):
        for x in ('{"arrets": 8}', '{"strategie": 4}', '{"trains": 5}', '{"relais": [["Léo", 2.5], ["Tom", 1.5]]}'):
            self.assertEqual(assistant.separer("Je le change.\nPLAN: " + x)[1], json.loads(x))
        for x in ('{"arrets": -1}', '{"strategie": 9}', '{"trains": 0}', '{"relais": [["Léo"]]}', '{"echange": ["a", 2]}', '{"hypothese": {"tour": -5}}', '{"effacer": true}', "n'importe quoi"):
            self.assertIsNone(assistant.separer("Oui.\nPLAN: " + x)[1], x)

    def test_sans_proposition(self):
        self.assertEqual(assistant.separer("Tout va bien."), ("Tout va bien.", None))


class TestContexte(CourseRoulee):
    """L'assistant reçoit ce que la page affiche."""

    def test_direct_recoit_aussi_la_page(self):
        c = assistant.contexte("direct", self.suivi, "On s'arrête quand ?", texte="Zoé monte à 16 h 10")
        self.assertIn("Zoé monte à 16 h 10", c)
        self.assertGreater(len(c), 2000)

    def test_la_preparation_voit_aussi_la_piste(self):
        c = assistant.contexte("preparer", self.suivi, "Je tiens combien de tours ?", texte="Course : 8 heures")
        self.assertIn("Course : 8 heures", c)
        self.assertIn("EN PISTE EN CE MOMENT", c)
        self.assertNotIn("EN PISTE", assistant.contexte("preparer", None, "?", texte="Course : 8 heures"))

    def test_l_ingenieur_connait_la_course_preparee_pendant_les_essais(self):
        s = self.suivi.dernier["session"]
        ici = identifiant(s["circuit"], s.get("longueur_circuit_m"))
        dit = lambda q: preparation.tableau(self.suivi, q)
        with mock.patch.object(self.suivi, "preparation", (ici, "Calcul : 303 tours, 9 arrêts"), create=True):
            self.assertNotIn("303 tours", dit("On fait combien d'arrêts en course ?"))      # course en cours : la stratégie en direct
            with mock.patch.dict(s, est_course=False):
                self.assertIn("303 tours", dit("On fait combien d'arrêts en course ?"))
                self.assertIn("303 tours", preparation.hors_piste("C'est quoi le plan pour les 8 heures ?", suivi=self.suivi))
                self.assertNotIn("303 tours", dit("Qui est derrière ?"))
                with mock.patch.object(self.suivi, "preparation", ("autre", "Calcul : 303 tours")):
                    self.assertNotIn("303 tours", dit("On fait combien d'arrêts en course ?"))

    def test_prochain_arret_sans_train_neuf_chronometre(self):
        with mock.patch.object(self.suivi, "chauffe_pneus", return_value={}):
            self.suivi._memo.pop("fiche_arret", None)
            f = plan_course.fiche_arret(self.suivi)
            self.suivi._memo.pop("fiche_arret", None)
        self.assertGreater(f["froid"]["cout_s"], 0)      # vide, la page Direct ne s'affichait plus
        self.assertTrue(arret_precis.lignes(f))

    def test_une_qualification_ne_dit_rien_de_l_usure(self):
        nom, c = self.archives[0]
        cle = tableau.cle_session(c)
        avant = tableau.preparer([(nom, c)], cle)
        vite = {**c, "type": "qualification 1", "tours": [{**t, "temps": t["temps"] and t["temps"] - 3 + 0.3 * t["num"]} for t in c["tours"]]}
        apres = tableau.preparer([("q", vite), (nom, c)], cle)
        self.assertTrue(apres["essais"][0]["qualif"] and not avant["essais"][0]["qualif"])
        self.assertEqual(apres["usure"], avant["usure"])
        self.assertIsNone(tableau.preparer([("q", vite)], cle)["usure"]["pente"])

    def test_revoir_donne_les_prenoms(self):
        r = tableau.revoir(self.archives[0][1])
        relais = json.loads(assistant.resume_revoir(r))["relais"]
        self.assertEqual(relais[0]["pilote"], r["pil"][r["relais"][0]["d"]])


class TestPagesDansLaFenetre(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        neuf = Path(dossier.name) / "jamais_cree"   # premier lancement : le dossier des réglages n'existe pas encore
        for nom, valeur in (("FICHIER", neuf / "config.ini"), ("dossier", lambda: neuf)):
            correctif = mock.patch.object(config, nom, valeur)
            correctif.start()
            self.addCleanup(correctif.stop)
        self.pont = fenetre.Pont("test", mock.Mock())

    def test_sans_aucune_donnee(self):
        self.assertEqual(self.pont.sessions(), [])
        self.assertIsNone(self.pont.direct())
        self.assertIsNone(self.pont.relief())
        self.assertIsNone(self.pont.revoir("inconnue"))
        self.assertGreater(len(self.pont.circuits()), 5)

    def test_les_plannings_survivent(self):
        p = [{"id": "p1", "circuit": "le_mans", "T": 6, "pil": ["Zoé"], "blocs": [[0, 0, 6]]}]
        self.pont.enregistrer_plans(p)
        self.assertEqual(fenetre.Pont("test", mock.Mock()).plans(), p)

    def test_les_dashboards_crees_survivent(self):
        t = {"Relais": {"x": 0, "y": 0, "w": 12, "h": 10}, "Préparation : Pilotes": {"x": 12, "y": 0, "w": 12, "h": 10}}
        self.assertIsNone(self.pont.enregistrer_dashboards([{"id": "d1", "nom": "Muret", "page": "direct"}, {"id": "d2", "nom": "Vide", "page": "revoir"}]))
        self.assertIsNone(self.pont.enregistrer_disposition("d1", t))
        autre = fenetre.Pont("test", mock.Mock())
        self.assertEqual([d["nom"] for d in autre.dashboards()], ["Muret", "Vide"])
        self.assertEqual(autre.dispositions(), {"d1": t, "d2": {}})
        for faux in ([{"id": "../x", "nom": "a", "page": "direct"}], [{"id": "d3", "nom": "", "page": "direct"}], [{"id": "d3", "nom": "a", "page": "course"}], {}):
            self.assertTrue(self.pont.enregistrer_dashboards(faux))
        self.pont.enregistrer_dashboards([])       # supprimé : ses tuiles ne reviennent pas
        self.assertEqual(autre.dispositions(), {})

    def test_les_tuiles_deplacees_survivent(self):
        t = {"Météo": {"x": 0, "y": 0, "w": 8, "h": 10}, "Journal": {"x": 8, "y": 0, "w": 8, "h": 10, "off": True}}
        self.assertIsNone(self.pont.enregistrer_disposition("direct", t))
        self.assertEqual(fenetre.Pont("test", mock.Mock()).dispositions(), {"direct": t})
        for faux in ({"Météo": {"x": 20, "y": 0, "w": 8, "h": 10}}, {"Météo": {"x": 0}}, [], "x"):
            self.assertTrue(self.pont.enregistrer_disposition("direct", faux))
        self.assertTrue(self.pont.enregistrer_disposition("inconnue", t))
        self.pont.enregistrer_disposition("direct", None)   # disposition d'origine
        self.assertEqual(self.pont.dispositions(), {})
        (config.dossier() / "tuiles.json").write_text('{"direct": {"Météo": 3}}', encoding="utf-8")
        self.assertEqual(self.pont.dispositions(), {})

    def attendre_reponse(self):
        for _ in range(200):
            d = self.pont.etat()["demande"]
            if d and d["fini"]:
                return d
            time.sleep(0.01)
        self.fail("pas de réponse")

    def test_question_a_l_assistant(self):
        ia = mock.Mock()
        ia.repondre.return_value = 'Oui.\nPLAN: {"echange": [1, 2]}'
        with mock.patch.object(self.pont, "_ia", return_value=ia):
            self.assertIsNotNone(self.pont.demander("preparer", "On échange ?", "Relais : 1. Zoé"))
            d = self.attendre_reponse()
        self.assertEqual((d["texte"], d["action"], d["erreur"]), ("Oui.", {"echange": [1, 2]}, False))
        self.assertIn("Zoé", ia.repondre.call_args[0][1])
        self.assertIsNone(self.pont.demander("inconnue", "x"))
        self.assertIsNone(self.pont.demander("preparer", "  "))

    def test_ia_en_panne(self):
        with mock.patch.object(self.pont, "_ia", side_effect=RuntimeError("Claude n'est pas connecté.")), mock.patch("traceback.print_exc"):
            self.pont.demander("revoir", "Où a-t-on perdu ?")
            d = self.attendre_reponse()
        self.assertTrue(d["erreur"])
        self.assertIn("connecté", d["texte"])


if __name__ == "__main__":
    unittest.main()
