"""
etl/load.py
Étape 2 — Load

Charge les enregistrements météo transformés dans MongoDB.
La connexion est configurée via les variables d'environnement du fichier .env.
"""

import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient, ASCENDING
from pymongo.errors import ConnectionFailure, DuplicateKeyError

load_dotenv()  # Charge .env si présent, sinon lit les vraies variables d'env (Docker)

MONGO_URI        = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME    = os.getenv("MONGO_DB_NAME", "weather_db")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION", "weather_data")


def get_collection():
    """
    Crée un client MongoDB et retourne la collection cible.

    Vérifie la connexion avec un ping avant de continuer.
    Lève ConnectionError si MongoDB est inaccessible.
    """
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        # Ping pour valider la connexion dès maintenant (pas au premier vrai appel)
        client.admin.command("ping")
        db = client[MONGO_DB_NAME]
        collection = db[MONGO_COLLECTION]

        # Index composé (city + fetched_at) pour des requêtes rapides par ville/date
        # unique=False : on peut avoir plusieurs relevés pour la même ville
        collection.create_index(
            [("city", ASCENDING), ("fetched_at", ASCENDING)],
            name="city_date_idx"
        )

        return collection
    except ConnectionFailure as e:
        raise ConnectionError(
            f"Impossible de joindre MongoDB à {MONGO_URI} : {e}\n"
            "Vérifiez que le conteneur tourne : docker ps | grep weather-mongo"
        )


def load_records(records: list[dict]) -> dict:
    """
    Insère une liste d'enregistrements météo dans MongoDB.

    Retourne un résumé du résultat :
    {
        "inserted": 3,
        "errors": 0,
        "total": 3
    }
    """
    if not records:
        print("  ⚠ Aucun enregistrement à charger.")
        return {"inserted": 0, "errors": 0, "total": 0}

    collection = get_collection()
    inserted = 0
    errors = 0

    for record in records:
        try:
            # On ajoute un timestamp d'insertion séparé du timestamp de collecte
            record_to_insert = {
                **record,
                "inserted_at": datetime.now(timezone.utc).isoformat(),
            }
            result = collection.insert_one(record_to_insert)
            print(f"  ✓ {record['city']} inséré (_id: {result.inserted_id})")
            inserted += 1
        except DuplicateKeyError:
            # Ne devrait pas arriver (pas d'index unique), mais on gère par sécurité
            print(f"  ⚠ Doublon ignoré pour {record.get('city', '?')}")
            errors += 1
        except Exception as e:
            print(f"  ✗ Erreur insertion {record.get('city', '?')} : {e}")
            errors += 1

    return {"inserted": inserted, "errors": errors, "total": len(records)}