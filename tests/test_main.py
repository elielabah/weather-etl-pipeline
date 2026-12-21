"""
tests/test_main.py
Teste l'orchestration du pipeline (main.py) : villes, puis E+T, puis L.
Tout est simulé : aucun réseau ni MongoDB nécessaire.
"""

from unittest.mock import patch

import main

CITIES = [{"name": "Paris", "latitude": 48.8, "longitude": 2.3}]


def test_run_pipeline_loads_extracted_records():
    """Les villes lues alimentent l'extraction, puis les relevés vont à Load."""
    records = [{"city": "Paris"}]
    summary = {"inserted": 1, "errors": 0, "total": 1}

    with patch("main.load_cities", return_value=CITIES), \
         patch("main.extract_and_transform", return_value=records) as mock_extract, \
         patch("main.load_records", return_value=summary) as mock_load:
        main.run_pipeline()

    mock_extract.assert_called_once_with(CITIES)
    mock_load.assert_called_once_with(records)


def test_run_pipeline_skips_load_when_no_data():
    """Sans donnée extraite, Load n'est jamais appelé (pas d'écriture inutile)."""
    with patch("main.load_cities", return_value=CITIES), \
         patch("main.extract_and_transform", return_value=[]), \
         patch("main.load_records") as mock_load:
        main.run_pipeline()

    mock_load.assert_not_called()
