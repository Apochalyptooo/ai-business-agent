import json
import unittest
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from unittest.mock import patch
from urllib.error import HTTPError

from src import ia, main


def reponse(texte="Brouillon fictif", statut="completed"):
    return BytesIO(json.dumps({
        "status": statut,
        "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": texte}]},
        ],
    }).encode())


class TestsIA(unittest.TestCase):
    def lancer(self, valeurs, environnement):
        sortie = StringIO()
        with patch.dict("os.environ", environnement, clear=True), patch("builtins.input", side_effect=valeurs):
            with redirect_stdout(sortie):
                main.main()
        return sortie.getvalue()

    @patch("src.ia.urlopen")
    def test_sans_configuration(self, appel):
        sortie = self.lancer(["8", "6"], {})
        self.assertIn("IA désactivée", sortie)
        appel.assert_not_called()

    @patch("src.ia.urlopen")
    def test_annulation(self, appel):
        sortie = self.lancer(["8", "1", "boulangeries", "non", "6"],
                             {"OPENAI_API_KEY": "fictive", "OPENAI_MODEL": "test"})
        self.assertIn("Génération annulée", sortie)
        appel.assert_not_called()

    @patch("src.ia.urlopen")
    def test_confirmation(self, appel):
        appel.return_value = reponse()
        sortie = self.lancer(["8", "2", "boulangeries", "oui", "6"],
                             {"OPENAI_API_KEY": "fictive", "OPENAI_MODEL": "test"})
        self.assertIn("Brouillon fictif", sortie)
        self.assertNotIn("fictive", sortie)
        appel.assert_called_once()
        requete = appel.call_args.args[0]
        self.assertEqual(requete.full_url, ia.API)
        self.assertEqual(requete.get_method(), "POST")
        corps = json.loads(requete.data)
        self.assertFalse(corps["store"])
        self.assertEqual(corps["max_output_tokens"], 1200)
        self.assertIn("boulangeries", corps["input"])

    @patch("src.ia.urlopen")
    def test_erreur_api_ne_divulgue_pas_le_corps(self, appel):
        appel.side_effect = HTTPError(ia.API, 429, "secret fictif", {}, None)
        with self.assertRaisesRegex(ia.ErreurIA, "quota ou les crédits"):
            ia.generer_brouillon("1", "commerce", cle="secret", modele="test")

    @patch("src.ia.urlopen")
    def test_reponse_incomplete(self, appel):
        appel.return_value = reponse(statut="incomplete")
        with self.assertRaisesRegex(ia.ErreurIA, "incomplète"):
            ia.generer_brouillon("1", "commerce", cle="fictive", modele="test")

    @patch("src.ia.urlopen")
    def test_entree_invalide(self, appel):
        with self.assertRaises(ValueError):
            ia.generer_brouillon("1", "x" * 2001, cle="fictive", modele="test")
        appel.assert_not_called()

    @patch("src.ia.urlopen")
    def test_reponse_illisible(self, appel):
        appel.return_value = BytesIO(b"non json")
        with self.assertRaisesRegex(ia.ErreurIA, "illisible"):
            ia.generer_brouillon("1", "commerce", cle="fictive", modele="test")

    @patch("src.ia.urlopen")
    def test_panne_reseau(self, appel):
        appel.side_effect = TimeoutError
        with self.assertRaisesRegex(ia.ErreurIA, "Connexion"):
            ia.generer_brouillon("1", "commerce", cle="fictive", modele="test")
        appel.assert_called_once()
