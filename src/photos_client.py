"""Photos privées d'un prospect : validation locale et optimisation web."""
from dataclasses import dataclass, field
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
import stat
import tempfile
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError, features

A_DEMANDER = "à demander"
RECUES = "reçues"
MENTION_ILLUSTRATION = "Photo d'illustration, remplacée par vos photos"
MAX_OCTETS = 30 * 1024 * 1024
MAX_PIXELS = 60_000_000
MAX_PHOTOS = 30
MAX_CANDIDATS = 120
DIMENSION_WEB = 1600
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
FORMATS = {"JPEG", "PNG", "WEBP", "HEIF"}

# Les photos HEIC des iPhone peuvent être lues si l'extra facultatif
# Pillow-HEIF a été installé. Aucune conversion ou envoi en ligne.
try:
    from pillow_heif import register_heif_opener
except ImportError:
    HEIC_DISPONIBLE = False
else:
    register_heif_opener()
    HEIC_DISPONIBLE = True


def chemin_relatif_photos(identifiant):
    if not isinstance(identifiant, str) or not re.fullmatch(r"[a-f0-9]{24}", identifiant):
        raise ValueError("Identifiant de prospect invalide.")
    return Path("clients") / identifiant / "photos_client"


def _repertoire(parent, nom):
    chemin = parent / nom
    if chemin.is_symlink():
        raise ValueError("Les dossiers clients ne peuvent pas être des liens symboliques.")
    chemin.mkdir(mode=0o700, exist_ok=True)
    if not chemin.is_dir() or chemin.is_symlink():
        raise ValueError("Dossier client invalide.")
    return chemin


def dossier_photos(racine, identifiant):
    relatif = chemin_relatif_photos(identifiant)
    racine = Path(racine).resolve()
    racine.mkdir(parents=True, mode=0o700, exist_ok=True)
    for segment in relatif.parts:
        racine = _repertoire(racine, segment)
    return racine


def dossier_maquette(racine, identifiant):
    return _repertoire(dossier_photos(racine, identifiant).parent, "maquette")


def dossier_media(racine, identifiant):
    return _repertoire(dossier_maquette(racine, identifiant), "media")


def _nom_affichable(chemin):
    return "".join(c for c in chemin.name if c.isprintable())[:150]


def fichiers_candidats(dossier):
    dossier = Path(dossier)
    resultats, avertissements = [], []
    for p in sorted(dossier.iterdir(), key=lambda p: (p.name.casefold(), p.name)):
        if p.name.startswith("."):
            continue
        if p.is_symlink():
            avertissements.append(f"{_nom_affichable(p)} : lien symbolique ignoré.")
            continue
        if not p.is_file():
            continue
        if p.suffix.lower() not in EXTENSIONS:
            avertissements.append(f"{_nom_affichable(p)} : format non pris en charge.")
            continue
        if p.suffix.lower() in {".heic", ".heif"} and not HEIC_DISPONIBLE:
            avertissements.append(f"{_nom_affichable(p)} : installer l'extra heic ou convertir en JPEG.")
            continue
        resultats.append(p)
    if len(resultats) > MAX_CANDIDATS:
        avertissements.append(f"Seuls les {MAX_CANDIDATS} premiers fichiers sont examinés.")
    return resultats[:MAX_CANDIDATS], avertissements


def signature_dossier(dossier):
    """Signature de surveillance : ajout, suppression, remplacement, modification."""
    signature = []
    for p in sorted(Path(dossier).iterdir(), key=lambda p: p.name):
        if p.name.startswith("."):
            continue
        try:
            s = p.lstat()
        except FileNotFoundError:  # copie en cours
            continue
        signature.append((p.name, s.st_size, s.st_mtime_ns, s.st_ino, s.st_mode))
    return tuple(signature)


def _lire_fichier(p):
    # Ne jamais suivre un lien vers un autre commerce, un secret ou un fichier système.
    if p.is_symlink():
        raise ValueError("Lien symbolique refusé.")
    fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as f:
        infos = os.fstat(f.fileno())
        if not stat.S_ISREG(infos.st_mode) or infos.st_size > MAX_OCTETS:
            raise ValueError("Fichier non ordinaire ou supérieur à 30 Mo.")
        brut = f.read(MAX_OCTETS + 1)
    if len(brut) > MAX_OCTETS or not brut:
        raise ValueError("Taille de fichier non valide.")
    return brut


