"""La récolte locale : ce qui est gardé, ce qui ne l'est jamais, et le droit de tout effacer."""

import configparser
import json
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from ingenieur import config, recolte

JOUR = "2026-12-20"


def tour(num, **plus):
    return {"num": num, "temps": 212.3, "secteurs": [73.0, 68.0, 71.3], "conso_l": 6.3, "propre": True, "pilote": "Jean Dupont",
            "ecarts": {"3": -4.6}, "fin_et": 400.0, "passages": [0.0, 1.0], **plus}


def session(**plus):
    return {"v": 1, "debut": f"{JOUR} 21:00:00", "circuit": "Circuit de la Sarthe", "type": "course 1", "est_course": True,
            "simulation": False, "longueur_m": 13626.0, "heure_du_jour": "15:12", "voiture": "Ferrari 499P #50", "classe": "Hypercar",
            "id": "1", "tours": [tour(1), tour(2, pilote="Marie Durand"), tour(3)],
            "arrets": [{"tour": 2, "duree_arret_s": 44.5, "secret": "x"}],
            "voitures": {"3": {"nom": "Écurie Martin #6", "position": 1}}, "trace": [[1, 2]], "vitesses": {}, "nouveau_champ": "secret", **plus}


OU = {"debut": f"{JOUR} 21:00:00", "circuit": "Circuit de la Sarthe", "type": "course 1", "tour": 4, "vitesse_kmh": 210,
      "ecart_derriere_s": 0.6}
RADIO = [
    {"h": "23:59:30", "genre": "annonce", "texte": "Écart derrière, six dixièmes.", "categorie": "rivaux", "coupe": True, "situation": OU,
     "appli": {"version": "0.10.0", "ia": "claude-haiku-5-5"}},
    {"h": "23:59:40", "genre": "pilote", "texte": "Parle moins Jean.", "situation": OU},
    {"h": "23:59:50", "genre": "pilote", "texte": "Combien il me reste d'essence ?"},
    {"h": "23:59:55", "genre": "ingenieur", "texte": "Ça va, Dupont."},
    {"h": "00:00:20", "genre": "pilote", "texte": "Oui mais combien de tours d'essence ?"},
    {"h": "00:01:00", "genre": "pilote", "texte": "Parle moins."},
    {"h": "00:02:00", "genre": "pilote", "texte": "Écris à jean@exemple.fr ou au 06 12 34 56 78."},
]


