"""La mise à jour automatique : trouver, télécharger, vérifier, installer au bon moment (jamais en pleine course)."""

import hashlib
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import edition
from ingenieur import config, miseajour as M

CONTENU = bytes(range(256)) * 8000      # 2 Mo


def annonce(version="1.2.0", contenu=CONTENU, **changer):
    a = {"name": f"{edition.CODE}-Setup.exe", "size": len(contenu), "digest": "sha256:" + hashlib.sha256(contenu).hexdigest(),
         "browser_download_url": f"{M.FICHIERS}x/{edition.CODE}-Setup.exe", **changer}
    return {"tag_name": edition.ETIQUETTE + version, "assets": [a]}


class Serveur(BaseHTTPRequestHandler):
    reponse, fichier, plages, statut = {}, CONTENU, [], 200

    def do_GET(self):
        c, statut = type(self), 200
        if self.path == "/api":
            corps, statut = json.dumps(c.reponse).encode(), c.statut
        else:
            plage = self.headers.get("Range")
            c.plages.append(plage)
            debut = int(plage[6:-1]) if plage else 0
            corps, statut = c.fichier[debut:], 206 if plage else 200
        self.send_response(statut)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        try:
            self.wfile.write(corps)
        except OSError:
            pass

    def log_message(self, *a):
        pass


