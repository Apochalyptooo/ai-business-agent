"""Contrats du rendu et vérifications réelles sur Chromium avec Playwright."""
from html import unescape
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import parse_qs, urlparse

from PIL import Image

from src import maquettes, maquette_premium as premium, photos_client
from src.prospection_locale import audit, cli, modeles, stockage

FICHE = {"nom": "Commerce de test", "metier": "Coiffeur", "ville": "Orléans",
         "adresse": "1 rue de l'Exemple, Orléans", "telephone": "01 02 03 04 05"}
HORAIRES = [
    [["09:00", "12:00"], ["14:00", "19:00"]], [],
    [["09:00", "18:30"]], [], [], [], [["10:00", "14:00"]]
]
CONTENU = {"email": "contact@example.com", "telephone": "+33 1 02 03 04 05",
           "adresse": "2 avenue de l'Exemple, Orléans", "horaires_confirmes": True,
           "horaires": HORAIRES,
           "avis": [{"auteur": "Client test", "texte": "Un avis réel transmis pour ce test."}],
           "services": [{"titre": "Prestation " + str(i), "description": "Description confirmée",
                         "points_cles": ["Premier", "Deuxième", "Troisième"]} for i in range(6)]}


class TestContrat(unittest.TestCase):
    def test_informations_manquantes(self):
        html = unescape(premium.construire_html({"nom": "Test", "metier": "Coiffeur"}, []))
        for note in (premium.BANDEAU, photos_client.MENTION_ILLUSTRATION, "Service d’exemple · à confirmer",
                     "Horaires à confirmer", "Adresse à confirmer", "Téléphone à confirmer", "E-mail à confirmer", "Présentation d’exemple · à confirmer"):
            self.assertIn(note, html)
        self.assertIn('content="noindex,nofollow"', html)
        self.assertNotIn('id="avis"', html)
        self.assertNotIn("mailto:", html)
        self.assertNotIn("tel:", html)
        self.assertNotIn("google.com/maps", html)
        self.assertNotIn("<form", html)
        self.assertEqual(html.count('class="visuel photo-illustration"'), 8)
        self.assertNotIn('class="photo illustration"', html)
        self.assertEqual(html.count('aria-disabled="true"'), 6)
        sections = [html.index('id="' + s + '"') for s in ("accueil", "services", "photos", "horaires", "contact")]
        self.assertEqual(sections, sorted(sections))

    def test_coordonnees_et_avis_confirmes(self):
        html = unescape(premium.construire_html(FICHE, [], CONTENU))
        self.assertIn('href="tel:+33102030405"', html)
        self.assertIn('href="mailto:contact@example.com"', html)
        destination = re.search(r'href="(https://www.google.com/maps/dir/\?[^"]+)"', html)[1]
        self.assertEqual(parse_qs(urlparse(destination).query)["destination"], [CONTENU["adresse"]])
        self.assertNotIn("Service d’exemple", html)
        self.assertIn("Avis transmis par le client.", html)
        self.assertIn(CONTENU["avis"][0]["texte"], html)
        self.assertNotIn("Adresse à confirmer", html)
        self.assertIn('data-confirme="true"', html)
        self.assertLess(html.index('id="horaires"'), html.index('id="avis"'))
        self.assertLess(html.index('id="avis"'), html.index('id="contact"'))
        self.assertNotIn("subject=Renseignement", html)
        self.assertNotIn("Se renseigner", html)

    def test_horaires_validation(self):
        cas = [
            {"horaires": [[]]}, {"horaires_confirmes": True},
            {"horaires": [[["10:00", "09:00"]]] + [None] * 6},
            {"horaires": [[["09:00", "12:00"], ["11:30", "14:00"]]] + [None] * 6},
            {"horaires": [[["24:00", "24:00"]]] + [None] * 6},
            {"horaires": [[["9:00", "12:00"]]] + [None] * 6},
            {"email": "javascript:alert(1)"}, {"telephone": "javascript:alert(1)"},
            {"services": CONTENU["services"][:1] * 2}, {"avis": [{"auteur": "Test"}]},
        ]
        for c in cas:
            with self.subTest(c=c), self.assertRaises(ValueError):
                premium.valider_contenu(c)
        self.assertEqual(premium.valider_contenu(CONTENU)["horaires"], HORAIRES)
        self.assertEqual(premium.valider_contenu({"horaires": [[["22:00", "24:00"]], [["00:00", "02:00"]]] + [[]] * 5})["horaires"][0][0][1], "24:00")

    def test_echappement(self):
        contenu = {"avis": [{"auteur": "<img src=x>", "texte": '"><script>alert(1)</script>'}]}
        html = premium.construire_html(FICHE, [], contenu)
        self.assertNotIn("<script>alert", html)
        self.assertNotIn("<img src=x>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_7_themes_et_contrastes(self):
        themes = set()
        css = (Path(premium.__file__).parent / "maquette_assets/premium.css").read_text()
        def luminance(c):
            valeurs = [int(c[i:i+2], 16) / 255 for i in (0, 2, 4)]
            return sum(p * (x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4)
                       for p, x in zip((.2126, .7152, .0722), valeurs))
        def contraste(a, b):
            a, b = sorted([luminance(a), luminance(b)])
            return (b + .05) / (a + .05)
        for libelle, *_ in modeles.METIERS.values():
            html = premium.construire_html({**FICHE, "metier": libelle}, [])
            theme = re.search(r'data-theme="([^"]+)"', html)[1]
            themes.add(theme)
            valeurs = dict(re.findall(r"--([a-z]+):#([0-9a-f]{6}|[0-9a-f]{3})(?=;|})", re.search(r"\[data-theme=" + theme + r"\]\{([^}]+)\}", css)[0]))
            valeurs = {k: "".join(c*2 for c in v) if len(v) == 3 else v for k,v in valeurs.items()}
            # Blanc #fff par défaut pour texte sur accent.
            for a, b in ((valeurs["text"], valeurs["bg"]), (valeurs["text"], valeurs["surface"]),
                         (valeurs["muted"], valeurs["bg"]), (valeurs["muted"], valeurs["surface"]),
                         (valeurs["accent"], valeurs["bg"]), (valeurs["accent"], valeurs["surface"]), (valeurs["accent"], valeurs.get("on", "ffffff")),
                         (valeurs["heroink"], valeurs["hero"]), (valeurs["heromuted"], valeurs["hero"]), (valeurs["muted"], valeurs["wash"])):
                with self.subTest(theme=theme, a=a, b=b):
                    self.assertGreaterEqual(contraste(a, b), 4.5)
            self.assertEqual(html.count('class="service"'), 3)
        self.assertEqual(len(themes), 7)
        self.assertEqual(len(set(premium.PRESENTATIONS_EXEMPLES.values())), 7)

    def test_presentation_confirmee_et_coordonnees_privees(self):
        html = unescape(premium.construire_html(FICHE, [], {"presentation": "Une description approuvée <test>."}))
        self.assertIn("Une description approuvée <test>.", html)
        self.assertNotIn("Présentation d’exemple", html)
        self.assertNotIn(FICHE["adresse"], html)
        self.assertNotIn(FICHE["telephone"], html)
        self.assertNotIn("tel:", html)
        self.assertNotIn("google.com/maps", html)
        secret = {"horaires": [[["07:13", "08:47"]]] + [None] * 6}
        brut = premium.construire_html({**FICHE, "adresse": "987 rue Secrète", "telephone": "0123456789"}, [], secret)
        for valeur in ("987 rue Secrète", "0123456789", "123456789", "07:13", "08:47", "07h13", "08h47", "maps/dir", "tel:"):
            self.assertNotIn(valeur, unescape(brut))
        self.assertIn("Horaires à confirmer", brut)
        self.assertNotIn('data-jour=', brut)
        self.assertIn('[null,null,null,null,null,null,null]', brut)
        html = premium.construire_html(FICHE, [], {"presentation": "<script>alert(1)</script>"})
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)
        with self.assertRaises(ValueError):
            premium.valider_contenu({"presentation": 123})

    def test_28_photos_stock_locales_et_dimensions(self):
        from importlib import resources
        assets = resources.files("src.maquette_assets")
        noms = set()
        for libelle in {v[0] for v in modeles.METIERS.values()}:
            photos = premium.photos_ambiance(libelle)
            self.assertEqual(len(photos), 4)
            for photo in photos:
                noms.add(photo.nom)
                with assets.joinpath(photo.nom).open("rb") as f, Image.open(f) as im:
                    self.assertEqual(im.size, (photo.largeur, photo.hauteur))
                    self.assertEqual(im.format, "WEBP")
        self.assertEqual(len(noms), 28)
        self.assertTrue(all(n in assets.joinpath("PHOTOS-ILLUSTRATION.txt").read_text() for n in noms))

    def test_multi_pages(self):
        with self.assertRaisesRegex(ValueError, "6 services"):
            premium.construire_html(FICHE, [], multi_pages=True)
        accueil = premium.construire_html(FICHE, [], CONTENU, multi_pages=True)
        services = premium.construire_html(FICHE, [], CONTENU, multi_pages=True, page_services=True)
        self.assertEqual(accueil.count('class="service"'), 3)
        self.assertEqual(services.count('class="service"'), 6)
        for html in (accueil, services):
            self.assertIn('content="noindex,nofollow"', html)
            self.assertIn(premium.BANDEAU, unescape(html))
        self.assertIn('href="services.html"', accueil)
        self.assertIn('href="index.html#accueil"', services)


