"""
api/main.py
Étape 4 — API FastAPI

Expose les données météo stockées dans MongoDB :
  GET /stats   → statistiques agrégées par ville
  GET /health  → vérifie que l'API et MongoDB répondent

Documentation interactive (Swagger) : http://localhost:8000/docs
"""

import os
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import PyMongoError

load_dotenv()

MONGO_URI        = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME    = os.getenv("MONGO_DB_NAME", "weather_db")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION", "weather_data")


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
    """
    Dépendance FastAPI : fournit la collection cible.
    Les tests la remplacent par un faux (dependency_overrides).
    """
    return get_client()[MONGO_DB_NAME][MONGO_COLLECTION]


# ---------------------------------------------------------------------------
# Modèles de réponse (documentent et valident le JSON renvoyé)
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
    description="Statistiques météo (Paris, New York, Tokyo) lues depuis MongoDB.",
    version="1.0.0",
)


@app.get("/health", tags=["monitoring"])
def health(collection: Collection = Depends(get_collection)):
    """Retourne 200 si l'API ET MongoDB répondent, 503 sinon."""
    try:
        collection.database.client.admin.command("ping")
    except PyMongoError as e:
        raise HTTPException(status_code=503, detail=f"MongoDB indisponible : {e}")
    return {"status": "ok"}


@app.get("/stats", response_model=StatsResponse, tags=["météo"])
def get_stats(collection: Collection = Depends(get_collection)):
    """Statistiques agrégées par ville : moyennes, min/max et dernier relevé."""
    try:
        rows = list(collection.aggregate(STATS_PIPELINE))
    except PyMongoError as e:
        raise HTTPException(status_code=503, detail=f"MongoDB indisponible : {e}")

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
