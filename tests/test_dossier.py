"""Le dossier à télécharger : complet pendant et après la course, sans clé ni jeton, prévisions comparées au réel."""

import json
import os
import sqlite3
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from banc import courses as banc
from ingenieur import carnet, config, dossier, recolte, revue

CLE = "sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV"
JETON_DISCORD = ".".join(("M" * 24, "a" * 6, "b" * 38))      # la forme d'un jeton Discord, pas un vrai
WEBHOOK = "https://discord.com/api/webhooks/123456/secret-du-salon"


class Horloge(types.SimpleNamespace):
    """L'heure du simulateur : une course d'une heure et demie tient en quelques secondes."""


def rouler(dossier_reglages, heures, jusqu_au_bout=True):
    """Une vraie course simulée, suivie par l'appli et son carnet. Renvoie (course, suivi, carnet)."""
    c = banc.CourseJugee(7)
    c.m["duree_s"] = heures * 3600
    c.suivi = suivi = banc.SuiviCourse(c, dossier_historique=dossier_reglages / "historique")
    c.politique = banc.STRATEGIES["plan"]
    livre = carnet.Carnet(dossier_reglages)
    temps = Horloge(strftime=time.strftime, monotonic=lambda: c.et)
    with mock.patch.object(carnet, "time", temps):
        fin = c.m["duree_s"] + 1500 if jusqu_au_bout else c.m["duree_s"] / 2
        apres = None
        while c.et < fin and (apres is None or c.et < apres + 200):
            c._pas(banc.PAS_S)
            c._pas(banc.PAS_S)
            suivi.ingerer(c.lire())
            livre.regarder(suivi)
            if c.moi.id in c.arrivees and apres is None:
                apres = c.et
    return c, suivi, livre


