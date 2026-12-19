"""Tests hors réseau : API, fusion, audit, erreurs, cache, reprise et permissions."""
import csv
from contextlib import redirect_stdout, redirect_stderr
from datetime import date
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from src.prospection_locale import audit, cli, modeles, sources, stockage, transport

VILLE = sources.Ville("Orléans", "45234", ["45000", "45100"], "45")
INFO = modeles.metier_info("coiffeur")
HTML_BON = """<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body>Salon Fictif <a href="tel:+33123456789">Téléphone</a>
<p>Horaires : lundi 09:00 - 18:00</p><footer>© 2026 Salon Fictif</footer></body></html>"""
HTML_FAIBLE = "<html><body>Salon Fictif <footer>Copyright 2019</footer></body></html>"


def commerce(numero=0, **kwargs):
    return modeles.Commerce(f"Salon Fictif {numero:02}", "Coiffeur",
                            f"{numero + 1} rue Exemple 45000 Orléans", **kwargs)


def etablissement(numero=0, **changements):
    return dict({"commune": "45234", "code_postal": "45000",
                 "siret": f"{numero + 1:014}", "etat_administratif": "A",
                 "statut_diffusion_etablissement": "O", "activite_principale": "96.02A",
                 "nom_commercial": f"Salon Fictif {numero:02}",
                 "adresse": f"{numero + 1} RUE EXEMPLE 45000 ORLEANS"}, **changements)


def entreprise(local, **changements):
    return dict({"nom_complet": "Société fictive", "etat_administratif": "A",
                 "statut_diffusion": "O", "nature_juridique": "5499",
                 "matching_etablissements": [local]}, **changements)


def osm_element(n, **tags):
    return {"type": "node", "id": n + 100, "tags": dict({
        "name": f"Salon Fictif {n:02}", "addr:housenumber": str(n + 1),
        "addr:street": "rue Exemple", "addr:postcode": "45000", "addr:city": "Orléans",
        "contact:phone": "+33123456789",
    }, **tags)}


class FauxClient:
    timeout = 5

    def __init__(self, nombre=25):
        self.appels = []
        self.nombre = nombre
        self.osm_en_panne = False

    def json(self, url, **kwargs):
        self.appels.append((url, kwargs))
        hote = urlsplit(url).hostname
        if hote == "geo.api.gouv.fr":
            return [{"nom": "Orléans", "code": "45234", "codesPostaux": ["45000", "45100"],
                     "codeDepartement": "45"}]
        if hote == "overpass.private.coffee":
            if self.osm_en_panne:
                raise transport.ErreurReseau("HTTP 503", statut=503)
            elements = []
            for n in range(self.nombre):
                tags = {}
                if 5 <= n < 10:
                    tags["website"] = f"https://facebook.com/salon-fictif-{n}"
                elif 10 <= n < 15:
                    tags["website"] = f"http://faible{n}.example.com/"
                elif 15 <= n < 20:
                    tags["website"] = f"https://bon{n}.example.com/"
                elements.append(osm_element(n, **tags))
            return {"elements": elements}
        if hote == "recherche-entreprises.api.gouv.fr":
            return {"results": [entreprise(etablissement(0))], "total_pages": 1}
        if hote == "www.googleapis.com":
            return {"lighthouseResult": {"categories": {"performance": {"score": 0.9}}}}
        if hote == "places.googleapis.com":
            return {"places": [{"displayName": {"text": "Donnée Google non exportable"},
                               "formattedAddress": "Adresse Google fictive",
                               "nationalPhoneNumber": "0102030405", "websiteUri": "https://google.example.com"}]}
        raise AssertionError(f"Appel imprévu : {hote}")


