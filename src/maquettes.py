"""Maquette HTML privée, demande de photos et surveillance locale."""
import argparse
from dataclasses import dataclass
from html import escape
import os
from pathlib import Path
import sys
import tempfile
import time

from src.photos_client import (
    MENTION_ILLUSTRATION, dossier_photos, dossier_maquette, dossier_media,
    examiner_photos, nettoyer_media, signature_dossier,
)
from src.prospection_locale.modeles import normaliser
from src.prospection_locale.stockage import Stockage

# Listes adaptées aux métiers réellement pris en charge dans la prospection.
# Aucun cliché fictif n'est présenté comme un travail réalisé par le commerce.
LISTES_PHOTOS = {
    "coiffeur": (
        "La devanture du salon et son enseigne",
        "2 à 3 photos de l’intérieur, des postes de coiffure et de l’espace d’accueil",
        "5 à 8 réalisations (coupes, couleurs ou coiffures), avec accord des personnes photographiées",
        "Un portrait du ou de la responsable, ou une photo d’équipe",
    ),
    "boulangerie": (
        "La devanture et l’enseigne",
        "L’intérieur de la boutique et les vitrines",
        "5 à 8 photos de pains, viennoiseries ou spécialités réellement proposées",
        "Un portrait du ou de la responsable ou de l’équipe, et éventuellement une photo du fournil",
    ),
    "restaurant traditionnel": (
        "La façade et l’enseigne",
        "2 à 3 photos de la salle et de la terrasse si disponible",
        "5 à 8 photos de plats réellement proposés",
        "Un portrait du chef ou de l’équipe, et une photo du menu actuel si souhaité",
    ),
    "fleuriste": (
        "La devanture et l’enseigne",
        "L’intérieur de la boutique",
        "5 à 8 photos de bouquets, compositions ou créations réellement réalisées",
        "Un portrait du ou de la fleuriste ou de l’équipe",
    ),
    "institut de beaute": (
        "La devanture et l’enseigne",
        "2 à 3 photos de l’espace d’accueil et des cabines",
        "5 à 8 photos de prestations ou réalisations, sans données personnelles et avec accord des clientes et clients",
        "Un portrait du ou de la responsable ou de l’équipe",
    ),
    "garage automobile": (
        "La façade et l’enseigne",
        "2 à 3 photos de l’atelier, de l’accueil et des équipements",
        "5 à 8 photos d’interventions réellement effectuées, sans plaques lisibles ni données de clients",
        "Un portrait du ou de la responsable ou de l’équipe",
    ),
    "opticien": (
        "La devanture et l’enseigne",
        "2 à 3 photos de l’intérieur et des présentoirs",
        "5 à 8 photos de montures ou collections réellement proposées",
        "Un portrait du ou de la responsable ou de l’équipe",
    ),
}
LISTE_GENERIQUE = (
    "La devanture et l’enseigne",
    "2 à 3 photos des locaux ou de l’espace d’accueil",
    "5 à 8 photos de produits, prestations ou réalisations réellement proposés",
    "Un portrait du ou de la responsable ou de l’équipe",
)


def liste_photos(metier):
    # Les alias utilisés par la CLI et les libellés historiques sont couverts.
    cle = normaliser(metier)
    alias = {"coiffure": "coiffeur", "boulanger": "boulangerie",
             "restaurant": "restaurant traditionnel", "garage": "garage automobile"}
    return LISTES_PHOTOS.get(alias.get(cle, cle), LISTE_GENERIQUE)


def message_photos(nom, metier):
    liste = "\n".join(f"- {item}" for item in liste_photos(metier))
    return (
        f"Bonjour,\n\n"
        f"Pour préparer la maquette de votre site pour {nom}, j’aimerais utiliser vos vraies photos "
        "plutôt que des images génériques. Pourriez-vous me transmettre si possible :\n\n"
        f"{liste}\n\n"
        "Idéalement, envoyez les fichiers originaux en bonne qualité (JPEG, PNG ou WebP), "
        "avec une lumière naturelle, sans filtre marqué ni texte ajouté. Si vous utilisez un iPhone, "
        "le format JPEG convient également. Merci de vérifier que vous êtes autorisé à me transmettre "
        "ces photos pour le site et que les personnes reconnaissables ont donné leur accord, "
        "en évitant toute donnée privée ou confidentielle.\n\n"
        "Je vous présenterai la maquette pour validation avant toute mise en ligne.\n\n"
        "Merci et à bientôt !\n"
    )