class TestMiseAJour(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dossier = Path(d.name)
        self.maj = self.dossier / M.DOSSIER
        serveur = ThreadingHTTPServer(("127.0.0.1", 0), Serveur)
        threading.Thread(target=serveur.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        self.base = f"http://127.0.0.1:{serveur.server_port}"
        Serveur.reponse, Serveur.fichier, Serveur.plages, Serveur.statut = {}, CONTENU, [], 200
        for objet, nom, valeur in ((config, "dossier", lambda: self.dossier), (M, "ADRESSE", self.base + "/api"),
                                   (M, "FICHIERS", self.base + "/"), (M, "installee", lambda: True),
                                   (M.diagnostic, "jeu_lance", lambda: False)):
            c = mock.patch.object(objet, nom, valeur)
            c.start()
            self.addCleanup(c.stop)
        c = mock.patch.object(M.subprocess, "Popen")
        self.lance = c.start()
        self.addCleanup(c.stop)

    def chercher(self, reponse, version="1.1.0"):
        Serveur.reponse = reponse
        m = M.MiseAJour(version)
        m.chercher()
        return m

    def test_numeros(self):
        self.assertTrue(M.plus_recente("0.13.0", "0.12.10"))
        self.assertTrue(M.plus_recente("0.12.10", "0.12.9"))
        for a, b in (("0.12.2", "0.12.2"), ("0.12.0", "0.12"), ("0.9", "0.12"), ("bientôt", "0.1"), (None, "0.1"), ("1.0", "test")):
            self.assertFalse(M.plus_recente(a, b), (a, b))

    def test_annonces_refusees(self):
        self.assertEqual(M.lire_annonce(annonce())["version"], "1.2.0")
        for r in ({}, {"tag_name": "autre-v1.2.0", "assets": annonce()["assets"]}, annonce(digest=None), annonce(name="autre.exe"),
                  annonce(browser_download_url="https://ailleurs.example/a.exe"), {**annonce(), "assets": []}):
            self.assertIsNone(M.lire_annonce(r))

    def test_telecharge_puis_installe_au_lancement_une_seule_fois(self):
        m = self.chercher(annonce())
        self.assertEqual(m.etat(), {"etape": "prete", "version": "1.2.0", "pct": 100, "faite": False})
        self.lance.assert_not_called()          # appli ouverte : elle n'est jamais coupée toute seule
        self.assertTrue(M.au_lancement("1.1.0"))
        commande = self.lance.call_args[0][0]
        self.assertEqual(Path(commande[0]).read_bytes(), CONTENU)
        self.assertIn("/RELANCER=1", commande)
        self.assertFalse(M.au_lancement("1.1.0"))           # l'installation a raté : l'appli s'ouvre
        self.assertEqual(self.chercher(annonce()).etape, "ratee")
        self.assertEqual(len(Serveur.plages), 1)            # sans retélécharger

    def test_apres_installation(self):
        self.chercher(annonce())
        M.au_lancement("1.1.0")
        self.assertFalse(M.au_lancement("1.2.0"))
        m = M.MiseAJour("1.2.0")
        self.assertTrue(m.etat()["faite"])
        m.chercher()
        self.assertEqual((m.etape, list(self.maj.glob("*.exe"))), ("a_jour", []))      # l'installeur ne reste pas sur le disque
        self.assertFalse(M.MiseAJour("1.2.0").faite)

    def test_jeu_ouvert_rien_ne_s_installe(self):
        self.chercher(annonce())
        with mock.patch.object(M.diagnostic, "jeu_lance", lambda: True):
            self.assertFalse(M.au_lancement("1.1.0"))
        self.lance.assert_not_called()
        self.assertTrue(M.au_lancement("1.1.0"))            # au lancement suivant, jeu fermé

    def test_interrompu_par_le_jeu_puis_repris(self):
        Serveur.reponse = annonce()
        m, gene = M.MiseAJour("1.1.0"), iter([False, False, True])      # le jeu démarre pendant le téléchargement
        with mock.patch.object(m, "_gene", lambda: next(gene)), mock.patch.object(M, "CONTROLE_S", 0), self.assertRaises(M.Interrompu):
            m.chercher()
        partiel = next(self.maj.glob("*.part")).stat().st_size
        self.assertTrue(0 < partiel < len(CONTENU))
        self.assertIsNone(M.prete("1.1.0"))
        self.assertEqual(self.chercher(annonce()).etape, "prete")
        self.assertEqual(Serveur.plages, [None, f"bytes={partiel}-"])

    def test_annoncee_meme_jeu_ouvert_mais_pas_telechargee(self):
        Serveur.reponse = annonce()
        m = M.MiseAJour("1.1.0")
        with mock.patch.object(M.diagnostic, "jeu_lance", lambda: True):
            self.assertEqual(m._passer(), M.OCCUPE_S)
            self.assertEqual((m.etape, m.nouvelle, Serveur.plages), ("attente", "1.2.0", []))
            with mock.patch.object(m, "chercher") as c:     # GitHub n'est pas interrogé chaque minute...
                m._passer()
                c.assert_not_called()
                m._demandee = True                          # ... sauf si on clique
                m._passer()
                c.assert_called_once()
        self.assertEqual((m._passer(), m.etape), (M.PAUSE_S, "prete"))      # jeu fermé

    def test_sans_reseau(self):
        Serveur.statut = 500
        m = M.MiseAJour("1.1.0")
        m._passer()
        self.assertEqual(m.etape, "hors_ligne")
        Serveur.statut, Serveur.reponse, Serveur.fichier = 200, annonce(), b"abime"
        m._passer()
        self.assertEqual((m.etape, m.nouvelle), ("echec", "1.2.0"))
        Serveur.fichier = CONTENU
        m._passer()
        Serveur.statut = 500
        m._passer()
        self.assertEqual(m.etape, "prete")                  # déjà téléchargée : toujours installable

    def test_bouton_rechercher(self):
        m = M.MiseAJour("1.1.0")
        self.assertIn("code", m.rechercher())               # lancée avec Python : rien à chercher
        Serveur.reponse = annonce()
        with mock.patch.object(M.sys, "frozen", True, create=True), mock.patch.object(M, "PREMIERE_S", 600):
            m.demarrer()
            self.assertIsNone(m.rechercher())               # tout de suite, sans attendre le prochain passage
            fin = time.monotonic() + 10
            while m.etape != "prete" and time.monotonic() < fin:
                time.sleep(0.01)
            m.arreter()
            m._fil.join(5)
        self.assertEqual(m.etape, "prete")
        self.assertFalse(m._fil.is_alive())

    def test_fichier_abime_jamais_lance(self):
        Serveur.fichier = CONTENU[:-1] + b"X"
        with self.assertRaises(ValueError):
            self.chercher(annonce())
        self.assertEqual(list(self.maj.glob("*")), [])
        self.assertFalse(M.au_lancement("1.1.0"))
        Serveur.fichier = CONTENU
        self.chercher(annonce())
        next(self.maj.glob("*.exe")).write_bytes(b"abime sur le disque")
        self.assertFalse(M.au_lancement("1.1.0"))
        self.lance.assert_not_called()

    def test_version_refaite_ou_depassee(self):
        self.chercher(annonce())
        Serveur.fichier = autre = CONTENU[::-1]
        self.assertEqual(self.chercher(annonce(contenu=autre)).etape, "prete")
        self.chercher(annonce("1.3.0", autre))
        self.assertEqual(M.prete("1.1.0")["version"], "1.3.0")
        self.assertEqual(len(list(self.maj.glob("*.exe"))), 1)

    def test_rien_de_neuf_ou_depot_absent(self):
        for r in (annonce("1.1.0"), annonce("1.0.0")):
            self.assertEqual(self.chercher(r).etat()["version"], "")
        Serveur.statut = 404
        self.assertEqual(self.chercher({"message": "Not Found"}).etape, "a_jour")
        self.assertEqual(Serveur.plages, [])

    def test_version_portable_prevenue_seulement(self):
        with mock.patch.object(M, "installee", lambda: False):
            self.assertEqual(self.chercher(annonce()).etape, "a_la_main")
            self.assertFalse(M.au_lancement("1.1.0"))
        self.assertEqual(Serveur.plages, [])

    def test_installeur_bloque_l_appli_s_ouvre(self):
        self.chercher(annonce())
        self.lance.side_effect = OSError("bloqué par Windows")
        self.assertFalse(M.au_lancement("1.1.0"))

    def test_etat_illisible(self):
        self.maj.mkdir()
        for t in ("", "[]", "{", '{"version": "9.0", "fichier": "../../x.exe", "essayee": false}'):
            (self.maj / "etat.json").write_text(t, encoding="utf-8")
            self.assertFalse(M.au_lancement("1.1.0"))
        self.lance.assert_not_called()

    def test_bouton_installer(self):
        from ingenieur import fenetre
        from tests.test_fenetre import FauxVolant
        with mock.patch.object(config, "FICHIER", self.dossier / "config.ini"):
            pont = fenetre.Pont("1.1.0", FauxVolant())
            quitter = pont._quitter = mock.Mock()
            Serveur.reponse = annonce()
            pont._maj.chercher()
            self.assertEqual(json.loads(json.dumps(pont.etat()))["maj"]["etape"], "prete")
            self.assertIn("installer_maj", [a for a, _ in pont.panneau("appli")["boutons"]])
            pont._radio = mock.Mock()
            self.assertIn("coupe la radio", pont.agir("appli", "installer_maj"))
            self.assertIsNone(pont._a_installer)
            pont._radio = None
            with mock.patch.object(fenetre.threading, "Timer") as minuteur:
                self.assertIsNone(pont.agir("appli", "installer_maj"))
            minuteur.assert_called_once_with(0.3, quitter)
            self.assertEqual(pont._a_installer["version"], "1.2.0")


if __name__ == "__main__":
    unittest.main()