class BaseLocale(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dossier = Path(self.temp.name)
        self.stockage = stockage.Stockage(self.dossier / "test.sqlite3")

    def tearDown(self):
        self.stockage.close()
        self.temp.cleanup()


class TestSources(BaseLocale):
    def test_commune_et_cache(self):
        client = FauxClient()
        self.assertEqual(sources.chercher_ville(client, self.stockage, "Orleans"), VILLE)
        self.assertEqual(sources.chercher_ville(client, self.stockage, "Orléans"), VILLE)
        self.assertEqual(len(client.appels), 1)

    def test_commune_ambigue(self):
        client = Mock()
        client.json.return_value = [{"nom": "Ville", "code": "01001", "codeDepartement": "01"},
                                    {"nom": "Ville", "code": "02001", "codeDepartement": "02"}]
        with self.assertRaisesRegex(ValueError, "ambiguë"):
            sources.chercher_ville(client, self.stockage, "Ville")

    def test_osm_sources_officielles_et_champs(self):
        client = FauxClient()
        c, plafond = sources.osm(client, self.stockage, VILLE, INFO)
        self.assertEqual(len(c), 25)
        self.assertFalse(plafond)
        self.assertEqual(c[5].sites, ["https://facebook.com/salon-fictif-5"])
        requete = parse_qs(urlsplit(client.appels[0][0]).query)["data"][0]
        self.assertIn('ref:INSEE"="45234', requete)
        self.assertIn('shop"="hairdresser', requete)
        self.assertIn("Overpass", client.appels[0][1]["groupe"])

    def test_registre_filtre_tous_statuts(self):
        locaux = [etablissement(0), etablissement(1, commune="45235"),
                  etablissement(2, statut_diffusion_etablissement="P"),
                  etablissement(3, etat_administratif="F"),
                  etablissement(4, activite_principale="56.10A")]
        d = {"results": [entreprise(l) for l in locaux] +
             [entreprise(etablissement(5), statut_diffusion="P"),
              entreprise(etablissement(6), etat_administratif="C"),
              entreprise(etablissement(7, nom_commercial=None), nature_juridique="1000")]}
        c = sources.parser_registre(d, VILLE, INFO)
        self.assertEqual([x.siret for x in c], [locaux[0]["siret"]])

    def test_registre_pages_et_cache_partiel(self):
        client = Mock()
        client.json.side_effect = [
            {"results": [entreprise(etablissement(0))], "total_pages": 2},
            transport.ErreurReseau("HTTP 503"),
            {"results": [entreprise(etablissement(1))], "total_pages": 2},
        ]
        c, tronque = sources.registre(client, self.stockage, VILLE, INFO)
        self.assertTrue(tronque)
        self.assertEqual(len(c), 1)
        c, tronque = sources.registre(client, self.stockage, VILLE, INFO)
        self.assertFalse(tronque)
        self.assertEqual(len(c), 2)
        self.assertEqual(client.json.call_count, 3)  # page 1 réutilisée
        params = parse_qs(urlsplit(client.json.call_args.args[0]).query)
        self.assertEqual(params["page"], ["2"])
        self.assertEqual(params["code_commune"], ["45234"])

    def test_fusion_prudente(self):
        a = commerce(0, telephone="+33 1 23 45 67 89", sources=["OpenStreetMap"])
        b = modeles.Commerce("SALON FICTIF 00 SAS", "Coiffeur", "1 R. EXEMPLE ORLEANS France",
                             "01 23 45 67 89", sources=["registre"], siret="00000000000001")
        c = modeles.Commerce("Salon Fictif 00", "Coiffeur", "2 rue Exemple Orléans",
                             "01 23 45 67 89", siret="00000000000002")
        r = modeles.fusionner([a, b, c])
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0].siret, b.siret)
        self.assertEqual(r[0].sources, ["OpenStreetMap", "registre"])

    def test_tout_en_cas_de_panne_osm(self):
        client = FauxClient()
        client.osm_en_panne = True
        c, avertissements, reussies = sources.decouvrir(client, self.stockage, VILLE, INFO)
        self.assertEqual(reussies, 1)
        self.assertEqual(len(c), 1)
        self.assertIn("OpenStreetMap indisponible", avertissements[0])
        self.assertEqual(c[0].statut_registre, "Établissement actif confirmé")

    def test_google_aucun_cache_et_cle_absente(self):
        client = FauxClient()
        self.assertEqual(sources.google_transitoire(client, VILLE, INFO, 20, ""), [])
        self.assertFalse(client.appels)
        self.assertEqual(len(sources.google_transitoire(client, VILLE, INFO, 20, "cle-fictive")), 1)
        self.assertEqual(client.appels[0][1]["tentatives"], 1)
        self.assertEqual(client.appels[0][1]["entetes"]["X-Goog-Api-Key"], "cle-fictive")


