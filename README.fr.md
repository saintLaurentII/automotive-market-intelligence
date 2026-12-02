# Automotive Market Intelligence

**Une application web personnelle et expérimentale de veille sur les annonces automobiles et d'aide à la décision.** Elle a été conçue et réalisée individuellement, de l'idée à son état actuel, sur environ une année.

[English version](README.md) · [Architecture](docs/architecture.md) · [Historique du projet](docs/project-history.md) · [Vidéo de démonstration](https://github.com/user-attachments/assets/403c0571-20e8-4738-afb7-9b0fdb26dfea)

> **Statut :** prototype archivé, non maintenu et non prêt pour la production. Les sites d'annonces et les API externes peuvent changer ou devenir indisponibles.

![Analyse d'une annonce automobile avec score de pertinence et indicateurs de marché](assets/screenshot.jpeg)

*Capture fournie par l'auteur ; l'interface et les indicateurs peuvent différer du code actuel.*

## Le projet en bref

Chercher un véhicule d'occasion précis demande souvent de répéter les mêmes recherches sur plusieurs sites, d'examiner les descriptions et de se demander si les prix sont cohérents. L'application automatise une partie de ce travail : on définit une recherche, les sources sont surveillées, et les annonces retenues sont accompagnées d'indications de pertinence et de marché.

Par exemple, une personne recherchant une Porsche 911 avec une finition, un budget, un kilométrage et des équipements précis peut créer une recherche. L'application tente d'identifier les annonces correspondantes, leur attribue un score et explique son appréciation. Elle peut comparer un prix affiché à la médiane des annonces comparables collectées. Pour un vendeur, ce contexte peut éclairer le choix d'un prix, mais il n'existe **pas de parcours dédié à l'estimation ou à la vente**.

Ces indications ne constituent pas une garantie : il faut vérifier l'annonce d'origine, le véhicule, son historique et son prix.

### Les avantages par rapport à une plateforme d'annonces classique

L'intérêt est de réunir ces capacités dans un même parcours, sans prétendre qu'elles sont absentes de toutes les plateformes :

- **Veille multi-sources :** une seule recherche permet de surveiller plusieurs sites activés et de retrouver leurs résultats au même endroit, plutôt que de répéter la recherche sur chaque plateforme.
- **Critères plus poussés grâce à l'IA :** au-delà des filtres proposés par chaque source, le modèle interprète l'annonce au regard de critères et préférences exprimés librement, comme une finition ou des équipements précis. Il fournit un score et une explication, avec un risque d'erreur ou de données manquantes.
- **Indicateurs de marché :** le nombre d'annonces comparables collectées, leur prix médian, l'écart en pourcentage du prix d'une annonce par rapport à cette médiane et, lorsqu'elle est disponible, une estimation de la durée moyenne en ligne des annonces qui ne sont plus observées aident à situer un prix. Ces indicateurs décrivent l'échantillon collecté, pas l'ensemble du marché.
- **Alertes par e-mail :** les recherches récurrentes peuvent envoyer une sélection de nouvelles annonces pertinentes, selon le seuil de score choisi et sous réserve d'une configuration SMTP fonctionnelle.

## Fonctionnalités et périmètre

| Fonction | État actuel |
| --- | --- |
| Comptes | Inscription, connexion, authentification JWT, profil et rôle administrateur |
| Recherches | Création, modification, activation/désactivation et suppression ; marque et modèle issus d'un catalogue |
| Critères | Budget, kilométrage, années, puissance, boîte, carburant, finition, couleur extérieure, équipements obligatoires et souhaités ; leur prise en charge varie selon la source |
| Sources | Adaptateurs Leboncoin, La Centrale et AutoScout24 ; `ACTIVE_SOURCES` détermine celles utilisées. L'exemple active Leboncoin et AutoScout24 |
| Analyse IA | Filtres numériques, score de pertinence de 0 à 100 et explication par un modèle de langage. La finition et les équipements sont interprétés par le modèle, sans garantie indépendante |
| Contexte de marché | Médiane des prix affichés des annonces comparables collectées, écart d'une annonce et estimation de durée à partir des annonces observées puis disparues |
| Veille | Relance programmée, suivi des identifiants vus, déduplication heuristique entre sites et file de tâches |
| Alertes | E-mail contenant jusqu'à 10 annonces bien notées par exécution, si SMTP est configuré |
| Administration | Affichage élémentaire de la file et des workers en cours |

Le catalogue fourni contient actuellement des modèles **Porsche et McLaren**, pas l'ensemble du marché automobile. Le formulaire web utilise la France par défaut ; les pays couverts varient selon l'adaptateur (AutoScout24 comporte plusieurs pays européens). Le dossier `assistant/` contient une expérimentation en ligne de commande : ce n'est **pas** un chatbot intégré à l'interface web.

La première exécution enrichit les annonces ; les suivantes cherchent à enrichir uniquement les nouvelles. Cela peut réduire les requêtes et appels au modèle, sans garantir les résultats, la détection des modifications ou les économies. Les données manquantes, changements des sites, erreurs du modèle et déduplications peuvent fausser les résultats. Une annonce disparue n'est **pas nécessairement vendue** ; l'ensemble des comparables peut inclure des annonces inactives et ne représente pas tout le marché.

## Sources prises en charge

L'application implémente actuellement **exactement trois sources** :

1. **Leboncoin** — `leboncoin`
2. **La Centrale** — `lacentrale`
3. **AutoScout24** — `autoscout24`

`ACTIVE_SOURCES` sélectionne les adaptateurs exécutés parmi ces trois sources. Le fichier `.env.example` active uniquement Leboncoin et AutoScout24 ; pour activer les trois, renseigner `ACTIVE_SOURCES=leboncoin,lacentrale,autoscout24`.

D'autres sources peuvent être ajoutées, mais elles ne sont **pas prises en charge par le simple ajout de leur nom dans la configuration ou le catalogue**. Il faut développer un scraper propre à la source, l'enregistrer dans la fonction `_get_scrapers` du worker dans [`workers/jobs.py`](workers/jobs.py), compléter si nécessaire les correspondances du catalogue et tester son fonctionnement.

**Une maintenance constante est nécessaire :** les sites d'annonces peuvent modifier la structure ou le code source de leurs pages, ainsi que leurs mécanismes d'accès, ce qui peut rendre l'extraction ou les URL de recherche inopérantes. Il faut surveiller, retester et adapter régulièrement les scrapers ; ce projet archivé n'est plus maintenu activement.

> **Attention à La Centrale :** d'après l'expérience du projet, son scraping est plus complexe, plus long et plus coûteux que celui de Leboncoin ou d'AutoScout24. Son adaptateur utilise notamment le rendu JavaScript et un proxy stealth via ScrapingBee. Les durées et coûts réels dépendent des requêtes, des tentatives et des tarifs du fournisseur ; surveiller la consommation avant d'activer des recherches récurrentes.

## Catalogue des véhicules

Le fichier [`storage/catalog.yaml`](storage/catalog.yaml) est le référentiel, maintenu manuellement, des marques et modèles recherchables dans l'application. Ce n'est pas une base d'annonces : il définit les choix proposés dans le formulaire et les identifiants permettant d'exprimer un modèle pour chaque site.

Chaque clé principale correspond à une marque ; `models` liste ses modèles par `name`. Pour chacun, `sources` peut contenir un `slug` propre à un site : c'est la valeur attendue dans son URL de recherche. Voici une entrée existante :

```yaml
porsche:
  models:
    - name: "911"
      sources:
        leboncoin:
          slug: "PORSCHE_911"
        lacentrale:
          slug: "PORSCHE:911"
        autoscout24:
          slug: "porsche/911"
```

Concrètement :

1. Le frontend récupère les marques et modèles auprès de l'API du catalogue ; le backend vérifie leur présence avant de créer une recherche.
2. Les scrapers Leboncoin et La Centrale consultent leur slug respectif pour construire l'URL de recherche. Un slug absent ne désactive **pas** la source : Leboncoin omet ses filtres de marque et de modèle, tandis que La Centrale utilise la marque seule ; la recherche peut donc être plus large.
3. Des slugs AutoScout24 figurent dans certaines entrées, mais le constructeur d'URL AutoScout24 **ne les utilise pas actuellement** : il construit le chemin à partir des noms de marque et de modèle. Leur présence ne garantit donc pas une recherche fonctionnelle sur cette source.

Pour ajouter un véhicule, ajouter la marque et le modèle ainsi que les identifiants des sources souhaitées, en respectant cette structure. Il faut vérifier les identifiants actuels de chaque site et tester les recherches : modifier le catalogue seul ne garantit pas la prise en charge par un adaptateur. Seules les sources activées dans `ACTIVE_SOURCES` sont exécutées. Après une modification, redémarrer le worker afin que les modules des scrapers rechargent le fichier.

## Fonctionnement

```mermaid
flowchart LR
    User["Interface web"] --> API["FastAPI"]
    API --> DB[("SQLite / PostgreSQL")]
    Scheduler["Planificateur / cron"] --> DB
    Worker["Worker"] --> DB
    Worker --> ScrapingBee --> Sites["Sites d'annonces"]
    Worker --> Groq
    Worker --> SMTP["E-mail"]
```

L'API place les recherches dans une file ; un worker séparé collecte et traite les annonces, stocke les résultats et envoie les alertes. Le planificateur relance les recherches actives. Les détails et limites figurent dans [l'architecture](docs/architecture.md).

## Moyens nécessaires et coûts

- Python avec `zoneinfo` et les annotations de types modernes ; les vérifications locales ont utilisé **Python 3.15**. Les autres versions, dont 3.13, n'ont pas été vérifiées pour cette livraison.
- Node.js et npm pour le frontend React/Vite ; la compilation locale a utilisé **Node 24**.
- Un compte [ScrapingBee](https://www.scrapingbee.com/) et une clé API, ainsi qu'une clé [Groq](https://groq.com/) pour effectuer de vraies recherches. Disponibilité, modèles, quotas et tarifs peuvent évoluer.
- Un compte SMTP pour les alertes ; SQLite ne nécessite pas de serveur de base de données. PostgreSQL et un hébergeur sont facultatifs.
- Un accès réseau aux services externes et aux sites ciblés. Requêtes, tentatives, rendu/proxies, appels IA, e-mails et hébergement peuvent être payants. Il n'existe **pas de coût fixe fiable par recherche** : vérifier les tarifs actuels et surveiller sa consommation avant toute exécution récurrente.

## Installation locale

Ces commandes s'exécutent depuis la racine du dépôt. Commencer avec une base SQLite vide : aucune migration n'est fournie.

1. Créer un environnement Python et installer les dépendances :

   ```sh
   python -m venv .venv
   # Windows PowerShell
   .\.venv\Scripts\Activate.ps1
   # macOS/Linux : source .venv/bin/activate
   python -m pip install -r requirements.txt
   ```

2. Copier `.env.example` vers `.env`. Renseigner `JWT_SECRET_KEY` et `ADMIN_SETUP_TOKEN` avec deux valeurs longues, aléatoires et distinctes, puis les clés `GROQ_API_KEY`, `SCRAPINGBEE_API_KEY` et les identifiants SMTP. Une valeur aléatoire peut être générée avec `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Ne jamais partager ni commiter ces valeurs.

   Laisser `DATABASE_URL` vide pour SQLite. Conserver `CLEANUP_DB_ON_START=false` : à `true`, la base locale est **supprimée au démarrage de l'API**. Ajuster `ACTIVE_SOURCES` et mettre `FRONTEND_URL=http://localhost:5173`.

3. Démarrer l'API depuis la racine :

   ```sh
   python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
   ```

   L'API initialise une nouvelle base et démarre son planificateur si `SCHEDULER_ENABLED=true`. Documentation interactive : <http://localhost:8000/docs> ; état de l'API : <http://localhost:8000/health>.

4. Dans un deuxième terminal, avec le même environnement activé et depuis la racine, démarrer **un seul** worker :

   ```sh
   python -m workers.worker
   ```

5. Dans un troisième terminal :

   ```sh
   cd frontend
   npm ci
   npm run dev
   ```

   Ouvrir <http://localhost:5173>, créer un compte puis une recherche. Vite transmet `/api` au port 8000. Sans worker les tâches restent en attente ; sans identifiants valides les recherches ne peuvent pas aboutir.

Un administrateur n'est pas nécessaire pour l'utilisation courante. Pour créer le premier, utiliser `POST /api/v1/auth/admin/setup` dans `/docs` avec `ADMIN_SETUP_TOKEN`, un e-mail et un mot de passe. Le jeton est actuellement envoyé en **paramètre d'URL** : utiliser uniquement une connexion de confiance, éviter de journaliser les URL et renouveler/désactiver le jeton après usage. Ne pas utiliser de jeton vide.

## Configuration

Les paramètres proviennent de l'environnement ou du fichier `.env` à la racine ; `.env.example` est un modèle sans identifiants utilisables. `VITE_API_URL` est une variable du frontend au moment de sa compilation.

| Variable | Rôle |
| --- | --- |
| `DATABASE_URL`, `DB_PATH`, `SCHEMA_PATH` | URL PostgreSQL ou chemin SQLite et schéma |
| `CLEANUP_DB_ON_START`, `TEST_MODE` | Réinitialisation SQLite destructive optionnelle ; choix de base en mode test |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRATION_MINUTES`, `ADMIN_SETUP_TOKEN` | Authentification et création initiale d'administrateur |
| `GROQ_API_KEY`, `GROQ_MODEL` | Identifiants et choix du modèle |
| `SCRAPINGBEE_API_KEY`, `SCRAPINGBEE_ENDPOINT`, `SCRAPINGBEE_MAX_CONCURRENCY` | Service de collecte et concurrence |
| `ACTIVE_SOURCES` | Liste séparée par des virgules : `leboncoin`, `lacentrale`, `autoscout24` |
| `SCHEDULER_ENABLED`, `SCHEDULE_CHECKER_INTERVAL_MINUTES`, `SEARCH_RESCHEDULE_INTERVAL_MINUTES`, `CLEANUP_ORPHANED_LISTINGS_INTERVAL_MINUTES` | Activation et cadence des tâches périodiques |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_FROM_EMAIL` | Envoi d'e-mails ; TLS implicite sur le port 465, STARTTLS sur les autres ports |
| `FRONTEND_URL` | Origine autorisée et lien optionnel dans les alertes |
| `DEFAULT_SEARCH_LIMIT`, `MAX_LISTINGS_LIMIT`, `LOG_LEVEL` | Quota initial, limite facultative par scraper et journalisation |
| `APP_ENV`, `DEBUG`, `LOG_FORMAT` | Paramètres stockés, sans effet garanti sur tous les comportements |
| `VITE_API_URL` | Origine de l'API pour compiler le frontend ; laisser vide avec le proxy Vite local |

Le fichier [render.yaml](render.yaml) propose un Blueprint [Render](https://render.com/) : API, un worker, deux crons, site statique et PostgreSQL. Renseigner les secrets et les véritables URL frontend/backend dans l'interface Render ; désactiver le planificateur interne lorsque les crons sont utilisés. Offres, noms de services et coûts sont indicatifs et doivent être vérifiés. Ce déploiement n'a pas été validé pour cette livraison.

## API et tests

L'API est préfixée par `/api/v1` et regroupe `auth`, `users`, `admin`, `queue`, `catalog`, `searches` et `listings`. `/docs` décrit les méthodes et formats effectifs. Une recherche crée une tâche en attente ; les résultats sont disponibles après traitement. L'authentification utilise un JWT Bearer.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
cd frontend
npm ci
npm run build
```

Les tests ciblés utilisent des données fictives et fonctionnent hors ligne ; ils ne valident pas la collecte réelle, la réception d'e-mails ni le déploiement. L'audit npm local a signalé des vulnérabilités dans les dépendances existantes : les examiner et les mettre à jour avant toute exposition.

## Limites et usage responsable

- Ce prototype n'a pas fait l'objet d'un audit de sécurité. Il n'offre ni garantie de production, ni réservation atomique des tâches pour plusieurs workers, ni migrations automatiques. Des échecs partiels et certains cas limites peuvent produire des résultats incomplets ou trompeurs : voir [l'architecture](docs/architecture.md).
- Les extractions et scores sont probabilistes ; les filtres numériques ne couvrent pas tous les champs et une donnée manquante peut passer. Le score n'est ni une expertise ni un conseil financier.
- Avant toute collecte, examiner les conditions applicables de chaque site, sa politique robots et la législation. La licence MIT couvre le code du projet, **pas** les annonces ou logos tiers, ni une autorisation de scraping. Traiter les données personnelles conformément aux règles applicables, notamment le RGPD le cas échéant. Une intention pédagogique ne vaut pas autorisation.
- Le projet n'est plus développé activement. Aucune feuille de route, assistance ou disponibilité n'est garantie.

## Licence

[MIT](LICENSE). Le projet a été créé à des fins pédagogiques et personnelles ; la licence MIT autorise également une réutilisation commerciale.
