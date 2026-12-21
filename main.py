"""
main.py
Point d'entrée du pipeline ETL complet.

Lit la liste des villes dans MongoDB (gérée via l'API : POST /cities),
puis lance les 3 étapes en séquence : Extract → Transform → Load.
C'est ce fichier qui est exécuté par Docker.
"""

from etl.cities import load_cities
from etl.extract_transform import extract_and_transform
from etl.load import load_records


def run_pipeline():
    print("=" * 50)
    print("  ETL Météo — Pipeline complet")
    print("=" * 50)

    # --- Villes à traiter ---
    cities = load_cities()
    print(f"\nVilles à traiter : {', '.join(c['name'] for c in cities)}")

    # --- Extract & Transform ---
    print("\n[1/2] Extract & Transform...")
    records = extract_and_transform(cities)

    if not records:
        print("\n✗ Aucune donnée récupérée. Pipeline arrêtée.")
        return

    # --- Load ---
    print(f"\n[2/2] Load → MongoDB ({len(records)} enregistrements)...")
    summary = load_records(records)

    # --- Résumé ---
    print("\n" + "=" * 50)
    print(f"  ✓ Pipeline terminée")
    print(f"  Insérés : {summary['inserted']} / {summary['total']}")
    if summary["errors"]:
        print(f"  Erreurs  : {summary['errors']}")
    print("=" * 50)


if __name__ == "__main__":
    run_pipeline()
