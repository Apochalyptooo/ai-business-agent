import json
import unittest
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from src import main, prospection

LOCAL = dict(siret="00000000000001", code_postal="01234", activite_principale="10.71C",
             etat_administratif="A", statut_diffusion_etablissement="O")
ENTREPRISE = dict(nom_complet="Commerce fictif", statut_diffusion="O",
                  etat_administratif="A", siege=LOCAL)


class ProspectionTests(unittest.TestCase):
    def test_filtre_et_dedoublonne(self):
        locaux = [LOCAL, dict(LOCAL, code_postal="75001", siret="00000000000002"),
                  dict(LOCAL, etat_administratif="F", siret="00000000000003"),
                  dict(LOCAL, activite_principale="56.10C", siret="00000000000004"),
                  dict(LOCAL, statut_diffusion_etablissement="P", siret="00000000000005")]
        data = {"results": [dict(ENTREPRISE, matching_etablissements=locaux)]}
        self.assertEqual(list(prospection.filtrer(data, "01234", "10.71C")), [LOCAL["siret"]])

    def test_enseigne_locale_preferee(self):
        data = {"results": [dict(ENTREPRISE, siege=dict(LOCAL, liste_enseignes=["Enseigne fictive"]))]}
        self.assertEqual(prospection.filtrer(data, "01234", "10.71C")[LOCAL["siret"]][0],
                         "Enseigne fictive")

    @patch("src.prospection.urlopen")
    def test_requete_annuaire(self, appel):
        appel.return_value = BytesIO(json.dumps({"results": [ENTREPRISE]}).encode())
        self.assertIn(LOCAL["siret"], prospection.rechercher("01234", "10.71C"))
        url = urlparse(appel.call_args.args[0])
        self.assertEqual(url.hostname, "recherche-entreprises.api.gouv.fr")
        self.assertEqual(parse_qs(url.query), {
            "activite_principale": ["10.71C"], "code_postal": ["01234"],
            "etat_administratif": ["A"], "per_page": ["10"],
        })
        self.assertEqual(appel.call_args.kwargs["timeout"], 12)

    def test_diffusion_partielle(self):
        data = {"results": [dict(ENTREPRISE, statut_diffusion="P")]}
        self.assertFalse(prospection.filtrer(data, "01234", "10.71C"))

    def test_code_invalide(self):
        with patch("src.prospection.urlopen") as appel, self.assertRaises(ValueError):
            prospection.rechercher("1234", "10.71C")
        appel.assert_not_called()

    def parcours(self, reponses):
        sortie = StringIO()
        with patch("builtins.input", side_effect=reponses), redirect_stdout(sortie):
            main.main()
        return sortie.getvalue()

    @patch("src.prospection.rechercher", side_effect=TimeoutError)
    def test_panne(self, recherche):
        self.assertIn("indisponible", self.parcours(["7", "1", "01234", "6"]))

    @patch("src.prospection.rechercher", return_value={})
    def test_aucun_resultat(self, recherche):
        self.assertIn("Aucun établissement", self.parcours(["7", "1", "01234", "6"]))

    @patch("src.prospection.rechercher", return_value={LOCAL["siret"]: ("Test", "Ville")})
    @patch("src.devis.charger_prix", return_value=dict(creation_site=100.01, forfait_mensuel=5,
           page_supplementaire=1, fiche_google_maps=2, formulaire_devis_rendez_vous=3))
    def test_parcours_devis(self, prix, recherche):
        sortie = self.parcours(["7", "1", "01234", "1", "oui", "0", "n", "n", "6"])
        for attendu in ("Devis pour Test", "50,01 €", "Solde : 50 €", "160,01 €", "Brouillon"):
            self.assertIn(attendu, sortie)
