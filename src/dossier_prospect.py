"""Préparer un dossier commercial interne, hors réseau et sans envoi.

La lecture de la base de prospection n'est pas une confirmation des coordonnées.
Les faits explicitement documentés sont fournis séparément par l'opérateur.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import date, datetime
from zoneinfo import ZoneInfo
import json
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

RACINE_PRIVEE = "dossiers_prospects"
CHAMPS = {
    "presence_web": "Présence sur Internet",
    "adresse": "Adresse",
    "telephone": "Téléphone",
    "horaires": "Horaires",
    "email": "E-mail",
}
OBJET_EMAIL = "Une idée de site pour [NOM DU COMMERCE]"
EMAIL = """Bonjour,

Je prépare une activité de création de sites internet pour les commerçants locaux. En regardant [détail vrai et vérifié sur le commerce], je me suis dit qu'un site simple, adapté aux smartphones, pourrait vous aider à présenter vos services et vos horaires.

Je peux vous montrer un aperçu, sans engagement. Un échange de dix minutes suffit pour me dire ce que vous en pensez.

Si cela ne vous intéresse pas, un simple « non merci » suffit.

Cordialement,
[SIGNATURE]"""
REGLE_EMAIL = ("Brouillon uniquement : renseigner les trois emplacements entre crochets, "
               "vérifier le détail et consigner sa source et sa date. "
               "Aucun envoi si un crochet subsiste dans l’objet ou le corps, "
               "si le détail n’est pas vérifié, ou sans validation humaine du texte exact. "
               "Moins de 120 mots, aucun prix, aucune promesse de classement.")
STATUT = "Dossier préparé · à relire · aucun contact effectué."
IDENTIFIANT = re.compile(r"[a-f0-9]{8,24}\Z")
CATEGORIES = {"Aucun site", "Réseaux sociaux uniquement", "Site à refaire", "Site correct"}


def _texte(valeur: str, limite: int = 800) -> str:
    """Texte simple sur une ligne ; neutralise le balisage Markdown/HTML."""
    if not isinstance(valeur, str) or not valeur.strip() or len(valeur) > limite:
        raise ValueError("Texte invalide.")
    if any(ord(c) < 32 or ord(c) == 127 for c in valeur):
        raise ValueError("Texte multiligne ou caractère de contrôle interdit.")
    # Échappement Markdown y compris les délimiteurs HTML et les images.
    return re.sub(r"([\\`*_{}\[\]<>#!|])", r"\\\1", valeur.strip())


def _date(valeur: str) -> str:
    if not isinstance(valeur, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valeur):
        raise ValueError("Date de confirmation attendue : AAAA-MM-JJ.")
    jour = date.fromisoformat(valeur)
    if jour > datetime.now(ZoneInfo("Europe/Paris")).date():
        raise ValueError("Date de confirmation future.")
    return jour.isoformat()


def lire_prospect(base: Path, identifiant: str) -> dict:
    """Lit la dernière fiche avec une connexion SQLite en lecture seule."""
    if not isinstance(identifiant, str) or not IDENTIFIANT.fullmatch(identifiant):
        raise ValueError("Identifiant invalide (8 à 24 caractères hexadécimaux).")
    chemin = Path(base).resolve(strict=True)
    with closing(sqlite3.connect(chemin.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """SELECT p.id,p.nom,p.metier,p.ville,p.source,p.categorie,p.etat,e.cree
               FROM prospects p JOIN executions e ON e.id=p.execution
               WHERE p.id LIKE ? ORDER BY e.cree DESC, p.execution DESC""",
            (identifiant + "%",),
        ).fetchall()
    ids = {x["id"] for x in rows}
    if not rows:
        raise ValueError("Prospect introuvable.")
    if len(ids) != 1:
        raise ValueError("Préfixe ambigu ; utilisez l’identifiant complet.")
    fiche = dict(rows[0])
    if not re.fullmatch(r"[a-f0-9]{24}", fiche["id"]):
        raise ValueError("Identifiant de fiche invalide.")
    return fiche


def lire_faits(chemin: Path | None) -> dict:
    """Ne reprend que les faits explicitement confirmés, datés et sourcés."""
    if chemin is None:
        return {}
    objet = json.loads(Path(chemin).read_text(encoding="utf-8"))
    if not isinstance(objet, dict) or set(objet) - CHAMPS.keys():
        raise ValueError("Champs de faits inconnus.")
    confirms = {}
    for cle, info in objet.items():
        if not isinstance(info, dict):
            raise ValueError("Chaque fait doit être un objet.")
        if info.get("confirme") is not True:
            # Aucun détail non confirmé n'est conservé, même en note.
            continue
        if not {"valeur", "source", "date"} <= info.keys():
            raise ValueError("Un fait confirmé exige valeur, source et date.")
        confirms[cle] = {
            "valeur": _texte(info["valeur"]),
            "source": _texte(info["source"]),
            "date": _date(info["date"]),
        }
    return confirms


def construire_dossier(fiche: dict, faits: dict | None = None, *, fictif=False) -> str:
    """Produit le document unique en Markdown, à relire intégralement."""
    faits = faits or {}
    nom = _texte(fiche["nom"], 160)
    metier = _texte(fiche["metier"], 100)
    lignes = [
        f"# {nom}",
        "",
        "**EXEMPLE FICTIF ANONYMISÉ — aucune entreprise réelle.**" if fictif else
        "**STRICTEMENT PRIVÉ — brouillon de travail. Ne pas transmettre ce dossier.**",
        "",
        f"Métier enregistré : {metier} (à confirmer)." if not fictif else f"Métier fictif : {metier}.",
    ]
    if not fictif:
        jour = datetime.fromtimestamp(fiche["cree"], ZoneInfo("Europe/Paris")).date().isoformat()
        source = _texte(fiche["source"] or "Source non renseignée")
        lignes += [f"Identité de travail à confirmer — fiche de prospection, {source}, relevé du {jour}."]
        categorie = fiche.get("categorie")
        if fiche.get("etat") == "termine" and categorie in CATEGORIES:
            lignes += [f"Observation historique du relevé : « {categorie} » — à revérifier ; ce n’est pas un fait confirmé sur la situation actuelle."]
    lignes += ["", "## Analyse", ""]
    for cle, etiquette in CHAMPS.items():
        if cle in faits:
            info = faits[cle]
            lignes.append(f"- {etiquette} : {info['valeur']} (source : {info['source']} ; vérifié le {info['date']} par l’opérateur).")
        else:
            lignes.append(f"- {etiquette} : à confirmer.")
    lignes += [
        "",
        "## Proposition de site",
        "",
        "Site vitrine mobile : présentation, services, galerie et contacts confirmés. Contenu, images et besoins à valider avec le client.",
        "Maquette : à joindre manuellement après contrôle de son contenu, dans le sous-dossier privé maquette/ ; ne pas publier.",
        "",
        "## Premier e-mail — brouillon non envoyé",
        "",
        REGLE_EMAIL,
        "",
        f"Objet : {OBJET_EMAIL}",
        "",
        EMAIL,
        "",
        "## Devis",
        "",
        "À préparer en privé avec le calculateur existant, après définition des besoins. Ne pas joindre au premier e-mail. Aucun tarif vidéo validé.",
        "",
        "## Scénario vidéo — exemple à valider (20 secondes)",
        "",
        "- 0–5 s : plan d’ambiance du commerce, avec images autorisées.",
        "- 5–15 s : gestes professionnels et réalisations réelles à fournir.",
        "- 15–20 s : nom du commerce et invitation à le découvrir, texte à valider.",
        "",
        "Aucune image, prestation, voix, musique ou promesse non autorisée ; pas de prix vidéo.",
        "",
        f"**Suivi :** {STATUT}",
        "",
    ]
    return "\n".join(lignes)


def enregistrer_dossier(base: Path, identifiant: str, *, fichier_faits: Path | None = None) -> Path:
    """Écrit uniquement près de la base, sous un nom de dossier ignoré par Git.

    Ne remplace jamais un dossier existant : l'opérateur conserve ses edits.
    Aucun fichier d'un prospect, de prix ou de maquette ne sort de ce dossier.
    """
    base = Path(base).resolve(strict=True)
    fiche = lire_prospect(base, identifiant)
    contenu = construire_dossier(fiche, lire_faits(fichier_faits))
    racine = base.parent / RACINE_PRIVEE
    if racine.is_symlink():
        raise ValueError("Dossier privé symbolique refusé.")
    racine.mkdir(mode=0o700, exist_ok=True)
    destination = racine / fiche["id"]
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Dossier déjà présent ; relisez ou modifiez le dossier existant.")
    # Un répertoire temporaire privé, dans la même racine, puis déplacement
    # atomique local (sans réseau) pour éviter un dossier partiellement écrit.
    temporaire = Path(tempfile.mkdtemp(prefix=".dossier-", dir=racine))
    try:
        (temporaire / "maquette").mkdir(mode=0o700)
        fichier = temporaire / "dossier.md"
        with fichier.open("x", encoding="utf-8") as sortie:
            sortie.write(contenu)
        fichier.chmod(0o600)
        temporaire.rename(destination)
    except BaseException:
        shutil.rmtree(temporaire, ignore_errors=True)
        raise
    return destination / "dossier.md"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prépare un dossier prospect privé, hors réseau.")
    parser.add_argument("--base", type=Path, default=Path("prospection_donnees/prospection.sqlite3"))
    parser.add_argument("--prospect", required=True, help="Identifiant complet ou préfixe unique de la fiche.")
    parser.add_argument("--faits", type=Path, help="JSON privé de faits confirmés, facultatif.")
    args = parser.parse_args(argv)
    try:
        chemin = enregistrer_dossier(args.base, args.prospect, fichier_faits=args.faits)
    except (OSError, sqlite3.Error, ValueError, TypeError) as erreur:
        # Pas de dump de contenu ni de coordonnées dans les journaux.
        parser.exit(1, f"Impossible de créer le dossier : {type(erreur).__name__}. Vérifiez les fichiers et l’identifiant.\n")
    print(f"Dossier privé créé : {chemin}")
    print(STATUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
