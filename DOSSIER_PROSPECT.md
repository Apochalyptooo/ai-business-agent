# Dossier prospect — V1 locale

## Modèle à relire

Un seul document interne `dossier.md`, à côté d’un sous-dossier `maquette/` facultatif, contient :

1. Identité de travail et provenance du relevé (à confirmer).
2. Analyse : présence web, adresse, téléphone, horaires, e-mail. Pour chaque fait confirmé, valeur, source et date ; sinon « à confirmer ».
3. Proposition de site et emplacement de la maquette à joindre manuellement, après contrôle.
4. Objet et brouillon de premier e-mail de moins de 120 mots, sans tarif, avec « non merci » et [SIGNATURE].
5. Devis à préparer manuellement en privé, avec le calculateur existant, après définition du périmètre.
6. Exemple de scénario vidéo de 20 secondes, à valider ; aucun tarif vidéo.
7. Une ligne de suivi : « Dossier préparé · à relire · aucun contact effectué. »

Voir [l'exemple fictif rempli](exemples/dossier_prospect_fictif.md).

## Essai à partir d'une prospection déjà enregistrée

Depuis la racine du projet, aucune installation supplémentaire :

```bash
python -m src.dossier_prospect --base prospection_donnees/prospection.sqlite3 --prospect IDENTIFIANT
```

Utiliser un identifiant hexadécimal complet ou un préfixe unique d’au moins huit caractères. La commande ne relance ni l'audit, ni les appels aux API. La base est ouverte en lecture seule. La catégorie d'un ancien audit est une observation datée à revérifier, jamais une preuve actuelle d’absence de site.

```text
prospection_donnees/
  dossiers_prospects/
    IDENTIFIANT/
      dossier.md
      maquette/
```

Le dossier de sortie est toujours créé sous `dossiers_prospects/`, à côté de la base, même avec un chemin de base personnalisé. Ce nom de dossier est ignoré par Git à toute profondeur. Le module refuse de remplacer un dossier existant : l'opérateur peut reprendre le document relu sans perdre ses modifications. Ne pas déplacer les dossiers réels vers les sources, ne jamais les ajouter de force à Git, ni les héberger. Le fichier du dossier est privé ; les droits locaux ne constituent pas une protection contre un partage volontaire ou un dépôt déjà suivi.

## Faits vérifiés manuellement

Sans fichier de faits, aucune adresse, aucun numéro, aucun e-mail et aucun horaire de la prospection n'est recopié. Si des faits sont confirmés, préparer le fichier **privé** de faits dans un dossier ignoré par Git, par exemple `prospection_donnees/dossiers_prospects/faits.json`. La structure de chaque entrée est :

```text
"telephone": {
  "confirme": true,
  "valeur": "<valeur effectivement confirmée>",
  "source": "<source de vérification>",
  "date": "<AAAA-MM-JJ>"
}
```

Clés possibles : `presence_web`, `adresse`, `telephone`, `horaires`, `email`. La commande accepte `--faits CHEMIN_PRIVE`. Un fait n'est pris en compte qu'avec `confirme: true`, valeur non vide, source non vide et date réelle non future. Les valeurs non confirmées sont ignorées intégralement. Le contrôle automatique est structurel : l'opérateur reste responsable d'avoir réellement vérifié chaque donnée. Aucun avis n'est généré. La maquette et le devis ne sont pas recalculés ni copiés automatiquement : les joindre / préparer à la main, après contrôle des données, des images et du périmètre. Ne pas copier le dossier entier dans un message à un prospect.

Ce module ne dépend que de la bibliothèque standard Python. Aucun compte, clé, réseau, paiement, installation, envoi ni publication n'est requis. Il ne planifie aucune action ni relance. Tout texte ou visuel reste un brouillon à valider ; aucune prise de contact n'est déclenchée.
