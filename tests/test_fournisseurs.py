import configparser
import json
import unittest

import httpx

from ingenieur import fournisseurs
from ingenieur.fournisseurs import ErreurIA, IngenieurCompatible


def flux_sse(morceaux, usage=None):
    lignes = [f"data: {json.dumps({'choices': [{'delta': {'content': m}}]})}" for m in morceaux]
    if usage:
        lignes.append(f"data: {json.dumps({'choices': [], 'usage': usage})}")
    lignes.append("data: [DONE]")
    return ("\n\n".join(lignes) + "\n\n").encode()


class TestCompatible(unittest.TestCase):
    def test_reponse_en_flux_et_cout(self):
        recu = []

        def serveur(requete):
            corps = json.loads(requete.content)
            recu.append(corps)
            self.assertEqual(requete.headers["authorization"], "Bearer cle-test")
            self.assertEqual(corps["messages"][0]["role"], "system")
            return httpx.Response(200, content=flux_sse(["Six tours", " et demi."],
                                                        {"prompt_tokens": 1000, "completion_tokens": 10}))

        ing = IngenieurCompatible("openai", "gpt-6-luna", "cle-test", transport=httpx.MockTransport(serveur))
        morceaux = []
        r = ing.repondre("combien de tours ?", "SESSION : course", au_fil=morceaux.append)
        self.assertEqual(r, "Six tours et demi.")
        self.assertEqual(morceaux, ["Six tours", " et demi."])
        self.assertEqual(ing.dernier_usage["input_tokens"], 1000)
        self.assertGreater(ing.cout_total, 0)
        self.assertIn("max_completion_tokens", recu[0])
        self.assertEqual(recu[0]["reasoning_effort"], "low")

    def test_reessai_sans_options(self):
        appels = []

        def serveur(requete):
            corps = json.loads(requete.content)
            appels.append(corps)
            if "max_tokens" in corps:
                return httpx.Response(400, json={"error": {"message": "max_tokens is not supported"}})
            return httpx.Response(200, content=flux_sse(["OK"]))

        ing = IngenieurCompatible("mistral", "mistral-small-latest", "k", transport=httpx.MockTransport(serveur))
        self.assertEqual(ing.repondre("q", "t", au_fil=lambda x: None), "OK")
        self.assertEqual(len(appels), 2)

    def test_cle_refusee(self):
        ing = IngenieurCompatible("gemini", "gemini-3.8-flash", "k", transport=httpx.MockTransport(
            lambda r: httpx.Response(401, json={"error": {"message": "API key not valid"}})))
        with self.assertRaises(ErreurIA) as e:
            ing.repondre("q", "t", au_fil=lambda x: None)
        self.assertIn("Clé API Gemini refusée", str(e.exception))


class TestGeminiGratuit(unittest.TestCase):
    def test_limite_gratuite_passe_au_modele_suivant(self):
        modeles = []

        def serveur(requete):
            corps = json.loads(requete.content)
            modeles.append(corps["model"])
            self.assertEqual(corps["max_tokens"], 2000)  # la réflexion ne doit pas couper la réponse
            if corps["model"] == "gemini-3.8-flash":
                return httpx.Response(429, json={"error": {"message": "Resource has been exhausted (quota)"}})
            return httpx.Response(200, content=flux_sse(["Box ce tour."]))

        ing = IngenieurCompatible("gemini", "gemini-3.8-flash", "AIza-test", transport=httpx.MockTransport(serveur))
        self.assertEqual(ing.repondre("q", "t", au_fil=lambda x: None), "Box ce tour.")
        self.assertEqual(modeles, ["gemini-3.8-flash", "gemini-3.6-flash"])
        ing.repondre("q", "t", au_fil=lambda x: None)
        self.assertEqual(modeles[-1], "gemini-3.6-flash")  # pas de nouvel essai inutile sur le modèle épuisé
        ing._limite_a -= fournisseurs.REESSAI_LIMITE_S + 1
        ing.repondre("q", "t", au_fil=lambda x: None)
        self.assertEqual(modeles[-2], "gemini-3.8-flash")  # dix minutes après, on revient au modèle choisi

    def test_toutes_les_limites_atteintes(self):
        ing = IngenieurCompatible("gemini", "gemini-3.8-flash", "AIza-test", transport=httpx.MockTransport(
            lambda r: httpx.Response(429, json={"error": {"message": "quota"}})))
        with self.assertRaises(ErreurIA) as e:
            ing.repondre("q", "t", au_fil=lambda x: None)
        self.assertIn("Limite gratuite de Gemini", str(e.exception))

    def test_autre_ia_sans_changement_de_modele(self):
        appels = []
        ing = IngenieurCompatible("mistral", "mistral-small-latest", "k", transport=httpx.MockTransport(
            lambda r: appels.append(1) or httpx.Response(429, json={"error": {"message": "rate"}})))
        with self.assertRaises(ErreurIA):
            ing.repondre("q", "t", au_fil=lambda x: None)
        self.assertEqual(len(appels), 1)


class TestReglages(unittest.TestCase):
    def cfg(self, **cerveau):
        c = configparser.ConfigParser(interpolation=None)
        c.read_dict({"cerveau": {"mode": "abonnement", "modele": "claude-haiku-5-5", "effort": "low",
                                 "cle_api": "", **cerveau}})
        return c

    def test_gemini_toujours_en_api(self):
        c = self.cfg(fournisseur="gemini", mode_gemini="abonnement")
        self.assertEqual(fournisseurs.mode_choisi(c), "api")
        self.assertEqual(fournisseurs.modele(c), "gemini-3.8-flash")

    def test_creation_selon_fournisseur(self):
        ing = fournisseurs.creer(self.cfg(fournisseur="mistral", cle_mistral="k"), "consignes")
        self.assertIsInstance(ing, IngenieurCompatible)
        from ingenieur.codex_cli import IngenieurCodex
        self.assertIsInstance(fournisseurs.creer(self.cfg(fournisseur="openai"), "c"), IngenieurCodex)
        with self.assertRaises(ErreurIA):
            fournisseurs.creer(self.cfg(fournisseur="grok"), "c")  # pas de clé


if __name__ == "__main__":
    unittest.main()
