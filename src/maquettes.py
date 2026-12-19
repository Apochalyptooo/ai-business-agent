"""Maquette HTML privée, demande de photos et surveillance locale."""
import argparse
from dataclasses import dataclass
from importlib import resources
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from src.photos_client import (
    dossier_photos, dossier_maquette, dossier_media, _repertoire, _lire_fichier,
    examiner_photos, nettoyer_media, signature_dossier,
)
from src.maquette_premium import construire_html, modele_contenu, valider_contenu, MIN_SERVICES, photos_ambiance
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


def _ecrire_atomique(chemin, texte):
    fd, temporaire = tempfile.mkstemp(prefix=".brouillon-", dir=chemin.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(texte.encode("utf-8") if isinstance(texte, str) else texte)
        os.replace(temporaire, chemin)
    finally:
        if os.path.exists(temporaire):
            os.unlink(temporaire)


def _fichier_contenu(dossier):
    chemin = dossier / "contenu_site.json"
    if chemin.is_symlink():
        raise ValueError("Le fichier de contenu ne peut pas être un lien symbolique.")
    if not chemin.exists():
        _ecrire_atomique(chemin, json.dumps(modele_contenu(), ensure_ascii=False, indent=2) + "\n")
    return chemin


def _lire_contenu(chemin):
    try:
        donnees = _lire_fichier(chemin)
        if len(donnees) > 256_000:
            raise ValueError("Fichier de contenu trop volumineux (256 ko maximum).")
        return valider_contenu(json.loads(donnees.decode("utf-8")))
    except (UnicodeError, json.JSONDecodeError) as e:
        raise ValueError("contenu_site.json invalide : vérifiez la syntaxe JSON.") from e


def _copier_assets(maquette, metier, *, illustrations):
    repertoire = _repertoire(maquette, "assets")
    selection = {p.nom for p in photos_ambiance(metier)} if illustrations else set()
    for fichier in resources.files("src.maquette_assets").iterdir():
        if fichier.name.endswith((".css", ".js", ".woff2", ".txt")) or fichier.name in selection:
            cible = repertoire / fichier.name
            brut = fichier.read_bytes()
            # Remplacer atomiquement un lien éventuel au lieu de le suivre.
            if cible.is_symlink() or not cible.is_file() or cible.read_bytes() != brut:
                _ecrire_atomique(cible, brut)
    # Une maquette ayant reçu des photos client ne conserve pas les anciens
    # visuels stock dans ses ressources déployables.
    for ancien in repertoire.glob("ambiance-*.webp"):
        if ancien.name not in selection and (ancien.is_file() or ancien.is_symlink()):
            ancien.unlink()


@dataclass
class Maquette:
    chemin: Path
    repertoire_photos: Path
    demande: Path
    statut: str
    nombre: int
    avertissements: list[str]
    contenu: Path
    page_services: Path | None = None


def generer_maquette(stockage, identifiant, *, multi_pages=False):
    fiche = stockage.fiche_prospect(identifiant)
    if fiche is None:
        raise ValueError("Prospect introuvable. Utilisez maquette --liste.")
    identifiant = fiche["id"]
    racine = stockage.chemin.parent
    photos = dossier_photos(racine, identifiant)
    maquette = dossier_maquette(racine, identifiant)
    media = dossier_media(racine, identifiant)
    contenu = _fichier_contenu(maquette.parent)
    donnees = _lire_contenu(contenu)
    if multi_pages and len(donnees["services"]) < MIN_SERVICES:
        raise ValueError(f"Le mode multi-pages exige au moins {MIN_SERVICES} services distincts confirmés.")
    inventaire = examiner_photos(photos, media=media)
    stockage.definir_statut_photos(identifiant, inventaire.statut)
    if inventaire.nombre and not inventaire.photos:
        stockage.exporter_derniere_execution()
        raise OSError("Photos reçues, mais aucune copie web n’a pu être créée.")
    html = maquette / "index.html"
    demande = maquette.parent / "demande_photos.txt"
    _copier_assets(maquette, fiche["metier"], illustrations=not inventaire.photos)
    page_services = maquette / "services.html"
    accueil = construire_html(fiche, inventaire.photos, donnees, multi_pages=multi_pages)
    if multi_pages:
        _ecrire_atomique(page_services, construire_html(fiche, inventaire.photos, donnees,
                                                       multi_pages=True, page_services=True))
    else:
        page_services.unlink(missing_ok=True)
    _ecrire_atomique(html, accueil)
    _ecrire_atomique(demande, message_photos(fiche["nom"], fiche["metier"]))
    nettoyer_media(media, inventaire.photos)
    stockage.exporter_derniere_execution()
    return Maquette(html, photos, demande, inventaire.statut, inventaire.nombre, inventaire.avertissements,
                    contenu, page_services if multi_pages else None)


def _afficher(resultat):
    print(f"Photos client : {resultat.statut} ({resultat.nombre} photo(s) valide(s)).")
    print(f"Dossier de dépôt : {resultat.repertoire_photos}")
    print(f"Maquette locale : {resultat.chemin}")
    print(f"Fiche à compléter avec le client : {resultat.contenu}")
    if resultat.page_services:
        print(f"Page services : {resultat.page_services}")
    print(f"Message à relire et copier : {resultat.demande}")
    for erreur in resultat.avertissements:
        print("Attention : " + erreur)


def surveiller(stockage, identifiant, *, attendre=time.sleep, intervalle=2, signaler=_afficher, multi_pages=False):
    """Générer, puis régénérer automatiquement lorsque le dossier change."""
    fiche = stockage.fiche_prospect(identifiant)
    if fiche is None:
        raise ValueError("Prospect introuvable.")
    identifiant = fiche["id"]
    dossier = dossier_photos(stockage.chemin.parent, identifiant)
    contenu = _fichier_contenu(dossier.parent)
    precedente = None
    while True:
        try:
            s = contenu.lstat()
            signature_contenu = (s.st_size, s.st_mtime_ns, s.st_ino, s.st_mode)
        except FileNotFoundError:
            signature_contenu = None
        signature = (signature_dossier(dossier), signature_contenu)
        if signature != precedente:
            try:
                resultat = generer_maquette(stockage, identifiant, multi_pages=multi_pages)
            except (OSError, ValueError) as e:
                print(f"Maquette non actualisée : {e}. Nouvel essai au prochain contrôle.")
            else:
                signaler(resultat)
                # Signature avant génération : une copie modifiée pendant
                # l'opération sera détectée au contrôle suivant.
                precedente = signature
        attendre(intervalle)


def main(argv=None):
    p = argparse.ArgumentParser(description="Maquettes premium privées et photos fournies par les clients.")
    groupe = p.add_mutually_exclusive_group(required=True)
    groupe.add_argument("--liste", action="store_true", help="Lister les prospects et dossiers photos")
    groupe.add_argument("--prospect", help="Identifiant du prospect ou préfixe unique (8 caractères minimum)")
    p.add_argument("--dossier", type=Path, default=Path("prospection_donnees"), help="Dossier privé de prospection")
    p.add_argument("--surveiller", action="store_true", help="Régénérer automatiquement après ajout/suppression de photos")
    p.add_argument("--multi-pages", action="store_true", help=f"Page de services séparée (au moins {MIN_SERVICES} services confirmés)")
    a = p.parse_args(argv)
    if (a.surveiller or a.multi_pages) and not a.prospect:
        p.error("--surveiller et --multi-pages exigent --prospect")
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
            surveiller(stockage, a.prospect, multi_pages=a.multi_pages)
        else:
            resultat = generer_maquette(stockage, a.prospect, multi_pages=a.multi_pages)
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
