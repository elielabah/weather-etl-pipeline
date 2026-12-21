"""
main.py
Point d'entrée du pipeline ETL complet.

Lance les 3 étapes en séquence : Extract → Transform → Load
C'est ce fichier qui sera exécuté par Docker à l'Étape 3.
"""

from etl.extract_transform import extract_and_transform
from etl.load import load_records


def run_pipeline():
    print("=" * 50)
    print("  ETL Météo — Pipeline complet")
    print("=" * 50)

    # --- Extract & Transform ---
    print("\n[1/2] Extract & Transform...")
    records = extract_and_transform()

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