"""Tests du calculateur de devis, avec des prix fictifs."""

import json
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal

from src.devis import calculer_devis, charger_prix

PRIX_FICTIFS = {
    "creation_site": 100,
    "forfait_mensuel": 10,
    "page_supplementaire": 5,
    "fiche_google_maps": 7,
    "formulaire_devis_rendez_vous": 9,
}


class DevisTests(unittest.TestCase):
    def test_devis_sans_option(self):
        devis = calculer_devis(PRIX_FICTIFS)
        self.assertEqual(devis["paiement_unique"], 100)
        self.assertEqual(devis["acompte"], 50)
        self.assertEqual(devis["total_12_mois"], 220)
        self.assertEqual(devis["total_24_mois"], 340)

    def test_devis_avec_options(self):
        devis = calculer_devis(PRIX_FICTIFS, 2, True, True)
        self.assertEqual(devis["options"], 26)
        self.assertEqual(devis["paiement_unique"], 126)
        self.assertEqual(devis["total_12_mois"], 246)

    def test_pages_negatives_refusees(self):
        with self.assertRaises(ValueError):
            calculer_devis(PRIX_FICTIFS, -1)

    def test_chargement_fichier_prive(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "prix_prives.json"
            chemin.write_text(json.dumps(PRIX_FICTIFS), encoding="utf-8")
            self.assertEqual(charger_prix(chemin), PRIX_FICTIFS)

    def test_arrondi_acompte_et_solde(self):
        prix = dict(PRIX_FICTIFS, creation_site=100.01)
        devis = calculer_devis(prix)
        self.assertEqual(devis["acompte"], Decimal("50.01"))
        self.assertEqual(devis["solde"], Decimal("50.00"))
        self.assertEqual(devis["acompte"] + devis["solde"], devis["paiement_unique"])

    def test_prix_invalides(self):
        for valeur in (True, float("nan"), float("inf"), -1, 0.001, "10"):
            with self.subTest(valeur=valeur), self.assertRaises(ValueError):
                calculer_devis(dict(PRIX_FICTIFS, creation_site=valeur))

    def test_pages_non_entieres(self):
        for pages in (1.5, True):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                calculer_devis(PRIX_FICTIFS, pages)

    def test_fichier_absent(self):
        with self.assertRaises(FileNotFoundError):
            charger_prix(Path("/tmp/prix-inexistant-xyz.json"))


if __name__ == "__main__":
    unittest.main()
