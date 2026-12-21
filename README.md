# 🌦️ Weather ETL Pipeline

[![CI](https://github.com/TON-USER/weather-etl-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/TON-USER/weather-etl-pipeline/actions/workflows/ci.yml)

Pipeline ETL minimale qui récupère les données météo de Paris, New York et Tokyo via l'API gratuite [Open-Meteo](https://open-meteo.com/), les nettoie, et les stocke dans une base MongoDB — le tout orchestré avec Docker Compose et testé via GitHub Actions.

> Projet pédagogique construit étape par étape pour illustrer une architecture Data/DevOps réelle.

---

## Table des matières

- [Architecture](#architecture)
- [Stack technique](#stack-technique)
- [Structure des fichiers](#structure-des-fichiers)
- [Intégration continue](#intégration-continue)
- [Installation locale](#installation-locale)
- [Étapes du projet](#étapes-du-projet)

---

## Architecture

```
Open-Meteo API
      │
      ▼
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Extract   │────▶│  Transform  │────▶│    Load     │
│  (API call) │     │ (clean/val) │     │  (MongoDB)  │
└─────────────┘     └─────────────┘     └─────────────┘
                                               │
                                               ▼
                                        ┌─────────────┐
                                        │  FastAPI    │
                                        │ /stats API  │
                                        └─────────────┘
```

Le pipeline est orchestré via **Docker Compose** et testé automatiquement à chaque push via **GitHub Actions**.

---

## Stack technique

| Outil | Rôle |
|---|---|
| Python 3.11 | Langage principal du pipeline |
| Open-Meteo API | Source de données météo (gratuite, sans clé) |
| MongoDB | Base de données de stockage |
| FastAPI | Mini API pour exposer les données |
| Docker + Compose | Conteneurisation et orchestration |
| pytest | Tests unitaires |
| GitHub Actions | CI/CD automatisé |

---

## Structure des fichiers

```
weather-etl-pipeline/
│
├── etl/                          # Package du pipeline ETL
│   ├── __init__.py               # Rend le dossier importable comme module Python
│   ├── extract_transform.py      # Étape 1 : Extract & Transform
│   ├── load.py                   # Étape 2 : Load vers MongoDB
│   └── cities.py                 # ← Gestion des villes surveillées (stockées dans MongoDB)
│
├── api/                          # Package de l'API REST
│   ├── __init__.py               # Rend le dossier importable
│   └── main.py                   # ← ÉTAPE 4 : API FastAPI (/stats, /health, /cities)
│
├── tests/                        # Tests unitaires (pytest)
│   ├── test_extract_transform.py # Tests de extract_transform.py
│   ├── test_load.py              # Tests de load.py
│   ├── test_api.py               # Tests de l'API (stats, villes, géocodage)
│   ├── test_cities.py            # ← Tests du module des villes
│   └── test_main.py              # ← ÉTAPE 5 : tests de l'orchestration (main.py)
│
├── .github/
│   └── workflows/
│       └── ci.yml                # ← ÉTAPE 5 : pipeline CI GitHub Actions
│
├── main.py                       # Point d'entrée du pipeline ETL (E+T+L)
├── Dockerfile                    # Étape 3 : image du script ETL
├── Dockerfile.api                # ← ÉTAPE 4 : image de l'API
├── docker-compose.yml            # Orchestration : mongo + etl + api
├── docker-compose.dev.yml        # MongoDB seul pour le développement local
├── .dockerignore                 # Fichiers exclus des images Docker
├── pytest.ini                    # ← ÉTAPE 4 : configuration de pytest
├── .env.example                  # Modèle de variables d'environnement
├── .gitignore                    # Fichiers exclus de Git (.env, .venv...)
├── .gitattributes                # Force les fins de ligne LF (Windows/Linux)
├── requirements.txt              # Dépendances Python du projet
└── README.md                     # Ce fichier
```

### Détail de chaque fichier

#### `etl/__init__.py`
Fichier vide qui signale à Python que `etl/` est un **package** (module importable). Sans lui, `from etl.extract_transform import ...` échouerait. C'est une convention Python standard.

#### `etl/extract_transform.py`
Cœur de l'**Étape 1**. Contient trois fonctions avec une responsabilité unique chacune :

- `fetch_weather(city, lat, lon)` — effectue l'appel HTTP vers l'API Open-Meteo pour une ville donnée. Gère les erreurs réseau (timeout, HTTP 4xx/5xx) avec des exceptions explicites.
- `transform_weather(city, raw_data)` — valide et normalise la réponse brute : types stricts, plages réalistes (humidité entre 0 et 100, vent positif), arrondi à 1 décimale. Retourne un dictionnaire propre avec un timestamp UTC.
- `extract_and_transform()` — orchestre les deux fonctions précédentes sur les 3 villes. Si une ville échoue (réseau coupé, API en erreur), les autres continuent : isolation des erreurs par ville.

Le script peut être lancé directement (`python -m etl.extract_transform`) pour un test rapide en ligne de commande.

#### `tests/test_extract_transform.py`
10 tests unitaires couvrant les cas nominaux et les cas d'erreur de `extract_transform.py`. Tous les tests utilisent `unittest.mock.patch` pour **simuler l'API** sans accès réseau réel — les tests restent rapides et fiables en CI.

Cas couverts : succès complet, timeout réseau, erreur HTTP 500, champ manquant, humidité hors plage, vent négatif, arrondi des valeurs, et résilience quand une ville échoue.

#### `requirements.txt`
Liste des dépendances Python avec versions épinglées (`==`) pour garantir la reproductibilité entre la machine locale, Docker et la CI. Contient toutes les dépendances des 5 étapes du projet dès le début pour éviter les mises à jour en cours de route.

| Paquet | Usage |
|---|---|
| `requests` | Appels HTTP vers Open-Meteo |
| `python-dotenv` | Lecture du fichier `.env` |
| `pymongo` | Connexion et écriture MongoDB (Étape 2) |
| `fastapi` + `uvicorn` | API REST (Étape 4) |
| `pytest` + `pytest-mock` | Tests unitaires |
| `httpx` | Client HTTP utilisé par le `TestClient` de FastAPI |

#### `.env.example`
Modèle de fichier de configuration à **ne jamais committer** sous le nom `.env`. Contient les variables d'environnement sensibles (URI MongoDB, noms de base). Procédure : copier ce fichier en `.env` et remplir les valeurs réelles.

```bash
cp .env.example .env
```

Le `.env` réel est listé dans `.gitignore` pour ne jamais exposer de credentials sur GitHub.

#### `etl/load.py`
Brique **Load** (Étape 2). `get_collection()` ouvre la connexion MongoDB, la valide par un ping et crée un index `(city, fetched_at)`. `load_records()` insère les relevés un par un (une erreur n'arrête pas les autres) et ajoute `inserted_at`, la date d'insertion, distincte de `fetched_at`, la date de collecte.

#### `etl/cities.py`
Gère la liste des villes surveillées, stockée dans la collection MongoDB `cities`. `ensure_default_cities()` crée un index unique sur le nom et insère Paris, New York et Tokyo si la collection est vide. `load_cities()` est appelée par le pipeline à chaque exécution. L'API réutilise ces fonctions, d'où la copie du dossier `etl/` dans `Dockerfile.api`.

#### `main.py`
Point d'entrée du pipeline : lit les villes dans MongoDB, puis enchaîne Extract, Transform et Load. C'est la commande lancée par le conteneur `etl`.

#### `Dockerfile`
Image du script ETL en **multi-stage** : un premier stage installe les dépendances, le second ne garde que le résultat (image plus légère). `requirements.txt` est copié avant le code pour profiter du cache Docker.

#### `docker-compose.yml`
Orchestre trois services :
- `mongo` : base de données, avec le volume `weather-mongo-data` qui conserve les données entre les redémarrages.
- `etl` : le script batch, qui démarre une fois MongoDB `healthy` (`depends_on` + `service_healthy`).
- `api` : l'API FastAPI, accessible sur `http://localhost:8000`.

Dans le réseau Docker, les services se parlent par leur nom : `MONGO_URI=mongodb://mongo:27017` (et non `localhost`).

#### `docker-compose.dev.yml`
MongoDB seul, pour développer en local sans lancer les autres services.

#### `.dockerignore`
Exclut `.venv/`, `tests/`, `.env` et les caches des images Docker.

#### `.gitignore` et `.gitattributes`
`.gitignore` empêche de committer `.env`, `.venv/` et les caches. `.gitattributes` force les fins de ligne LF pour éviter les problèmes dans les conteneurs Linux quand on édite sous Windows.

#### `api/main.py`
API **FastAPI** avec ces endpoints :
- `GET /stats` : statistiques agrégées par ville (nombre de relevés, température moyenne/min/max, humidité et vent moyens, dernier relevé). Le calcul est fait par MongoDB via un pipeline d'agrégation.
- `GET /health` : renvoie 200 si l'API et MongoDB répondent, 503 sinon.
- `GET /cities` : liste les villes surveillées par le pipeline.
- `POST /cities` : ajoute une ville. Il suffit d'envoyer son nom : les coordonnées sont trouvées via l'API de géocodage gratuite d'Open-Meteo. On peut aussi fournir `latitude` et `longitude` pour éviter cette recherche. Réponses : 201 (ajoutée), 404 (ville introuvable), 409 (déjà présente), 422 (données invalides), 502 (géocodage indisponible).
- `DELETE /cities/{name}` : retire une ville de la surveillance (ses relevés déjà enregistrés sont conservés).

Le client MongoDB est créé une seule fois (`lru_cache`) et injecté via `Depends`, ce qui permet de le remplacer par un faux dans les tests. Si MongoDB est injoignable, l'API répond 503 au lieu de planter.

#### `Dockerfile.api`
Image de l'API, lancée par `uvicorn` sur `0.0.0.0:8000` (indispensable pour être joignable depuis le navigateur de l'hôte).

#### `tests/test_api.py`
Tests de l'API avec MongoDB simulé (`dependency_overrides`) : statistiques, santé, ajout / liste / suppression de villes, validation des entrées, doublons, géocodage et pannes (404, 409, 422, 502, 503).

#### `tests/test_cities.py`
Tests du module `etl/cities.py` (création des villes par défaut, absence de doublons, protection de la constante) et du pipeline avec une liste de villes personnalisée.

#### `pytest.ini`
Ajoute la racine du projet au chemin Python (`pythonpath = .`) pour que `pytest` trouve les packages `etl` et `api`.

#### `tests/test_main.py`
2 tests de l'orchestration de `main.py` : les villes lues alimentent l'extraction, les relevés sont transmis à Load, et Load n'est pas appelé quand aucune donnée n'a été extraite.

#### `.github/workflows/ci.yml`
Workflow **GitHub Actions** exécuté à chaque push et pull request sur `main`. Il contient deux jobs (détail dans la section [Intégration continue](#intégration-continue)).

---

## Intégration continue

Le fichier `.github/workflows/ci.yml` définit deux jobs :

| Job | Rôle | Durée typique |
|---|---|---|
| `test` | Installe Python 3.11 et les dépendances, puis lance `pytest` (45 tests, sans réseau ni base de données) | ~30 s |
| `docker` | Construit les images `etl` et `api`, démarre MongoDB et l'API avec Docker Compose, puis vérifie que `/health`, `/stats` et `/cities` répondent (dont l'ajout d'une ville avec coordonnées) | ~1-2 min |

Le job `docker` ne démarre que si `test` a réussi (`needs: test`). Le smoke test n'appelle pas Open-Meteo : il ne dépend donc d'aucun service externe et reste fiable.

Les résultats sont visibles dans l'onglet **Actions** du dépôt GitHub. Le badge en haut du README indique l'état du dernier run sur `main` (remplacer `TON-USER` par ton nom d'utilisateur GitHub).

---

## Utiliser l'API

```powershell
docker compose up -d --build
```

| URL | Contenu |
|---|---|
| http://localhost:8000/docs | Documentation interactive Swagger |
| http://localhost:8000/stats | Statistiques par ville (JSON) |
| http://localhost:8000/cities | Villes surveillées |
| http://localhost:8000/health | État de l'API et de MongoDB |

### Ajouter une ville depuis `/docs`

1. Ouvrir http://localhost:8000/docs
2. Déplier **POST /cities**, cliquer **Try it out**
3. Remplacer le corps par `{"name": "Lyon"}`, puis **Execute**
4. Relancer le pipeline pour collecter sa météo :

```powershell
docker compose run --rm etl
```

Les relevés de la nouvelle ville apparaissent ensuite dans `/stats`. Pour une localité introuvable par son nom, fournir les coordonnées : `{"name": "Mon village", "latitude": 46.2, "longitude": 6.1}`.

---|---|
| http://localhost:8000/docs | Documentation interactive Swagger |
| http://localhost:8000/stats | Statistiques par ville (JSON) |
| http://localhost:8000/health | État de l'API et de MongoDB |

Chaque exécution du pipeline (`docker compose run --rm etl`) ajoute des relevés, que `/stats` agrège.

---

## Installation locale

### Prérequis

- Python 3.11+
- Git

### Étapes

```bash
# 1. Cloner le dépôt
git clone https://github.com/ton-user/weather-etl-pipeline.git
cd weather-etl-pipeline

# 2. Créer et activer l'environnement virtuel
python -m venv .venv
source .venv/bin/activate        # Linux / macOS
# .venv\Scripts\activate         # Windows

# 3. Installer les dépendances
pip install -r requirements.txt

# 4. Copier et configurer les variables d'environnement
cp .env.example .env

# 5. Lancer le script Extract & Transform (appel réseau réel)
python -m etl.extract_transform

# 6. Lancer les tests unitaires (sans réseau)
pytest tests/ -v
```

---

## Installation sous Windows

### Prérequis

| Outil | Installation |
|---|---|
| Python 3.11+ | https://www.python.org/downloads/ (cocher **Add python.exe to PATH**) |
| Git | https://git-scm.com/download/win |
| Docker Desktop | https://www.docker.com/products/docker-desktop/ (backend **WSL 2** activé) |

Vérification dans PowerShell :

```powershell
python --version
git --version
docker --version
docker compose version
```

### Commandes équivalentes (PowerShell)

```powershell
# Environnement virtuel
python -m venv .venv
.venv\Scripts\Activate.ps1

# Si l'activation est bloquée (politique d'exécution) :
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

# Dépendances
pip install -r requirements.txt

# Copier le .env (équivalent de cp)
Copy-Item .env.example .env

# Lancer le pipeline en local
python main.py

# Tests
pytest tests/ -v

# Docker (identique à Linux)
docker compose up --build
docker compose down
```

### Points d'attention

- Si le port 27017 est déjà utilisé (MongoDB installé sur Windows), arrêter ce service ou changer le port exposé dans `docker-compose.yml` (`"27018:27017"`).
- Les fins de ligne sont forcées en LF par `.gitattributes` pour éviter les problèmes dans les conteneurs Linux.
- Pour les commandes sur plusieurs lignes, PowerShell utilise le backtick `` ` `` au lieu de `\`.

---

## Étapes du projet

| # | Domaine | Description | Statut |
|---|---|---|---|
| 1 | Dev | Script Python Extract & Transform via Open-Meteo | ✅ Fait |
| 2 | Data | Configuration MongoDB + brique Load avec pymongo | ✅ Fait |
| 3 | Ops | Dockerfile + docker-compose.yml avec volume persistant | ✅ Fait |
| 4 | Dev Backend | Mini API FastAPI avec endpoint `/stats` | ✅ Fait |
| 5 | Ops / CI-CD | Tests pytest + workflow GitHub Actions | ✅ Fait |
