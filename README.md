# Natation — suivi des performances du club

Application auto-hébergée qui importe automatiquement, chaque semaine, les
résultats de compétition de votre club depuis la base officielle de la
Fédération Française de Natation, et vous permet de consulter l'historique
de performances de chaque nageur (tableau + graphique), avec comparaison
entre nageurs et détail des temps de passage.

## Fonctionnalités

- Import automatique hebdomadaire (jour/heure/fuseau configurables dans
  l'interface), + import manuel, + **import ciblé sur une année précise**.
- Historique des imports (succès, erreurs, nombre de nouvelles compétitions
  / résultats, doublons ignorés) consultable dans l'interface.
- Liste des nageurs du club avec recherche et filtre par catégorie d'âge.
- Fiche nageur : tableau ET graphique d'évolution des performances (temps
  affichés en `m:ss` au-delà d'une minute), avec filtres par discipline,
  distance, taille de bassin (25/50 m), et inclusion ou non des relais.
- **Temps de passage** : cliquer sur une performance affiche le détail des
  repères de distance (temps cumulé, split). Sur un relais, le temps
  affiché est le temps **individuel** du nageur sur sa portion (pas le
  temps total de l'équipe), avec sa position dans le relais.
- **Comparaison de plusieurs nageurs** (sans limite) sur un même graphique,
  pour une épreuve donnée.
- **Onglet Compétition** : liste des compétitions en direct sur liveffn.com
  (le site de résultats temps réel de la FFN, avant leur publication
  officielle sur la base ffn.extranat.fr), filtrable par recherche/niveau,
  avec les lives récemment terminés en option. Choisir un live affiche ses
  épreuves ; choisir une épreuve affiche ses résultats, actualisés
  automatiquement (toutes les 8 s), avec comparaison immédiate du temps du
  live au meilleur temps déjà importé pour les nageurs du club reconnus
  (même épreuve, même taille de bassin).
- Liste des années déjà importées affichée dans l'onglet Nageurs.
- Thème clair / sombre (bouton dans l'en-tête, mémorisé par navigateur).
- Recherche live du club dans l'annuaire officiel FFN (pas d'ID à deviner
  ou coder en dur).
- Catégories d'âge éditables.
- **Sauvegarde / restauration des données en un clic** depuis l'onglet
  Réglages (voir section dédiée plus bas).

## Architecture

**Deux services Docker séparés** (la base de données n'est ni accessible ni
même visible depuis le conteneur frontend) :

- `backend` — API FastAPI + planificateur APScheduler intégré + base
  SQLite sur un volume Docker dédié (`natation_data`). N'est **pas** exposé
  à l'extérieur, ni même au réseau Traefik : uniquement joignable depuis le
  conteneur `frontend`, via un réseau Docker interne privé (`internal`).
- `frontend` — nginx, sert les fichiers statiques (HTML/JS/CSS "vanilla",
  pas de framework, graphiques via Chart.js vendored en local — pas de
  dépendance à un CDN externe) et reverse-proxy les appels `/api/*` vers
  `backend`. C'est le **seul** service exposé à Traefik.

Le navigateur ne parle qu'à `frontend` (une seule origine, pas de CORS à
gérer). `frontend` ne stocke et ne voit aucune donnée : il ne fait que
transmettre les requêtes API à `backend`, qui est seul à toucher au fichier
SQLite.

```
natation/
├── backend/
│   ├── app/
│   │   ├── main.py            # App FastAPI (API uniquement, aucun fichier statique)
│   │   ├── models.py          # Modèles SQLAlchemy (clubs, nageurs, compétitions, résultats...)
│   │   ├── db.py               # Initialisation SQLite + migrations légères + catégories par défaut
│   │   ├── scheduler.py        # Planification APScheduler (cron configurable)
│   │   ├── import_manager.py   # Exécution des imports en tâche de fond (un seul à la fois)
│   │   ├── schemas.py          # Schémas Pydantic (API)
│   │   ├── routers/            # Endpoints API (club, swimmers, meta, import, settings, backup, live)
│   │   └── scraper/
│   │       ├── ffn_client.py       # Requêtes HTTP vers ffn.extranat.fr/webffn
│   │       ├── html_parsing.py     # Parsing HTML défensif (basé sur le contenu)
│   │       ├── parsing.py          # Fonctions pures (temps, âge, libellés d'épreuve...)
│   │       ├── importer.py         # Orchestration: compétitions -> nageurs -> résultats
│   │       ├── live_client.py      # Requêtes HTTP vers liveffn.com (résultats en direct)
│   │       └── live_parsing.py     # Parsing HTML défensif des pages liveffn.com
│   ├── requirements.txt
│   └── Dockerfile              # Contexte de build: ./backend
├── frontend/
│   ├── index.html
│   ├── css/style.css
│   ├── js/api.js, app.js
│   ├── vendor/chart.umd.min.js  (Chart.js, vendored)
│   ├── nginx.conf               # Sert le statique + proxy /api/* vers backend:8000
│   └── Dockerfile               # Contexte de build: ./frontend (image nginx:alpine)
├── docker-compose.yml
├── .env.example                 # Modèle de configuration (à copier vers .env)
└── README.md                    # Ce fichier
```

## Prérequis

- Un serveur Linux avec **Docker** et le plugin **Docker Compose** installés.
- Une installation **Traefik** (v3) existante faisant déjà tourner d'autres
  services (l'application s'intègre à votre Traefik via labels, elle n'en
  embarque pas).
- Un nom de domaine qui pointe déjà vers votre serveur.
- Un accès `sudo` sur le serveur (toutes les commandes ci-dessous en ont
  besoin, sauf si votre utilisateur fait déjà partie du groupe `docker`).

## Installation

### 1. Récupérer le projet

```bash
sudo git clone https://github.com/XPouPouille/natation.git /opt/natation
cd /opt/natation
```

(Adaptez `/opt/natation` à l'emplacement de votre choix.)

### 2. Configurer le fichier `.env`

Toute la configuration propre à votre installation (domaine, réseau
Traefik, entrypoint, resolver Let's Encrypt) passe par un fichier `.env` —
jamais commité dans git, il ne quitte pas votre serveur.

```bash
sudo cp .env.example .env
sudo nano .env
```

Variables à adapter :

| Variable               | Rôle                                                              | Exemple                        |
|-------------------------|--------------------------------------------------------------------|---------------------------------|
| `NATATION_DOMAIN`       | Nom de domaine complet sur lequel l'app sera accessible            | `natation.exemple.com`         |
| `TRAEFIK_NETWORK`       | Réseau Docker **externe** déjà utilisé par votre Traefik           | `frontend`                     |
| `TRAEFIK_ENTRYPOINT`    | Entrypoint HTTPS déclaré dans votre config Traefik                 | `websecure`                    |
| `TRAEFIK_CERTRESOLVER`  | Resolver ACME / Let's Encrypt déclaré dans votre config Traefik    | `letsencrypt`                  |

Vérifiez ces trois derniers noms dans votre configuration Traefik existante
(`traefik.yml`, ou les labels d'un autre service déjà fonctionnel) — ce sont
les noms **chez vous**, pas des valeurs universelles.

### 3. DNS

Assurez-vous que le domaine renseigné dans `NATATION_DOMAIN` pointe bien
vers votre serveur (enregistrement A/AAAA ou sous-domaine chez votre
fournisseur DNS/DDNS).

### 4. Démarrer

```bash
sudo docker compose up -d --build
sudo docker compose logs -f
```

L'application est ensuite accessible sur `https://<NATATION_DOMAIN>`.

### 5. Configuration initiale (dans l'interface web)

1. Onglet **Réglages** → champ de recherche club : taper le nom de votre
   club (recherche live sur le site FFN, 3 caractères minimum), cliquer sur
   le résultat pour le sélectionner.
2. Choisir le jour/l'heure de l'import automatique (par défaut: lundi 07h00,
   Europe/Paris) et les années à suivre.
3. Cliquer sur **"Import ciblé…"** dans l'onglet Nageurs, choisir une année
   où vous savez qu'il y a eu des compétitions (ex: l'année en cours) pour
   valider que tout fonctionne, puis vérifier que des nageurs et résultats
   apparaissent.

## Mettre à jour le projet

```bash
cd /opt/natation
sudo git pull
sudo docker compose up -d --build
sudo docker compose logs -f
```

Le `.env` n'est jamais touché par un `git pull` (il n'est pas versionné) :
vos réglages sont conservés. Si de nouvelles variables apparaissent dans
`.env.example` lors d'une mise à jour, ajoutez-les manuellement à votre
`.env`.

Les données (base SQLite) vivent dans le volume Docker `natation_data`,
indépendant des conteneurs : un rebuild/redémarrage ne les efface jamais.

## Sauvegarde / restauration des données

**Depuis l'interface** (recommandé) : onglet Réglages → section
"Sauvegarde des données" →

- **💾 Télécharger une sauvegarde** : télécharge un fichier `.db` (copie
  cohérente de la base, via l'API de backup native de SQLite — fonctionne
  même si l'application écrit en même temps).
- **⤴ Restaurer cette sauvegarde** : choisissez un fichier précédemment
  téléchargé et cliquez sur le bouton. **Remplace intégralement** les
  données actuelles (une confirmation est demandée). Le fichier est validé
  (intégrité SQLite + présence des tables attendues) avant tout
  remplacement ; en cas de fichier invalide, rien n'est modifié.

Ces deux opérations passent par l'API du service `backend`
(`/api/backup/export` et `/api/backup/import`), pas besoin d'accéder au
serveur en ligne de commande.

**En ligne de commande** (alternative, ex: pour une sauvegarde automatisée
par cron sur l'hôte — remplacez `<NATATION_DOMAIN>` par votre domaine) :

```bash
# Sauvegarde
curl -o natation-backup.db https://<NATATION_DOMAIN>/api/backup/export

# Restauration
curl -X POST -F "file=@natation-backup.db" https://<NATATION_DOMAIN>/api/backup/import
```

Ou directement sur le volume Docker (application arrêtée, pour éviter toute
écriture concurrente — adaptez `natation_natation_data` au nom réel du
volume, visible via `sudo docker volume ls`) :

```bash
sudo docker compose stop backend
sudo docker run --rm -v natation_natation_data:/data -v "$(pwd)":/backup \
  alpine cp /data/natation.db /backup/natation-backup.db
sudo docker compose start backend
```

## Arrêter / désinstaller

```bash
# Arrêter les conteneurs (conserve les données)
sudo docker compose stop

# Arrêter et supprimer les conteneurs (conserve les données, dans le volume)
sudo docker compose down

# Tout supprimer, y compris les données (irréversible)
sudo docker compose down -v
```

## Notes de conception

- **Source des données : `ffn.extranat.fr/webffn` et non `liveffn.com`.**
  `liveffn.com` affiche les résultats en direct pendant le week-end de
  compétition (données temporaires). `ffn.extranat.fr/webffn` est la base
  officielle et pérenne de la FFN — c'est la source adaptée à un import
  hebdomadaire automatisé.
- **Détection "le club a-t-il participé ?" déléguée au moteur de recherche
  FFN lui-même** (`competitions.php?idrch=str|IDCLUB&idann=ANNEE`) plutôt
  que de parcourir tout le calendrier puis croiser les participants.
- **Détection des doublons à l'import** : une compétition entièrement
  importée n'est jamais re-téléchargée. Une tentative précédente restée en
  échec (coupure réseau...) est automatiquement retentée, mais chaque
  résultat est vérifié individuellement avant insertion (même nageur + même
  compétition + même épreuve + même temps = doublon ignoré).
- **Temps individuel sur les relais** : la page FFN n'affiche que le temps
  total de l'équipe dans la cellule principale. Le temps individuel de
  chaque relayeur est reconstruit à partir des temps de passage (infobulle
  de détail de la performance), au repère de distance correspondant à sa
  position dans le relais.
- **Âge / catégorie** : la FFN n'expose que l'**année de naissance**
  publiquement (pas la date complète), donc l'âge utilisé est l'âge FFN
  standard = *année de la compétition − année de naissance*. Les tranches
  de catégories (Avenirs, Poussins, Benjamins…) sont préremplies avec des
  valeurs usuelles mais **entièrement modifiables** depuis l'onglet
  Réglages, puisqu'elles évoluent selon les saisons/règlements.
- **Parsing HTML défensif** (`backend/app/scraper/html_parsing.py`) : basé
  sur le CONTENU plutôt que sur des positions fixes de colonnes (un temps
  chronométré est reconnu à sa forme `01:02.35`, un nageur à
  `NOM Prénom (année) [iuf]`, etc.), pour limiter le risque de casse si la
  mise en page du site FFN évolue. Si un import ramène 0 résultat alors que
  vous savez qu'il y en a, consultez les logs
  (`sudo docker compose logs backend`) — l'ajustement se fait dans ce seul
  fichier, sans toucher au reste de l'application.

## Dépannage

```bash
# Logs en direct des deux services
sudo docker compose logs -f

# Logs d'un seul service
sudo docker compose logs -f backend
sudo docker compose logs -f frontend

# État des conteneurs
sudo docker compose ps

# Redémarrer un service
sudo docker compose restart backend
```

## Prochaines évolutions possibles

- Export CSV/Excel de l'historique.
- Notifications (email/Discord) quand de nouveaux résultats sont importés.
