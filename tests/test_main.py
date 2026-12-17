"""Tests automatisés du menu interactif AI Business Agent."""

import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from src import main as app


ROOT = Path(__file__).resolve().parents[1]


class MenuTests(unittest.TestCase):
    def run_app(self, answers):
        output = StringIO()
        with patch("builtins.input", side_effect=answers), redirect_stdout(output):
            app.main()
        return output.getvalue()

    def test_quit_displays_menu_and_exits(self):
        output = self.run_app(["6"])
        for option in (
            "1. Rechercher une idée de business",
            "2. Analyser un marché",
            "3. Créer une publication Facebook",
            "4. Trouver des idées de revenus",
            "6. Quitter",
        ):
            self.assertIn(option, output)
        self.assertIn("Merci d'avoir utilisé AI Business Agent", output)

    def test_invalid_choice_is_rejected(self):
        output = self.run_app(["9", "6"])
        self.assertIn("Choix invalide", output)

    def test_all_four_actions_are_available(self):
        output = self.run_app(
            ["1", "artisanat", "2", "café local", "3", "cours de yoga", "4", "design", "6"]
        )
        self.assertIn("Créer un service spécialisé dans artisanat", output)
        self.assertIn("Trame d'analyse pour : café local", output)
        self.assertIn("Brouillon de publication Facebook", output)
        self.assertIn("cours de yoga", output)
        self.assertIn("compétences ou ressources (design)", output)

    def test_empty_answers_are_reprompted(self):
        output = self.run_app(["1", "   ", "jardinage", "6"])
        self.assertIn("Veuillez saisir une réponse", output)
        self.assertIn("jardinage", output)

    def test_program_runs_as_documented_command(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "src" / "main.py")],
            input="6\n",
            text=True,
            capture_output=True,
            cwd=ROOT,
            timeout=5,
            check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("6. Quitter", result.stdout)
        self.assertIn("Merci d'avoir utilisé AI Business Agent", result.stdout)


if __name__ == "__main__":
    unittest.main()
