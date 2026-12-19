import hashlib
import json
from pathlib import Path
import sqlite3
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from src.dossier_prospect import (
    EMAIL, OBJET_EMAIL, REGLE_EMAIL, STATUT, construire_dossier, enregistrer_dossier, lire_faits, lire_prospect,
)


ID = "a" * 24
AUTRE = "a" * 8 + "b" * 16


class DossierProspectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.racine = Path(self.temp.name)
        self.base = self.racine / "prospection.sqlite3"
        self.faits = self.racine / "faits.json"
        with sqlite3.connect(self.base) as db:
            db.executescript(
                """CREATE TABLE executions(id TEXT, cree REAL);
                   CREATE TABLE prospects(execution TEXT, id TEXT, nom TEXT, metier TEXT,
                   ville TEXT, source TEXT, categorie TEXT, etat TEXT, adresse TEXT, telephone TEXT);"""
            )
            db.execute("INSERT INTO executions VALUES (?,?)", ("e1", 1700000000))
            db.execute("INSERT INTO executions VALUES (?,?)", ("e2", 1700000100))
            db.executemany("INSERT INTO prospects VALUES (?,?,?,?,?,?,?,?,?,?)", [
                ("e1", ID, "Ancienne fiche fictive", "Coiffeur", "Ville fictive", "Source de test",
                 "Aucun site", "termine", "ADRESSE_NON_CONFIRMEE", "TEL_NON_CONFIRME"),
                ("e2", ID, "Atelier Horizon", "Coiffeur", "Ville fictive", "Source de test",
                 "Aucun site", "termine", "ADRESSE_NON_CONFIRMEE", "TEL_NON_CONFIRME"),
            ])

    def ecrire_faits(self, contenu):
        self.faits.write_text(json.dumps(contenu), encoding="utf-8")

    def test_creation_locale_sans_reseau_ni_modification_base(self):
        avant = hashlib.sha256(self.base.read_bytes()).digest()
        with patch("socket.socket.connect", side_effect=AssertionError("réseau interdit")):
            chemin = enregistrer_dossier(self.base, ID[:8])
        self.assertEqual(chemin, self.racine / "dossiers_prospects" / ID / "dossier.md")
        self.assertEqual(hashlib.sha256(self.base.read_bytes()).digest(), avant)
        self.assertTrue((chemin.parent / "maquette").is_dir())
        self.assertEqual(chemin.stat().st_mode & 0o777, 0o600)
        self.assertEqual(chemin.parent.stat().st_mode & 0o777, 0o700)
        texte = chemin.read_text()
        self.assertIn("Atelier Horizon", texte)
        self.assertNotIn("Ancienne fiche", texte)
        self.assertIn("Source de test", texte)
        self.assertIn("2023-11-14", texte)
        self.assertIn("Observation historique", texte)
        self.assertIn("à revérifier", texte)
        for champ in ("Présence sur Internet", "Adresse", "Téléphone", "Horaires", "E-mail"):
            self.assertIn(f"{champ} : à confirmer.", texte)
        for secret in ("ADRESSE_NON_CONFIRMEE", "TEL_NON_CONFIRME", "Ville fictive"):
            self.assertNotIn(secret, texte)
        self.assertEqual(texte.count("**Suivi :**"), 1)
        self.assertIn(STATUT, texte)

    def test_faits_confirmes_source_et_date(self):
        self.ecrire_faits({"presence_web": {
            "confirme": True, "valeur": "Site de démonstration vérifié",
            "source": "Source fictive de test", "date": "2023-11-14",
        }, "horaires": {"confirme": False, "valeur": "HORAIRE_NON_CONFIRME",
                        "source": "SOURCE_NON_CONFIRMEE", "date": "2023-11-14"}})
        chemin = enregistrer_dossier(self.base, ID, fichier_faits=self.faits)
        texte = chemin.read_text()
        self.assertIn("Site de démonstration vérifié", texte)
        self.assertIn("Source fictive de test ; vérifié le 2023-11-14", texte)
        self.assertIn("Horaires : à confirmer", texte)
        self.assertNotIn("HORAIRE_NON_CONFIRME", texte)
        self.assertNotIn("SOURCE_NON_CONFIRMEE", texte)

    def test_faits_incomplets_invalides_et_date_future(self):
        for info in ({"confirme": True, "valeur": "exemple", "date": "2023-11-14"},
                     {"confirme": True, "valeur": "exemple", "source": "test", "date": "2023-02-31"},
                     {"confirme": True, "valeur": "exemple", "source": "test", "date": "9999-12-31"},
                     {"confirme": True, "valeur": "", "source": "test", "date": "2023-11-14"}):
            self.ecrire_faits({"adresse": info})
            with self.subTest(info=info), self.assertRaises(ValueError):
                enregistrer_dossier(self.base, ID, fichier_faits=self.faits)
            self.assertFalse((self.racine / "dossiers_prospects").exists())

    def test_pas_de_confirmation_implicite(self):
        for v in ("true", 1, None):
            self.ecrire_faits({"telephone": {"confirme": v, "valeur": "NON_CONFIRME"}})
            self.assertEqual(lire_faits(self.faits), {})

    def test_injection_markdown_neutre_et_multiligne_refuse(self):
        self.ecrire_faits({"presence_web": {"confirme": True,
            "valeur": "![image](https://example.invalid/a)", "source": "test", "date": "2023-11-14"}})
        self.assertIn(r"\!\[image\]", lire_faits(self.faits)["presence_web"]["valeur"])
        self.ecrire_faits({"presence_web": {"confirme": True, "valeur": "a\n## section",
            "source": "test", "date": "2023-11-14"}})
        with self.assertRaises(ValueError):
            lire_faits(self.faits)

    def test_non_ecrasement_relecture(self):
        chemin = enregistrer_dossier(self.base, ID)
        chemin.write_text("Modifications manuelles conservées.")
        with self.assertRaises(FileExistsError):
            enregistrer_dossier(self.base, ID)
        self.assertEqual(chemin.read_text(), "Modifications manuelles conservées.")

    def test_identifiant_invalide_ambigu_ou_inconnu(self):
        for mauvais in ("../dossier", "a" * 25, "zzz", "c" * 8):
            with self.subTest(mauvais=mauvais), self.assertRaises(ValueError):
                lire_prospect(self.base, mauvais)
        with sqlite3.connect(self.base) as db:
            db.execute("INSERT INTO prospects VALUES (?,?,?,?,?,?,?,?,?,?)",
                       ("e2", AUTRE, "Autre fiche fictive", "Coiffeur", "", "", "", "attente", "", ""))
        with self.assertRaisesRegex(ValueError, "ambigu"):
            lire_prospect(self.base, ID[:8])

    def test_racine_symbolique_refusee(self):
        autre = self.racine / "autre"
        autre.mkdir()
        (self.racine / "dossiers_prospects").symlink_to(autre, target_is_directory=True)
        with self.assertRaises(ValueError):
            enregistrer_dossier(self.base, ID)
        self.assertEqual(list(autre.iterdir()), [])

    @unittest.skipUnless(shutil.which("git"), "Git indisponible")
    def test_regle_git_ignore_tout_dossier_prive(self):
        repo = self.racine / "depot"
        repo.mkdir()
        (repo / ".gitignore").write_bytes((Path(__file__).resolve().parents[1] / ".gitignore").read_bytes())
        subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
        for relatif in ("dossiers_prospects/fiche/dossier.md",
                         "autre/dossiers_prospects/fiche/maquette/index.html",
                         "prix_prives.json"):
            fichier = repo / relatif
            fichier.parent.mkdir(parents=True, exist_ok=True)
            fichier.touch()
            resultat = subprocess.run(["git", "-C", str(repo), "check-ignore", "--", relatif],
                                      capture_output=True, text=True)
            self.assertEqual(resultat.returncode, 0)
        self.assertNotEqual(subprocess.run(["git", "-C", str(repo), "check-ignore",
                                          "--", "exemples/dossier_prospect_fictif.md"],
                                         capture_output=True).returncode, 0)

    def test_modele_email_exact_et_crochets_obligatoires(self):
        attendu = """Bonjour,

Je prépare une activité de création de sites internet pour les commerçants locaux. En regardant [détail vrai et vérifié sur le commerce], je me suis dit qu'un site simple, adapté aux smartphones, pourrait vous aider à présenter vos services et vos horaires.

Je peux vous montrer un aperçu, sans engagement. Un échange de dix minutes suffit pour me dire ce que vous en pensez.

Si cela ne vous intéresse pas, un simple « non merci » suffit.

Cordialement,
[SIGNATURE]"""
        self.assertEqual(EMAIL, attendu)
        self.assertEqual(OBJET_EMAIL, "Une idée de site pour [NOM DU COMMERCE]")
        modele = OBJET_EMAIL + "\n" + EMAIL
        self.assertEqual(modele.count("["), 3)
        self.assertEqual(modele.count("]"), 3)
        self.assertNotRegex(modele.lower(), r"[€$]|\d|prix|tarif|classement|référencement|google")
        self.assertIn("Aucun envoi si un crochet subsiste", REGLE_EMAIL)
        self.assertIn("si le détail n’est pas vérifié", REGLE_EMAIL)
        self.assertIn("sans validation humaine du texte exact", REGLE_EMAIL)

    def test_brouillon_non_personnalise_meme_avec_faits_confirmes(self):
        self.ecrire_faits({"presence_web": {
            "confirme": True, "valeur": "Site de démonstration vérifié",
            "source": "Source fictive de test", "date": "2023-11-14",
        }})
        texte = enregistrer_dossier(self.base, ID, fichier_faits=self.faits).read_text()
        section = texte.split("## Premier e-mail — brouillon non envoyé", 1)[1].split("## Devis", 1)[0]
        self.assertIn(REGLE_EMAIL, section)
        self.assertIn("Objet : " + OBJET_EMAIL, section)
        self.assertIn(EMAIL, section)
        self.assertNotIn("Atelier Horizon", section)
        self.assertNotIn("Site de démonstration vérifié", section)

    def test_documentation_pause_et_changement_manuel(self):
        doc = (Path(__file__).resolve().parents[1] / "DOSSIER_PROSPECT.md").read_text()
        self.assertIn("Je crée des sites internet pour les commerçants locaux.", doc)
        self.assertIn("Pendant les fêtes", doc)
        self.assertIn("janvier 2027", doc)
        self.assertIn("après l'avis du conseiller et la création effective de l'activité", doc)
        self.assertIn("Aucun envoi si un crochet", doc)

    def test_email_video_et_exemple_public(self):
        exemple = construire_dossier({"nom": "Atelier Horizon", "metier": "Coiffeur"}, fictif=True)
        self.assertIn("EXEMPLE FICTIF ANONYMISÉ", exemple)
        self.assertEqual(exemple, (Path(__file__).resolve().parents[1] /
                         "exemples/dossier_prospect_fictif.md").read_text())
        self.assertLess(len(EMAIL.split()), 120)
        self.assertLess(len((OBJET_EMAIL + " " + EMAIL).split()), 120)
        self.assertIn("non merci", EMAIL)
        self.assertTrue(EMAIL.endswith("[SIGNATURE]"))
        self.assertNotRegex(EMAIL, r"[€$]|\d|tarif|prix|@")
        self.assertNotRegex(exemple, r"[€$]|\d+\s*(?:euros|EUR)")
        self.assertIn("20 secondes", exemple)
        self.assertNotIn("avis client", exemple)
        self.assertIn("dossiers_prospects/", (Path(__file__).resolve().parents[1] / ".gitignore").read_text())


if __name__ == "__main__":
    unittest.main()
