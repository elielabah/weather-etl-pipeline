"""
api/main.py
API FastAPI

Données météo :
  GET    /stats            → statistiques agrégées par ville
  GET    /health           → vérifie que l'API et MongoDB répondent

Gestion des villes surveillées par le pipeline ETL :
  GET    /cities           → liste des villes
  POST   /cities           → ajoute une ville (juste son nom, ou nom + coordonnées)
  DELETE /cities/{name}    → supprime une ville

Documentation interactive (Swagger) : http://localhost:8000/docs
"""

import os
from functools import lru_cache

import requests
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError, PyMongoError

from etl.cities import ensure_default_cities, list_cities

load_dotenv()

MONGO_URI               = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME           = os.getenv("MONGO_DB_NAME", "weather_db")
MONGO_COLLECTION        = os.getenv("MONGO_COLLECTION", "weather_data")
MONGO_CITIES_COLLECTION = os.getenv("MONGO_CITIES_COLLECTION", "cities")

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
GEOCODING_TIMEOUT = 10  # secondes


# ---------------------------------------------------------------------------
# Connexion MongoDB
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_client() -> MongoClient:
    """
    Crée UN SEUL client MongoDB réutilisé pour toutes les requêtes
    (lru_cache). Le client se connecte paresseusement : l'API démarre
    même si MongoDB n'est pas encore joignable.
    """
    return MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)


def get_collection() -> Collection:
    """Dépendance FastAPI : collection des relevés météo."""
    return get_client()[MONGO_DB_NAME][MONGO_COLLECTION]


def get_cities_collection() -> Collection:
    """Dépendance FastAPI : collection des villes à surveiller."""
    return get_client()[MONGO_DB_NAME][MONGO_CITIES_COLLECTION]


# ---------------------------------------------------------------------------
# Modèles (documentent et valident le JSON reçu / renvoyé)
# ---------------------------------------------------------------------------

class CityStats(BaseModel):
    city: str
    records_count: int
    avg_temperature_c: float
    min_temperature_c: float
    max_temperature_c: float
    avg_humidity_pct: float
    avg_wind_speed_kmh: float
    last_temperature_c: float
    last_fetched_at: str


class StatsResponse(BaseModel):
    total_records: int
    cities_count: int
    cities: list[CityStats]


class CityIn(BaseModel):
    """
    Ville à ajouter. Deux façons de l'utiliser :
    - juste le nom : les coordonnées sont trouvées automatiquement ;
    - nom + latitude + longitude : aucune recherche, on utilise vos valeurs.
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [
                {"name": "Lyon"},
                {"name": "Mon village", "latitude": 46.2, "longitude": 6.1},
            ]
        },
    )

    name: str = Field(min_length=1, max_length=100)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def coordinates_come_together(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude et longitude vont ensemble : fournissez les deux ou aucune.")
        return self


class CityOut(BaseModel):
    name: str
    latitude: float
    longitude: float
    country: str | None = None


# ---------------------------------------------------------------------------
# Géocodage : nom de ville → coordonnées (API gratuite Open-Meteo, sans clé)
# ---------------------------------------------------------------------------

def geocode_city(name: str) -> dict:
    """Trouve les coordonnées d'une ville. Lève 404 si inconnue, 502 si le service est HS."""
    try:
        response = requests.get(
            GEOCODING_URL,
            params={"name": name, "count": 1, "language": "fr", "format": "json"},
            timeout=GEOCODING_TIMEOUT,
        )
        response.raise_for_status()
    except requests.RequestException as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Service de géocodage indisponible : {e}",
        )

    # Quand rien ne correspond, l'API omet simplement la clé "results"
    results = response.json().get("results") or []
    if not results:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ville introuvable : {name!r}. Vérifiez l'orthographe ou fournissez latitude et longitude.",
        )

    best = results[0]
    return {
        "name": best["name"],
        "latitude": best["latitude"],
        "longitude": best["longitude"],
        "country": best.get("country"),
    }


# ---------------------------------------------------------------------------
# Pipeline d'agrégation MongoDB : une ligne de stats par ville
# ---------------------------------------------------------------------------

