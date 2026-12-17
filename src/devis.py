"""Calculateur de devis.

Les prix réels vivent dans un fichier privé ``prix_prives.json`` à la racine
du projet. Ce fichier est ignoré par Git et ne doit jamais être publié.
Un modèle sans prix réels est fourni dans ``prix.exemple.json``.
"""

import json
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
FICHIER_PRIX_PRIVES = RACINE / "prix_prives.json"

CLES_REQUISES = (
    "creation_site",
    "forfait_mensuel",
    "page_supplementaire",
    "fiche_google_maps",
    "formulaire_devis_rendez_vous",
)


def charger_prix(chemin: Path = FICHIER_PRIX_PRIVES) -> dict:
    """Charge et valide les prix depuis le fichier privé."""
    if not chemin.exists():
        raise FileNotFoundError(
            "Fichier de prix privé introuvable. "
            "Copiez prix.exemple.json en prix_prives.json et renseignez vos prix."
        )
    prix = json.loads(chemin.read_text(encoding="utf-8"))
    for cle in CLES_REQUISES:
        if cle not in prix:
            raise ValueError(f"Prix manquant dans le fichier privé : {cle}")
        if not isinstance(prix[cle], (int, float)) or prix[cle] < 0:
            raise ValueError(f"Prix invalide dans le fichier privé : {cle}")
    return prix


def calculer_devis(
    prix: dict,
    pages_supplementaires: int = 0,
    fiche_google_maps: bool = False,
    formulaire: bool = False,
) -> dict:
    """Calcule un devis à partir des prix fournis, sans prix en dur."""
    if pages_supplementaires < 0:
        raise ValueError("Le nombre de pages supplémentaires ne peut pas être négatif.")
    options = pages_supplementaires * prix["page_supplementaire"]
    if fiche_google_maps:
        options += prix["fiche_google_maps"]
    if formulaire:
        options += prix["formulaire_devis_rendez_vous"]
    paiement_unique = prix["creation_site"] + options
    mensuel = prix["forfait_mensuel"]
    return {
        "creation_site": prix["creation_site"],
        "options": options,
        "paiement_unique": paiement_unique,
        "acompte": round(paiement_unique / 2, 2),
        "solde": round(paiement_unique - paiement_unique / 2, 2),
        "forfait_mensuel": mensuel,
        "total_12_mois": paiement_unique + mensuel * 12,
        "total_24_mois": paiement_unique + mensuel * 24,
    }


def _demander_oui_non(message: str) -> bool:
    while True:
        reponse = input(message).strip().lower()
        if reponse in ("o", "oui"):
            return True
        if reponse in ("n", "non", ""):
            return False
        print("Répondez par oui ou non.")


def _demander_nombre(message: str) -> int:
    while True:
        reponse = input(message).strip()
        if reponse == "":
            return 0
        try:
            nombre = int(reponse)
        except ValueError:
            print("Saisissez un nombre entier.")
            continue
        if nombre < 0:
            print("Le nombre ne peut pas être négatif.")
            continue
        return nombre


def _euros(montant: float) -> str:
    if float(montant).is_integer():
        return f"{int(montant)} €"
    return f"{montant:.2f} €".replace(".", ",")


def calculer_devis_interactif() -> None:
    """Demande les options et affiche le devis calculé."""
    try:
        prix = charger_prix()
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as erreur:
        print(f"\n{erreur}\n")
        return
    pages = _demander_nombre("Pages supplémentaires (0 si aucune) : ")
    fiche = _demander_oui_non("Fiche Google Maps ? (oui/non) ")
    formulaire = _demander_oui_non("Formulaire de devis ou de rendez-vous ? (oui/non) ")
    devis = calculer_devis(prix, pages, fiche, formulaire)
    print("\n=== Devis ===")
    print(f"Création du site : {_euros(devis['creation_site'])}")
    print(f"Options : {_euros(devis['options'])}")
    print(f"Paiement unique total : {_euros(devis['paiement_unique'])}")
    print(f"Acompte (50 %) : {_euros(devis['acompte'])}")
    print(f"Solde : {_euros(devis['solde'])}")
    print(f"Forfait mensuel, sans engagement long : {_euros(devis['forfait_mensuel'])} / mois")
    print(f"Total première année : {_euros(devis['total_12_mois'])}")
    print(f"Total sur 24 mois : {_euros(devis['total_24_mois'])}")
    print("\nBrouillon à relire avant tout envoi.\n")
