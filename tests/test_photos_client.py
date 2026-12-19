"""Photos, maquettes, migration et devis : uniquement des images fictives."""
from contextlib import redirect_stdout
import csv
from decimal import Decimal
from html import unescape
import hashlib
from io import StringIO
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from src import devis, maquettes, photos_client
from src.prospection_locale import audit, cli, modeles, stockage

PRIX = {"creation_site": 100, "forfait_mensuel": 10, "page_supplementaire": 5,
        "fiche_google_maps": 7, "formulaire_devis_rendez_vous": 9}


def photo(chemin, *, dimensions=(100, 60), couleur=(67, 93, 120), orientation=None):
    with Image.new("RGB", dimensions, couleur) as im:
        params = {}
        if orientation:
            exif = Image.Exif()
            exif[274] = orientation
            exif[270] = "Métadonnée fictive à supprimer"
            params["exif"] = exif
        im.save(chemin, quality=100, **params)


class TestMaquettes(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.racine = Path(self.temp.name)
        self.stockage = stockage.Stockage(self.racine / "prospection.sqlite3")
        self.c1 = modeles.Commerce("Salon Fictif", "Coiffeur", "1 rue Exemple, Orléans",
                                  telephone="01 02 03 04 05", siret="00000000000001")
        self.c2 = modeles.Commerce("Salon Fictif", "Coiffeur", "2 rue Exemple, Orléans",
                                  siret="00000000000002")
        self.execution = self.creer([self.c1, self.c2])
        self.id = self.c1.identifiant
        self.dossier = photos_client.dossier_photos(self.racine, self.id)

    def tearDown(self):
        self.stockage.close()
        self.temp.cleanup()

    def creer(self, commerces):
        execution = self.stockage.creer_execution("test", "Orléans", commerces, [], 2)
        for c in commerces:
            ligne = cli.construire_ligne(c, audit.Audit("Aucun site", 0), "Orléans")
            self.stockage.enregistrer(execution, c.identifiant, ligne)
        return execution

    def statut(self, identifiant=None):
        return self.stockage.fiche_prospect(identifiant or self.id)["photos_client"]

    def html(self, resultat):
        return unescape(resultat.chemin.read_text(encoding="utf-8"))

    def test_fiche_dossier_et_csv(self):
        self.assertEqual(self.statut(), "à demander")
        self.assertTrue(self.dossier.is_dir())
        autre = photos_client.dossier_photos(self.racine, self.c2.identifiant)
        self.assertNotEqual(self.dossier, autre)
        self.assertTrue(autre.is_dir())
        self.stockage.exporter_derniere_execution()
        with (self.racine / "prospects.csv").open(newline="", encoding="utf-8-sig") as f:
            lignes = list(csv.DictReader(f, delimiter=";"))
        self.assertEqual(len(lignes), 2)
        for l in lignes:
            self.assertEqual(l["photos_client"], "à demander")
            self.assertEqual(l["dossier_photos"], f"clients/{l['prospect_id']}/photos_client")

    def test_maquette_sans_photo_et_message(self):
        res = maquettes.generer_maquette(self.stockage, self.id)
        self.assertEqual(res.statut, "à demander")
        html = self.html(res)
        self.assertEqual(html.count('<figcaption class="photo-legende">' + photos_client.MENTION_ILLUSTRATION + '</figcaption>'), 8)
        self.assertEqual(html.count('src="assets/ambiance-'), 8)
        self.assertEqual(len(list((res.chemin.parent / "assets").glob("ambiance-*.webp"))), 4)
        self.assertIn("Maquette non officielle · ce site n'est pas en ligne", html)
        self.assertNotIn('class="photo illustration"', html)
        self.assertNotIn('src="https://', html)
        self.assertIn("Adresse à confirmer", html)
        self.assertIn("Salon Fictif", html)
        texte = res.demande.read_text(encoding="utf-8")
        for chaine in ("devanture", "intérieur", "5 à 8 réalisations", "portrait", "validation", "accord"):
            self.assertIn(chaine, texte)

    def test_depot_remplacement_compression_et_original(self):
        res = maquettes.generer_maquette(self.stockage, self.id)
        original = self.dossier / "devanture.jpg"
        photo(original, dimensions=(3000, 1000), orientation=6)
        taille = original.stat().st_size
        sha = hashlib.sha256(original.read_bytes()).hexdigest()
        res = maquettes.generer_maquette(self.stockage, self.id)
        html = self.html(res)
        self.assertEqual(res.statut, "reçues")
        self.assertEqual(self.statut(), "reçues")
        self.assertEqual(res.nombre, 1)
        self.assertNotIn(photos_client.MENTION_ILLUSTRATION, html)
        self.assertFalse(list((res.chemin.parent / "assets").glob("ambiance-*.webp")))
        self.assertEqual(html.count('src="media/'), 5)
        self.assertIn('id="visionneuse"', html)
        self.assertIn("Photo fournie par le client", html)
        assets = list((res.chemin.parent / "media").iterdir())
        self.assertEqual(len(assets), 1)
        with Image.open(assets[0]) as im:
            self.assertEqual(im.height, 1600)
            self.assertLess(im.width, im.height)
            self.assertFalse(im.getexif())
        self.assertLess(assets[0].stat().st_size, taille)
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), sha)
        # La photo de ce salon n'est pas réutilisée par l'autre malgré son nom identique.
        self.assertEqual(self.statut(self.c2.identifiant), "à demander")
        autre = maquettes.generer_maquette(self.stockage, self.c2.identifiant)
        self.assertNotIn('src="media/', self.html(autre))
        self.assertIn('src="assets/ambiance-', self.html(autre))

    def test_statut_persistant_et_csv_actualise(self):
        photo(self.dossier / "interieur.png")
        self.stockage.synchroniser_photos()
        self.assertEqual(self.statut(), "reçues")
        nouvelle = self.creer([self.c1])
        self.assertEqual(self.stockage.lignes(nouvelle)[0]["photos_client"], "reçues")
        self.assertEqual(self.stockage.lignes(self.execution)[0]["photos_client"], "reçues")
        res = maquettes.generer_maquette(self.stockage, self.id)
        with (self.racine / "prospects.csv").open(newline="", encoding="utf-8-sig") as f:
            ligne = next(csv.DictReader(f, delimiter=";"))
        self.assertEqual(ligne["prospect_id"], self.id)
        self.assertEqual(ligne["photos_client"], "reçues")
        self.assertEqual(res.statut, "reçues")

    @unittest.skipUnless(photos_client.HEIC_DISPONIBLE, "Extension HEIC facultative non installée")
    def test_photo_iphone_heic(self):
        p = self.dossier / "iphone.heic"
        with Image.new("RGB", (100, 60), (123, 80, 60)) as im:
            im.save(p, format="HEIF")
        res = maquettes.generer_maquette(self.stockage, self.id)
        self.assertEqual(res.statut, "reçues")
        self.assertEqual(res.nombre, 1)
        self.assertIn("<img ", self.html(res))

    def test_suppression_et_nettoyage_copies(self):
        p = self.dossier / "realisation.jpg"
        photo(p)
        res = maquettes.generer_maquette(self.stockage, self.id)
        media = res.chemin.parent / "media"
        autre = media / "fichier-manuel.txt"
        autre.write_text("à conserver")
        copie = next(media.glob("photo-*"))
        self.assertTrue(copie.is_file())
        p.unlink()
        res = maquettes.generer_maquette(self.stockage, self.id)
        self.assertEqual(res.statut, "à demander")
        self.assertFalse(copie.exists())
        self.assertTrue(autre.exists())
        self.assertIn(photos_client.MENTION_ILLUSTRATION, self.html(res))
        self.assertEqual(self.statut(), "à demander")

    def test_fichiers_invalides_et_doublons(self):
        (self.dossier / "faux.jpg").write_bytes(b"pas une photo")
        (self.dossier / "dangereux.svg").write_text('<svg><script>alert(1)</script></svg>')
        photo(self.dossier / "bonne.jpg")
        shutil.copyfile(self.dossier / "bonne.jpg", self.dossier / "duplicata.jpg")
        res = maquettes.generer_maquette(self.stockage, self.id)
        self.assertEqual(res.nombre, 1)
        self.assertEqual(res.statut, "reçues")
        self.assertEqual(len(res.avertissements), 2)
        self.assertNotIn("dangereux.svg", self.html(res))
        self.assertEqual(len(list((res.chemin.parent / "media").glob("photo-*"))), 1)

    def test_fichier_invalide_seul(self):
        (self.dossier / "faux.png").write_bytes(b"abc")
        r = maquettes.generer_maquette(self.stockage, self.id)
        self.assertEqual(r.statut, "à demander")
        self.assertEqual(len(r.avertissements), 1)

    def test_lien_symbolique_photo_ignore(self):
        p = self.racine / "hors.jpg"
        photo(p)
        try:
            (self.dossier / "lien.jpg").symlink_to(p)
        except (OSError, NotImplementedError):
            self.skipTest("Liens symboliques non disponibles")
        r = maquettes.generer_maquette(self.stockage, self.id)
        self.assertEqual(r.statut, "à demander")
        self.assertTrue(any("lien symbolique" in x for x in r.avertissements))
        self.assertNotIn('src="media/', self.html(r))
        self.assertIn('src="assets/ambiance-', self.html(r))

    def test_lien_symbolique_dossier_refuse(self):
        autre = photos_client.dossier_photos(self.racine, self.c2.identifiant)
        photo(autre / "photo.jpg")
        self.dossier.rmdir()
        try:
            self.dossier.symlink_to(autre, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Liens symboliques non disponibles")
        with self.assertRaisesRegex(ValueError, "liens symboliques"):
            maquettes.generer_maquette(self.stockage, self.id)
        self.assertTrue((autre / "photo.jpg").is_file())

    def test_limites_octets_pixels_et_nombre(self):
        photo(self.dossier / "a.jpg", dimensions=(100, 100))
        with patch.object(photos_client, "MAX_OCTETS", 10):
            r = photos_client.examiner_photos(self.dossier)
        self.assertEqual(r.nombre, 0)
        with patch.object(photos_client, "MAX_PIXELS", 500):
            r = photos_client.examiner_photos(self.dossier)
        self.assertEqual(r.nombre, 0)
        photo(self.dossier / "b.jpg", couleur=(5, 6, 7))
        with patch.object(photos_client, "MAX_PHOTOS", 1):
            r = photos_client.examiner_photos(self.dossier)
        self.assertEqual(r.nombre, 1)
        self.assertTrue(r.avertissements)

    def test_echec_compression_ne_masque_pas_reception(self):
        photo(self.dossier / "a.jpg")
        with patch("src.photos_client._optimiser", side_effect=OSError("test")):
            with self.assertRaisesRegex(OSError, "aucune copie web"):
                maquettes.generer_maquette(self.stockage, self.id)
        self.assertEqual(self.statut(), "reçues")

    def test_surveillance_depot_et_retrait(self):
        vus = []
        p = self.dossier / "client.jpg"

        def attendre(_):
            if len(vus) == 1:
                photo(p)
            elif len(vus) == 2:
                p.unlink()
            else:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            maquettes.surveiller(self.stockage, self.id, attendre=attendre,
                                 signaler=lambda r: vus.append(r.statut))
        self.assertEqual(vus, ["à demander", "reçues", "à demander"])

    def test_prefixe_et_validation_identifiant(self):
        self.assertEqual(self.stockage.fiche_prospect(self.id[:8])["id"], self.id)
        with self.assertRaises(ValueError):
            photos_client.dossier_photos(self.racine, "../../autre")
        with self.assertRaises(ValueError):
            maquettes.generer_maquette(self.stockage, "does-not-exist")
        with self.assertRaisesRegex(ValueError, "introuvable"):
            maquettes.generer_maquette(self.stockage, "f" * 24)

    def test_html_donnees_non_interpretees(self):
        fiche = {"nom": '<script>alert(1)</script>', "metier": "Coiffeur",
                 "adresse": '<img src="https://example.com">', "telephone": "?", "ville": ""}
        html = maquettes.construire_html(fiche, [])
        self.assertNotIn("<script>", html)
        self.assertNotIn('<img src="https://example.com">', html)
        self.assertIn("&lt;script&gt;", html)

    def test_cli_liste_et_generation_sans_reseau(self):
        sortie = StringIO()
        with redirect_stdout(sortie):
            self.assertEqual(maquettes.main(["--dossier", str(self.racine), "--liste"]), 0)
        self.assertIn(self.id, sortie.getvalue())
        self.assertIn("à demander", sortie.getvalue())
        sortie = StringIO()
        with redirect_stdout(sortie):
            self.assertEqual(maquettes.main(["--dossier", str(self.racine), "--prospect", self.id[:8]]), 0)
        self.assertIn("Aucun message envoyé", sortie.getvalue())
        self.assertTrue((self.dossier.parent / "maquette" / "index.html").exists())


class TestMigration(unittest.TestCase):
    def test_migration_base_existante_sans_perte(self):
        with tempfile.TemporaryDirectory() as temporaire:
            racine = Path(temporaire)
            chemin = racine / "prospection.sqlite3"
            c = modeles.Commerce("Fictif", "Coiffeur", siret="00000000000001")
            with sqlite3.connect(chemin) as db:
                db.executescript("""
                    CREATE TABLE executions(id TEXT PRIMARY KEY, scope TEXT NOT NULL, ville TEXT NOT NULL,
                        cree REAL NOT NULL, terminee INTEGER NOT NULL DEFAULT 0,
                        avertissements TEXT NOT NULL, sources_reussies INTEGER NOT NULL);
                    CREATE TABLE prospects(execution TEXT NOT NULL REFERENCES executions(id), id TEXT NOT NULL,
                        ordinal INTEGER NOT NULL, commerce TEXT NOT NULL, nom TEXT NOT NULL,
                        metier TEXT NOT NULL, adresse TEXT, telephone TEXT, categorie TEXT, score INTEGER,
                        defauts TEXT, source TEXT, site TEXT, statut_registre TEXT, siret TEXT,
                        fiabilite TEXT, notes TEXT, temps_html REAL, pagespeed INTEGER, copyright INTEGER,
                        argumentaire TEXT, fourchette_prix TEXT, etat TEXT NOT NULL, ville TEXT NOT NULL,
                        resultat TEXT, PRIMARY KEY(execution,id));
                    INSERT INTO executions VALUES ('ancienne','scope','Orléans',1,1,'[]',2);
                """)
                import json
                l = cli.construire_ligne(c, audit.Audit("Site correct", 85), "Orléans")
                db.execute("""INSERT INTO prospects(execution,id,ordinal,commerce,nom,metier,siret,
                        categorie,score,etat,ville,resultat) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("ancienne", c.identifiant, 0, json.dumps(c.vers_dict()), c.nom, c.metier,
                         c.siret, "Site correct", 85, "termine", "Orléans", json.dumps(l)))
            s = stockage.Stockage(chemin)
            try:
                self.assertEqual(s.lignes("ancienne")[0]["score"], 85)
                self.assertEqual(s.fiche_prospect(c.identifiant)["photos_client"], "à demander")
                self.assertTrue(photos_client.dossier_photos(racine, c.identifiant).is_dir())
            finally:
                s.close()
            # Réouverture : la migration est idempotente.
            s = stockage.Stockage(chemin)
            try:
                self.assertEqual(len(s.lignes("ancienne")), 1)
            finally:
                s.close()


class TestListesEtDevis(unittest.TestCase):
    def test_tous_les_metiers_pris_en_charge(self):
        for libelle, _, _, _ in modeles.METIERS.values():
            with self.subTest(metier=libelle):
                self.assertNotEqual(maquettes.liste_photos(libelle), maquettes.LISTE_GENERIQUE)
                self.assertGreaterEqual(len(maquettes.liste_photos(libelle)), 4)
                self.assertIn("validation", maquettes.message_photos("Commerce fictif", libelle))
        self.assertIn("plaques lisibles", " ".join(maquettes.liste_photos("Garage")))

    def test_devis_ligne_et_totaux_inchanges(self):
        calcul = devis.calculer_devis(PRIX, 2, True, True)
        self.assertEqual(calcul["photos_client"], "Photos fournies par le client")
        self.assertEqual(calcul["paiement_unique"], Decimal("126"))
        self.assertEqual(calcul["total_12_mois"], Decimal("246"))
        sortie = StringIO()
        with patch("src.devis.charger_prix", return_value=PRIX), patch("builtins.input",
             side_effect=["2", "oui", "oui"]), redirect_stdout(sortie):
            devis.calculer_devis_interactif()
        self.assertIn("Photos fournies par le client", sortie.getvalue())
        self.assertIn("Paiement unique total : 126 €", sortie.getvalue())


if __name__ == "__main__":
    unittest.main()