CSS = """
:root{color-scheme:light;--fond:#f5f4f1;--texte:#242826;--muted:#6b706c;
--accent:#33534a;--trait:#deded8;--gris:#e1e3e1}
*{box-sizing:border-box}
body{margin:0;background:var(--fond);color:var(--texte);font:16px/1.6 system-ui,sans-serif}
.preview{background:#242826;color:#fff;text-align:center;padding:10px 18px;font-size:.81rem;letter-spacing:.02em}
.shell{width:min(1120px,100% - 40px);margin:auto}
header{display:flex;justify-content:space-between;align-items:center;padding:24px 0;border-bottom:1px solid var(--trait);gap:18px}
.brand{font-weight:750;font-size:1.04rem;overflow-wrap:anywhere}
nav{display:flex;gap:22px;flex-wrap:wrap;font-size:.86rem}
a{color:inherit;text-decoration:none}
a:hover{text-decoration:underline}
.hero{display:grid;grid-template-columns:1fr 1.05fr;gap:48px;align-items:center;padding:56px 0}
.eyebrow{font-size:.84rem;letter-spacing:.07em;color:var(--accent);font-weight:700;text-transform:uppercase}
h1{font-size:clamp(2.4rem,6vw,4.2rem);line-height:1.08;letter-spacing:-.05em;margin:12px 0 22px;overflow-wrap:anywhere}
h2{font-size:clamp(1.7rem,3vw,2.4rem);line-height:1.15;letter-spacing:-.035em;margin:0 0 20px}
p{margin:0 0 16px}.muted{color:var(--muted)}
.button{display:inline-block;background:var(--accent);color:white;padding:13px 20px;border-radius:4px;font-weight:650;margin-top:12px}
figure{margin:0;min-width:0}
.photo{width:100%;aspect-ratio:4/3;object-fit:cover;display:block;border-radius:8px;background:var(--gris)}
.hero .photo{aspect-ratio:5/4}
.illustration{display:grid;place-items:center;padding:18px;text-align:center;color:#414744;border:1px solid #c9ceca;
background:#e2e4e2}
.illustration span{display:block;font-size:.82rem;font-weight:600;max-width:230px;line-height:1.45}
section.galerie{padding:24px 0 58px;border-bottom:1px solid var(--trait)}
.grille{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}
figcaption{font-size:.76rem;color:var(--muted);margin:7px 0 0}
.contact{padding:42px 0;display:grid;grid-template-columns:1fr 1fr;gap:24px}
.contact dl{margin:0}.contact dt{font-weight:650;margin-top:12px}.contact dd{margin:0;overflow-wrap:anywhere}
footer{border-top:1px solid var(--trait);font-size:.83rem;padding:20px 0;color:var(--muted)}
@media(max-width:700px){.shell{width:calc(100% - 28px)} header{align-items:flex-start;padding:20px 0}
nav{gap:12px}.hero{grid-template-columns:1fr;gap:22px;padding:32px 0}
.grille{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.contact{grid-template-columns:1fr}}
@media(max-width:400px){.grille{grid-template-columns:1fr}}
"""


def _figure(photo=None, *, hero=False):
    if photo is None:
        return (f'<figure><div class="photo illustration" role="img" '
                f'aria-label="{escape(MENTION_ILLUSTRATION, quote=True)}">'
                f'<span>{escape(MENTION_ILLUSTRATION)}</span></div></figure>')
    src = escape("media/" + photo.nom, quote=True)
    chargement = "" if hero else ' loading="lazy"'
    return (
        f'<figure><img class="photo" src="{src}" width="{photo.largeur}" height="{photo.hauteur}" '
        f'alt="Photo fournie par le client"{chargement} decoding="async">'
        '<figcaption>Photo fournie par le client</figcaption></figure>'
    )


