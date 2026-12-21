"""
tests/test_api.py
Tests de l'API FastAPI. MongoDB est remplacé par un faux (MagicMock)
via dependency_overrides : aucun serveur nécessaire.
"""

import pytest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient
from pymongo.errors import ServerSelectionTimeoutError

from api.main import app, get_collection


@pytest.fixture(autouse=True)
def reset_overrides():
    """Nettoie les overrides après chaque test pour éviter les fuites."""
    yield
    app.dependency_overrides.clear()


def client_with(collection) -> TestClient:
    app.dependency_overrides[get_collection] = lambda: collection
    return TestClient(app)


# Lignes telles que MongoDB les renverrait après l'agrégation
AGG_ROWS = [
    {
        "_id": "New York", "count": 2,
        "avg_temperature_c": 22.04, "min_temperature_c": 20.0, "max_temperature_c": 24.5,
        "avg_humidity_pct": 55.25, "avg_wind_speed_kmh": 11.84,
        "last_temperature_c": 24.5, "last_fetched_at": "2026-12-18T12:00:00+00:00",
    },
    {
        "_id": "Paris", "count": 1,
        "avg_temperature_c": 17.2, "min_temperature_c": 17.2, "max_temperature_c": 17.2,
        "avg_humidity_pct": 68.0, "avg_wind_speed_kmh": 22.1,
        "last_temperature_c": 17.2, "last_fetched_at": "2026-12-18T12:00:00+00:00",
    },
]


def test_stats_returns_aggregated_data():
    collection = MagicMock()
    collection.aggregate.return_value = AGG_ROWS

    response = client_with(collection).get("/stats")

    assert response.status_code == 200
    body = response.json()
    assert body["total_records"] == 3
    assert body["cities_count"] == 2
    assert body["cities"][0]["city"] == "New York"
    assert body["cities"][0]["avg_temperature_c"] == 22.0   # arrondi à 1 décimale
    assert body["cities"][0]["avg_humidity_pct"] == 55.2


def test_stats_empty_database():
    collection = MagicMock()
    collection.aggregate.return_value = []

    response = client_with(collection).get("/stats")

    assert response.status_code == 200
    assert response.json() == {"total_records": 0, "cities_count": 0, "cities": []}


def test_stats_returns_503_when_mongo_down():
    collection = MagicMock()
    collection.aggregate.side_effect = ServerSelectionTimeoutError("down")

    response = client_with(collection).get("/stats")

    assert response.status_code == 503
    assert "MongoDB" in response.json()["detail"]


def test_health_ok():
    response = client_with(MagicMock()).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_returns_503_when_mongo_down():
    collection = MagicMock()
    collection.database.client.admin.command.side_effect = ServerSelectionTimeoutError("down")

    response = client_with(collection).get("/health")

    assert response.status_code == 503
