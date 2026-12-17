"""Tests automatisés du menu interactif AI Business Agent."""

import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from src import main as app


class MenuTests(unittest.TestCase):
    def run_app(self, answers):
        output = StringIO()
        with patch("builtins.input", side_effect=answers), redirect_stdout(output):
            app.main()
        return output.getvalue()

    def test_quit_displays_menu_and_exits(self):
        output = self.run_app(["5"])
        self.assertIn("1. Rechercher une idée de business", output)
        self.assertIn("5. Quitter", output)
        self.assertIn("Merci d'avoir utilisé AI Business Agent", output)

    def test_invalid_choice_is_rejected(self):
        output = self.run_app(["9", "5"])
        self.assertIn("Choix invalide", output)

    def test_all_four_actions_are_available(self):
        output = self.run_app(
            ["1", "artisanat", "2", "café local", "3", "cours de yoga", "4", "design", "5"]
        )
        self.assertIn("Créer un service spécialisé dans artisanat", output)
        self.assertIn("Trame d'analyse pour : café local", output)
        self.assertIn("Brouillon de publication Facebook", output)
        self.assertIn("cours de yoga", output)
        self.assertIn("compétences ou ressources (design)", output)

    def test_empty_answers_are_reprompted(self):
        output = self.run_app(["1", "   ", "jardinage", "5"])
        self.assertIn("Veuillez saisir une réponse", output)
        self.assertIn("jardinage", output)


if __name__ == "__main__":
    unittest.main()
