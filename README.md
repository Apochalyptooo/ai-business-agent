# AI Business Agent

AI Business Agent est un petit programme en Python qui aide à réfléchir à un projet d'entreprise locale : trouver une idée, préparer une analyse de marché, rédiger un brouillon de publication Facebook et explorer des pistes de revenus.

Il est pensé pour un projet de création de sites vitrines simples pour les commerçants locaux, afin de les aider à être visibles sur Internet.

## Ce que fait le programme aujourd'hui

Un menu interactif en français, en ligne de commande, avec quatre choix :

1. Rechercher une idée de business
2. Analyser un marché
3. Créer une publication Facebook
4. Trouver des idées de revenus
5. Calculer un devis

Les réponses sont des exemples locaux, écrits dans le code. Aucune API d'intelligence artificielle n'est encore connectée au projet, et le programme ne publie rien tout seul : chaque texte doit être relu et adapté avant publication.

## Calculateur de devis

Le calculateur lit les prix dans un fichier privé `prix_prives.json`, ignoré par Git et jamais publié. Pour l'utiliser, copiez `prix.exemple.json` en `prix_prives.json`, renseignez vos prix, puis choisissez « Calculer un devis » dans le menu. Il calcule le paiement unique, l'acompte de 50 %, le forfait mensuel et les totaux sur 12 et 24 mois.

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
- [ ] Connecter un modèle d'intelligence artificielle
- [ ] Ajouter un module de recherche d'opportunités locales
- [ ] Ajouter la génération de contenu pour les commerçants
- [ ] Créer une interface simple, utilisable sur téléphone
- [ ] Tester et améliorer le système

## État du projet

Développement précoce. Les fonctions sont ajoutées progressivement, et chaque étape est testée avant d'être annoncée comme prête.

## Droits

Tous droits réservés. Aucune licence d'utilisation, de copie ou de modification n'est accordée pour ce projet.
