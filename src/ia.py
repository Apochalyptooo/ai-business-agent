"""Génération facultative de brouillons avec l'API OpenAI.

Le programme fonctionne sans configuration ni clé. Aucun appel automatique,
aucun prix privé ni donnée de prospect n'est transmis par le programme.
"""
import json
import os
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = "https://api.openai.com/v1/responses"
INSTRUCTIONS = (
    "Tu assistes un prestataire français de sites vitrines pour les commerces locaux. "
    "Réponds en français clair, de manière concrète et concise. "
    "Rédige uniquement un brouillon à vérifier avant usage. "
    "N'invente ni prix, ni coordonnées, ni avis, ni chiffres, ni observations sur un commerce. "
    "Signale les informations manquantes et n'affirme pas avoir fait de recherche en ligne. "
    "Ne promets aucun résultat commercial ou référencement garanti."
)
FORMATS = {
    "1": (
        "Proposition commerciale",
        "Propose un court message de prise de contact, non insistant, pour offrir un site vitrine "
        "adapté à ce secteur. Explique les bénéfices possibles sans affirmer un besoin non vérifié.",
    ),
    "2": (
        "Contenu de site vitrine",
        "Propose un titre d'accueil, trois sections et un appel à l'action, "
        "avec des emplacements à compléter pour les faits inconnus.",
    ),
    "3": (
        "Publication Facebook",
        "Propose une publication courte présentant une prestation ou un commerce, "
        "avec un appel à l'action. N'invente aucune offre ni actualité.",
    ),
    "4": (
        "Plan de prospection",
        "Propose une stratégie de recherche et de qualification manuelle pour ce secteur, "
        "avec des critères vérifiables et des étapes concrètes.",
    ),
}


class ErreurIA(RuntimeError):
    """Erreur présentable sans révéler de clé ni de contenu privé."""


def _extraire_texte(donnees: dict) -> str:
    if not isinstance(donnees, dict) or donnees.get("status") != "completed":
        raise ErreurIA("Réponse IA incomplète ou indisponible. Aucun brouillon validé.")
    try:
        textes = [
            contenu["text"]
            for element in donnees["output"]
            if element.get("type") == "message"
            for contenu in element.get("content", [])
            if contenu.get("type") == "output_text"
            and isinstance(contenu.get("text"), str)
        ]
    except (KeyError, TypeError, AttributeError) as erreur:
        raise ErreurIA("Format de réponse IA inattendu.") from erreur
    texte = "\n".join(textes).strip()
    if not texte:
        raise ErreurIA("L'IA n'a fourni aucun texte exploitable.")
    return texte


def generer_brouillon(format_id: str, contexte: str, *, cle: str, modele: str) -> str:
    """Un appel borné, sans outil externe, sans stockage de la réponse demandé."""
    if format_id not in FORMATS:
        raise ValueError("Format inconnu.")
    contexte = contexte.strip()
    if not contexte or len(contexte) > 2000:
        raise ValueError("Décrivez le secteur en 1 à 2 000 caractères.")
    if not cle.strip() or not modele.strip():
        raise ErreurIA("Configurez OPENAI_API_KEY et OPENAI_MODEL avant toute génération.")

    corps = {
        "model": modele.strip(),
        "instructions": INSTRUCTIONS,
        "input": FORMATS[format_id][1] + "\nContexte fourni :\n" + contexte,
        "max_output_tokens": 1200,
        "store": False,
    }
    requete = Request(
        API,
        data=json.dumps(corps, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {cle.strip()}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(requete, timeout=60) as reponse:
            donnees = json.load(reponse)
    except HTTPError as erreur:
        if erreur.code in (401, 403):
            message = "Accès API refusé. Vérifiez la clé et les autorisations du modèle."
        elif erreur.code == 429:
            message = "Limite d'API atteinte. Vérifiez le quota ou les crédits avant de réessayer."
        else:
            message = f"API indisponible ou requête refusée (HTTP {erreur.code})."
        raise ErreurIA(message) from None
    except (HTTPException, OSError):
        raise ErreurIA("Connexion à l'API impossible. Vérifiez le réseau avant de réessayer.") from None
    except (ValueError, UnicodeError):
        raise ErreurIA("Réponse de l'API illisible.") from None
    return _extraire_texte(donnees)


def assistant_ia() -> None:
    cle = os.environ.get("OPENAI_API_KEY", "").strip()
    modele = os.environ.get("OPENAI_MODEL", "").strip()
    if not cle or not modele:
        print("\nIA désactivée : configurez OPENAI_API_KEY et OPENAI_MODEL pour l'utiliser.")
        print("Le reste du programme fonctionne sans API OpenAI.\n")
        return
    print("\n=== Génération IA facultative ===")
    for numero, (libelle, _) in FORMATS.items():
        print(f"{numero}. {libelle}")
    choix = input("Format (Entrée pour revenir) : ").strip()
    if choix not in FORMATS:
        return
    print("Indiquez un secteur et un objectif généraux, sans données personnelles, prix privés ni secret.")
    contexte = input("Contexte : ").strip()
    if not contexte or len(contexte) > 2000:
        print("Décrivez le secteur en 1 à 2 000 caractères.")
        return
    print(f"Le contexte sera envoyé à l'API OpenAI avec le modèle {modele}.")
    print("L'utilisation peut consommer des crédits ou être facturée séparément.")
    if input("Confirmer cet appel API unique ? (oui/non) ").strip().lower() not in ("oui", "o"):
        print("Génération annulée. Aucun appel API.")
        return
    try:
        texte = generer_brouillon(choix, contexte, cle=cle, modele=modele)
    except (ErreurIA, ValueError) as erreur:
        print(f"\n{erreur}\n")
        return
    print("\n=== Brouillon IA à relire ===\n")
    print(texte)
    print("\nAucune publication ni aucun envoi automatique.\n")
