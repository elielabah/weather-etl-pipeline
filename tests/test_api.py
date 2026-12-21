"""
tests/test_api.py
Tests de l'API FastAPI. MongoDB est remplacé par un faux (MagicMock)
via dependency_overrides : aucun serveur nécessaire.
"""

import pytest
from unittest.mock import MagicMock, patch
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


# ===========================================================================
# Gestion des villes : GET / POST / DELETE /cities
# ===========================================================================

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from api.main import geocode_city, get_cities_collection

LYON = {"name": "Lyon", "latitude": 45.74846, "longitude": 4.84671, "country": "France"}


def cities_client(collection) -> TestClient:
    app.dependency_overrides[get_cities_collection] = lambda: collection
    return TestClient(app)


def test_list_cities():
    collection = MagicMock()
    collection.find.return_value.sort.return_value = [
        {"name": "Paris", "latitude": 48.8566, "longitude": 2.3522},
    ]

    response = cities_client(collection).get("/cities")

    assert response.status_code == 200
    assert response.json() == [
        {"name": "Paris", "latitude": 48.8566, "longitude": 2.3522, "country": None}
    ]


def test_add_city_by_name_uses_geocoding():
    collection = MagicMock()

    with patch("api.main.geocode_city", return_value=dict(LYON)) as mock_geo:
        response = cities_client(collection).post("/cities", json={"name": "lyon"})

    assert response.status_code == 201
    assert response.json()["name"] == "Lyon"
    mock_geo.assert_called_once_with("lyon")
    inserted = collection.insert_one.call_args[0][0]
    assert inserted["name"] == "Lyon"
    assert inserted["latitude"] == 45.74846


def test_add_city_with_coordinates_skips_geocoding():
    collection = MagicMock()
    payload = {"name": "  Mon village  ", "latitude": 46.2, "longitude": 6.1}

    with patch("api.main.geocode_city") as mock_geo:
        response = cities_client(collection).post("/cities", json=payload)

    assert response.status_code == 201
    assert response.json()["name"] == "Mon village"   # espaces retirés
    mock_geo.assert_not_called()


def test_add_city_requires_both_coordinates():
    response = cities_client(MagicMock()).post(
        "/cities", json={"name": "X", "latitude": 46.2}
    )
    assert response.status_code == 422


def test_add_city_rejects_invalid_latitude():
    response = cities_client(MagicMock()).post(
        "/cities", json={"name": "X", "latitude": 200, "longitude": 0}
    )
    assert response.status_code == 422


def test_add_city_rejects_blank_name():
    response = cities_client(MagicMock()).post("/cities", json={"name": "   "})
    assert response.status_code == 422


def test_add_city_duplicate_returns_409():
    collection = MagicMock()
    collection.insert_one.side_effect = DuplicateKeyError("dup")

    with patch("api.main.geocode_city", return_value=dict(LYON)):
        response = cities_client(collection).post("/cities", json={"name": "Lyon"})

    assert response.status_code == 409


def test_add_city_unknown_city_propagates_404():
    with patch("api.main.geocode_city",
               side_effect=HTTPException(status_code=404, detail="introuvable")):
        response = cities_client(MagicMock()).post("/cities", json={"name": "Zzzzzz"})

    assert response.status_code == 404


def test_add_city_returns_503_when_mongo_down():
    collection = MagicMock()
    collection.insert_one.side_effect = ServerSelectionTimeoutError("down")

    with patch("api.main.geocode_city", return_value=dict(LYON)):
        response = cities_client(collection).post("/cities", json={"name": "Lyon"})

    assert response.status_code == 503


def test_delete_city_ok():
    collection = MagicMock()
    collection.delete_one.return_value.deleted_count = 1

    response = cities_client(collection).delete("/cities/Lyon")

    assert response.status_code == 204
    collection.delete_one.assert_called_once_with({"name": "Lyon"})


def test_delete_city_not_found():
    collection = MagicMock()
    collection.delete_one.return_value.deleted_count = 0

    response = cities_client(collection).delete("/cities/Atlantis")

    assert response.status_code == 404


# --- geocode_city (appel HTTP simulé) --------------------------------------

def test_geocode_city_parses_first_result():
    fake = MagicMock()
    fake.json.return_value = {"results": [
        {"name": "Lyon", "latitude": 45.74846, "longitude": 4.84671, "country": "France"},
        {"name": "Lyon", "latitude": 0.0, "longitude": 0.0, "country": "Autre"},
    ]}

    with patch("api.main.requests.get", return_value=fake):
        result = geocode_city("lyon")

    assert result == LYON


def test_geocode_city_unknown_returns_404():
    fake = MagicMock()
    fake.json.return_value = {}   # l'API omet "results" quand rien ne correspond

    with patch("api.main.requests.get", return_value=fake):
        with pytest.raises(HTTPException) as exc:
            geocode_city("zzzzzz")

    assert exc.value.status_code == 404


def test_geocode_city_service_down_returns_502():
    import requests as req_lib

    with patch("api.main.requests.get", side_effect=req_lib.exceptions.Timeout):
        with pytest.raises(HTTPException) as exc:
            geocode_city("Lyon")

    assert exc.value.status_code == 502
