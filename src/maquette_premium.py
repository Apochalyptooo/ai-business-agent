"""Rendu mobile-first, sans données commerciales fictives non signalées."""
import json
import re
from functools import lru_cache
from importlib import resources
from html import escape
from urllib.parse import quote, urlencode

from src.photos_client import MENTION_ILLUSTRATION, PhotoWeb
from src.prospection_locale.modeles import normaliser

JOURS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
MIN_SERVICES = 6
BANDEAU = "Maquette non officielle · ce site n'est pas en ligne"
ALIASES = {"coiffure": "coiffeur", "boulanger": "boulangerie",
           "restaurant": "restaurant traditionnel", "garage": "garage automobile"}
# Les noms de services sont des pistes de présentation, jamais des prestations attestées.
THEMES = {
    "coiffeur": ("coiffeur", [
        ("Coupe & coiffage", "Choisir une coupe et un style.", ["Conseil", "Longueur", "Finition"]),
        ("Couleur", "Échanger sur le résultat souhaité.", ["Teinte", "Entretien", "Diagnostic"]),
        ("Soins capillaires", "Découvrir les possibilités de soins.", ["Type de cheveux", "Routine", "Conseil"])]),
    "boulangerie": ("boulangerie", [
        ("Pains", "Présenter la gamme de pains.", ["Variétés", "Formats", "Disponibilité"]),
        ("Viennoiseries", "Présenter les spécialités du matin.", ["Choix", "Quantités", "Réservation"]),
        ("Pâtisseries", "Découvrir les idées gourmandes.", ["Parfums", "Occasions", "Commande"])]),
    "restaurant traditionnel": ("restaurant", [
        ("À la carte", "Présenter les plats proposés.", ["Entrées", "Plats", "Desserts"]),
        ("Menu", "Échanger sur les formules disponibles.", ["Choix", "Allergènes", "Tarifs"]),
        ("Réservation", "Préparer une visite au restaurant.", ["Date", "Convives", "Disponibilité"])]),
    "fleuriste": ("fleuriste", [
        ("Bouquets", "Choisir une composition adaptée.", ["Couleurs", "Saison", "Budget"]),
        ("Événements", "Échanger sur le projet floral.", ["Occasion", "Style", "Mise en place"]),
        ("Plantes", "Découvrir les possibilités végétales.", ["Variétés", "Emplacement", "Entretien"])]),
    "institut de beaute": ("beaute", [
        ("Soins du visage", "Échanger sur les besoins de la peau.", ["Besoin", "Durée", "Conseil"]),
        ("Soins du corps", "Découvrir les prestations possibles.", ["Type de soin", "Durée", "Disponibilité"]),
        ("Beauté des mains", "Choisir une mise en beauté.", ["Style", "Finition", "Entretien"])]),
    "garage automobile": ("garage", [
        ("Entretien", "Préparer l'entretien d'un véhicule.", ["Véhicule", "Besoins", "Devis"]),
        ("Diagnostic", "Décrire les symptômes rencontrés.", ["Contrôle", "Recherche", "Suite à donner"]),
        ("Réparation", "Échanger sur une intervention.", ["Travaux", "Pièces", "Disponibilité"])]),
    "opticien": ("opticien", [
        ("Montures", "Choisir une monture adaptée.", ["Style", "Confort", "Forme"]),
        ("Verres", "Échanger sur les besoins visuels.", ["Usage", "Correction", "Options"]),
        ("Ajustement", "Préparer un ajustement de lunettes.", ["Confort", "Tenue", "Conseil"])]),
}
# Texte de démonstration éditorial, explicitement non validé par le commerce.
PRESENTATIONS_EXEMPLES = {
    "coiffeur": "Une parenthèse pour soi, pour une coiffure qui vous ressemble.",
    "boulangerie": "Une invitation à découvrir les pains, les gourmandises et les idées du jour.",
    "restaurant": "Un moment à table, à partager selon vos envies.",
    "fleuriste": "Des idées fleuries pour vos moments du quotidien et vos occasions.",
    "beaute": "Un moment de détente et de beauté, à découvrir selon vos envies.",
    "garage": "Échangez sur les besoins de votre véhicule et préparez votre prochaine visite.",
    "opticien": "Découvrez des idées de lunettes adaptées à votre style et à vos besoins.",
}

DEFAUT = ("opticien", [
    ("Prestations", "Présenter les services.", ["Besoins", "Choix", "Devis"])])


def modele_contenu():
    # null = jour non renseigné (donc non confirmé), [] = fermé.
    return {"adresse": "", "telephone": "", "email": "", "presentation": "", "horaires_confirmes": False,
            "horaires": [None for _ in JOURS], "services": [], "avis": []}