class TestAudit(BaseLocale):
    def setUp(self):
        super().setUp()
        self.client = FauxClient()
        self.psi = audit.PageSpeed(self.client, self.stockage, actif=False)

    def test_absence_provisoire(self):
        a = audit.verifier_commerce(commerce(), self.client, self.stockage, self.psi)
        self.assertEqual((a.categorie, a.score, a.fiabilite), ("Aucun site", 0, "Présomption"))
        self.assertIn("Absence non démontrée", a.notes[0])

    def test_social_et_plateforme(self):
        for url in ("https://instagram.com/salon", "https://booksy.com/salon", "facebook.com/salon"):
            a = audit.verifier_commerce(commerce(sites=[url]), self.client, self.stockage, self.psi)
            self.assertEqual(a.categorie, "Réseaux sociaux uniquement")
            self.assertEqual(a.score, 10)
        self.assertFalse(audit.type_plateforme("https://facebook.com.example.org"))

    def test_bon_site(self):
        a = audit.noter_page(transport.Page("https://salon.example.com", 200, HTML_BON, 0.3),
                              nom="Salon Fictif", mesure={"score": 91}, annee=2026)
        self.assertEqual((a.categorie, a.score, a.copyright, a.pagespeed), ("Site correct", 100, 2026, 91))
        self.assertFalse(a.defauts)

    def test_mauvais_site_et_defauts(self):
        a = audit.noter_page(transport.Page("http://salon.example.com", 200, HTML_FAIBLE, 4),
                              mesure={"score": 30}, annee=2026)
        self.assertEqual(a.categorie, "Site à refaire")
        self.assertEqual(a.score, 0)
        for attendu in ("HTTPS", "mobile", "PageSpeed", "téléphonique", "Horaires", "Copyright"):
            self.assertIn(attendu, " ".join(a.defauts))

    def test_404_et_403(self):
        a = audit.noter_page(transport.Page("https://salon.example.com", 404, "", 0.7))
        self.assertEqual(a.categorie, "Site à refaire")
        self.assertFalse(a.echec)
        b = audit.noter_page(transport.Page("https://salon.example.com", 403, "", 0.7))
        self.assertTrue(b.echec)
        self.assertEqual(b.fiabilite, "À vérifier")

    def test_parked(self):
        a = audit.noter_page(transport.Page("https://salon.example.com", 200,
                          '<meta name="viewport" content="width=device-width"><p>Domain for sale</p>', 0.5))
        self.assertLessEqual(a.score, 15)
        self.assertEqual(a.categorie, "Site à refaire")

    def test_horaires_script_non_visibles(self):
        p = audit.PageHTML()
        p.feed('<script type="application/ld+json">{"openingHours":"Lundi 09:00"}</script>')
        self.assertTrue(p.donnees_horaires)
        self.assertFalse(audit.horaires_visibles(p.texte))

    @patch("src.prospection_locale.audit.charger_page")
    def test_audit_cache_et_erreur_non_cachee(self, charger):
        charger.return_value = transport.Page("https://salon.example.com", 200, HTML_BON, 0.4)
        c = commerce(sites=["https://salon.example.com"])
        self.assertEqual(audit.verifier_commerce(c, self.client, self.stockage, self.psi).categorie, "Site correct")
        audit.verifier_commerce(c, self.client, self.stockage, self.psi)
        charger.assert_called_once()
        charger.side_effect = transport.ErreurReseau("HTTP 503")
        c = commerce(sites=["https://panne.example.com"])
        self.assertTrue(audit.verifier_commerce(c, self.client, self.stockage, self.psi).echec)
        self.assertTrue(audit.verifier_commerce(c, self.client, self.stockage, self.psi).echec)
        self.assertEqual(charger.call_count, 3)

    def test_pagespeed_cache_et_panne(self):
        psi = audit.PageSpeed(self.client, self.stockage)
        self.assertEqual(psi.mesurer("https://salon.example.com/?tracking=x"), {"score": 90})
        self.assertEqual(psi.mesurer("https://salon.example.com/?tracking=y"), {"score": 90})
        self.assertEqual(len(self.client.appels), 1)
        self.assertNotIn("tracking", self.client.appels[0][0])
        faux = Mock()
        faux.json.side_effect = transport.ErreurReseau("HTTP 429")
        psi = audit.PageSpeed(faux, self.stockage)
        self.assertIsNone(psi.mesurer("https://panne.example.com"))
        self.assertIsNone(psi.mesurer("https://autre.example.com"))
        faux.json.assert_called_once()


