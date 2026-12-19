# Maquettes premium, mobile d’abord et photos du client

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
      contenu_site.json     # informations confirmées à compléter en privé
      maquette/
        index.html          # ouvrir dans le navigateur
        media/              # copies web optimisées uniquement
        assets/             # styles, JavaScript et polices locales sous licence OFL
        services.html       # uniquement si --multi-pages est activé
```

Les coordonnées issues de la prospection restent étiquetées « à confirmer » ; celles renseignées dans `contenu_site.json` doivent être confirmées par le client. Les coordonnées manquantes ne sont jamais inventées. La maquette n'est pas le site officiel. Les images d'illustration sont uniquement des blocs gris, portant chacun la mention **« Photo d'illustration, remplacée par vos photos »**. Aucune photo trouvée sur Internet n'est attribuée au commerce.

## Présentation et contenu confirmé

La page unique se compose de l’en-tête, accueil, services, galerie, horaires et accès, avis (masqués si aucun avis fourni), contact. L’en-tête mobile ne répète pas le nom ou le bouton Appeler ; seule la barre fixe appelle, y compris au défilement. Les actions dont les coordonnées sont issues de la prospection portent « À confirmer ». Les visuels manquants sont des aplats décoratifs plus compacts, colorés selon le métier et explicitement étiquetés. Les services, horaires, accès et coordonnées sont présentés en cartes. Le thème est adapté à chacun des sept métiers : tons chauds pour les coiffeurs et boulangers, végétal pour les fleuristes, rose poudré pour la beauté, bleu clair pour les opticiens, sombre pour les restaurants et garages. Les titres utilisent Playfair Display, le texte DM Sans, sous SIL Open Font License ; les fichiers et licences sont fournis localement. Pas de CDN, tracker, API cartographique ni formulaire : les liens téléphone, itinéraire et e-mail ne s'activent qu'à la demande de la personne qui consulte. Si une coordonnée manque, l'action correspondante est désactivée. Toute page porte le bandeau « Maquette non officielle · ce site n'est pas en ligne » et la balise noindex (qui ne remplace pas un contrôle d'accès).

Pour personnaliser la maquette, ouvrez le fichier privé `contenu_site.json` créé lors de la première génération dans le dossier du commerce. Renseignez seulement des données vérifiées auprès du client ; le générateur ne peut pas vérifier l'authenticité d'un avis ou la validité opérationnelle d'une coordonnée. Voici la structure avec le lundi en deux créneaux, mardi fermé, et les autres jours inconnus (horaires purement illustratifs, non confirmés ; ne pas les recopier comme horaires réels) :

```json
{
  "adresse": "",
  "telephone": "",
  "email": "",
  "presentation": "",
  "horaires_confirmes": false,
  "horaires": [
    [["09:00", "12:00"], ["14:00", "19:00"]],
    [],
    null,
    null,
    null,
    null,
    null
  ],
  "services": [],
  "avis": []
}
```

- Présentation : une phrase éditoriale différente selon le métier est explicitement marquée « Présentation d’exemple · à confirmer ». Après validation par le client, indiquez son texte dans `presentation` (vide par défaut, 500 caractères au maximum).
- Horaires : du lundi au dimanche ; `null` = inconnu, `[]` = fermé ; chaque créneau est une paire HH:MM. Pour une ouverture de 22 h à 2 h le lendemain, séparer en deux créneaux : 22:00–24:00 et 00:00–02:00. Mettre `horaires_confirmes` à `true` uniquement lorsque **les sept jours** ont été vérifiés. Le statut se met à jour toutes les 15 secondes en Europe/Paris (heure d'été/hiver, pauses et journées fermées). Les exceptions ponctuelles (jours fériés, congés) ne sont pas modélisées : corrigez les horaires ou désactivez leur confirmation en cas de changement.
- Services : les suggestions par métier restent marquées comme exemples tant qu'aucun contenu confirmé n'est fourni. Renseignez chaque vrai service sous la forme `{"titre":"…","description":"…","points_cles":["…","…","…"]}`. Le bouton ouvre le composeur e-mail avec l'objet du service si l'adresse existe, sinon propose l'appel quand le téléphone est disponible.
- Avis : ajouter uniquement les avis authentiques fournis par le client, avec accord de publication, sous la forme `{"auteur":"…","texte":"…"}`. Sinon laissez la liste vide : la section est masquée.
- Coordonnées : une valeur renseignée dans le fichier remplace la donnée à confirmer provenant de la fiche. Un e-mail vide ne crée pas de lien artificiel. Aucun message n'est envoyé automatiquement.

Relancez la génération après modification (ou gardez la surveillance active).

### Option multi-pages

```bash
maquette --prospect IDENTIFIANT --multi-pages
```

Cette option est réservée à un commerce ayant **au moins six services distincts confirmés** dans le fichier de contenu : la page d'accueil présente les trois premiers services et un lien vers `services.html` qui les présente tous. La page supplémentaire conserve le bandeau, noindex et les actions, sans avis inventés ni formulaire. Relancer sans cette option repasse en page unique. Le seuil de six services est un choix de conception, pas une obligation commerciale.

## Après réception des photos

1. Déposez les fichiers originaux directement dans le dossier `photos_client/` du bon prospect (pas dans `media/`).
2. Relancez `maquette --prospect IDENTIFIANT`. La maquette choisit automatiquement les photos valides, dans l'ordre alphabétique des noms de fichiers, et abandonne les blocs gris dès qu'au moins une photo valide est disponible. La première photo devient l'image principale ; toutes apparaissent dans la galerie tactile. Les cartes de services reprennent ces photos comme visuels, avec la mention « association au service à confirmer » (aucune association n'est inférée). Pour choisir la première, préfixez son nom par `01-`.
3. Ouvrez ou actualisez `maquette/index.html`. Si vous partagez un aperçu validé, gardez le dossier `maquette/` avec ses sous-dossiers `media/` et `assets/`. Ne partagez pas les originaux ni les autres dossiers privés.

### Actualisation automatique

```bash
maquette --prospect IDENTIFIANT --surveiller
```

Cette commande crée la maquette immédiatement puis surveille le dossier toutes les deux secondes, tant qu'elle reste ouverte. Elle régénère les images, le HTML et le statut dès qu'une photo est ajoutée, modifiée ou retirée, ou que le fichier de contenu privé change. Actualisez le navigateur pour voir la nouvelle version. Ctrl+C arrête la surveillance ; aucun service permanent ne tourne après l'arrêt. Sans surveillance active, la prochaine génération détecte les changements automatiquement.

Le champ `photos_client` est **à demander** quand aucune photo valide n'est trouvée, et **reçues** dès qu'au moins une photo a été validée. Ce statut ne certifie pas que la liste complète est reçue ni que tous les droits ont été vérifiés. Il est synchronisé dans SQLite et dans le dernier CSV à la génération, à la commande `maquette --liste` ou à la prochaine prospection. Les anciennes bases sont migrées automatiquement, sans perte des audits précédents. Une même identité de prospect réutilise le même dossier ; si une source change son identifiant, l'outil ne déplace **jamais** les photos vers une fiche incertaine sans intervention manuelle.

Le traitement conserve les originaux intacts, corrige l'orientation EXIF, réduit la plus grande dimension à 1 600 pixels sans agrandissement, compresse en WebP (JPEG en repli si WebP indisponible), retire les métadonnées EXIF/GPS et élimine les doublons binaires. Limites : images statiques, 30 Mo et 60 mégapixels par fichier, 30 photos valides au plus par maquette. Les fichiers corrompus, non pris en charge et liens symboliques sont ignorés avec un avertissement. Les copies web obsolètes sont supprimées après régénération, sans toucher aux originaux.

Les dossiers `clients/` et `prospection_donnees/` sont ignorés par Git ; ils ne doivent pas être publiés. Vérifiez le droit d'utiliser les photos, l'accord des personnes reconnaissables et l'absence de données personnelles/confidentielles avant partage ou mise en ligne. L'outil n'analyse pas les visages ni le contenu des photos.

## Demander les photos au client

`demande_photos.txt` est automatiquement généré et imprimé dans la commande de génération. Le message s'adapte aux sept métiers pris en charge (coiffeur, boulangerie, restaurant, fleuriste, institut de beauté, garage, opticien). Pour un coiffeur : devanture, intérieur, 5 à 8 réalisations et portrait/équipe. Vous relisez, adaptez et envoyez vous-même ce message, si vous le souhaitez.

Le calculateur de devis affiche la ligne **Photos fournies par le client**. Aucun supplément ni tarif nouveau n'est ajouté automatiquement ; les calculs des prix privés et les totaux restent identiques.

## Tests

```bash
python3 -m pip install -e '.[test,heic]'
python3 -m playwright install chromium
REQUIRE_PLAYWRIGHT=1 python3 -m unittest discover -s tests -v
```

Les tests Playwright couvrent la barre fixe et les liens (320, 390, 428, 430 et 768 px), l’unicité du bouton Appeler mobile, les sept finitions et leurs contrastes, les fontes locales, le badge en Europe/Paris (variations saisonnières, pauses, fermetures), le toucher de la galerie et le remplacement des photos. Les tests de contrat contrôlent le noindex, les informations inconnues, les 7 palettes (contrastes de texte ≥ 4,5:1) et le seuil multi-pages. Pour exécuter Chromium depuis une installation existante, renseigner `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`. Sans Playwright ou Chromium et sans `REQUIRE_PLAYWRIGHT=1`, les tests navigateur sont explicitement marqués ignorés.

Tests de migration SQLite, séparation des établissements homonymes, synchronisation CSV, maquette sans photos et avec photos, correction d'orientation, compression, conservation des originaux, suppression des copies obsolètes, fichiers invalides et liens symboliques, surveillance du dossier, messages pour chaque métier et ligne de devis. Les tests utilisent uniquement des photos fictives créées localement.