class AvecDossier(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.racine = Path(tmp.name)
        self.reglages = self.racine / "reglages"
        self.reglages.mkdir()
        for nom, valeur in (("dossier", lambda: self.reglages), ("FICHIER", self.reglages / "config.ini")):
            p = mock.patch.object(config, nom, valeur)
            p.start()
            self.addCleanup(p.stop)

    def preparer(self, **plus):
        r = dossier.preparer("9.9", sortie=self.racine / "sortie", **plus)
        with zipfile.ZipFile(r["leger"]) as z:
            self.assertIsNone(z.testzip())
            return r, {n: z.read(n) for n in z.namelist()}


class Course(AvecDossier):
    def test_apres_la_course_les_previsions_sont_comparees_au_reel(self):
        c, _, livre = rouler(self.reglages, 1.5)
        livre.fermer()
        r, f = self.preparer()
        lignes = revue.lire_carnet((self.reglages / "carnet").glob("*.jsonl"))
        (session, comparaisons), = revue.bilans(lignes, self.reglages)
        par = {}
        for x in comparaisons:
            par.setdefault(x["mesure"], []).append(x)
        self.assertEqual(set(par), set(revue.MESURES))
        self.assertEqual({x["reel"] for x in par["tour_arrivee"]}, {c.moi.tours})
        self.assertLessEqual({x["reel"] for x in par["prochain_arret"]}, {a["tour"] for a in c.journal})
        self.assertLess(revue.resumer(comparaisons)["energie_par_tour"][1], 0.5)
        self.assertIn("| Énergie par tour |", f["bilan.md"].decode())
        self.assertTrue(any(n.startswith("courses/") for n in f))
        self.assertTrue(any(n.endswith(carnet.ALLEGEE) for n in f))

    def test_pendant_la_course_sans_l_enregistrement_complet(self):
        (self.reglages / "boite_noire").mkdir()
        (self.reglages / "boite_noire" / f"x{dossier.EXTENSION}").write_bytes(b"brut" * 100)
        _, _, livre = rouler(self.reglages, 1.0, jusqu_au_bout=False)
        livre.vider()
        r, f = self.preparer(en_course=True)
        self.assertIsNone(r["complet"])
        self.assertIn("Énergie par tour", f["bilan.md"].decode())
        livre.fermer()
        r, _ = self.preparer()
        with zipfile.ZipFile(r["complet"]) as z:
            self.assertEqual(z.read(f"x{dossier.EXTENSION}"), b"brut" * 100)
        self.assertFalse(list(r["dossier"].glob("*.tmp")))


class Secrets(AvecDossier):
    def test_ni_cle_ni_jeton_ni_fichier_inconnu(self):
        cfg = config.charger()
        cfg.set("cerveau", "cle_api", CLE)
        cfg.add_section("equipe") if not cfg.has_section("equipe") else None
        cfg.set("equipe", "jeton_session", "abc123jeton")
        cfg.set("equipe", "webhook", WEBHOOK)
        with open(config.FICHIER, "w", encoding="utf-8") as f:
            cfg.write(f)
        (self.reglages / "session_discord.json").write_text(json.dumps({"access_token": "jeton-inconnu"}), encoding="utf-8")
        (self.reglages / "pilote.json").write_text(json.dumps({"consignes": [JETON_DISCORD]}), encoding="utf-8")
        (self.reglages / "radio").mkdir()
        (self.reglages / "radio" / "a.jsonl").write_text(f"erreur {CLE} {WEBHOOK}\n", encoding="utf-8")
        b = sqlite3.connect(self.reglages / "memoire.sqlite")
        b.execute("CREATE TABLE notes (texte TEXT)")
        b.execute("INSERT INTO notes VALUES (?)", (f"usure 3 % {CLE}",))
        b.commit()
        b.close()
        livre = carnet.Carnet(self.reglages)
        livre.noter("echange", question="q", tableau="t", brut="r", dit="r", erreur=f"refus {CLE} pour {JETON_DISCORD}",
                    ia={"fournisseur": "openai", "modele": "m", "mode": "api"})
        livre.fermer()
        r, f = self.preparer()
        tout = b"\n".join(f.values()).decode("utf-8", errors="replace")
        for secret in (CLE, JETON_DISCORD, "secret-du-salon", "abc123jeton", "jeton-inconnu"):
            self.assertNotIn(secret, tout)
        self.assertNotIn("session_discord.json", f)
        self.assertIn("jeton_session", f["reglages.ini"].decode())      # le réglage est là, sa valeur non
        self.assertIn("usure 3 %", f["memoire.json"].decode())
        self.assertIn("ChatGPT (m, clé) : 1", f["bilan.md"].decode())

    def test_fichiers_abimes_ou_absents(self):
        self.preparer()                                         # rien n'a jamais roulé
        (self.reglages / "carnet").mkdir()
        (self.reglages / "carnet" / "2026.jsonl").write_text('{"genre": "alerte", "quand": "2026-01-02 10:00:00"}\n{"genre', encoding="utf-8")
        (self.reglages / "courses").mkdir()
        (self.reglages / "courses" / "x.json").write_text("{pas du json", encoding="utf-8")
        (self.reglages / "memoire.sqlite").write_bytes(b"pas une base")
        _, f = self.preparer()
        self.assertIn("Alertes produites : 1", f["bilan.md"].decode())


class Tenue(AvecDossier):
    def test_vieux_fichiers_laisses_de_cote(self):
        (self.reglages / "radio").mkdir()
        vieux = self.reglages / "radio" / "vieux.jsonl"
        vieux.write_text("{}", encoding="utf-8")
        date = time.time() - (dossier.JOURS + 1) * 86400
        os.utime(vieux, (date, date))
        self.assertNotIn("radio/vieux.jsonl", self.preparer()[1])

    def test_effacer_prend_aussi_le_carnet_et_la_boite_noire(self):
        for nom in ("carnet", "boite_noire"):
            (self.reglages / nom).mkdir()
            (self.reglages / nom / "x").write_text("x", encoding="utf-8")
        recolte.effacer(self.reglages)
        self.assertFalse((self.reglages / "carnet").exists() or (self.reglages / "boite_noire").exists())

    def test_le_carnet_ne_leve_jamais_d_erreur(self):
        livre = carnet.Carnet(self.reglages)
        livre.regarder(mock.Mock(_verrou=mock.MagicMock(), dernier=None))
        livre.noter("x", objet=object())
        livre.fermer()


if __name__ == "__main__":
    unittest.main()
