"""
tests/test_load.py
Tests unitaires pour la brique Load.

On mocke MongoClient pour ne pas dépendre d'une vraie instance MongoDB.
"""

import pytest
from unittest.mock import patch, MagicMock

from etl.load import load_records, get_collection


# ---------------------------------------------------------------------------
# Fixture : enregistrements propres simulant la sortie de transform_weather
# ---------------------------------------------------------------------------
SAMPLE_RECORDS = [
    {
        "city": "Paris",
        "temperature_c": 17.2,
        "humidity_pct": 68,
        "wind_speed_kmh": 22.1,
        "fetched_at": "2024-01-15T12:00:00+00:00",
        "source": "open-meteo",
    },
    {
        "city": "New York",
        "temperature_c": 24.5,
        "humidity_pct": 55,
        "wind_speed_kmh": 11.8,
        "fetched_at": "2024-01-15T12:00:00+00:00",
        "source": "open-meteo",
    },
    {
        "city": "Tokyo",
        "temperature_c": 9.1,
        "humidity_pct": 80,
        "wind_speed_kmh": 5.3,
        "fetched_at": "2024-01-15T12:00:00+00:00",
        "source": "open-meteo",
    },
]


# ---------------------------------------------------------------------------
# Helper : construit un mock MongoClient complet
# ---------------------------------------------------------------------------
def make_mongo_mock():
    mock_client   = MagicMock()
    mock_db       = MagicMock()
    mock_col      = MagicMock()
    mock_result   = MagicMock()
    mock_result.inserted_id = "fake_id_123"

    mock_client.__getitem__.return_value = mock_db
    mock_db.__getitem__.return_value     = mock_col
    mock_col.insert_one.return_value     = mock_result

    return mock_client, mock_col


# ---------------------------------------------------------------------------
# Tests de get_collection
# ---------------------------------------------------------------------------

def test_get_collection_success():
    """get_collection retourne une collection si MongoDB répond au ping."""
    mock_client, mock_col = make_mongo_mock()

    with patch("etl.load.MongoClient", return_value=mock_client):
        col = get_collection()

    mock_client.admin.command.assert_called_once_with("ping")
    assert col is not None


def test_get_collection_connection_failure():
    """get_collection lève ConnectionError si MongoDB est inaccessible."""
    from pymongo.errors import ConnectionFailure

    with patch("etl.load.MongoClient") as mock_cls:
        mock_cls.return_value.admin.command.side_effect = ConnectionFailure("unreachable")
        with pytest.raises(ConnectionError, match="MongoDB"):
            get_collection()


# ---------------------------------------------------------------------------
# Tests de load_records
# ---------------------------------------------------------------------------

def test_load_records_inserts_all(monkeypatch):
    """load_records insère tous les enregistrements et retourne le bon résumé."""
    mock_client, mock_col = make_mongo_mock()

    with patch("etl.load.get_collection", return_value=mock_col):
        summary = load_records(SAMPLE_RECORDS)

    assert summary["inserted"] == 3
    assert summary["errors"]   == 0
    assert summary["total"]    == 3
    assert mock_col.insert_one.call_count == 3


def test_load_records_empty_list():
    """load_records retourne un résumé vide sans appeler MongoDB."""
    with patch("etl.load.get_collection") as mock_get:
        summary = load_records([])

    mock_get.assert_not_called()
    assert summary == {"inserted": 0, "errors": 0, "total": 0}


def test_load_records_partial_failure():
    """load_records continue si une insertion échoue, et compte les erreurs."""
    mock_client, mock_col = make_mongo_mock()

    # La 2e insertion lève une exception générique
    mock_col.insert_one.side_effect = [
        MagicMock(inserted_id="id_1"),
        Exception("Write error"),
        MagicMock(inserted_id="id_3"),
    ]

    with patch("etl.load.get_collection", return_value=mock_col):
        summary = load_records(SAMPLE_RECORDS)

    assert summary["inserted"] == 2
    assert summary["errors"]   == 1
    assert summary["total"]    == 3


def test_load_records_adds_inserted_at():
    """load_records ajoute un champ inserted_at à chaque document."""
    mock_client, mock_col = make_mongo_mock()

    with patch("etl.load.get_collection", return_value=mock_col):
        load_records([SAMPLE_RECORDS[0]])

    call_args = mock_col.insert_one.call_args[0][0]
    assert "inserted_at" in call_args
    # Le document original n'est pas muté
    assert "inserted_at" not in SAMPLE_RECORDS[0]