"""
etl/extract_transform.py
Étape 1 — Extract & Transform

Récupère la météo actuelle de 3 villes via l'API Open-Meteo (gratuite, sans clé)
et retourne un dictionnaire propre et normalisé.
"""

import requests
from datetime import datetime, timezone
import math


# ---------------------------------------------------------------------------
# Configuration des villes cibles
# Coordonnées GPS issues de la doc Open-Meteo (WMO standard)
# ---------------------------------------------------------------------------
CITIES = {
    "Paris": {"latitude": 48.8566, "longitude": 2.3522},
    "New York": {"latitude": 40.7128, "longitude": -74.0060},
    "Tokyo": {"latitude": 35.6895, "longitude": 139.6917},
}

# Variables météo demandées à l'API
# Référence : https://open-meteo.com/en/docs
WEATHER_VARIABLES = [
    "temperature_2m",        # Température à 2 m du sol (°C)
    "relative_humidity_2m",  # Humidité relative (%)
    "wind_speed_10m",        # Vitesse du vent à 10 m (km/h)
]

BASE_URL = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT = 10  # secondes


# ---------------------------------------------------------------------------
# Fonctions
# ---------------------------------------------------------------------------

def fetch_weather(city: str, lat: float, lon: float) -> dict:
    """
    Appelle l'API Open-Meteo pour une ville donnée.

    Retourne le JSON brut de l'API ou lève une exception explicite.
    """
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": ",".join(WEATHER_VARIABLES),
        "wind_speed_unit": "kmh",
        "timezone": "auto",  # Détecte le fuseau horaire local de la ville
    }

    try:
        response = requests.get(BASE_URL, params=params, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()  # Lève une HTTPError si code 4xx/5xx
        return response.json()
    except requests.exceptions.Timeout:
        raise TimeoutError(f"[{city}] L'API Open-Meteo n'a pas répondu en {REQUEST_TIMEOUT}s.")
    except requests.exceptions.HTTPError as e:
        raise ConnectionError(f"[{city}] Erreur HTTP : {e.response.status_code} — {e.response.text}")
    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"[{city}] Erreur réseau : {e}")


def transform_weather(city: str, raw_data: dict) -> dict:
    """
    Transforme la réponse brute de l'API en dictionnaire normalisé.

    Valide la présence des champs attendus et applique un typage strict.
    Retourne un dict prêt à être inséré en base de données.
    """
    try:
        current = raw_data["current"]

        temperature = current["temperature_2m"]
        humidity = current["relative_humidity_2m"]
        wind_speed = current["wind_speed_10m"]

        # Validation : les valeurs doivent être des nombres dans des plages réalistes
        if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not math.isfinite(temperature):
            raise ValueError(f"[{city}] Température invalide : {temperature!r}")
        if isinstance(humidity, bool) or not isinstance(humidity, (int, float)) or not math.isfinite(humidity) or not (0 <= humidity <= 100):
            raise ValueError(f"[{city}] Humidité invalide : {humidity!r}")
        if isinstance(wind_speed, bool) or not isinstance(wind_speed, (int, float)) or not math.isfinite(wind_speed) or wind_speed < 0:
            raise ValueError(f"[{city}] Vitesse du vent invalide : {wind_speed!r}")

        return {
            "city": city,
            "temperature_c": round(float(temperature), 1),
            "humidity_pct": int(humidity),
            "wind_speed_kmh": round(float(wind_speed), 1),
            "fetched_at": datetime.now(timezone.utc).isoformat(),  # Timestamp UTC ISO 8601
            "source": "open-meteo",
        }

    except KeyError as e:
        raise ValueError(f"[{city}] Champ manquant dans la réponse API : {e}")


def extract_and_transform() -> list[dict]:
    """
    Point d'entrée principal de l'étape E+T.

    Itère sur les 3 villes, appelle l'API, transforme les données,
    et retourne une liste de dictionnaires propres.

    Les erreurs par ville sont logguées sans interrompre les autres.
    """
    results = []

    for city, coords in CITIES.items():
        try:
            print(f"  → Extraction pour {city}...")
            raw = fetch_weather(city, coords["latitude"], coords["longitude"])
            clean = transform_weather(city, raw)
            results.append(clean)
            print(f"    ✓ {city} : {clean['temperature_c']}°C, "
                  f"{clean['humidity_pct']}% humidité, "
                  f"{clean['wind_speed_kmh']} km/h")
        except (TimeoutError, ConnectionError, ValueError) as e:
            # On logue l'erreur mais on continue les autres villes
            print(f"    ✗ Erreur pour {city} : {e}")

    return results


# ---------------------------------------------------------------------------
# Exécution directe (test rapide en ligne de commande)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=== ETL Météo — Étape 1 : Extract & Transform ===\n")
    data = extract_and_transform()

    print(f"\n=== Résultat : {len(data)}/3 villes récupérées ===")
    for record in data:
        print(record)