class TestTransport(unittest.TestCase):
    def test_urls_dangereuses(self):
        for url in ("http://127.0.0.1/", "http://169.254.169.254/", "http://[::1]/",
                    "https://user:pass@example.com/", "http://example.com:8080/", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(transport.ErreurReseau):
                transport.url_publique(url)
        self.assertEqual(transport.url_publique("SALON.example.com/#id"), "https://salon.example.com/")

    @patch("src.prospection_locale.transport.socket.getaddrinfo")
    def test_dns_prive_ou_mixte(self, dns):
        dns.return_value = [(None, None, None, "", ("93.184.216.34", 443)),
                            (None, None, None, "", ("127.0.0.1", 443))]
        with self.assertRaisesRegex(transport.ErreurReseau, "privée"):
            transport.ip_publique("example.com", 443)

    @patch("src.prospection_locale.transport._charger_page")
    def test_redirection_vers_prive_refusee(self, charger):
        charger.return_value = (302, "http://127.0.0.1/", "", .1, False)
        with self.assertRaises(transport.ErreurReseau):
            transport.charger_page(transport.ClientHTTP(sommeil=lambda _: None), "https://salon.example.com")
        charger.assert_called_once()

    @patch("src.prospection_locale.transport._charger_page")
    def test_redirection_sociale_et_relative(self, charger):
        charger.side_effect = [(301, "https://salon.example.com/accueil", "", .1, False),
                               (302, "https://www.facebook.com/salon", "", .2, False)]
        p = transport.charger_page(transport.ClientHTTP(sommeil=lambda _: None), "https://salon.example.com",
                                   stop_social=audit.type_plateforme)
        self.assertEqual(p.statut, 0)
        self.assertEqual(audit.noter_page(p).categorie, "Réseaux sociaux uniquement")
        self.assertEqual(charger.call_count, 2)

    @patch("src.prospection_locale.transport.urlopen")
    def test_reessais_429_et_503(self, appel):
        sommeil = Mock()
        client = transport.ClientHTTP(sommeil=sommeil, horloge=lambda: 0)
        appel.side_effect = [
            HTTPError("https://example.com", 429, "", {"Retry-After": "4"}, BytesIO()),
            HTTPError("https://example.com", 503, "", {}, BytesIO()),
            BytesIO(b'{"ok": true}'),
        ]
        self.assertEqual(client.json("https://example.com"), {"ok": True})
        self.assertEqual(appel.call_count, 3)
        attentes = [a.args[0] for a in sommeil.call_args_list]
        self.assertIn(4, attentes)
        self.assertIn(2, attentes)

    @patch("src.prospection_locale.transport.urlopen")
    def test_retry_after_long_arrete_appel(self, appel):
        sommeil = Mock()
        appel.side_effect = HTTPError("https://example.com", 429, "", {"Retry-After": "600"}, BytesIO())
        with self.assertRaises(transport.ErreurReseau):
            transport.ClientHTTP(sommeil=sommeil).json("https://example.com")
        appel.assert_called_once()
        sommeil.assert_not_called()

    @patch("src.prospection_locale.transport._charger_page")
    def test_boucle_redirection(self, charger):
        charger.return_value = (302, "https://salon.example.com/", "", .1, False)
        with self.assertRaisesRegex(transport.ErreurReseau, "Boucle"):
            transport.charger_page(transport.ClientHTTP(sommeil=Mock()), "https://salon.example.com/")
        charger.assert_called_once()

    @patch("src.prospection_locale.transport.urlopen")
    def test_403_pas_de_reessai(self, appel):
        appel.side_effect = HTTPError("https://example.com", 403, "", {}, BytesIO())
        with self.assertRaises(transport.ErreurReseau):
            transport.ClientHTTP(sommeil=Mock()).json("https://example.com")
        appel.assert_called_once()


class TestCLI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dossier = Path(self.temp.name)
        self.client = FauxClient()
        self.args = ["--ville", "Orléans", "--metier", "coiffeur", "--limite", "20",
                     "--dossier", str(self.dossier), "--sans-pagespeed"]

    def tearDown(self):
        self.temp.cleanup()

    def lancer(self, *extra):
        sortie = StringIO()
        with redirect_stdout(sortie):
            statut = cli.executer(cli.arguments(self.args + list(extra)), client=self.client)
        return statut, sortie.getvalue()

    def lignes(self):
        with (self.dossier / "prospects.csv").open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f, delimiter=";"))

    def test_parcours_20_classement_csv_sqlite(self):
        def page(client, url, **kwargs):
            if "faible" in url:
                return transport.Page(url, 200, HTML_FAIBLE, 4)
            return transport.Page(url, 200, HTML_BON, .3)

        with patch("src.prospection_locale.audit.charger_page", side_effect=page) as appel:
            statut, sortie = self.lancer()
        self.assertEqual(statut, 0, sortie)
        self.assertIn("20 traités, 0 échecs", sortie)
        self.assertEqual(appel.call_count, 10)
        lignes = self.lignes()
        self.assertEqual(len(lignes), 20)
        self.assertEqual([l["categorie"] for l in lignes],
                         ["Aucun site"] * 5 + ["Réseaux sociaux uniquement"] * 5 +
                         ["Site à refaire"] * 5 + ["Site correct"] * 5)
        with sqlite3.connect(self.dossier / "prospection.sqlite3") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM prospects").fetchone()[0], 20)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM prospects WHERE score IS NOT NULL").fetchone()[0], 20)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM cache").fetchone()[0], 13)
        self.assertTrue(lignes[0]["telephone"].startswith("'+33"))

    def test_erreur_isolee_puis_reprise(self):
        self.client.nombre = 3
        with patch("src.prospection_locale.cli.verifier_commerce",
                   side_effect=[RuntimeError("test"), audit.Audit("Site correct", 100),
                                audit.Audit("Aucun site", 0)]) as appel:
            statut, sortie = self.lancer()
        self.assertEqual(statut, 1)
        self.assertIn("3 traités, 1 échecs", sortie)
        self.assertEqual(appel.call_count, 3)
        with patch("src.prospection_locale.cli.verifier_commerce",
                   return_value=audit.Audit("Site correct", 100)) as appel:
            statut, sortie = self.lancer()
        self.assertEqual(statut, 0)
        self.assertIn("Reprise de l'exécution", sortie)
        self.assertIn("3 traités, 0 échecs", sortie)
        appel.assert_called_once()

    def test_interruption_et_reprise_sans_reaudit(self):
        self.client.nombre = 3
        with patch("src.prospection_locale.cli.verifier_commerce",
                   side_effect=[audit.Audit("Aucun site", 0), KeyboardInterrupt]):
            statut, sortie = self.lancer()
        self.assertEqual(statut, 130)
        self.assertIn("1 traités, 0 échecs d'audit, 2 en attente", sortie)
        appels = len(self.client.appels)
        with patch("src.prospection_locale.cli.verifier_commerce",
                   return_value=audit.Audit("Site correct", 100)) as appel:
            statut, sortie = self.lancer()
        self.assertEqual(statut, 0)
        self.assertEqual(appel.call_count, 2)
        self.assertEqual(len(self.client.appels), appels)
        self.assertEqual(len(self.lignes()), 3)

    def test_panne_source_affiche_couverture(self):
        self.client.osm_en_panne = True
        statut, sortie = self.lancer()
        self.assertEqual(statut, 1)
        self.assertIn("1/2 sources ouvertes disponibles", sortie)
        self.assertEqual(len(self.lignes()), 1)
        self.assertEqual(self.lignes()[0]["fiabilite"], "Présomption")

    @patch("src.prospection_locale.cli.decouvrir", return_value=([], ["Deux sources indisponibles"], 0))
    def test_toutes_sources_en_panne(self, decouverte):
        statut, sortie = self.lancer()
        self.assertEqual(statut, 2)
        self.assertIn("0 traités, 0 échecs", sortie)
        self.assertIn("0/2 sources ouvertes disponibles", sortie)
        self.assertEqual(self.lignes(), [])

    @patch.dict(os.environ, {"GOOGLE_PLACES_API_KEY": "google-fictive", "OPENAI_API_KEY": "ia-fictive",
                              "OPENAI_MODEL": "fictif"}, clear=True)
    @patch("src.prospection_locale.cli.generer_brouillon")
    def test_aucun_appel_payant_sans_accord(self, ia):
        self.client.nombre = 1
        statut, sortie = self.lancer("--google-places", "--ia")
        self.assertEqual(statut, 0)
        self.assertIn("IA ignorée", sortie)
        self.assertIn("Google Places ignoré", sortie)
        self.assertFalse(any("places.googleapis.com" in x[0] for x in self.client.appels))
        ia.assert_not_called()

    @patch.dict(os.environ, {"GOOGLE_PLACES_API_KEY": "google-fictive", "OPENAI_API_KEY": "ia-fictive",
                              "OPENAI_MODEL": "fictif"}, clear=True)
    @patch("src.prospection_locale.cli.generer_brouillon", return_value="Brouillon fictif")
    @patch("src.prospection_locale.cli._fourchette_prix", return_value="Prix local non transmis")
    def test_accord_google_transitoire_ia_sans_donnees_personnelles(self, prix, ia):
        self.client.nombre = 1
        statut, sortie = self.lancer("--google-places", "--ia", "--accord-api")
        self.assertEqual(statut, 0)
        self.assertIn("Donnée Google non exportable", sortie)
        self.assertEqual(ia.call_count, 1)
        contexte = ia.call_args.args[1]
        for prive in ("Salon Fictif", "rue Exemple", "+33123456789", "Prix local", "Donnée Google"):
            self.assertNotIn(prive, contexte)
        self.assertEqual(self.lignes()[0]["argumentaire"], "Brouillon fictif")
        self.assertEqual(self.lignes()[0]["fourchette_prix"], "Prix local non transmis")
        with sqlite3.connect(self.dossier / "prospection.sqlite3") as db:
            dump = "\n".join(db.iterdump())
        self.assertNotIn("Donnée Google", dump)
        self.assertNotIn("google-fictive", dump)
        self.assertNotIn("Donnée Google", (self.dossier / "prospects.csv").read_text())

    def test_limite_invalide(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            cli.arguments(["--ville", "Orléans", "--metier", "coiffeur", "--limite", "0"])


if __name__ == "__main__":
    unittest.main()