def construire_html(fiche, photos):
    nom = escape(fiche["nom"])
    metier = escape(fiche["metier"])
    ville = escape(fiche.get("ville") or "")
    adresse = escape(fiche.get("adresse") or "À confirmer")
    telephone = escape(fiche.get("telephone") or "À confirmer")
    # Si des photos valides sont reçues, aucun visuel de remplissage ne remplace
    # un cliché manquant. Les photos réelles sont montrées autant qu'il y en a.
    hero = _figure(photos[0], hero=True) if photos else _figure()
    galerie = "".join(_figure(p) for p in photos[1:]) if photos else "".join(_figure() for _ in range(3))
    section_galerie = (
        f'<section class="galerie" id="photos"><h2>En images</h2><div class="grille">{galerie}</div></section>'
        if galerie else ""
    )
    lien_galerie = '<a href="#photos">Photos</a>' if galerie else ""
    localisation = f" · {ville}" if ville else ""
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow"><meta http-equiv="Content-Security-Policy"
content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Maquette — {nom}</title><style>{CSS}</style></head>
<body><div class="preview">Maquette privée · non publiée · à valider</div>
<div class="shell">
<header><div class="brand">{nom}</div><nav>{lien_galerie}<a href="#contact">Contact</a></nav></header>
<main><section class="hero"><div><p class="eyebrow">{metier}{localisation}</p>
<h1>{nom}</h1><p class="muted">Présentation du commerce à compléter et à valider avec le client.</p>
<a class="button" href="#contact">Coordonnées</a></div>{hero}</section>
{section_galerie}
<section class="contact" id="contact"><div><h2>Nous trouver</h2>
<p class="muted">Informations à confirmer avant publication.</p></div>
<dl><dt>Adresse</dt><dd>{adresse}</dd><dt>Téléphone</dt><dd>{telephone}</dd></dl></section>
</main><footer>{nom} — projet de site vitrine à valider.</footer></div></body></html>
"""


def _ecrire_atomique(chemin, texte):
    fd, temporaire = tempfile.mkstemp(prefix=".brouillon-", dir=chemin.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texte)
        os.replace(temporaire, chemin)
    finally:
        if os.path.exists(temporaire):
            os.unlink(temporaire)


@dataclass
class Maquette:
    chemin: Path
    repertoire_photos: Path
    demande: Path
    statut: str
    nombre: int
    avertissements: list[str]


def generer_maquette(stockage, identifiant):
    fiche = stockage.fiche_prospect(identifiant)
    if fiche is None:
        raise ValueError("Prospect introuvable. Utilisez maquette --liste.")
    identifiant = fiche["id"]
    racine = stockage.chemin.parent
    photos = dossier_photos(racine, identifiant)
    maquette = dossier_maquette(racine, identifiant)
    media = dossier_media(racine, identifiant)
    inventaire = examiner_photos(photos, media=media)
    stockage.definir_statut_photos(identifiant, inventaire.statut)
    if inventaire.nombre and not inventaire.photos:
        stockage.exporter_derniere_execution()
        raise OSError("Photos reçues, mais aucune copie web n’a pu être créée.")
    html = maquette / "index.html"
    demande = maquette.parent / "demande_photos.txt"
    _ecrire_atomique(html, construire_html(fiche, inventaire.photos))
    _ecrire_atomique(demande, message_photos(fiche["nom"], fiche["metier"]))
    nettoyer_media(media, inventaire.photos)
    stockage.exporter_derniere_execution()
    return Maquette(html, photos, demande, inventaire.statut, inventaire.nombre, inventaire.avertissements)


def _afficher(resultat):
    print(f"Photos client : {resultat.statut} ({resultat.nombre} photo(s) valide(s)).")
    print(f"Dossier de dépôt : {resultat.repertoire_photos}")
    print(f"Maquette locale : {resultat.chemin}")
    print(f"Message à relire et copier : {resultat.demande}")
    for erreur in resultat.avertissements:
        print("Attention : " + erreur)


def surveiller(stockage, identifiant, *, attendre=time.sleep, intervalle=2, signaler=_afficher):
    """Générer, puis régénérer automatiquement lorsque le dossier change."""
    fiche = stockage.fiche_prospect(identifiant)
    if fiche is None:
        raise ValueError("Prospect introuvable.")
    identifiant = fiche["id"]
    dossier = dossier_photos(stockage.chemin.parent, identifiant)
    precedente = None
    while True:
        signature = signature_dossier(dossier)
        if signature != precedente:
            try:
                resultat = generer_maquette(stockage, identifiant)
            except (OSError, ValueError) as e:
                print(f"Maquette non actualisée : {e}. Nouvel essai au prochain contrôle.")
            else:
                signaler(resultat)
                # Signature avant génération : une copie modifiée pendant
                # l'opération sera détectée au contrôle suivant.
                precedente = signature
        attendre(intervalle)


def main(argv=None):
    p = argparse.ArgumentParser(description="Maquettes privées et photos fournies par les clients.")
    groupe = p.add_mutually_exclusive_group(required=True)
    groupe.add_argument("--liste", action="store_true", help="Lister les prospects et dossiers photos")
    groupe.add_argument("--prospect", help="Identifiant du prospect ou préfixe unique (8 caractères minimum)")
    p.add_argument("--dossier", type=Path, default=Path("prospection_donnees"), help="Dossier privé de prospection")
    p.add_argument("--surveiller", action="store_true", help="Régénérer automatiquement après ajout/suppression de photos")
    a = p.parse_args(argv)
    if a.surveiller and not a.prospect:
        p.error("--surveiller exige --prospect")
    fichier = a.dossier / "prospection.sqlite3"
    if not fichier.is_file():
        print("Base de prospection introuvable. Lancez d’abord la commande prospection.")
        return 2
    ancien = os.umask(0o077)
    stockage = None
    try:
        stockage = Stockage(fichier)
        if a.liste:
            stockage.synchroniser_photos()
            stockage.exporter_derniere_execution()
            for f in stockage.lister_fiches():
                print(f"{f['id']} | {f['nom']} | {f['metier']} | {f['photos_client']} | {f['dossier_photos']}")
        elif a.surveiller:
            print("Surveillance active. Déposez les photos dans le dossier indiqué ; Ctrl+C pour arrêter.")
            surveiller(stockage, a.prospect)
        else:
            resultat = generer_maquette(stockage, a.prospect)
            _afficher(resultat)
            print("\n" + resultat.demande.read_text(encoding="utf-8"))
            print("Brouillon uniquement. Aucun message envoyé.")
        return 0
    except KeyboardInterrupt:
        print("\nSurveillance terminée ; fichiers locaux conservés.")
        return 0
    except (OSError, ValueError) as e:
        print(f"Erreur : {e}")
        return 2
    finally:
        if stockage:
            stockage.close()
        os.umask(ancien)


if __name__ == "__main__":
    sys.exit(main())
