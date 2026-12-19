"""Recherche ponctuelle dans l'API Recherche d'entreprises de la DINUM."""

import json
import re
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import urlopen

API = "https://recherche-entreprises.api.gouv.fr/search"
ACTIVITES = {
    "1": ("Boulangerie", "10.71C", "présenter vos spécialités et vos horaires"),
    "2": ("Coiffure", "96.02A", "présenter vos prestations et faciliter la prise de rendez-vous"),
    "3": ("Restaurant traditionnel", "56.10A", "afficher votre carte et faciliter les réservations"),
}


def filtrer(donnees, cp, code):
    if not isinstance(donnees, dict) or not isinstance(donnees.get("results"), list):
        raise ValueError("Réponse de l’annuaire illisible.")
    retenus = {}
    for entreprise in donnees["results"]:
        if not isinstance(entreprise, dict) or entreprise.get("statut_diffusion") != "O":
            continue
        if entreprise.get("etat_administratif") != "A":
            continue
        locaux = entreprise.get("matching_etablissements") or []
        if not isinstance(locaux, list):
            continue
        for local in locaux + [entreprise.get("siege")]:
            if not isinstance(local, dict):
                continue
            if (local.get("code_postal") != cp or local.get("activite_principale") != code
                    or local.get("etat_administratif") != "A"
                    or local.get("statut_diffusion_etablissement") != "O"):
                continue
            siret = local.get("siret")
            enseignes = local.get("liste_enseignes")
            nom_enseigne = next(
                (n for n in enseignes if isinstance(n, str) and n.strip()), None
            ) if isinstance(enseignes, list) else None
            nom = local.get("nom_commercial") or nom_enseigne or entreprise.get("nom_complet")
            if isinstance(nom, str) and nom.strip() and re.fullmatch("[0-9]{14}", str(siret)):
                retenus[str(siret)] = (nom.strip(), local.get("adresse") or cp)
    return retenus


def rechercher(cp, code):
    if not re.fullmatch("[0-9]{5}", cp):
        raise ValueError("Le code postal doit contenir cinq chiffres.")
    params = urlencode(dict(activite_principale=code, code_postal=cp,
                            etat_administratif="A", per_page=10))
    with urlopen(f"{API}?{params}", timeout=12) as reponse:
        return filtrer(json.load(reponse), cp, code)


def prospecter(devis):
    for numero, (libelle, _, _) in ACTIVITES.items():
        print(f"{numero}. {libelle}")
    choix = input("Activité (Entrée pour revenir) : ").strip()
    if choix not in ACTIVITES:
        return
    _, code, objectif = ACTIVITES[choix]
    cp = input("Code postal : ").strip()
    try:
        pistes = list(rechercher(cp, code).items())
    except (HTTPException, OSError):
        print("Annuaire indisponible. Réessayez plus tard.")
        return
    except ValueError as erreur:
        print(erreur)
        return
    if not pistes:
        print("Aucun établissement correspondant sur la première page.")
        return
    print("Source : API Recherche d’entreprises (DINUM), première page.")
    for i, (siret, (nom, adresse)) in enumerate(pistes, 1):
        print(f"{i}. {nom} — {adresse}")
        print(f"https://annuaire-entreprises.data.gouv.fr/etablissement/{siret}")
    selection = input("Numéro du commerce (Entrée pour revenir) : ").strip()
    if selection not in {str(i) for i in range(1, len(pistes) + 1)}:
        return
    siret, (nom, _) = pistes[int(selection) - 1]
    print("Vérifiez la fiche, le site existant et le besoin avant tout contact.")
    print(f"Brouillon à relire — {nom} ({siret})")
    print(f"Bonjour, je propose de créer ou d’adapter une page web pour {nom} "
          f"afin de {objectif}. Souhaitez-vous recevoir une proposition ?")
    if input("Préparer un devis ? (oui/non) ").strip().lower() in ("o", "oui"):
        print(f"Devis pour {nom} — SIRET {siret}")
        devis()
