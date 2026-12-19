# Prospection locale

Le module analyse des pistes commerciales en France. Il **ne contacte personne, ne publie rien**, ne recherche pas de coordonnées personnelles et ne garantit ni l'exhaustivité de l'annuaire ni l'absence de site. Chaque résultat est à vérifier avant toute prise de contact.

## Lancement

Python 3.10+ et Pillow pour la gestion locale des photos (installer avec `python3 -m pip install -e .`).

Depuis la racine du dépôt, sur Linux/macOS/Codespaces :

```bash
./prospection --ville "Orléans" --metier "coiffeur" --limite 20
```

Ou sur tout système :

```bash
python3 -m src.prospection_locale --ville "Orléans" --metier "coiffeur" --limite 20
```

Pour installer la commande `prospection` dans un environnement Python :

```bash
python3 -m pip install -e .
prospection --ville "Orléans" --metier "coiffeur" --limite 20
```

Sur Windows, utiliser éventuellement `py -m pip install -e .` ou `py -m src.prospection_locale ...`.

Métiers pris en charge : coiffeur, boulangerie, restaurant traditionnel, fleuriste, institut de beauté, garage automobile et opticien. Les codes NAF du registre et catégories OSM sont explicites dans `modeles.py`. En cas de commune homonyme, ajoutez `--departement 45`. La limite 1–100 s'applique aux commerces audités et exportés, pas au volume raisonnable de découverte nécessaire au dédoublonnage : jusqu'à 1 000 objets OSM et 12 pages de 25 entreprises au registre. L'outil ne prétend pas prospecter l'ensemble d'une ville au-delà de ces plafonds.

## Sources et qualité des données

