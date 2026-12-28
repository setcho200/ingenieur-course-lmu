"""ChatGPT par l'abonnement, via Codex : sans Codex installé, on simule ses réponses."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ingenieur import codex_cli, config


def sortie(texte=None, erreur=None):
    lignes = [{"type": "thread.started"}, {"type": "turn.started"}]
    if texte:
        lignes += [{"type": "item.completed", "item": {"type": "agent_message", "text": texte}},
                   {"type": "turn.completed", "usage": {"input_tokens": 900, "output_tokens": 8}}]
    if erreur:
        lignes.append({"type": "turn.failed", "error": {"message": erreur}})
    return subprocess.CompletedProcess([], 0 if texte else 1, "\n".join(json.dumps(x) for x in lignes), "")


class TestCodex(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        p = mock.patch.object(config, "dossier", lambda: Path(dossier.name))
        p.start()
        self.addCleanup(p.stop)
        codex_cli._leger["ok"] = True
        self.appels = []

    def lancer(self, *reponses):
        reponses = list(reponses)

        def faux(arguments, entree=None, delai=30):
            self.appels.append((arguments, entree))
            return reponses.pop(0)
        return mock.patch.object(codex_cli, "_lancer", faux)

    def test_nos_consignes_remplacent_celles_de_programmeur(self):
        with self.lancer(sortie("Box dans deux tours.")):
            inge = codex_cli.IngenieurCodex(consignes="Tu es l'ingénieur de course.")
            r = inge.repondre("On rentre quand ?", "SESSION : course", au_fil=lambda x: None)
        self.assertEqual(r, "Box dans deux tours.")
        arguments, entree = self.appels[0]
        reglage = next(a for a in arguments if a.startswith("model_instructions_file="))
        self.assertEqual(Path(reglage.split("=", 1)[1]).read_text(encoding="utf-8"), "Tu es l'ingénieur de course.")
        self.assertNotIn('"', reglage)  # pas de guillemets : rien à échapper dans le .cmd de Windows
        for option in ("--ignore-user-config", "shell_tool", "--ephemeral", "read-only"):
            self.assertIn(option, arguments)
        self.assertEqual(arguments[arguments.index("-m") + 1], codex_cli.MODELE_RAPIDE)
        self.assertNotIn("consignes", entree)
        self.assertEqual(inge.dernier_usage["input_tokens"], 900)
        self.assertTrue(inge.abonnement)

    def test_vieux_codex_sans_les_options(self):
        with self.lancer(sortie(erreur="Unknown feature flag: shell_tool"), sortie("OK")):
            r, _ = codex_cli.demander("question", "gpt-6-luna", consignes="Réponds court.")
        self.assertEqual(r, "OK")
        arguments, entree = self.appels[1]
        self.assertNotIn("--ignore-user-config", arguments)
        self.assertIn("<consignes>", entree)  # les consignes passent alors devant la question
        self.assertFalse(codex_cli._leger["ok"])

    def test_modele_refuse_par_l_abonnement(self):
        with self.lancer(sortie(erreur="The 'gpt-6-luna' model is not supported when using Codex with a ChatGPT account."),
                         sortie("OK")):
            codex_cli.demander("question", "gpt-6-luna", consignes="c")
        self.assertIn("-m", self.appels[0][0])
        self.assertNotIn("-m", self.appels[1][0])  # Codex choisit alors le modèle de l'abonnement

    def test_limite_de_l_abonnement(self):
        with self.lancer(sortie(erreur="You've hit your usage limit.")):
            with self.assertRaises(codex_cli.ErreurCodex) as e:
                codex_cli.demander("q", "", consignes="c")
        self.assertIn("Limite d'utilisation", str(e.exception))
        self.assertEqual(len(self.appels), 1)


if __name__ == "__main__":
    unittest.main()
