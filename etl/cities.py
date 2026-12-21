"""
etl/cities.py
Gestion des villes à surveiller, stockées dans MongoDB (collection "cities").

Partagé par l'ETL (qui lit la liste à chaque exécution) et par l'API
(qui permet d'ajouter / supprimer des villes depuis la page /docs).
"""

import os

from dotenv import load_dotenv
from pymongo import ASCENDING, MongoClient
from pymongo.collection import Collection
from pymongo.errors import BulkWriteError, PyMongoError

load_dotenv()

MONGO_URI               = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME           = os.getenv("MONGO_DB_NAME", "weather_db")
MONGO_CITIES_COLLECTION = os.getenv("MONGO_CITIES_COLLECTION", "cities")

# Villes insérées automatiquement quand la collection est vide
DEFAULT_CITIES = [
    {"name": "Paris",    "latitude": 48.8566, "longitude": 2.3522},
    {"name": "New York", "latitude": 40.7128, "longitude": -74.0060},
    {"name": "Tokyo",    "latitude": 35.6895, "longitude": 139.6917},
]


def ensure_default_cities(collection: Collection) -> None:
    """
    Garantit que la collection existe, avec un index unique sur "name",
    et la remplit avec les villes par défaut si elle est vide.

    Appelée avant toute lecture ou ajout : ajouter "Lyon" sur une base vierge
    ne fait donc pas disparaître Paris, New York et Tokyo.
    """
    # L'index unique empêche les doublons, même si l'API et l'ETL
    # démarrent exactement en même temps.
    collection.create_index([("name", ASCENDING)], unique=True, name="city_name_unique")

    if collection.count_documents({}, limit=1) == 0:
        try:
            # dict(c) : insert_many ajoute "_id" au dict, on protège la constante
            collection.insert_many([dict(c) for c in DEFAULT_CITIES], ordered=False)
        except BulkWriteError:
            # Un autre processus vient d'insérer les mêmes villes : tout va bien
            pass


def list_cities(collection: Collection) -> list[dict]:
    """Retourne toutes les villes (name, latitude, longitude, country), triées par nom."""
    return list(collection.find({}, {"_id": 0}).sort("name", ASCENDING))


def load_cities() -> list[dict]:
    """
    Utilisée par l'ETL : se connecte à MongoDB et retourne la liste
    des villes à traiter (en créant les villes par défaut si besoin).
    """
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        collection = client[MONGO_DB_NAME][MONGO_CITIES_COLLECTION]
        ensure_default_cities(collection)
        return list_cities(collection)
    except PyMongoError as e:
        raise ConnectionError(
            f"Impossible de lire les villes dans MongoDB ({MONGO_URI}) : {e}"
        )