class TestRecolte(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dossier = Path(temp.name)
        self.cfg = configparser.ConfigParser(interpolation=None)
        self.cfg.read_dict(config.DEFAUTS)
        self.poser_session("a", session())
        self.poser_radio(f"{JOUR}_23h59m20.jsonl", RADIO)

    def poser_session(self, nom, contenu):
        (self.dossier / "courses").mkdir(exist_ok=True)
        (self.dossier / "courses" / f"{nom}.json").write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")

    def poser_radio(self, nom, lignes):
        (self.dossier / "radio").mkdir(exist_ok=True)
        (self.dossier / "radio" / nom).write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lignes), encoding="utf-8")

    def recolter(self):
        return recolte.recolter(self.dossier, self.cfg)

    def fiches(self, genre):
        return [json.loads(f.read_text(encoding="utf-8")) for f in sorted((self.dossier / "recolte" / genre).glob("*.json"))]

    def test_stop_est_une_regle_pas_une_phrase_personnelle(self):
        for phrase in ("Stop.", "Tais-toi."):
            c = recolte.consigne(phrase)
            self.assertEqual((c["type"], c["volume"]), ("regle", "urgences"), phrase)

    def test_fiche_de_piste_sans_aucun_nom(self):
        self.recolter()
        f, = self.fiches("piste")
        self.assertEqual((f["circuit"], f["voiture"], f["mois"]), ("le_mans", "Ferrari 499P", "2026-12"))
        self.assertEqual([t["pilote"] for t in f["tours"]], [1, 2, 1])
        self.assertEqual(f["arrets"], [{"tour": 2, "duree_arret_s": 44.5}])
        brut = json.dumps(f, ensure_ascii=False)
        for interdit in ("Dupont", "Durand", "Martin", "secret", "ecarts", JOUR, "21:00", "15:12"):
            self.assertNotIn(interdit, brut)

    def test_un_nom_d_equipe_n_est_pas_pris_pour_un_modele(self):
        self.poser_session("a", session(voiture="Team Dupont"))
        self.recolter()
        self.assertIsNone(self.fiches("piste")[0]["voiture"])

    def test_personne_n_a_donne_son_accord(self):
        self.recolter()
        for genre in recolte.FICHES:
            self.assertEqual([f["accord"] for f in self.fiches(genre)], [None], genre)

    def test_reactions_sans_aucune_phrase(self):
        self.recolter()
        f, = self.fiches("reactions")
        faits = f["faits"]
        self.assertTrue(faits[0]["coupe"])
        self.assertEqual(faits[0]["session"], self.fiches("piste")[0]["id"])
        self.assertEqual(faits[0]["situation"], {"tour": 4, "vitesse_kmh": 210, "ecart_derriere_s": 0.6})
        self.assertEqual([x["consigne"]["volume"] for x in faits if x.get("consigne")], ["moins", "moins"])
        self.assertEqual(faits[4]["redemande"], ["carburant"])      # 30 s après, en passant minuit
        self.assertEqual(faits[2]["redemande"], [])
        self.assertEqual(f["appli"], {"version": "0.10.0", "ia": "claude-haiku-5-5"})
        brut = json.dumps(f, ensure_ascii=False)
        for x in RADIO:
            self.assertNotIn(x["texte"], brut)
        self.assertNotIn("Dupont", brut)

    def test_les_mots_du_pilote_ne_vont_que_dans_les_textes(self):
        self.assertEqual(recolte.consigne("À partir de maintenant donne-moi l'écart avec Paul"), {"type": "personnelle"})
        self.assertIsNone(recolte.consigne("Combien il me reste d'essence ?"))

    def test_textes_masques(self):
        self.cfg.set("ingenieur", "prenom", "Tancrède")
        self.poser_radio(f"{JOUR}_23h59m20.jsonl", RADIO + [{"h": "00:03:00", "genre": "ingenieur", "texte": "Bien joué Tancrède."}])
        self.recolter()
        brut = json.dumps(self.fiches("textes")[0], ensure_ascii=False)
        self.assertIn("Parle moins [nom].", brut)
        self.assertIsNone(re.search("Dupont|Tancrède|exemple|34 56", brut))

    def test_relancer_ne_refait_que_ce_qui_a_change(self):
        self.assertEqual(self.recolter(), 2)
        self.assertEqual(self.recolter(), 0)
        journal = self.dossier / "radio" / f"{JOUR}_23h59m20.jsonl"
        journal.rename(journal.with_name(f"{JOUR}_23h59m20.lu.jsonl"))     # relu après la session : même radio
        self.assertEqual(self.recolter(), 0)
        self.poser_session("a", session(tours=[tour(1)]))
        os.utime(self.dossier / "courses" / "a.json", (time.time() + 5, time.time() + 5))
        self.assertEqual(self.recolter(), 1)
        self.assertEqual(len(self.fiches("piste")), 1)

    def test_la_fiche_survit_a_l_effacement_du_journal(self):
        self.recolter()
        (self.dossier / "radio" / f"{JOUR}_23h59m20.jsonl").unlink()
        self.recolter()
        self.assertEqual(len(self.fiches("reactions")), 1)

    def test_refus(self):
        self.cfg.set("donnees", "recolte", "non")
        self.assertEqual(self.recolter(), 0)
        self.assertFalse((self.dossier / "recolte").exists())

    def test_tout_effacer(self):
        self.recolter()
        avant = json.loads((self.dossier / "recolte" / "etat.json").read_text(encoding="utf-8"))["installation"]
        recolte.effacer(self.dossier)
        self.recolter()
        for genre in recolte.FICHES:
            self.assertEqual(self.fiches(genre), [])     # les vieilles sessions ne reviennent pas
        self.assertNotIn(avant, (self.dossier / "recolte" / "etat.json").read_text(encoding="utf-8"))
        self.assertTrue((self.dossier / "courses" / "a.json").exists())
        self.poser_session("b", session(debut="2099-01-01 10:00:00"))
        self.assertEqual(self.recolter(), 1)

    def test_consigne_comprise_par_l_ia(self):
        c = {"texte": "Il aime entendre les secteurs.", "muets": [], "volume": None, "portee": "toujours", "origine": "dit"}
        (self.dossier / "pilote.json").write_text(json.dumps({"consignes": [
            {**c, "cree": f"{JOUR} 23:59"}, {**c, "texte": "Une autre fois.", "cree": "2026-11-01 10:00"}]}), encoding="utf-8")
        self.recolter()
        self.assertEqual(len(self.fiches("reactions")[0]["consignes_comprises_par_l_ia"]), 1)
        self.assertEqual(self.fiches("textes")[0]["consignes_comprises_par_l_ia"], ["Il aime entendre les secteurs."])

    def test_bilan(self):
        self.recolter()
        b = (self.dossier / "recolte" / "bilan.txt").read_text(encoding="utf-8")
        self.assertIn("1 session dans le jeu, 3 tours.", b)
        self.assertIn("Parle moins : seulement ce qui compte vraiment. 2 fois, dans 1 radio", b)
        self.assertIn("rivaux : 1 sur 1", b)
        self.assertIn("dont 1 juste après une première réponse", b)

    def test_aucun_reseau(self):
        code = Path(recolte.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(code, r"(?m)^\s*(import|from) (socket|urllib|http|requests|anthropic|webbrowser)")

    def test_situation_jamais_bloquante(self):
        self.assertEqual(recolte.situation(None), {})
        self.assertEqual(recolte.situation(SimpleNamespace(dernier=None)), {})


if __name__ == "__main__":
    unittest.main()
