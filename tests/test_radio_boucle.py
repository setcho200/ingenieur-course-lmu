"""La boucle de la radio de bout en bout, sans micro, sans carte son et sans IA : ce que le pilote dit, ce qu'il entend."""

import json
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.modules.setdefault("sounddevice", types.ModuleType("sounddevice"))

from banc import scenarios  # noqa: E402
from ingenieur import agents, config, recolte  # noqa: E402


class Parole:
    debut_lecture_s = 0.1
    annule = False  # le pilote n'a pas coupé la parole

    def __init__(self, voix):
        self.voix, self.texte, self.fini = voix, "", threading.Event()

    def ajouter(self, morceau):
        self.texte += morceau

    def terminer(self, remplacement=None):
        self.texte = remplacement or self.texte
        self.fini.set()

    def attendre(self, interrompre=None):
        self.fini.wait(5)
        self.voix.dits.append(self.texte)
        return False


class Voix:
    moteur = dernier_moteur = "windows"
    sortie_trouvee = True

    def __init__(self, dits):
        self.dits = dits

    def dire(self, texte, interrompre=None):
        self.dits.append(texte)
        return False

    def bip(self, aigu=True):
        pass

    def parole(self):
        return Parole(self)


class Cerveau:
    """Répond une phrase et, si on lui parle de vibreurs, ajoute la ligne cachée."""

    abonnement = True
    premier_mot_s = 0.1
    consignes = ""
    recus = []

    def __init__(self):
        self.echanges = []

    def repondre(self, question, tableau, afficher=print, au_fil=None):
        Cerveau.recus.append((question, tableau))
        reponse = "Ça marche." + ("\n[RETENIR toujours | limites | Vibreurs exprès.]" if "vibreurs" in question else "")
        for m in reponse:
            au_fil(m)
        self.echanges.append((question, reponse))
        return reponse


class TestBoucle(unittest.TestCase):
    def jouer(self, phrases, en_piste=True):
        from ingenieur import moteur
        suivi = scenarios.construire("course")[0]
        dits, journal, file = [], [], list(phrases)
        Cerveau.recus = []
        with tempfile.TemporaryDirectory() as d:
            cfg = config.configparser.ConfigParser(interpolation=None)
            cfg.read_dict(config.DEFAUTS)
            radio = moteur.Radio(cfg, None, lambda t, g: journal.append((g, t)))
            appuis = {"n": 0}

            def appuye():
                """Le bouton : enfoncé un instant pour chaque phrase, quand la radio n'a plus rien à dire."""
                appuis["n"] += 1
                if not file:
                    if appuis["n"] > 60 and radio.rappels.empty():
                        radio.arret.set()
                    return False
                return appuis["n"] % 40 < 2

            class Ecoute:
                def transcrire(self, son):
                    appuis["n"] = 2
                    return file.pop(0)
            fausse_voix = types.ModuleType("ingenieur.voix")
            fausse_voix.Voix = types.SimpleNamespace(depuis_config=lambda v, agent="ingenieur": Voix(dits))
            micro = types.SimpleNamespace(demarrer=lambda: None, arreter=lambda: [0] * 16000)
            radio.appuye = appuye
            with mock.patch.object(moteur, "charger_ecoute", lambda *a: Ecoute()), \
                    mock.patch.object(moteur, "ouvrir_suivi", lambda nom: suivi), \
                    mock.patch.object(moteur, "Enregistreur", lambda *a: micro), \
                    mock.patch.object(moteur, "trouver_micro", lambda x: None), \
                    mock.patch.object(moteur, "creer_ingenieur", lambda cfg, agent=None: Cerveau()), \
                    mock.patch.object(moteur, "FIN_ENREGISTREMENT_S", 0), \
                    mock.patch.object(suivi, "pret", lambda: en_piste), \
                    mock.patch.object(suivi, "arreter", lambda: None), \
                    mock.patch.object(config, "dossier", lambda: Path(d)), \
                    mock.patch.dict(sys.modules, {"ingenieur.voix": fausse_voix}):
                radio.run()
                time.sleep(0.05)
            erreurs = [t for g, t in journal if g == "erreur"]
            self.assertEqual(erreurs, [])
            recolte.recolter(Path(d), cfg)
            self.reactions = [json.loads(f.read_text(encoding="utf-8")) for f in (Path(d) / "recolte" / "reactions").glob("*.json")]
            journaux = "".join(f.read_text(encoding="utf-8") for f in (Path(d) / "radio").glob("*.jsonl"))
        return dits, radio, journaux

    def test_consigne_en_piste_sans_ia(self):
        dits, radio, ecrit = self.jouer(["Parle moins.", "Où je perds du temps ?"])
        self.assertIn("Reçu, je parle moins.", dits)
        self.assertEqual([q for q, _ in Cerveau.recus], ["Où je perds du temps ?"])
        self.assertIn("CE QUE TON PILOTE T'A DEMANDÉ", Cerveau.recus[0][1])
        self.assertEqual(radio.memoire.volume, "moins")
        self.assertIn("Où je perds du temps", ecrit)
        r, = self.reactions    # la même radio, telle que la récolte la range
        pilote = [f for f in r["faits"] if f["genre"] == "pilote"]
        self.assertEqual(pilote[0]["consigne"]["volume"], "moins")
        self.assertGreaterEqual(pilote[0]["situation"]["tour"], 1)
        self.assertTrue(r["appli"]["ia"])

    def test_consigne_reperee_par_l_ia(self):
        dits, radio, _ = self.jouer(["Les vibreurs c'est voulu, t'inquiète."])
        self.assertIn("Ça marche.", [d.strip() for d in dits])
        self.assertFalse(any("RETENIR" in d for d in dits))
        self.assertEqual(radio.memoire.muets, {"limites"})
        self.assertFalse(any("RETENIR" in r for c in radio.cerveaux.values() for _, r in c.echanges))

    def test_au_garage_on_peut_discuter(self):
        dits, _, _ = self.jouer(["T'as trop insisté sur mes freins aujourd'hui."], en_piste=False)
        self.assertIn("Ça marche.", dits)
        self.assertIn("n'est pas en piste", Cerveau.recus[0][1])

    def test_grosse_analyse_rappelle(self):
        dits, radio, _ = self.jouer(["Stratège, analyse ma stratégie jusqu'à la fin."])
        i = dits.index("Je regarde ça, je reviens vers toi.")
        self.assertIn("Ça marche.", dits[i + 1:])
        self.assertIn(agents.STRATEGIE, radio.derniers)


if __name__ == "__main__":
    unittest.main()
