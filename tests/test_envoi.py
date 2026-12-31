"""« Nettoyer mes données » : rien n'est effacé tant que l'envoi n'est pas vérifié, et la mémoire des essais reste."""

import hashlib
import json
import os
import re
import tempfile
import time
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest import mock

import httpx

from ingenieur import carnet, config, envoi, fenetre, recolte
from telemetrie import acquis
from telemetrie.archive import Archives
from telemetrie.memoire_longue import HORS_GARAGE, MemoireLongue

CODE = "ABCDEF012345"


class Espace:
    """L'espace en ligne, en mémoire : mêmes réponses que service/donnees.sql."""

    def __init__(self, abime=False, code="oui", panne=False):
        self.fichiers, self.abime, self.code, self.panne = {}, abime, code, panne

    def __call__(self, demande):
        if self.panne:
            raise httpx.ConnectError("coupé")
        chemin = demande.url.path
        if chemin.endswith("depot_possible"):
            return httpx.Response(200, json=self.code if json.loads(demande.content)["p_code"] == CODE else "code")
        if chemin.endswith("depot_arrive"):
            b = self.fichiers.get(json.loads(demande.content)["p_chemin"])
            return httpx.Response(200, json=b and {"taille": len(b), "empreinte": hashlib.md5(b).hexdigest()})
        nom = chemin.removeprefix("/storage/v1/object/donnees/")
        if not re.fullmatch(r"[A-Z0-9]{12}/[A-Za-z0-9._-]{1,150}", nom):
            return httpx.Response(400)
        self.fichiers[nom] = demande.content[:-1] if self.abime else demande.content
        return httpx.Response(200, json={})


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        for nom, valeur in (("dossier", lambda: self.d), ("FICHIER", self.d / "config.ini")):
            p = mock.patch.object(config, nom, valeur)
            p.start()
            self.addCleanup(p.stop)
        self.jetables = ["carnet/2025-01-01_10h00m00.jsonl", f"carnet/2025-01-01_10h00m00{carnet.ALLEGEE}", "boite_noire/x.jsonl.gz"]
        self.gardes = ["courses/c.json", "historique/h.jsonl", "circuits/s.json", "memoire.sqlite", "pilote.json", "radio/r.jsonl"]
        for nom in self.jetables + self.gardes:
            f = self.d / nom
            f.parent.mkdir(exist_ok=True)
            f.write_text('{"genre": "calculs", "quand": "2025-01-01 10:00:00", "pilote": "Zoé Élan"}\n', encoding="utf-8")
            os.utime(f, (time.time() - 40 * 86400,) * 2)        # vieux : le nettoyage envoie aussi ce que « Télécharger » laisse

    def presents(self, noms):
        return [n for n in noms if (self.d / n).exists()]