def creer_stockage(racine):
    s = stockage.Stockage(racine / "prospection.sqlite3")
    c = modeles.Commerce(FICHE["nom"], FICHE["metier"], FICHE["adresse"], telephone=FICHE["telephone"], siret="00000000000001")
    execution = s.creer_execution("test", FICHE["ville"], [c], [], 2)
    s.enregistrer(execution, c.identifiant, cli.construire_ligne(c, audit.Audit("Aucun site", 0), FICHE["ville"]))
    return s, c.identifiant


class TestFichiers(unittest.TestCase):
    def test_generation_contenu_assets_et_multi_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, ident = creer_stockage(Path(tmp))
            try:
                resultat = maquettes.generer_maquette(s, ident)
                self.assertEqual(json.loads(resultat.contenu.read_text()), premium.modele_contenu())
                self.assertEqual(len(list((resultat.chemin.parent / "assets").glob("*.woff2"))), 3)
                self.assertIsNone(resultat.page_services)
                resultat.contenu.write_text(json.dumps(CONTENU))
                resultat = maquettes.generer_maquette(s, ident, multi_pages=True)
                self.assertTrue(resultat.page_services.is_file())
                self.assertEqual(json.loads(resultat.contenu.read_text()), CONTENU)
                maquettes.generer_maquette(s, ident)
                self.assertFalse(resultat.page_services.exists())
                avant = resultat.chemin.read_bytes()
                resultat.contenu.write_text("{")
                with self.assertRaisesRegex(ValueError, "JSON"):
                    maquettes.generer_maquette(s, ident)
                self.assertEqual(resultat.chemin.read_bytes(), avant)
            finally:
                s.close()


