# AI Business Agent

AI Business Agent est un petit programme en Python qui aide à réfléchir à un projet d'entreprise locale : trouver une idée, préparer une analyse de marché, rédiger un brouillon de publication Facebook et explorer des pistes de revenus.

Il est pensé pour un projet de création de sites vitrines simples pour les commerçants locaux, afin de les aider à être visibles sur Internet.

## Ce que fait le programme aujourd'hui

Un menu interactif en français, en ligne de commande, avec huit choix :

1. Rechercher une idée de business
2. Analyser un marché
3. Créer une publication Facebook
4. Trouver des idées de revenus
5. Calculer un devis
6. Quitter
7. Rechercher des commerces et préparer un devis
8. Générer un brouillon avec l’IA (facultatif)

Les quatre premières fonctions utilisent des exemples locaux. L'option 7 interroge un annuaire public et l'option 8 permet une génération IA facultative. Le programme ne publie rien tout seul : chaque texte doit être relu et adapté avant publication.

## Nouveau module : Prospection locale (commande dédiée)

```bash
./prospection --ville "Orléans" --metier "coiffeur" --limite 20
```

Recherche OpenStreetMap et registre public, dédoublonnage prudent, audit des sites, score et défauts, CSV classé, SQLite et reprise après interruption. Google Places et l'IA sont facultatifs et ne nécessitent aucune clé par défaut. Voir le [guide complet](PROSPECTION.md), notamment les limites de fiabilité et de stockage des données Google. L'option 7 du menu historique reste disponible pour la recherche simple par code postal.

## Maquettes premium et photos client

```bash
python3 -m pip install -e .
maquette --liste
maquette --prospect IDENTIFIANT --surveiller
```

Fiches avec statut `photos_client`, dossier privé par établissement, site vitrine mobile-first en un écran défilant, 7 palettes, polices locales, barre d’actions fixes, horaires dynamiques Europe/Paris et galerie tactile. Blocs gris étiquetés puis photos du client optimisées automatiquement ; contenu confirmé dans `contenu_site.json`. Maquette non officielle, noindex, aucun formulaire. Option `--multi-pages` à partir de six services confirmés. Les demandes de photos sont des brouillons adaptés au métier, à valider et envoyer soi-même. Voir [le guide des maquettes](MAQUETTES.md).

## Dossier prospect (V1 locale)

Préparation hors réseau d’un dossier privé à relire à partir d’une fiche existante : analyse sourcée ou « à confirmer », proposition de site, e-mail court sans tarif, devis à préparer, scénario vidéo et une ligne de suivi. Voir [le modèle et l’exemple fictif](DOSSIER_PROSPECT.md). Aucun dossier réel ne doit être ajouté au dépôt.

## Prospection en France

Choisissez 7, puis une activité (boulangerie, coiffure ou restauration traditionnelle) et un code postal. Le programme interroge [l’API Recherche d’entreprises](https://recherche-entreprises.api.gouv.fr/docs/) sans clé. Seule la première page de dix entreprises maximum est examinée. Le filtre d’activité porte sur l’entreprise puis sur chaque établissement. Des commerces peuvent donc manquer.

Le programme retient les établissements actifs à diffusion publique et supprime les doublons par SIRET. Consultez la fiche liée et vérifiez sur le terrain ou en ligne que le commerce accueille bien du public et pourrait bénéficier de votre offre. Le registre ne confirme ni un besoin ni l’absence de site.

Sélectionnez un numéro pour afficher un brouillon adapté au secteur. Répondez « oui » pour calculer un devis avec vos prix locaux. Aucun message ne part et aucune liste de prospects n’est sauvegardée.

## Assistant IA facultatif

L'option 8 produit des brouillons de propositions commerciales, de contenus de site, de publications Facebook ou de plans de prospection via l'[API OpenAI Responses](https://developers.openai.com/api/docs/quickstart). Elle reste désactivée par défaut. Les autres fonctions ne nécessitent ni clé OpenAI ni abonnement API.

Pour l'activer volontairement :

1. Vérifiez votre accès et vos crédits sur [la plateforme API](https://platform.openai.com/). L'API est facturée séparément de ChatGPT : vérifiez votre budget et les tarifs du modèle avant utilisation.
2. Créez une clé API depuis votre compte API. Ne l'ajoutez jamais à GitHub, au code source ou à un message.
3. Définissez les variables d'environnement `OPENAI_API_KEY` et `OPENAI_MODEL` (identifiant d'un modèle Responses auquel vous avez accès), puis lancez le programme. Dans un terminal Bash, par exemple :

```bash
read -rsp "Clé API OpenAI : " OPENAI_API_KEY; echo
export OPENAI_API_KEY
read -rp "Identifiant du modèle : " OPENAI_MODEL
export OPENAI_MODEL
python3 src/main.py
unset OPENAI_API_KEY OPENAI_MODEL
```

Le programme ne charge pas automatiquement les fichiers .env. Si le choix 8 est utilisé, le contexte est envoyé uniquement après confirmation explicite ; un seul appel est réalisé, sans nouvel essai automatique et avec au maximum 1 200 tokens de sortie. Ne saisissez pas de prix privés ni de données personnelles ou confidentielles. Les réponses sont des brouillons, sans recherche en ligne ni publication automatique. Le mode IA a été testé avec des réponses simulées ; un accès API réel doit encore être validé par son propriétaire.

## Calculateur de devis

Le calculateur lit les prix dans un fichier privé `prix_prives.json`, ignoré par Git et jamais publié. Pour l'utiliser, copiez `prix.exemple.json` en `prix_prives.json`, renseignez vos prix, puis choisissez « Calculer un devis » dans le menu. Il calcule le paiement unique, l'acompte de 50 %, le forfait mensuel et les totaux sur 12 et 24 mois. Le devis inclut la ligne « Photos fournies par le client », sans modification des tarifs.

Utilisez deux décimales au maximum. Le calcul utilise Decimal. Un demi-centime est arrondi au centime supérieur pour l’acompte, puis le solde est obtenu par différence.

## Lancer le programme

```bash
python3 src/main.py
```

## Lancer les tests

```bash
python3 -m unittest discover -s tests
```

## Feuille de route

- [x] Créer le dépôt GitHub
- [x] Premier menu interactif en français, avec tests automatisés
- [x] Calculateur de devis avec prix privés, hors dépôt public
- [ ] Adapter les réponses au projet de sites pour commerçants locaux
- [x] Préparer une connexion IA facultative (tests simulés)
- [ ] Valider un véritable appel IA avec les crédits du propriétaire
- [x] Ajouter un module de recherche d'opportunités locales
- [x] Génération IA de brouillons pour les commerçants (facultative)
- [ ] Créer une interface simple, utilisable sur téléphone
- [ ] Tester et améliorer le système

## État du projet

Développement précoce. Les fonctions sont ajoutées progressivement, et chaque étape est testée avant d'être annoncée comme prête.

## Droits

Tous droits réservés. Aucune licence d'utilisation, de copie ou de modification n'est accordée pour ce projet.