STATS_PIPELINE = [
    # Tri chronologique (fetched_at est en ISO 8601 UTC : l'ordre texte = ordre temps)
    {"$sort": {"fetched_at": 1}},
    {
        "$group": {
            "_id": "$city",
            "count": {"$sum": 1},
            "avg_temperature_c": {"$avg": "$temperature_c"},
            "min_temperature_c": {"$min": "$temperature_c"},
            "max_temperature_c": {"$max": "$temperature_c"},
            "avg_humidity_pct": {"$avg": "$humidity_pct"},
            "avg_wind_speed_kmh": {"$avg": "$wind_speed_kmh"},
            # $last = dernier document du groupe, donc le relevé le plus récent
            "last_temperature_c": {"$last": "$temperature_c"},
            "last_fetched_at": {"$last": "$fetched_at"},
        }
    },
    {"$sort": {"_id": 1}},
]


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Weather ETL API",
    description=(
        "Statistiques météo lues depuis MongoDB, et gestion des villes "
        "surveillées par le pipeline ETL."
    ),
    version="1.1.0",
)


def mongo_unavailable(error: Exception) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=f"MongoDB indisponible : {error}",
    )


@app.get("/health", tags=["monitoring"])
def health(collection: Collection = Depends(get_collection)):
    """Retourne 200 si l'API ET MongoDB répondent, 503 sinon."""
    try:
        collection.database.client.admin.command("ping")
    except PyMongoError as e:
        raise mongo_unavailable(e)
    return {"status": "ok"}


@app.get("/stats", response_model=StatsResponse, tags=["météo"])
def get_stats(collection: Collection = Depends(get_collection)):
    """Statistiques agrégées par ville : moyennes, min/max et dernier relevé."""
    try:
        rows = list(collection.aggregate(STATS_PIPELINE))
    except PyMongoError as e:
        raise mongo_unavailable(e)

    cities = [
        CityStats(
            city=row["_id"],
            records_count=row["count"],
            avg_temperature_c=round(row["avg_temperature_c"], 1),
            min_temperature_c=row["min_temperature_c"],
            max_temperature_c=row["max_temperature_c"],
            avg_humidity_pct=round(row["avg_humidity_pct"], 1),
            avg_wind_speed_kmh=round(row["avg_wind_speed_kmh"], 1),
            last_temperature_c=row["last_temperature_c"],
            last_fetched_at=row["last_fetched_at"],
        )
        for row in rows
    ]

    return StatsResponse(
        total_records=sum(c.records_count for c in cities),
        cities_count=len(cities),
        cities=cities,
    )


@app.get("/cities", response_model=list[CityOut], tags=["villes"])
def get_cities(collection: Collection = Depends(get_cities_collection)):
    """Liste les villes surveillées par le pipeline."""
    try:
        ensure_default_cities(collection)
        return list_cities(collection)
    except PyMongoError as e:
        raise mongo_unavailable(e)


@app.post("/cities", response_model=CityOut, status_code=status.HTTP_201_CREATED, tags=["villes"])
def add_city(city: CityIn, collection: Collection = Depends(get_cities_collection)):
    """
    Ajoute une ville à surveiller. Elle sera incluse dès la prochaine
    exécution du pipeline (`docker compose run --rm etl`).

    Envoyez juste `{"name": "Lyon"}` : les coordonnées sont trouvées
    automatiquement. Ou fournissez aussi `latitude` et `longitude`.
    """
    if city.latitude is None:
        data = geocode_city(city.name)
    else:
        data = {
            "name": city.name,
            "latitude": city.latitude,
            "longitude": city.longitude,
            "country": None,
        }

    try:
        # D'abord les villes par défaut, pour ne pas les perdre sur une base vierge
        ensure_default_cities(collection)
        # dict(data) : insert_one ajoute "_id" au dict qu'on lui donne
        collection.insert_one(dict(data))
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"La ville {data['name']!r} existe déjà.",
        )
    except PyMongoError as e:
        raise mongo_unavailable(e)

    return CityOut(**data)


@app.delete("/cities/{name}", status_code=status.HTTP_204_NO_CONTENT, tags=["villes"])
def delete_city(name: str, collection: Collection = Depends(get_cities_collection)):
    """
    Retire une ville de la surveillance (nom exact, ex. `Lyon`).
    Ses relevés déjà enregistrés restent dans la base.
    """
    try:
        result = collection.delete_one({"name": name})
    except PyMongoError as e:
        raise mongo_unavailable(e)

    if result.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ville introuvable : {name!r}.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
