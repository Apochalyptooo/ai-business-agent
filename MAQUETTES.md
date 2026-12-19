# Maquettes et photos fournies par le client

Le générateur crée localement une maquette HTML responsive et un message de demande de photos, à partir de la fiche d'un prospect déjà enregistré dans SQLite. Il ne publie pas de site et n'envoie aucun message. Les photos ne sont envoyées à aucune API.

## Installer et retrouver un prospect

Python 3.10+ avec Pillow (traitement local de photos) :

```bash
python3 -m pip install -e .
maquette --liste
```

Si le client transmet des fichiers HEIC/HEIF (courants sur iPhone), installer l'extension facultative :

```bash
python3 -m pip install -e '.[heic]'
```

Sans cette extension, les fichiers HEIC sont ignorés avec un avertissement : demander ou convertir en JPEG. Les formats ordinaires JPEG, PNG et WebP sont pris en charge sans extension supplémentaire. Les commandes existent aussi sans installation de l'entrée console, depuis la racine du dépôt si les dépendances Python sont installées : `./maquette --liste` ou `python3 -m src.maquettes --liste`.

La commande `maquette --liste` affiche l'identifiant, le nom, le métier, le statut `photos_client` et le dossier de dépôt de chaque prospect connu. Les identifiants sont propres aux établissements, pas uniquement à leur nom commercial. Ils sont également ajoutés au CSV. Utilisez l'identifiant complet ou un préfixe unique d'au moins huit caractères.

## Créer la maquette

```bash
maquette --prospect IDENTIFIANT
```

Pour un dossier de données personnalisé, ajoutez `--dossier MON_DOSSIER_PRIVE`, le même que pour la prospection.

Le programme crée :

```text
prospection_donnees/
  clients/
    <identifiant>/
      photos_client/        # vos photos originales, à déposer directement ici
      demande_photos.txt    # brouillon à valider et copier
      maquette/
        index.html          # ouvrir dans le navigateur
        media/              # copies web optimisées uniquement
```

Les informations commerciales proviennent de la fiche ; les informations manquantes ou à confirmer restent indiquées comme telles. La maquette n'est pas le site officiel. Les images d'illustration sont uniquement des blocs gris, portant chacun la mention **« Photo d'illustration, remplacée par vos photos »**. Aucune photo trouvée sur Internet n'est attribuée au commerce.

## Après réception des photos

1. Déposez les fichiers originaux directement dans le dossier `photos_client/` du bon prospect (pas dans `media/`).
2. Relancez `maquette --prospect IDENTIFIANT`. La maquette choisit automatiquement les photos valides, dans l'ordre alphabétique des noms de fichiers, et abandonne les blocs gris dès qu'au moins une photo valide est disponible. La première photo devient l'image principale ; les autres apparaissent dans la galerie. Pour choisir la première, préfixez son nom par `01-`.
3. Ouvrez ou actualisez `maquette/index.html`. Si vous partagez un aperçu validé, gardez le dossier `maquette/` et son sous-dossier `media/` ensemble. Ne partagez pas les originaux ni les autres dossiers privés.

### Actualisation automatique

```bash
maquette --prospect IDENTIFIANT --surveiller
```

Cette commande crée la maquette immédiatement puis surveille le dossier toutes les deux secondes, tant qu'elle reste ouverte. Elle régénère les images, le HTML et le statut dès qu'une photo est ajoutée, modifiée ou retirée. Actualisez le navigateur pour voir la nouvelle version. Ctrl+C arrête la surveillance ; aucun service permanent ne tourne après l'arrêt. Sans surveillance active, la prochaine génération détecte les changements automatiquement.

Le champ `photos_client` est **à demander** quand aucune photo valide n'est trouvée, et **reçues** dès qu'au moins une photo a été validée. Ce statut ne certifie pas que la liste complète est reçue ni que tous les droits ont été vérifiés. Il est synchronisé dans SQLite et dans le dernier CSV à la génération, à la commande `maquette --liste` ou à la prochaine prospection. Les anciennes bases sont migrées automatiquement, sans perte des audits précédents. Une même identité de prospect réutilise le même dossier ; si une source change son identifiant, l'outil ne déplace **jamais** les photos vers une fiche incertaine sans intervention manuelle.

Le traitement conserve les originaux intacts, corrige l'orientation EXIF, réduit la plus grande dimension à 1 600 pixels sans agrandissement, compresse en WebP (JPEG en repli si WebP indisponible), retire les métadonnées EXIF/GPS et élimine les doublons binaires. Limites : images statiques, 30 Mo et 60 mégapixels par fichier, 30 photos valides au plus par maquette. Les fichiers corrompus, non pris en charge et liens symboliques sont ignorés avec un avertissement. Les copies web obsolètes sont supprimées après régénération, sans toucher aux originaux.

Les dossiers `clients/` et `prospection_donnees/` sont ignorés par Git ; ils ne doivent pas être publiés. Vérifiez le droit d'utiliser les photos, l'accord des personnes reconnaissables et l'absence de données personnelles/confidentielles avant partage ou mise en ligne. L'outil n'analyse pas les visages ni le contenu des photos.

## Demander les photos au client

`demande_photos.txt` est automatiquement généré et imprimé dans la commande de génération. Le message s'adapte aux sept métiers pris en charge (coiffeur, boulangerie, restaurant, fleuriste, institut de beauté, garage, opticien). Pour un coiffeur : devanture, intérieur, 5 à 8 réalisations et portrait/équipe. Vous relisez, adaptez et envoyez vous-même ce message, si vous le souhaitez.

Le calculateur de devis affiche la ligne **Photos fournies par le client**. Aucun supplément ni tarif nouveau n'est ajouté automatiquement ; les calculs des prix privés et les totaux restent identiques.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Tests de migration SQLite, séparation des établissements homonymes, synchronisation CSV, maquette sans photos et avec photos, correction d'orientation, compression, conservation des originaux, suppression des copies obsolètes, fichiers invalides et liens symboliques, surveillance du dossier, messages pour chaque métier et ligne de devis. Les tests utilisent uniquement des photos fictives créées localement.
