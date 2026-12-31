"""L'équipe en ligne, sans réseau : un faux service en mémoire relie plusieurs PC. Les vraies règles d'accès de
service/supabase.sql se vérifient sur un vrai Supabase, pas ici."""

import json
import re
import sqlite3
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import edition
from ingenieur import config, dossier, equipe, fenetre, rapport, reprise, tableau
from ingenieur.equipe import CerveauEquipe, Equipe
from ingenieur.service import ErreurService, Service, compresser, decompresser

RACINE = Path(__file__).resolve().parent.parent


def attendre(condition, quoi="", delai=8):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        r = condition()
        if r:
            return r
        time.sleep(0.01)
    raise AssertionError(f"jamais arrivé : {quoi}")


class FauxNuage:
    """Une seule salle « s1 », ses membres, ses documents, ses questions, et le canal qui relie les PC."""

    def __init__(self, membres, central):
        self.membres = [{"utilisateur": m, "nom": m.title()} for m in membres]
        self.partis = []
        self.salle = {"id": "s1", "nom": "Essai", "code": "ABCDE12345", "central": central, "mode_ia": "valide"}
        self.documents, self.questions, self.canaux, self.coupe = {}, [], [], False


class FauxService(Service):
    def __init__(self, nuage, moi):
        self.nuage, self.moi, self.garder = nuage, moi, lambda s: None
        self.session = {"id": moi, "nom": moi.title(), "refresh_token": "jeton-secret"}

    def fermer(self):
        pass

    def _verifier(self):
        if self.nuage.coupe:
            raise ErreurService("Pas de réseau.", reseau=True)

    def lire(self, table, **f):
        self._verifier()
        n = self.nuage
        if table == "documents":
            return [{"cle": c, "par": None, **d} for c, d in n.documents.items()]
        return json.loads(json.dumps({"salles": [n.salle], "membres": n.membres, "questions": n.questions[::-1]}[table]))

    def appeler(self, fonction, **p):
        self._verifier()
        n = self.nuage
        if fonction == "ecrire_document":
            d = n.documents.get(p["cle"], {"contenu": None, "version": 0})
            ecrit = p.get("version") in (None, d["version"])
            if ecrit:
                d = n.documents[p["cle"]] = {"contenu": p["contenu"], "version": d["version"] + 1}
            return [{"ecrit": ecrit, **d}]
        if fonction == "poser_question":
            n.questions.append({"id": len(n.questions) + 1, "de": self.moi, "nom": self.moi.title(), "texte": p["texte"],
                                "donnees": p.get("donnees"), "reponse": p.get("reponse"), "posee_le": "2026-12-28T20:00:00Z",
                                "etat": "repondue" if p.get("reponse") else "attente"})
            return len(n.questions)
        if fonction == "traiter_question":
            n.questions[p["id"] - 1].update(etat=p["etat"], reponse=p.get("reponse"))
            return True
        if fonction == "quitter_salle":
            n.partis.append(self.moi)
            return None
        raise AssertionError(fonction)


class FauxCanal:
    def __init__(self, service, salle):
        service._verifier()
        self.nuage, self.file = service.nuage, []
        self.nuage.canaux.append(self)

    def diffuser(self, evenement, contenu):
        for c in self.nuage.canaux:
            if c is not self:
                c.file.append((evenement, json.loads(json.dumps(contenu))))

    def ecouter(self, delai):
        if self.nuage.coupe:
            raise ErreurService("Coupé.", reseau=True)
        if self.file:
            return self.file.pop(0)
        time.sleep(0.005)
        return None

    def entretenir(self, service):
        pass

    def fermer(self):
        if self in self.nuage.canaux:
            self.nuage.canaux.remove(self)


