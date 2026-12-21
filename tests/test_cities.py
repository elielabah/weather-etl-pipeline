"""
tests/test_cities.py
Tests du module etl/cities.py et de l'utilisation d'une liste de villes
personnalisée par extract_and_transform. MongoDB est simulé.
"""

import pytest
from unittest.mock import MagicMock, patch
from pymongo.errors import BulkWriteError, ServerSelectionTimeoutError

from etl.cities import DEFAULT_CITIES, ensure_default_cities, list_cities, load_cities
from etl.extract_transform import extract_and_transform


def test_ensure_default_cities_seeds_empty_collection():
    collection = MagicMock()
    collection.count_documents.return_value = 0

    ensure_default_cities(collection)

    collection.create_index.assert_called_once()
    inserted = collection.insert_many.call_args[0][0]
    assert [c["name"] for c in inserted] == ["Paris", "New York", "Tokyo"]


def test_ensure_default_cities_keeps_existing_cities():
    """Si l'utilisateur a déjà des villes, on n'ajoute rien (même s'il a supprimé Paris)."""
    collection = MagicMock()
    collection.count_documents.return_value = 2

    ensure_default_cities(collection)

    collection.insert_many.assert_not_called()


def test_ensure_default_cities_does_not_mutate_constant():
    """insert_many ajoute '_id' aux dicts reçus : la constante doit rester intacte."""
    collection = MagicMock()
    collection.count_documents.return_value = 0
    collection.insert_many.side_effect = lambda docs, **kw: [d.update(_id="x") for d in docs]

    ensure_default_cities(collection)

    assert all("_id" not in c for c in DEFAULT_CITIES)


def test_ensure_default_cities_tolerates_concurrent_seeding():
    collection = MagicMock()
    collection.count_documents.return_value = 0
    collection.insert_many.side_effect = BulkWriteError({"writeErrors": []})

    ensure_default_cities(collection)   # ne doit pas lever d'exception


def test_list_cities_sorts_by_name_and_hides_id():
    collection = MagicMock()
    collection.find.return_value.sort.return_value = [{"name": "Lyon"}]

    assert list_cities(collection) == [{"name": "Lyon"}]
    collection.find.assert_called_once_with({}, {"_id": 0})


def test_load_cities_returns_list():
    collection = MagicMock()
    collection.count_documents.return_value = 1
    collection.find.return_value.sort.return_value = [{"name": "Lyon", "latitude": 1, "longitude": 2}]
    client = MagicMock()
    client.__getitem__.return_value.__getitem__.return_value = collection

    with patch("etl.cities.MongoClient", return_value=client):
        cities = load_cities()

    assert cities == [{"name": "Lyon", "latitude": 1, "longitude": 2}]


def test_load_cities_raises_connection_error_when_mongo_down():
    collection = MagicMock()
    collection.create_index.side_effect = ServerSelectionTimeoutError("down")
    client = MagicMock()
    client.__getitem__.return_value.__getitem__.return_value = collection

    with patch("etl.cities.MongoClient", return_value=client):
        with pytest.raises(ConnectionError, match="villes"):
            load_cities()


def test_extract_and_transform_uses_given_cities():
    """Le pipeline traite exactement les villes passées en paramètre."""
    fake = MagicMock()
    fake.json.return_value = {"current": {
        "temperature_2m": 10.0, "relative_humidity_2m": 50, "wind_speed_10m": 5.0}}
    fake.raise_for_status.return_value = None
    cities = [{"name": "Lyon", "latitude": 45.75, "longitude": 4.85}]

    with patch("etl.extract_transform.requests.get", return_value=fake) as mock_get:
        results = extract_and_transform(cities)

    assert [r["city"] for r in results] == ["Lyon"]
    assert mock_get.call_args.kwargs["params"]["latitude"] == 45.75