def _charger_image(brut):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(BytesIO(brut)) as im:
            if im.format not in FORMATS or getattr(im, "n_frames", 1) != 1:
                raise ValueError("Seules les images statiques JPEG, PNG, WebP et HEIC sont acceptées.")
            if im.width * im.height > MAX_PIXELS:
                raise ValueError("Photo supérieure à 60 mégapixels.")
            im.load()
            return ImageOps.exif_transpose(im)


def _erreur_photo(p, e):
    if isinstance(e, ValueError):
        raison = str(e)
    elif isinstance(e, (Image.DecompressionBombError, Image.DecompressionBombWarning)):
        raison = "Dimensions excessives."
    else:
        raison = "Photo illisible ou incomplète."
    return f"{_nom_affichable(p)} : {raison}"


@dataclass
class PhotoWeb:
    nom: str
    largeur: int
    hauteur: int


@dataclass
class Inventaire:
    nombre: int = 0
    photos: list[PhotoWeb] = field(default_factory=list)
    avertissements: list[str] = field(default_factory=list)

    @property
    def statut(self):
        return RECUES if self.nombre else A_DEMANDER


def _optimiser(im, destination, identifiant_image):
    """Redimensionner sans agrandir, supprimer les métadonnées et compresser."""
    im.thumbnail((DIMENSION_WEB, DIMENSION_WEB), Image.Resampling.LANCZOS)
    # Une image neuve évite de propager EXIF, GPS et autres métadonnées.
    fond = Image.new("RGB", im.size, "white")
    if "A" in im.getbands() or "transparency" in im.info:
        rgba = im.convert("RGBA")
        fond.paste(rgba, mask=rgba.getchannel("A"))
        rgba.close()
    else:
        rgb = im.convert("RGB")
        fond.paste(rgb)
        rgb.close()
    extension, format_image = (".webp", "WEBP") if features.check("webp") else (".jpg", "JPEG")
    nom = "photo-" + identifiant_image + extension
    cible = destination / nom
    # os.replace n'écrit jamais à travers un lien cible ; le contenu de sortie
    # est intégralement produit à partir de la photo validée.
    fd, temp = tempfile.mkstemp(prefix=".photo-", suffix=extension, dir=destination)
    os.close(fd)
    try:
        fond.save(temp, format=format_image, quality=80, optimize=True)
        os.replace(temp, cible)
    finally:
        fond.close()
        if os.path.exists(temp):
            os.unlink(temp)
    return PhotoWeb(nom, im.width, im.height)


def examiner_photos(dossier, *, media=None):
    """Le statut est 'reçues' iff au moins une photo valide a été décodée.

    Si media est fourni, produit les copies web ; jamais les originaux.
    Les images incorrectes sont isolées, et les doublons binaires écartés.
    """
    candidats, erreurs = fichiers_candidats(dossier)
    inventaire = Inventaire(avertissements=erreurs)
    vus = set()
    for p in candidats:
        if inventaire.nombre >= MAX_PHOTOS:
            inventaire.avertissements.append(f"Limite de {MAX_PHOTOS} photos valides atteinte.")
            break
        try:
            brut = _lire_fichier(p)
            h = hashlib.sha256(brut).hexdigest()
            if h in vus:
                continue
            with _charger_image(brut) as im:
                vus.add(h)
                inventaire.nombre += 1
                if media is not None:
                    try:
                        inventaire.photos.append(_optimiser(im, Path(media), h))
                    except (OSError, ValueError) as e:
                        inventaire.avertissements.append(f"{_nom_affichable(p)} : copie web impossible ({type(e).__name__}).")
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError,
                Image.DecompressionBombWarning) as e:
            inventaire.avertissements.append(_erreur_photo(p, e))
    return inventaire


def nettoyer_media(media, photos):
    """Retirer uniquement les anciennes copies créées par ce module."""
    gardees = {p.nom for p in photos}
    for p in Path(media).iterdir():
        if re.fullmatch(r"photo-[a-f0-9]{64}\.(?:webp|jpg)", p.name) and p.name not in gardees:
            if p.is_file() or p.is_symlink():
                p.unlink()