class AvecEquipe(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dossier = Path(tmp.name)
        for nom, v in (("Canal", FauxCanal), ("ENVOI_S", 0.03), ("VIEUX_S", 0.4)):
            p = mock.patch.object(equipe, nom, v)
            p.start()
            self.addCleanup(p.stop)
        self.nuage = FauxNuage(["leo", "zoe", "tom"], "leo")
        self.volant, self.acceptees = {}, []

    def pc(self, nom):
        e = Equipe(self.dossier / f"{nom}.json", "http://x", "cle", lambda: self.volant.get(nom), self.acceptees.append)
        e.service = FauxService(self.nuage, nom)
        self.addCleanup(e.fermer)
        e.demarrer()
        attendre(lambda: e._canal_ok, f"{nom} connecté")
        return e


class TestPartage(AvecEquipe):
    def test_celui_qui_conduit_est_vu_par_tous_puis_le_relais_passe(self):
        leo, zoe, tom = self.pc("leo"), self.pc("zoe"), self.pc("tom")
        self.volant["leo"] = {"tour": 3, "contexte": "texte de Léo", "trace": [1]}
        for e in (zoe, tom):
            attendre(lambda e=e: (e.recu() or {}).get("tour") == 3, "tableau de Léo")
            self.assertEqual(e.contexte(), "texte de Léo")
        self.assertIsNone(leo.recu())                     # mon propre tableau ne me revient pas
        del self.volant["leo"]
        attendre(lambda: not zoe.recu()["source"]["direct"], "données anciennes signalées")
        self.volant["tom"] = {"tour": 9, "contexte": "texte de Tom", "trace": [2]}
        r = attendre(lambda: (zoe.recu() or {}).get("tour") == 9 and zoe.recu(), "tableau de Tom")
        self.assertEqual((r["source"]["nom"], r["contexte"], r["trace"]), ("Tom", "texte de Tom", [2]))   # aucun mélange

    def test_document_partage_et_conflit_annonce(self):
        leo, zoe = self.pc("leo"), self.pc("zoe")
        leo.ecrire("plan:p1", {"nom": "Indianapolis"})
        attendre(lambda: zoe.lire("plan:p1"), "planning partagé")
        self.nuage.documents["plan:p1"] = {"contenu": {"nom": "autre"}, "version": 2}     # changé juste avant Zoé
        zoe.ecrire("plan:p1", {"nom": "Zoé"})
        attendre(lambda: "juste avant toi" in zoe.erreur, "conflit annoncé")
        self.assertEqual(zoe.lire("plan:p1"), {"nom": "autre"})

    def test_reseau_coupe_la_modification_part_au_retour(self):
        leo = self.pc("leo")
        self.nuage.coupe = True
        leo.ecrire("tuiles:direct", [1])
        self.assertEqual(leo.lire("tuiles:direct"), [1])  # visible ici tout de suite
        time.sleep(0.2)
        self.assertNotIn("tuiles:direct", self.nuage.documents)
        self.nuage.coupe = False
        attendre(lambda: "tuiles:direct" in self.nuage.documents, "envoi au retour")

    def test_rien_n_est_ecrit_avant_le_chargement(self):
        e = Equipe(self.dossier / "x.json", "http://x", "cle")
        self.assertRaises(ErreurService, e.ecrire, "plan:p1", {})
        e.service.fermer()


class TestRelaisPartages(AvecEquipe):
    def test_un_relais_deplace_arrive_chez_l_equipier(self):
        ponts = []
        for nom in ("leo", "zoe"):
            pont = fenetre.Pont.__new__(fenetre.Pont)
            pont._ligne, pont._plans_donnes = self.pc(nom), {}
            ponts.append(pont)
        leo, zoe = ponts
        plan = {"id": "p1", "pil": ["Léo", "Zoé"], "T": 8, "blocs": [[0, 0, 4], [1, 4, 8]]}
        self.assertIsNone(leo.enregistrer_plans([plan]))
        attendre(lambda: zoe.plans(), "planning reçu")
        self.assertIsNone(leo.enregistrer_plans([{**plan, "blocs": [[1, 0, 4], [0, 4, 8]]}]))
        attendre(lambda: zoe.plans()[0]["blocs"][0][0] == 1, "relais déplacé reçu")
        # et dans l'autre sens, pendant la course
        self.assertIsNone(zoe.enregistrer_plans([{**zoe.plans()[0], "blocs": [[1, 0, 5], [0, 5, 8]]}]))
        attendre(lambda: leo.plans()[0]["blocs"][0][2] == 5, "relais allongé reçu")

    def test_chacun_voit_qui_est_dans_le_salon(self):
        leo, zoe = self.pc("leo"), self.pc("zoe")
        ou = lambda e, u: next(m["salon"] for m in e.etat()["membres"] if m["id"] == u)
        leo.entrer("p1")
        attendre(lambda: ou(zoe, "leo") == "p1", "Léo dans le salon")
        self.volant["leo"] = {"tour": 3}                    # son direct ne doit pas le faire sortir
        attendre(lambda: zoe.recu(), "direct de Léo")
        self.assertEqual((ou(zoe, "leo"), ou(leo, "leo"), ou(zoe, "zoe")), ("p1", "p1", None))
        tom = self.pc("tom")                                # celui qui arrive après le voit aussi
        attendre(lambda: ou(tom, "leo") == "p1", "Tom voit Léo")
        leo.entrer(None)
        attendre(lambda: ou(zoe, "leo") is None, "Léo sorti")

    def test_une_course_solo_reste_sur_mon_pc(self):
        ponts = []
        locaux = [{"id": "p1", "nom": "Endurance pas encore partagée"}]
        for nom in ("leo", "zoe"):
            pont = fenetre.Pont.__new__(fenetre.Pont)
            pont._ligne, pont._plans_donnes, pont._verrou = self.pc(nom), {}, threading.RLock()
            ponts.append(pont)
        leo, zoe = ponts
        (self.dossier / "plannings.json").write_text(json.dumps(locaux), encoding="utf-8")
        solo, equipe_ = {"id": "p2", "solo": True, "circuit": "indy"}, {"id": "p3", "circuit": "indy"}
        with mock.patch.object(fenetre.config, "dossier", lambda: self.dossier):
            self.assertIsNone(leo.enregistrer_plans([solo, equipe_]))
            attendre(lambda: "plan:p3" in self.nuage.documents, "endurance partagée")
            time.sleep(0.1)
            self.assertNotIn("plan:p2", self.nuage.documents)
            self.assertEqual(leo.plans(), [solo, equipe_])
            self.assertEqual(json.loads((self.dossier / "plannings.json").read_text(encoding="utf-8")), locaux + [solo])
            self.assertEqual([p["id"] for p in leo.plans_locaux()], ["p1"])
            suivi = mock.Mock(dernier={"session": {}})      # une course solo plus récente ne donne pas les relais de l'équipe
            leo.enregistrer_plans([equipe_, {**solo, "id": "p9"}])
            with mock.patch.object(fenetre, "identifiant", lambda *a: "indy"):
                self.assertEqual(leo._equipe(suivi)["id"], "p3")
            leo.enregistrer_plans([equipe_])
            self.assertEqual(leo.plans(), [equipe_])
        attendre(lambda: zoe._ligne.lire("plan:p3"), "endurance chez Zoé")


    def test_mon_nom_dans_l_equipe(self):
        leo, zoe = self.pc("leo"), self.pc("zoe")
        vu = lambda e, u: next(m for m in e.etat()["membres"] if m["id"] == u)
        self.assertEqual((vu(zoe, "leo")["nom"], vu(zoe, "leo")["nomme"]), ("Leo", False))
        leo.nommer("  Léo   Martin, le rapide ")            # espaces en trop, 16 lettres au plus
        attendre(lambda: vu(zoe, "leo")["nom"] == "Léo Martin, le r", "nouveau nom chez Zoé")
        self.assertTrue(vu(zoe, "leo")["nomme"])
        zoe.poser("On rentre ?")
        attendre(lambda: leo.etat()["questions"], "question")
        zoe.nommer("Zoé")
        attendre(lambda: leo.etat()["questions"][0]["nom"] == "Zoé", "nom à jour dans les questions")
        for nom in ("", "   ", "ZOÉ"):                      # vide, ou déjà pris
            with self.assertRaises(ErreurService):
                leo.nommer(nom)
        zoe.quitter()
        self.assertEqual((self.nuage.partis, self.nuage.documents["nom:zoe"]["contenu"]), (["zoe"], None))

    def test_lien_d_invitation(self):
        lien = self.pc("leo").etat()["salle"]["lien"]
        self.assertTrue(lien.startswith("https://github.com/") and lien.endswith("/INVITATION.md#invitation=ABCDE12345"))
        self.assertEqual(equipe.lire_invitation(f" {lien}.p17 "), ("ABCDE12345", "p17"))
        for code in ("ABCDE-12345", "abcde12345", lien):    # les codes des versions d'avant marchent encore
            self.assertEqual(re.sub("[^A-Z0-9]", "", equipe.lire_invitation(code)[0].upper()), "ABCDE12345")
        for faux in ("", None, "https://github.com/", "bonjour"):
            with self.assertRaises(ErreurService):
                equipe.lire_invitation(faux)

    def test_inviter_partage_l_endurance_et_la_supprimer_l_enleve_du_pc(self):
        pont = fenetre.Pont.__new__(fenetre.Pont)
        pont._ligne, pont._plans_donnes, pont._verrou = self.pc("leo"), {}, threading.RLock()
        fichier = self.dossier / "plannings.json"
        fichier.write_text(json.dumps([{"id": "p1", "nom": "8 h"}, {"id": "p2", "nom": "6 h"}]), encoding="utf-8")
        with mock.patch.object(fenetre.config, "dossier", lambda: self.dossier):
            self.assertIsNone(pont.equipe("inviter", "p1"))
            attendre(lambda: "plan:p1" in self.nuage.documents, "endurance partagée")
            self.assertEqual([p["id"] for p in pont.plans()], ["p1"])
            self.assertIsNone(pont.enregistrer_plans([]))
            self.assertEqual([p["id"] for p in pont.plans_locaux()], ["p2"])     # l'autre reste


class TestQuestions(AvecEquipe):
    def test_aucune_question_ne_part_sans_l_accord_du_pc_central(self):
        leo, zoe = self.pc("leo"), self.pc("zoe")
        n = zoe.poser("On s'arrête quand ?", "tableau")
        attendre(lambda: leo._question(n), "question reçue")
        time.sleep(0.2)
        self.assertEqual(self.acceptees, [])
        leo.traiter(n, True)
        self.assertEqual([(q["texte"], q["donnees"]) for q in self.acceptees], [("On s'arrête quand ?", "tableau")])
        leo.repondre(n, "Dans 3 tours.")
        self.assertEqual(zoe.attendre(n, delai=5), "Dans 3 tours.")

    def test_refus(self):
        leo, zoe = self.pc("leo"), self.pc("zoe")
        n = zoe.poser("x")
        attendre(lambda: leo._question(n), "question reçue")
        leo.traiter(n, False)
        self.assertRaisesRegex(ErreurService, "Leo n'a pas transmis", zoe.attendre, n, delai=5)
        self.assertEqual(self.acceptees, [])

    def test_la_radio_d_un_equipier_n_utilise_jamais_sa_propre_ia(self):
        from ingenieur.fournisseurs import ErreurIA
        zoe = self.pc("zoe")
        c = CerveauEquipe(zoe, "strategie", lambda: self.fail("l'IA de Zoé ne doit pas servir"))
        self.assertTrue(c.a_distance)
        with mock.patch.object(zoe, "attendre", return_value="Au tour 12."):
            self.assertEqual(c.repondre("Quand ?", "données"), "Au tour 12.")
        self.assertEqual(self.nuage.questions[-1]["donnees"], "[radio:strategie]\ndonnées")
        with mock.patch.object(zoe, "attendre", side_effect=ErreurService("Pas transmis.")):
            self.assertRaisesRegex(ErreurIA, "Pas transmis", c.repondre, "Quand ?", "données")

    def test_le_pc_central_garde_son_ia(self):
        ia = mock.Mock(echanges=[], **{"repondre.return_value": "ok"})
        c = CerveauEquipe(self.pc("leo"), None, lambda: ia)
        self.assertEqual(c.repondre("q", "d"), "ok")
        self.assertEqual(self.nuage.questions, [])


class TestSecrets(AvecEquipe):
    def test_la_session_discord_ne_sort_ni_dans_les_donnees_ni_dans_le_rapport(self):
        (self.dossier / "equipe.json").write_text(json.dumps({"session": {"refresh_token": "JETON-SECRET"}}), encoding="utf-8")
        (self.dossier / "pilote.json").write_text("{}", encoding="utf-8")
        with mock.patch.object(config, "dossier", lambda: self.dossier), \
                mock.patch.object(config, "FICHIER", self.dossier / "config.ini"):
            r = dossier.preparer("9.9", sortie=self.dossier / "sortie")
        with zipfile.ZipFile(r["leger"]) as z:
            self.assertIn("pilote.json", z.namelist())
            self.assertNotIn("equipe.json", z.namelist())
            self.assertFalse([n for n in z.namelist() if b"JETON-SECRET" in z.read(n)])
        self.assertNotIn("equipe.json", (RACINE / "ingenieur" / "rapport.py").read_text(encoding="utf-8"))

    def test_seule_une_cle_publique_est_dans_le_code(self):
        self.assertNotRegex(edition.SERVICE_CLE, r"^sb_secret_")
        if edition.SERVICE_CLE.startswith("ey"):
            import base64
            corps = edition.SERVICE_CLE.split(".")[1]
            self.assertEqual(json.loads(base64.urlsafe_b64decode(corps + "=" * (-len(corps) % 4)))["role"], "anon")
        self.assertRegex(edition.SERVICE_URL, r"^(https://[a-z0-9]+\.supabase\.co)?$")

    def test_compression(self):
        self.assertEqual(decompresser(compresser({"é": [1, None]})), {"é": [1, None]})


class TestReprise(unittest.TestCase):
    def memoire(self, chemin, sessions):
        from telemetrie.memoire_longue import SCHEMA
        base = sqlite3.connect(chemin)
        base.executescript(SCHEMA)
        for cle in sessions:
            i = base.execute("insert into sessions (cle, circuit) values (?, 'indianapolis')", (cle,)).lastrowid
            base.executemany("insert into tours (session_id, num) values (?, ?)", [(i, 1), (i, 2)])
            base.execute("insert into rivaux (circuit, session_cle) values ('indianapolis', ?)", (cle,))
        base.commit()
        base.close()

    def tours(self, d, quoi="select s.cle, t.num from tours t join sessions s on s.id = t.session_id order by 1, 2"):
        base = sqlite3.connect(d / "memoire.sqlite")
        try:
            return base.execute(quoi).fetchall()
        finally:
            base.close()

    def test_les_nouveaux_essais_hors_ligne_s_ajoutent_une_seule_fois(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            a.mkdir()
            b.mkdir()
            self.memoire(a / "memoire.sqlite", ["s1", "s2"])
            self.memoire(b / "memoire.sqlite", ["ici", "s1"])      # les numéros internes ne sont pas les mêmes
            self.assertEqual(reprise.reprendre(a, b), 1)
            attendu = [(c, n) for c in ("ici", "s1", "s2") for n in (1, 2)]
            self.assertEqual(self.tours(b), attendu)
            self.assertEqual(self.tours(b, "select count(*) from rivaux"), [(3,)])
            self.assertEqual(reprise.reprendre(a, b), 0)
            self.assertEqual(self.tours(b), attendu)

    def test_une_table_absente_n_empeche_pas_de_reprendre_les_essais(self):
        """Premier essai chez l'utilisateur (30 déc. 2026) : « near FROM: syntax error », et aucun essai repris."""
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            a.mkdir(), b.mkdir()
            self.memoire(a / "memoire.sqlite", ["s1", "s2"])
            self.memoire(b / "memoire.sqlite", ["s1"])
            for table in ("habitudes", "couts_arret", "fichiers", "rivaux", "arrets"):
                base = sqlite3.connect(a / "memoire.sqlite")
                base.execute(f"DROP TABLE IF EXISTS {table}")
                base.commit()
                base.close()
            self.assertEqual(reprise._completer(a / "memoire.sqlite", b / "memoire.sqlite"), 1)
            base = sqlite3.connect(b / "memoire.sqlite")
            self.assertEqual(base.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 2)
            base.close()

    def test_copie_ce_qui_manque_sans_toucher_a_l_edition_hors_ligne(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "IngenieurCourseIA", Path(d) / "equipe"
            (a / "courses").mkdir(parents=True)
            (a / "courses" / "x.json").write_text("{}")
            (a / "config.ini").write_text("hors ligne")
            self.memoire(a / "memoire.sqlite", ["s1"])
            avant = {f: f.stat().st_mtime_ns for f in a.rglob("*")}
            self.assertEqual(reprise.reprendre(a, b), 3)
            self.assertEqual(self.tours(b), [("s1", 1), ("s1", 2)])
            (b / "config.ini").write_text("équipe", encoding="utf-8")
            self.assertEqual(reprise.reprendre(a, b), 0)
            self.assertEqual((b / "config.ini").read_text(encoding="utf-8"), "équipe")
            self.assertEqual({f: f.stat().st_mtime_ns for f in a.rglob("*")}, avant)


class TestRaccorder(unittest.TestCase):
    def tableau(self, pilote, tours, num=1, depart=1000.0):
        t = [{"n": n, "d": 0, "rel": num, "t": 90.0} for n in tours]
        return {"course": True, "circuit": "Indianapolis", "voiture": "#7", "depart": depart, "tour": tours[-1], "pil": [pilote],
                "tours": t, "relais": [{"num": num, "de": tours[0], "a": tours[-1], "d": 0}],
                "blocs": [{"num": num, "d": 0, "de": tours[0], "z": tours[-1], "a": 0.0, "b": 1.0, "etat": "en piste"}],
                "meilleurs": {"tous": None, "pil": [None]}}

    def test_les_relais_du_pilote_precedent_restent(self):
        avant, apres = self.tableau("Léo", range(1, 11)), self.tableau("Zoé", range(11, 15))
        apres["blocs"][0].update(a=1.0, b=2.0)
        r = tableau.raccorder(apres, avant)
        self.assertEqual([r["pil"][b["d"]] for b in r["blocs"]], ["Léo", "Zoé"])
        self.assertEqual([t["n"] for t in r["tours"]], list(range(1, 15)))
        self.assertEqual([x["num"] for x in r["relais"]], [1, 2])

    def test_une_autre_course_n_est_pas_melangee(self):
        avant, apres = self.tableau("Léo", range(1, 11), depart=1000.0), self.tableau("Zoé", range(11, 15), depart=99000.0)
        self.assertIs(tableau.raccorder(apres, avant), apres)


class TestFenetreEquipe(unittest.TestCase):
    def test_sans_service_regle_l_appli_marche_seule(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "dossier", lambda: Path(d)), \
                mock.patch.object(config, "FICHIER", Path(d) / "config.ini"), mock.patch.object(edition, "SERVICE_URL", ""), \
                mock.patch.dict("os.environ", {"INGENIEUR_SERVICE_URL": ""}):
            pont = fenetre.Pont("test", mock.Mock(erreur=None))
            self.assertEqual(pont.etat()["equipe"], {"pret": False})
            self.assertIn("pas encore", pont.equipe("creer", "x"))
            self.assertIsNone(pont.direct())


class TestServiceSql(unittest.TestCase):
    def test_chaque_table_est_protegee(self):
        sql = (RACINE / "service" / "supabase.sql").read_text(encoding="utf-8")
        for t in re.findall(r"create table if not exists public\.(\w+)", sql):
            self.assertRegex(sql, rf"alter table public\.{t} enable row level security")


if __name__ == "__main__":
    unittest.main()
