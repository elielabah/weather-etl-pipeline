"""
tests/test_extract_transform.py
Tests unitaires pour l'étape Extract & Transform.

On mocke requests.get pour ne pas dépendre du réseau.
"""

import pytest
import math
from unittest.mock import patch, MagicMock

from etl.extract_transform import (
    fetch_weather,
    transform_weather,
    extract_and_transform,
    CITIES,
)


# ---------------------------------------------------------------------------
# Fixture : réponse API simulée pour Paris
# ---------------------------------------------------------------------------
MOCK_API_RESPONSE = {
    "current": {
        "temperature_2m": 18.5,
        "relative_humidity_2m": 72,
        "wind_speed_10m": 14.3,
    }
}


# ---------------------------------------------------------------------------
# Tests de fetch_weather
# ---------------------------------------------------------------------------

def test_fetch_weather_success():
    """fetch_weather retourne le JSON de l'API en cas de succès."""
    mock_response = MagicMock()
    mock_response.json.return_value = MOCK_API_RESPONSE
    mock_response.raise_for_status.return_value = None

    with patch("etl.extract_transform.requests.get", return_value=mock_response):
        result = fetch_weather("Paris", 48.8566, 2.3522)

    assert result == MOCK_API_RESPONSE


def test_fetch_weather_timeout():
    """fetch_weather lève TimeoutError si l'API ne répond pas."""
    import requests as req_lib

    with patch("etl.extract_transform.requests.get",
               side_effect=req_lib.exceptions.Timeout):
        with pytest.raises(TimeoutError, match="Paris"):
            fetch_weather("Paris", 48.8566, 2.3522)


def test_fetch_weather_http_error():
    """fetch_weather lève ConnectionError sur une réponse HTTP 4xx/5xx."""
    import requests as req_lib

    mock_response = MagicMock()
    mock_response.status_code = 500
    mock_response.text = "Internal Server Error"
    http_error = req_lib.exceptions.HTTPError(response=mock_response)

    with patch("etl.extract_transform.requests.get") as mock_get:
        mock_get.return_value.raise_for_status.side_effect = http_error
        with pytest.raises(ConnectionError, match="Paris"):
            fetch_weather("Paris", 48.8566, 2.3522)


# ---------------------------------------------------------------------------
# Tests de transform_weather
# ---------------------------------------------------------------------------

def test_transform_weather_happy_path():
    """transform_weather produit un dict propre et bien typé."""
    result = transform_weather("Paris", MOCK_API_RESPONSE)

    assert result["city"] == "Paris"
    assert result["temperature_c"] == 18.5
    assert result["humidity_pct"] == 72
    assert result["wind_speed_kmh"] == 14.3
    assert result["source"] == "open-meteo"
    assert "fetched_at" in result  # Timestamp présent


def test_transform_weather_rounds_values():
    """transform_weather arrondit à 1 décimale."""
    raw = {"current": {"temperature_2m": 18.567, "relative_humidity_2m": 72, "wind_speed_10m": 14.349}}
    result = transform_weather("Paris", raw)

    assert result["temperature_c"] == 18.6
    assert result["wind_speed_kmh"] == 14.3


def test_transform_weather_missing_field():
    """transform_weather lève ValueError si un champ est absent."""
    bad_raw = {"current": {"temperature_2m": 18.5}}  # Manque humidité et vent

    with pytest.raises(ValueError, match="Paris"):
        transform_weather("Paris", bad_raw)


def test_transform_weather_invalid_humidity():
    """transform_weather lève ValueError si l'humidité est hors plage [0, 100]."""
    raw = {"current": {"temperature_2m": 18.5, "relative_humidity_2m": 150, "wind_speed_10m": 10.0}}

    with pytest.raises(ValueError, match="Humidité"):
        transform_weather("Paris", raw)


def test_transform_weather_negative_wind():
    """transform_weather lève ValueError si la vitesse du vent est négative."""
    raw = {"current": {"temperature_2m": 18.5, "relative_humidity_2m": 72, "wind_speed_10m": -5.0}}

    with pytest.raises(ValueError, match="vent"):
        transform_weather("Paris", raw)


@pytest.mark.parametrize("raw", [
    {"current": {"temperature_2m": True, "relative_humidity_2m": 72, "wind_speed_10m": 10.0}},
    {"current": {"temperature_2m": math.nan, "relative_humidity_2m": 72, "wind_speed_10m": 10.0}},
])
def test_transform_weather_invalid_temperature(raw):
    """transform_weather rejette les valeurs booléennes et non finies."""
    with pytest.raises(ValueError, match="Température"):
        transform_weather("Paris", raw)


# ---------------------------------------------------------------------------
# Tests de extract_and_transform (intégration légère)
# ---------------------------------------------------------------------------

def test_extract_and_transform_returns_all_cities():
    """extract_and_transform retourne 3 enregistrements si tout va bien."""
    mock_response = MagicMock()
    mock_response.json.return_value = MOCK_API_RESPONSE
    mock_response.raise_for_status.return_value = None

    with patch("etl.extract_transform.requests.get", return_value=mock_response):
        results = extract_and_transform()

    assert len(results) == 3
    cities_returned = {r["city"] for r in results}
    assert cities_returned == set(CITIES.keys())


def test_extract_and_transform_continues_on_error():
    """extract_and_transform continue si une ville échoue, retourne les autres."""
    import requests as req_lib

    call_count = 0
    def side_effect(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:  # Première ville : erreur réseau
            raise req_lib.exceptions.Timeout
        mock = MagicMock()
        mock.json.return_value = MOCK_API_RESPONSE
        mock.raise_for_status.return_value = None
        return mock

    with patch("etl.extract_transform.requests.get", side_effect=side_effect):
        results = extract_and_transform()

    assert len(results) == 2  # 2 villes réussies sur 3