- [API Découpage administratif](https://geo.api.gouv.fr/decoupage-administratif/communes) : choix de la commune française et de son code INSEE.
- [OpenStreetMap, API Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API) : commerces cartographiés dans la commune, noms, coordonnées professionnelles et URL quand renseignées. Instance [Private.coffee](https://overpass.private.coffee/) autorisant les petits projets commerciaux gratuits ; débit conservateur, pas de requêtes parallèles ni de réutilisation intensive. Données © contributeurs [OpenStreetMap](https://www.openstreetmap.org/copyright), sous ODbL. Respecter l'attribution et les obligations ODbL éventuelles en cas de redistribution de la base.
- [API Recherche d'entreprises](https://www.data.gouv.fr/dataservices/api-recherche-dentreprises) : établissements actifs et à diffusion publique, vérifiés par commune et activité NAF. Utilise le SIRET et filtre les établissements eux-mêmes, pas uniquement leur siège. Le registre ne fournit généralement pas les sites ou téléphones. Les entrepreneurs individuels sans enseigne sont écartés pour éviter les adresses privées. Un établissement actif au registre peut ne pas accueillir de clientèle.
- Fusion prudente : SIRET commun, identifiant OSM commun, ou nom normalisé et adresse/numéro de téléphone concordants ; éviter les fusions ambiguës et entre SIRET différents. Une enseigne identique à deux adresses peut être deux commerces distincts. Aucune correspondance incertaine forcée.
- Si une source est indisponible ou partielle, l'autre continue ; le message et le CSV précisent la couverture incomplète. Les éléments OSM non confirmés au registre sont signalés, pas présentés comme actifs avec certitude.

### Google Places : consultation seulement

L'option `--google-places --accord-api` avec `GOOGLE_PLACES_API_KEY` défini déclenche **une seule** requête à [Places Text Search (New)](https://developers.google.com/maps/documentation/places/web-service/text-search), susceptible d'être facturée (les champs site/téléphone relèvent notamment du SKU Enterprise). Sans clé ou sans accord, aucun appel n'est effectué.

**Limite volontaire :** les [règles Google Places](https://developers.google.com/maps/documentation/places/web-service/policies) et les [conditions EEE](https://cloud.google.com/terms/maps-platform/eea) restreignent stockage, extraction, export et contenu dérivé. Les résultats Google sont donc affichés à part, avec attribution Google Maps, sans fusion dans le classement, CSV, SQLite, cache ou argumentaire IA. Aucune donnée Google n'est enregistrée ni envoyée au modèle. Ce fonctionnement ne remplace pas une autorisation/licence spécifique requise pour un usage d'export commercial. Aucun scraping de Google Maps.

## Audit des sites

Le module vérifie au plus trois URL publiques par établissement, uniquement la page d'accueil déclarée. Requêtes avec délais et taille plafonnée (1 Mo), jusqu'à cinq redirections, vérification TLS, protection contre les URL locales, IP privées, ports inhabituels et rebinding DNS (IP publique résolue puis utilisée directement). Les réseaux sociaux, plateformes de réservation ou annuaires tiers ne sont pas assimilés à un site propriétaire. La commande ne crawl pas les sites et ne récupère pas d'adresse e-mail.

Le score est un **indice de qualité de présence web**, 0 à 100 (plus bas = potentiel commercial indicatif plus élevé), pas un audit professionnel complet.

| Indice | Pénalité indicative |
|---|---:|
| La page finale ne répond pas en HTTPS | −20 |
| Viewport mobile non détecté | −25 |
| PageSpeed mobile < 50 / 50 à 79 | −20 / −10 |
| Sans PageSpeed, HTML > 3 s / > 1,5 s | −15 / −5 |
| Lien `tel:` valide non détecté sur l'accueil | −15 |
| Horaires visibles non détectés sur l'accueil | −15 |
| Copyright de plus de 2 ans (indice seulement) | −5 |

Score plafonné à 0–100. **Site correct** exige notamment HTTPS, viewport, score ≥70, absence de troncature et PageSpeed ≥50 si disponible. Un copyright absent ne donne pas de pénalité. Un parking de domaine probable est plafonné à 15. Une page 404/410 vaut 0 ; un accès bloqué, non vérifiable ou une panne vaut 0 *provisoire* et constitue un échec d'audit à reprendre. Le viewport n'atteste pas que la mise en page est réellement adaptée au mobile ; la durée HTML n'inclut ni JavaScript, images, ni rendu. Les horaires et liens téléphoniques peuvent être présents ailleurs ou générés dynamiquement : les notes disent « non détecté », non « absent ». Le contenu d'une page ne garantit pas qu'elle appartient au commerce.

- **Aucun site (0)** : aucune URL trouvée dans les sources, **présomption**, pas une preuve d'absence.
- **Réseaux sociaux uniquement (10)** : lien vers réseau social, annuaire ou système de réservation tiers, aucun site indépendant connu ; à vérifier.
- **Site à refaire** : défauts détectés ou score provisoire si vérification impossible.
- **Site correct** : bons indices sur la page en question ; cela ne prouve pas l'absence de défauts.

Classement par catégorie dans cet ordre, puis score croissant, confirmation du registre et nom. La sélection des 20 premiers candidats privilégie les POI OSM et les établissements confirmés au registre ; le classement porte sur ces 20, pas sur tous les candidats non audités.

[PageSpeed Insights API](https://developers.google.com/speed/docs/insights/v5/get-started/) : performance mobile, mode sans clé par défaut (gratuit, sous réserve de quota/service disponible). En cas d'échec, la mesure HTML prend le relais et le journal signale PageSpeed indisponible. `--sans-pagespeed` permet de désactiver ce service ; une éventuelle `PAGESPEED_API_KEY` n'est utilisée qu'avec `--accord-api`. Les URLs soumises à PageSpeed sont publiques et leurs paramètres de requête sont retirés.

## Cache, journaux et reprise

Tous les fichiers produits vont dans `prospection_donnees/`, ignoré par Git :

- `prospection.sqlite3` : tables `cache`, `executions`, `prospects`. Chaque audit est enregistré dans une transaction. Résultats de source et audits conservés 24 h, commune 7 jours. Seules les données utiles et normalisées des sources sont stockées (pas les réponses brutes du registre ni les données Google).
- `prospects.csv` : export UTF-8 BOM, séparateur point-virgule, trié par potentiel. Il contient nom, métier, adresse, téléphone, catégorie, score, défauts, source, lien, fiabilité, statut registre/SIRET et notes ; si renseignés, argumentaire et fourchette de prix. Les colonnes `prospect_id`, `photos_client` et `dossier_photos` permettent de préparer les maquettes privées. Les chaînes susceptibles de devenir des formules de tableur sont neutralisées (téléphones +33 compris).
- `prospection.log` : pannes, réessais, contrôles et résumé, sans clé API ni réponse brute.

Relancer la même commande après interruption : les commerces déjà terminés ne sont pas réaudités, les échecs et les éléments en attente le sont. Si l'exécution précédente est terminée, une nouvelle recherche peut réutiliser le cache encore valide. `--actualiser` démarre une nouvelle exécution en ignorant les caches et la file précédente. En cas de panne source, relancer après rétablissement pour enrichir la découverte. Utiliser un dossier distinct via `--dossier` pour séparer des campagnes, et ne pas commettre de données réelles dans le dépôt. Un arrêt machine brutal peut interrompre l'export CSV, mais les audits déjà validés restent dans SQLite.

Réessais bornés (jusqu'à 3 tentatives) avec attente exponentielle, prise en compte de Retry-After et limitation par service/hôte. Les accès optionnels susceptibles d'être facturés n'ont pas de réessai automatique. Une erreur sur un établissement est isolée et notée. Le code de sortie est 0 si tous les contrôles aboutissent et les deux sources sont disponibles, 1 si couverture partielle/échec d'audit, 2 si panne globale, 130 en cas d'interruption clavier.

## IA facultative, aucun envoi

L'option `--ia --accord-api` avec `OPENAI_API_KEY` et `OPENAI_MODEL` configurés autorise au plus un appel par commerce audité avec succès (donc maximum 20 pour le test de 20). Sans clé/modèle et accord, zéro appel. Cette API peut consommer des crédits ou être facturée indépendamment de ChatGPT. Voir [documentation OpenAI](https://developers.openai.com/api/docs/quickstart) et [facturation](https://help.openai.com/fr-fr/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform).

Le modèle ne reçoit que le métier et les constats génériques, jamais les noms, coordonnées, tarifs privés ni contenu Google. Il propose un court brouillon à vérifier. La fourchette est calculée localement à partir de `prix_prives.json` : création minimale jusqu'à deux pages supplémentaires + deux options, forfait mensuel séparé. Aucun montant fictif n'est inventé si les prix sont absents. Définir autrement cette fourchette en fonction du projet réel. L'outil ne rédige ni n'envoie une campagne automatique : valider puis contacter manuellement, avec une démarche pertinente et respectueuse des oppositions à la prospection.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Les tests remplacent les réponses d'API et de sites par des fixtures fictives : quatre catégories, 20 commerces, limites, dédoublonnage, erreurs d'API et individuelles, redirections bloquées, reprise, CSV/SQLite, cache, confirmation des options payantes. Ils ne consomment aucun crédit. Un résultat réel dépend de l'état des API et de la disponibilité des sites ; une panne ne doit pas produire de fausses certitudes.

## Maquettes privées

La commande `maquette --liste` affiche les dossiers de photos par prospect. Voir [MAQUETTES.md](MAQUETTES.md) pour créer une maquette, demander les photos et activer la surveillance.