class Envoi(Base):
    def nettoyer(self, espace, **plus):
        return envoi.nettoyer("9.9", self.d, CODE, transport=httpx.MockTransport(espace), **plus)

    def test_envoie_puis_efface_sans_toucher_a_la_memoire(self):
        espace = Espace()
        r = self.nettoyer(espace)
        self.assertEqual(self.presents(self.jetables), [])
        self.assertEqual(self.presents(self.gardes), self.gardes)
        self.assertGreater(r["libere_mo"], 0)
        (nom, contenu), = espace.fichiers.items()
        self.assertTrue(nom.startswith(f"{CODE}/") and nom.endswith("1-a-envoyer-Zoe-Elan.zip"), nom)
        self.assertLessEqual(set(self.jetables[:2]), set(zipfile.ZipFile(BytesIO(contenu)).namelist()))

    def test_le_retour_sur_un_circuit_sait_encore_tout(self):
        """Demande du pilote : après un nettoyage, ses temps et ses arrêts sur chaque circuit servent toujours."""
        base = self.d / "memoire.sqlite"
        base.unlink()
        circuits = {"Indianapolis Road Course": 3905, "Circuit de la Sarthe": 13626}
        meteos = {"medium": {"humidite_piste_pct": 0, "temp_piste_c": 25}, "pluie": {"humidite_piste_pct": 40, "temp_piste_c": 18}}

        def contexte(circuit, session):
            return {"circuit": circuit, "cle_circuit": circuit, "longueur_m": circuits[circuit], "voiture": "Lamborghini Huracan LMGT3 Evo",
                    "classe": "GT3", "type_session": "course 1", "capacite_l": 120, "session": session}

        with MemoireLongue(base) as m:
            for circuit in circuits:
                for n, (gomme, meteo) in enumerate(meteos.items()):
                    ctx = {**contexte(circuit, f"{circuit} {gomme}"), **meteo}
                    for num in range(1, 9):
                        m.enregistrer_tour(ctx, {
                            "num": num, "temps": 85 + 8 * n + 0.05 * num, "secteurs": [28, 32, 25], "conso_l": 2.8 - n / 10,
                            "conso_ve_pct": 2.4 - n / 10, "carbu_fin_l": 100 - 3 * num, "age_pneus": num, "compose": gomme,
                            "usure_pct": dict.fromkeys(("AVG", "AVD", "ARG", "ARD"), 0.8), "propre": num > 1, "sortie_stands": num == 1})
                    m.enregistrer_arret(ctx, {"tour": 8, "perte_s": 61.0, "pneus": True, "details": HORS_GARAGE})
                    m.enregistrer_cout_arret(ctx, {"arrets_mesures": 1, "voie_mesuree": True, "voie_s": 39, "fixe_s": 2.1, "plein_s": 35.5, "pneus_s": 12})
        course = {"v": 1, "circuit": "Indianapolis Road Course", "tours": [{"num": 1, "temps": 97.1, "sortie_stands": True, "genre": "sortie", "perte_s": 12.0}],
                  "arrets": [{"tour": 8, "duree_arret_s": 30.2, "plein_ajoute_pct": 60, "pneus": True}]}
        (self.d / "courses/c.json").write_text(json.dumps(course), encoding="utf-8")

        def au_retour():
            with MemoireLongue(base) as m:
                return ({(c, g): acquis.charger(m, contexte(c, "retour"), meteo, g) for c in circuits for g, meteo in meteos.items()},
                        Archives(self.d / "courses").toutes())
        avant = au_retour()
        for (_, gomme), x in avant[0].items():
            self.assertEqual((x["compose"], x["perte_arret"], x["arret"]["voie_s"]), (gomme, 61.0, 39))
            self.assertTrue(all(x[k] for k in ("tour_s", "conso_l", "conso_ve", "usure", "degradation")), x)
        self.nettoyer(Espace())
        self.assertEqual(self.presents(self.jetables), [])
        self.assertEqual(au_retour(), avant)
        recolte.effacer(self.d)                  # l'autre bouton, « Effacer ces données »
        self.assertEqual(au_retour(), avant)

    def test_rien_d_efface_si_l_envoi_echoue(self):
        for espace in (Espace(abime=True), Espace(panne=True), Espace(code="code"), Espace(code="plein")):
            with self.assertRaises(envoi.ErreurEnvoi):
                self.nettoyer(espace)
            self.assertEqual(self.presents(self.jetables), self.jetables)

    def test_ce_qui_est_en_cours_reste(self):
        os.utime(self.d / "boite_noire/x.jsonl.gz")
        self.nettoyer(Espace(), sauf=self.d / "carnet/2025-01-01_10h00m00.jsonl")
        self.assertEqual(self.presents(self.jetables), self.jetables)

    def test_un_carnet_illisible_n_est_pas_efface(self):
        lire = Path.read_text

        def rate(f, *a, **k):
            if f.name == "2025-01-01_10h00m00.jsonl":
                raise OSError("illisible")
            return lire(f, *a, **k)
        with mock.patch.object(Path, "read_text", rate):
            self.nettoyer(Espace())
        self.assertEqual(self.presents(self.jetables), self.jetables[:1])

    def test_gros_dossier_en_morceaux(self):
        espace = Espace()
        with mock.patch.object(envoi, "PART", 500):
            self.nettoyer(espace)
        self.assertGreater(len(espace.fichiers), 1)
        self.assertIsNone(zipfile.ZipFile(BytesIO(b"".join(b for _, b in sorted(espace.fichiers.items())))).testzip())

    def test_empreinte_d_un_gros_fichier(self):
        """Vu sur le vrai service : à partir d'une certaine taille, l'empreinte est celle des parts, suivie de leur nombre."""
        bloc, part = os.urandom(3 << 20) + b"fin", 2 << 20
        md5 = lambda b: hashlib.md5(b).digest()  # noqa: E731
        bonne = md5(md5(bloc[:part]) + md5(bloc[part:])).hex() + "-2"
        self.assertTrue(envoi.meme_empreinte(bloc, bonne))
        for fausse in (None, "", bonne[:-2], bonne[:-1] + "3", "0" * 32 + "-2"):
            self.assertFalse(envoi.meme_empreinte(bloc, fausse))
        self.assertFalse(envoi.meme_empreinte(b"X" + bloc[1:], bonne))

    def test_code(self):
        self.assertEqual(envoi.lire_code(" abcdef-012345 "), CODE)
        for faux in (None, "", "ABC", CODE + "/", "../../secret"):
            self.assertIsNone(envoi.lire_code(faux))


class Fenetre(Base):
    """Les mêmes règles, vues depuis la page."""

    def test_confirmation_code_puis_nettoyage(self):
        pont = fenetre.Pont("9.9", mock.Mock(erreur=None))
        pont._ouvrir_carnet()
        self.assertIsNotNone(pont.agir("donnees", "nettoyer_confirme"))      # jamais sans être passé par l'explication
        self.assertIsNone(pont.agir("donnees", "nettoyer"))
        p = pont.panneau("donnees")
        self.assertIn("noms des pilotes", p["texte"])
        self.assertNotIn("nettoyer_confirme", [b[0] for b in p["boutons"]])
        self.assertIsNotNone(pont.agir("donnees", "code_envoi", "trop court"))
        self.assertIsNone(pont.agir("donnees", "code_envoi", CODE))
        self.assertNotIn(CODE, json.dumps(pont.panneau("donnees")))
        espace = Espace()
        vrai = envoi._client
        with mock.patch.object(envoi, "_client", lambda t=None: vrai(httpx.MockTransport(espace))):
            self.assertIsNone(pont.agir("donnees", "nettoyer_confirme"))
            fin = time.monotonic() + 10
            while pont.etat()["export"] == "encours" and time.monotonic() < fin:
                time.sleep(0.01)
        self.assertIn("bien arrivé", pont.panneau("donnees")["texte"])
        self.assertNotIn(CODE.encode(), b"".join(zipfile.ZipFile(BytesIO(b)).read("reglages.ini") for b in espace.fichiers.values()))
        self.assertEqual(self.presents(self.jetables), [])
        self.assertIsNotNone(pont._carnet)                                   # la suite de la journée est toujours notée
        pont._carnet.fermer()

    def test_pas_pendant_la_course(self):
        pont = fenetre.Pont("9.9", mock.Mock(erreur=None))
        with mock.patch.object(pont, "_suivi", lambda: mock.Mock(drapeau_a_damier=False, **{"pret.return_value": True})):
            self.assertIn("fin de la course", pont.agir("donnees", "nettoyer"))


if __name__ == "__main__":
    unittest.main()