def _texte(v, titre, limite=500, vide=False):
    if not isinstance(v, str) or len(v) > limite or (not vide and not v.strip()):
        raise ValueError(f"{titre} : texte invalide ou trop long.")
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError(f"{titre} : caractère de contrôle refusé.")
    return v.strip()


def telephone_lien(valeur):
    if not isinstance(valeur, str) or not re.fullmatch(r"[+0-9 ().-]+", valeur):
        return ""
    t = re.sub(r"[ ().-]", "", valeur)
    return t if re.fullmatch(r"\+?\d{7,15}", t) else ""


def email_valide(v):
    return bool(isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", v))


def _minute(h):
    if not isinstance(h, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d|24:00", h):
        raise ValueError("Horaires : utilisez HH:MM (24:00 uniquement en fin).")
    a, b = map(int, h.split(":"))
    return a * 60 + b


def valider_contenu(brut):
    if not isinstance(brut, dict) or set(brut) - set(modele_contenu()):
        raise ValueError("contenu_site.json : objet ou champ inconnu.")
    d = {**modele_contenu(), **brut}
    for k in ("adresse", "telephone", "email"):
        d[k] = _texte(d[k], k, 300, vide=True)
    d["presentation"] = _texte(d["presentation"], "Présentation", 500, vide=True)
    if d["telephone"] and not telephone_lien(d["telephone"]):
        raise ValueError("Téléphone confirmé invalide.")
    if d["email"] and not email_valide(d["email"]):
        raise ValueError("E-mail confirmé invalide.")
    if type(d["horaires_confirmes"]) is not bool:
        raise ValueError("horaires_confirmes doit être vrai ou faux.")
    h = d["horaires"]
    if not isinstance(h, list) or len(h) != 7:
        raise ValueError("Horaires : sept jours du lundi au dimanche requis.")
    # Intervalles par jour : non chevauchants, séparés à minuit.
    for jour in h:
        if jour is None:
            if d["horaires_confirmes"]:
                raise ValueError("Horaires confirmés : renseignez les sept jours (ou [] si fermé).")
            continue
        if not isinstance(jour, list) or len(jour) > 12:
            raise ValueError("Horaires : liste de créneaux ou null.")
        precedent = -1
        for c in jour:
            if not isinstance(c, list) or len(c) != 2:
                raise ValueError("Horaires : chaque créneau contient début et fin.")
            debut, fin = map(_minute, c)
            if not precedent <= debut < fin <= 1440:
                raise ValueError("Horaires : chevauchement, ordre ou créneau nocturne invalide (séparer à minuit).")
            precedent = fin
    s = d["services"]
    if not isinstance(s, list) or len(s) > 40:
        raise ValueError("Services : liste de 40 maximum.")
    titres = set()
    for service in s:
        if not isinstance(service, dict) or set(service) != {"titre", "description", "points_cles"}:
            raise ValueError("Service : titre, description et points_cles obligatoires.")
        titre = _texte(service["titre"], "Titre", 100)
        cle = normaliser(titre)
        if cle in titres:
            raise ValueError("Services : titre en double.")
        titres.add(cle)
        _texte(service["description"], "Description")
        points = service["points_cles"]
        if not isinstance(points, list) or len(points) != 3:
            raise ValueError("Service : exactement trois points clés.")
        for point in points:
            _texte(point, "Point clé", 120)
    avis = d["avis"]
    if not isinstance(avis, list) or len(avis) > 30:
        raise ValueError("Avis : liste de 30 maximum.")
    for a in avis:
        if not isinstance(a, dict) or set(a) != {"auteur", "texte"}:
            raise ValueError("Avis : auteur et texte d'un vrai avis transmis par le client.")
        _texte(a["auteur"], "Auteur", 100)
        _texte(a["texte"], "Avis", 1000)
    return d


def e(v):
    return escape(str(v), quote=True)


def _lien(libelle, href, classe="", *, attributs=""):
    if not href:
        return f'<span class="{classe} indisponible" aria-disabled="true">{e(libelle)}<small>À confirmer</small></span>'
    return f'<a class="{classe}" href="{e(href)}"{attributs}>{e(libelle)}</a>'


@lru_cache(maxsize=1)
def _dimensions_ambiance():
    return json.loads(resources.files("src.maquette_assets").joinpath("ambiance_dimensions.json").read_text(encoding="utf-8"))


def theme_metier(metier):
    cle = normaliser(metier)
    return THEMES.get(ALIASES.get(cle, cle), DEFAUT)


def photos_ambiance(metier):
    """Quatre photos stock locales par métier ; jamais des preuves du commerce."""
    theme = theme_metier(metier)[0]
    dimensions = _dimensions_ambiance()
    return [PhotoWeb(f"ambiance-{theme}-{i}.webp", *dimensions[f"ambiance-{theme}-{i}.webp"]) for i in range(4)]


def _figure(photo, *, hero=False, galerie=False, illustration=False, ambiance=False):
    src = ("assets/" if illustration else "media/") + photo.nom
    mention = MENTION_ILLUSTRATION if illustration else "Photo fournie par le client"
    if ambiance and not illustration:
        mention += " · association au service à confirmer"
    alt = "Photo d’ambiance du métier, ne représente pas ce commerce" if illustration else "Photo fournie par le client"
    chargement = ' fetchpriority="high"' if hero else ' loading="lazy"'
    image = (f'<img class="photo" src="{e(src)}" width="{photo.largeur}" height="{photo.hauteur}" '
             f'alt="{e(alt)}" decoding="async"{chargement}>')
    if galerie:
        image = f'<a class="agrandir" href="{e(src)}" data-legende="{e(mention)}" aria-label="Agrandir : {e(mention)}">{image}</a>'
    cls = " photo-illustration" if illustration else " photo-client"
    return f'<figure class="visuel{cls}">{image}<figcaption class="photo-legende">{e(mention)}</figcaption></figure>'


def _services(d, theme, photos, *, illustration):
    exemples = not d["services"]
    liste = d["services"] or [{"titre": t, "description": desc, "points_cles": p} for t, desc, p in theme[1]]
    articles = []
    for i, s in enumerate(liste):
        # La première image stock est réservée à l'accueil.
        photo = photos[1 + i % (len(photos)-1)] if illustration else photos[i % len(photos)]
        image = _figure(photo, illustration=illustration, ambiance=True)
        points = "".join(f"<li>{e(p)}</li>" for p in s["points_cles"])
        note = '<p class="etiquette">Service d’exemple · à confirmer</p>' if exemples else ""
        articles.append(f'<article class="service"><div class="service-texte"><div class="service-entete"><span class="service-numero">{i+1:02d}</span>'
                        f'<h3>{e(s["titre"])}</h3></div>{note}<p>{e(s["description"])}</p><ul>{points}</ul></div>{image}</article>')
    return '<div class="services-liste">' + "".join(articles) + "</div>"


def construire_html(fiche, photos, contenu=None, *, multi_pages=False, page_services=False):
    d = valider_contenu(contenu if contenu is not None else modele_contenu())
    if multi_pages and len(d["services"]) < MIN_SERVICES:
        raise ValueError(f"Le mode multi-pages exige au moins {MIN_SERVICES} services distincts confirmés.")
    if page_services and not multi_pages:
        raise ValueError("La page services exige le mode multi-pages.")
    theme = theme_metier(fiche["metier"])
    illustration = not photos
    visuels = list(photos) if photos else photos_ambiance(fiche["metier"])
    presentation = d["presentation"] or PRESENTATIONS_EXEMPLES.get(theme[0], "Découvrez les prestations et préparez votre visite.")
    etiquette_presentation = '' if d["presentation"] else '<span class="note presentation-label">Présentation d’exemple · à confirmer</span>' 
    nom = e(fiche["nom"])
    metier = e(fiche["metier"])
    ville = e(fiche.get("ville") or "")
    # Les données prospectées sont privées : aucun repli sur la fiche brute,
    # ni dans le texte, ni dans les href ou autres attributs HTML.
    adresse = d["adresse"]
    telephone = d["telephone"]
    numero = telephone_lien(telephone)
    tel = "tel:" + numero if numero else ""
    mail = "mailto:" + quote(d["email"], safe="@") if d["email"] else ""
    carte = "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "destination": adresse}) if adresse else ""
    actions = (_lien("Appeler", tel, "action appel") + _lien("Itinéraire", carte, "action carte",
               attributs=' rel="noreferrer noopener"') + _lien("Écrire", mail, "action mail"))
    prefixe = "index.html" if page_services else ""
    nav = f'<a href="{prefixe}#services">Services</a><a href="{prefixe}#photos">Galerie</a><a href="{prefixe}#horaires">Horaires</a><a href="{prefixe}#contact">Contact</a>'
    if multi_pages:
        nav = nav.replace(f'href="{prefixe}#services"', 'href="services.html"')
    header = f'<header class="entete shell"><a class="brand" href="{prefixe}#accueil">{nom}</a><nav aria-label="Navigation principale">{nav}</nav>{_lien("Appeler", tel, "bouton entete-appel")}</header>'
    services = _services({**d, "services": d["services"][:3]} if multi_pages and not page_services else d, theme, visuels, illustration=illustration)
    services_note = '<p class="note">Exemples de services : à valider avec le client.</p>' if not d["services"] else ""
    titre_services = f'<section class="section" id="services"><h2>Services</h2>{services_note}{services}</section>'
    if multi_pages and not page_services:
        titre_services = titre_services.replace("</section>", '<a class="bouton secondaire tous-services" href="services.html">Voir tous les services</a></section>')
    # Les créneaux saisis mais non confirmés restent dans la fiche privée.
    # Ils ne sont jamais sérialisés dans une maquette, même masqués en CSS.
    horaires_publics = d["horaires"] if d["horaires_confirmes"] else [None] * 7
    lignes = []
    if d["horaires_confirmes"]:
        for i, jour in enumerate(horaires_publics):
            label = "Fermé" if not jour else " · ".join(f"{a.replace(':', 'h')} – {b.replace(':', 'h')}" for a, b in jour)
            lignes.append(f'<tr data-jour="{i}"><th scope="row">{JOURS[i]}</th><td>{e(label)}</td></tr>')
    donnees_horaires = e(json.dumps(horaires_publics, separators=(",", ":")))
    confirme = "true" if d["horaires_confirmes"] else "false"
    statut = f'<p id="statut-ouverture" class="statut" role="status" data-confirme="{confirme}" data-horaires="{donnees_horaires}">Horaires à confirmer</p>'
    tableau = (f'<table><caption>Europe/Paris</caption><tbody>{"".join(lignes)}</tbody></table>' if lignes
               else '<p class="note">Horaires à confirmer</p>')
    adresse_html = e(adresse) if adresse else "Adresse à confirmer"
    coord = '<ul class="coordonnees">' + "".join(
        f'<li><span class="coord-libelle">{e(k)}</span><strong>{e(v)}</strong></li>' if v
        else f'<li class="note">{e(k)} à confirmer</li>'
        for k, v in (("Adresse", adresse), ("Téléphone", telephone), ("E-mail", d["email"]))) + '</ul>'
    images = "".join(_figure(p, galerie=True, illustration=illustration) for p in visuels)
    avis = ""
    if d["avis"]:
        blocs = "".join(f'<blockquote><p>{e(a["texte"])}</p><cite>{e(a["auteur"])}</cite></blockquote>' for a in d["avis"])
        avis = f'<section class="section" id="avis"><h2>Avis</h2><p class="note">Avis transmis par le client.</p><div class="avis-grille">{blocs}</div></section>'
    if page_services:
        corps = f'<a href="index.html#accueil" class="retour">← Retour à l’accueil</a>{titre_services}'
    else:
        corps = f"""
<section class="hero" id="accueil"><div class="hero-texte"><p class="metier">{metier}{' · ' + ville if ville else ''}</p>
<h1>{nom}</h1>{statut}<div class="presentation-exemple">{etiquette_presentation}<p>{e(presentation)}</p></div>
</div>{_figure(visuels[0], hero=True, illustration=illustration)}</section>
{titre_services}
<section class="section" id="photos"><h2>Galerie</h2><div class="galerie-grille">{images}</div></section>
<section class="section" id="horaires"><h2>Horaires &amp; accès</h2><div class="acces"><div class="panneau horaires-panneau"><h3>Horaires</h3>{tableau}</div>
<div class="panneau acces-carte"><h3>Nous trouver</h3><p class="adresse-ligne">{adresse_html}</p>{_lien("Itinéraire", carte, "bouton secondaire") if carte else ""}</div></div></section>
{avis}"""
    visionneuse = ('<dialog id="visionneuse" aria-label="Photo agrandie"><button type="button" class="fermer" aria-label="Fermer la photo">×</button><figure><img alt=""><figcaption class="visionneuse-legende"></figcaption></figure></dialog>' if not page_services else "")
    return f"""<!doctype html>
<html lang="fr" data-theme="{theme[0]}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex,nofollow"><meta http-equiv="Content-Security-Policy"
content="default-src 'none'; img-src 'self' file:; style-src 'self' file:; font-src 'self' file:; script-src 'self' file:; base-uri 'none'; form-action 'none'">
<title>Maquette — {nom}</title><link rel="stylesheet" href="assets/premium.css"><script defer src="assets/premium.js"></script></head>
<body><div class="preview">{e(BANDEAU)}</div><div class="entete-fond">{header}</div>
<main class="shell">{corps}<section class="section" id="contact"><h2>Contact</h2><div class="contact"><div>{coord}</div><div class="contact-actions">{_lien("Appeler", tel, "bouton appel-bureau")}{_lien("Écrire", mail, "bouton secondaire ecrire-bureau")}</div></div></section></main>
<footer class="shell">{nom} · Maquette privée à valider</footer>
<nav class="barre-mobile" aria-label="Actions rapides">{actions}</nav>
{visionneuse}
</body></html>"""