class TestNavigateur(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            if os.environ.get("REQUIRE_PLAYWRIGHT") == "1":
                raise
            raise unittest.SkipTest("Installer pip install -e '.[test]' et playwright install chromium.")
        cls.pw = sync_playwright().start()
        chemin = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
        try:
            cls.browser = cls.pw.chromium.launch(**({"executable_path": chemin} if chemin else {}))
        except Exception as e:
            cls.pw.stop()
            if os.environ.get("REQUIRE_PLAYWRIGHT") == "1":
                raise
            raise unittest.SkipTest("Chromium indisponible : " + str(e).splitlines()[0])

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.s, self.ident = creer_stockage(Path(self.temp.name))
        self.r = maquettes.generer_maquette(self.s, self.ident)
        self.context = self.browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                                has_touch=True, device_scale_factor=3, timezone_id="America/New_York")
        self.page = self.context.new_page()
        self.erreurs = []
        self.page.on("pageerror", lambda e: self.erreurs.append(str(e)))
        self.requetes = []
        self.page.on("request", lambda r: self.requetes.append(r.url))

    def tearDown(self):
        self.context.close()
        self.s.close()
        self.temp.cleanup()

    def ouvrir(self):
        self.page.goto(self.r.chemin.as_uri())
        self.page.evaluate("document.fonts.ready")
        self.page.wait_for_function("() => !!window.MaquetteHoraires")

    def confirmer(self):
        self.r.contenu.write_text(json.dumps(CONTENU))
        self.r = maquettes.generer_maquette(self.s, self.ident)

    def test_mobile_barre_liens_polices_et_absence_reseau(self):
        self.confirmer()
        self.ouvrir()
        bar = self.page.locator(".barre-mobile")
        self.assertTrue(bar.is_visible())
        self.assertEqual(bar.evaluate("e => getComputedStyle(e).position"), "fixed")
        self.assertEqual(bar.locator("a").count(), 3)
        self.assertEqual(bar.locator(".appel").get_attribute("href"), "tel:+33102030405")
        self.assertEqual(bar.locator(".mail").get_attribute("href"), "mailto:contact@example.com")
        self.assertIn("destination=", bar.locator(".carte").get_attribute("href"))
        self.assertEqual(self.page.locator(".entete-appel").get_attribute("href"), "tel:+33102030405")
        # Mesurer à différentes largeurs, y compris les très petits mobiles.
        for largeur in (320, 390, 430, 768):
            self.page.set_viewport_size({"width": largeur, "height": 844})
            self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), largeur)
            self.assertAlmostEqual(bar.bounding_box()["y"] + bar.bounding_box()["height"], 844, delta=2)
            for a in bar.locator("a").all():
                self.assertGreaterEqual(a.bounding_box()["height"], 44)
        self.assertTrue(self.page.evaluate("document.fonts.check('16px Playfair') && document.fonts.check('16px \"DM Sans\"')"))
        self.assertEqual(self.page.evaluate("Array.from(document.fonts).filter(f => f.status === 'loaded').length"), 3)
        self.assertEqual(self.erreurs, [])
        self.assertFalse(any(u.startswith(("http://", "https://")) for u in self.requetes))
        self.assertEqual(self.page.locator("form").count(), 0)
        self.assertEqual(self.page.locator('meta[name=robots]').get_attribute("content"), "noindex,nofollow")

    def test_accueil_mobile_epure(self):
        self.ouvrir()
        for largeur in (320, 390, 428, 768):
            self.page.set_viewport_size({"width": largeur, "height": 926})
            self.page.evaluate("window.scrollTo(0, 0)")
            self.assertTrue(self.page.locator(".barre-mobile .appel").is_visible())
            self.assertEqual(self.page.locator(".barre-mobile .appel").get_attribute("aria-disabled"), "true")
            self.assertFalse(self.page.locator(".entete-appel").is_visible())
            self.assertFalse(self.page.locator(".entete .brand").is_visible())
            self.assertEqual(self.page.locator('a[href^="tel:"]:visible').count(), 0)
            self.assertEqual(self.page.locator("h1:visible").count(), 1)
            self.assertTrue(self.page.locator(".presentation-label").is_visible())
            self.assertIn("à confirmer", self.page.locator(".presentation-label").inner_text())
            self.assertEqual(self.page.locator(".hero .photo-legende").inner_text(), photos_client.MENTION_ILLUSTRATION)
            bloc = self.page.locator(".hero img").bounding_box()
            self.assertGreaterEqual(bloc["height"], 180)
            self.assertLess(bloc["y"] + bloc["height"] / 2, 840)
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), largeur)
        self.page.set_viewport_size({"width": 1280, "height": 900})
        self.assertTrue(self.page.locator(".entete-appel").is_visible())
        self.assertFalse(self.page.locator(".barre-mobile").is_visible())

    def test_finitions_7_metiers_sur_mobile(self):
        dossier = self.r.chemin.parent
        themes, palettes, images = set(), set(), set()
        for libelle in sorted({v[0] for v in modeles.METIERS.values()}):
            with self.subTest(metier=libelle):
                maquettes._copier_assets(dossier, libelle, illustrations=True)
                self.r.chemin.write_text(premium.construire_html({**FICHE, "metier": libelle}, []))
                self.page.set_viewport_size({"width": 428, "height": 926})
                self.ouvrir()
                themes.add(self.page.locator("html").get_attribute("data-theme"))
                palettes.add(self.page.locator(".hero").evaluate("el => getComputedStyle(el).backgroundColor"))
                images.add(self.page.locator(".hero img").get_attribute("src"))
                self.assertEqual(self.page.locator('a[href^="tel:"]:visible').count(), 0)
                self.assertEqual(self.page.locator(".service").count(), 3)
                for i, service in enumerate(self.page.locator(".service").all()):
                    self.assertEqual(service.locator("li").count(), 3)
                    self.assertEqual(service.locator(".service-numero").inner_text(), f"{i+1:02d}")
                    self.assertEqual(service.locator("a,button").count(), 0)
                self.assertTrue(self.page.locator(".horaires-panneau").is_visible())
                self.assertTrue(self.page.locator(".acces-carte").is_visible())
                self.assertTrue(self.page.locator(".presentation-label").is_visible())
                self.assertEqual(self.page.locator(".photo-illustration img").count(), 8)
                self.assertEqual(self.page.locator(".photo-illustration .photo-legende").count(), 8)
                self.page.evaluate("Promise.all([...document.querySelectorAll('figure.visuel img')].map(img => {img.loading='eager';return img.decode()}))")
                self.assertTrue(self.page.evaluate("[...document.querySelectorAll('figure.visuel img')].every(i => i.naturalWidth>0)"))
                self.assertEqual(self.page.locator(".illustration").count(), 0)
                self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 428)
                self.assertFalse(any(u.startswith(("http://", "https://")) for u in self.requetes))
                self.page.locator("#contact").scroll_into_view_if_needed()
                self.assertTrue(self.page.locator(".preview").is_visible())
                self.assertTrue(self.page.locator(".barre-mobile .appel").is_visible())
        self.assertEqual(len(themes), 7)
        self.assertEqual(len(palettes), 7)
        self.assertEqual(len(images), 7)
        self.assertEqual(self.erreurs, [])

    def test_horaires_dynamique_et_jour_paris(self):
        self.confirmer()
        # Lundi 6 juillet 11h30 à Paris, encore tôt à New York.
        self.page.clock.install(time=__import__("datetime").datetime.fromisoformat("2026-07-06T09:30:00+00:00"))
        self.ouvrir()
        badge = self.page.locator("#statut-ouverture")
        self.assertEqual(badge.inner_text(), "Ouvert jusqu’à 12h")
        self.assertEqual(self.page.locator("tr.aujourdhui th").inner_text(), "Lundi")
        self.page.clock.fast_forward(30 * 60 * 1000)
        self.assertEqual(badge.inner_text(), "Fermé · rouvre à 14h")
        cas = [
            (HORAIRES, True, "2026-07-06T12:00:00Z", "Ouvert jusqu’à 19h"),
            (HORAIRES, True, "2026-07-06T17:00:00Z", "Fermé · rouvre mercredi à 9h"),
            (HORAIRES, True, "2026-07-07T10:00:00Z", "Fermé · rouvre demain à 9h"),
            (HORAIRES, True, "2026-07-08T16:29:00Z", "Ouvert jusqu’à 18h30"),
            (HORAIRES, True, "2026-12-07T08:30:00Z", "Ouvert jusqu’à 12h"),  # hiver UTC+1
            (HORAIRES, True, "2026-07-05T21:59:00Z", "Fermé · rouvre demain à 9h"),
            (HORAIRES, False, "2026-07-06T10:00:00Z", "Horaires à confirmer"),
            ([[]] * 7, True, "2026-07-06T10:00:00Z", "Fermé · aucune ouverture renseignée"),
            ([[["00:00", "24:00"]]] * 7, True, "2026-07-06T10:00:00Z", "Ouvert 24h/24"),
            ([[["22:00", "24:00"]], [["00:00", "02:00"]]] + [[]] * 5, True,
             "2026-07-06T21:00:00Z", "Ouvert jusqu’à demain à 2h"),
        ]
        for horaires, confirme, instant, attendu in cas:
            with self.subTest(instant=instant, attendu=attendu):
                result = self.page.evaluate("([h, c, t]) => MaquetteHoraires.calculerStatut(h,c,new Date(t))",
                                            [horaires, confirme, instant])
                self.assertEqual(result["texte"], attendu)

    def test_photos_et_galerie_tactile(self):
        self.ouvrir()
        self.assertEqual(self.page.locator(".photo-illustration").count(), 8)
        self.assertEqual(self.page.locator(".galerie-grille .agrandir").count(), 4)
        lien = self.page.locator(".agrandir").first
        lien.scroll_into_view_if_needed()
        lien.tap()
        self.assertTrue(self.page.locator("#visionneuse").is_visible())
        self.assertEqual(self.page.locator(".visionneuse-legende").inner_text(), photos_client.MENTION_ILLUSTRATION)
        self.page.locator(".fermer").tap()
        self.assertEqual(self.page.locator("#avis").count(), 0)
        self.assertEqual(self.page.locator("#statut-ouverture").inner_text(), "Horaires à confirmer")
        self.assertEqual(self.page.locator(".barre-mobile .mail").get_attribute("aria-disabled"), "true")
        for i in range(2):
            Image.new("RGB", (400, 300), (20 + i * 100, 40, 100)).save(self.r.repertoire_photos / f"photo-{i}.jpg")
        self.r = maquettes.generer_maquette(self.s, self.ident)
        self.ouvrir()
        self.assertEqual(self.page.locator(".photo-illustration").count(), 0)
        self.assertEqual(self.page.locator(".galerie-grille img[loading=lazy]").count(), 2)
        self.assertFalse(list((self.r.chemin.parent / "assets").glob("ambiance-*.webp")))
        lien = self.page.locator(".agrandir").first
        lien.scroll_into_view_if_needed()
        lien.tap()
        self.assertTrue(self.page.locator("#visionneuse").is_visible())
        self.page.wait_for_function("() => document.querySelector('#visionneuse img').naturalWidth > 0")
        self.page.locator(".fermer").tap()
        self.assertFalse(self.page.locator("#visionneuse").is_visible())
        self.assertEqual(self.erreurs, [])


if __name__ == "__main__":
    unittest.main()
