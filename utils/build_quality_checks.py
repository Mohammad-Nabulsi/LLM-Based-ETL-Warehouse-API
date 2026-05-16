from __future__ import annotations

from ._core import *

def build_quality_checks(
    sources: Dict[str, pd.DataFrame],
    warehouse: Dict[str, pd.DataFrame],
    run_timestamp: str,
) -> pd.DataFrame:
    """
    Generate ETL data-quality checks from source and warehouse data.

    Args:
        sources: Cleaned source tables.
        warehouse: Built warehouse tables before/after load.
        run_timestamp: UTC timestamp string attached to each check row.

    Returns:
        pandas.DataFrame: Row-wise quality check results with status and counts.

    Raises:
        None explicitly.

    How it works:
        Computes reconciliation, uniqueness, FK completeness, and business-rule
        checks; records each as PASS/FAIL with details and failed counts.
    """
    logging.info("Running data quality checks")
    rows: List[Dict[str, object]] = []

    def add(check_name: str, failed_count: int, details: str = "") -> None:
        rows.append({
            "run_timestamp": run_timestamp,
            "check_name": check_name,
            "status": "PASS" if failed_count == 0 else "FAIL",
            "failed_count": int(failed_count),
            "details": details,
        })

    row_count_pairs = [
        ("source rental rows vs fact_rental rows", len(sources["rental"]), len(warehouse["fact_rental"])),
        ("source payment rows vs fact_payment rows", len(sources["payment"]), len(warehouse["fact_payment"])),
        ("source customer rows vs dim_customer rows", len(sources["customer"]), len(warehouse["dim_customer"])),
        ("source staff rows vs dim_staff rows", len(sources["staff"]), len(warehouse["dim_staff"])),
        ("source store rows vs dim_store rows", len(sources["store"]), len(warehouse["dim_store"])),
        ("source film rows vs dim_film rows", len(sources["film"]), len(warehouse["dim_film"])),
        ("source actor rows vs dim_actor rows", len(sources["actor"]), len(warehouse["dim_actor"])),
        ("source category rows vs dim_category rows", len(sources["category"]), len(warehouse["dim_category"])),
        ("source language rows vs dim_language rows", len(sources["language"]), len(warehouse["dim_language"])),
    ]
    for name, source_count, target_count in row_count_pairs:
        add(name, 0 if source_count == target_count else abs(source_count - target_count), f"source={source_count}, target={target_count}")

    surrogate_keys = {
        "dim_customer": "customer_key",
        "dim_staff": "staff_key",
        "dim_store": "store_key",
        "dim_film": "film_key",
        "dim_actor": "actor_key",
        "dim_category": "category_key",
        "dim_language": "language_key",
        "fact_rental": "rental_fact_key",
        "fact_payment": "payment_fact_key",
        "fact_inventory_snapshot": "inventory_snapshot_key",
    }
    for table, key in surrogate_keys.items():
        duplicate_count = warehouse[table][key].duplicated().sum()
        add(f"duplicate surrogate keys in {table}.{key}", duplicate_count)

    fk_checks = {
        "fact_rental customer_key missing": warehouse["fact_rental"]["customer_key"].isna().sum(),
        "fact_rental staff_key missing": warehouse["fact_rental"]["staff_key"].isna().sum(),
        "fact_rental store_key missing": warehouse["fact_rental"]["store_key"].isna().sum(),
        "fact_rental film_key missing": warehouse["fact_rental"]["film_key"].isna().sum(),
        "fact_rental rental_date_key missing": warehouse["fact_rental"]["rental_date_key"].isna().sum(),
        "fact_payment customer_key missing": warehouse["fact_payment"]["customer_key"].isna().sum(),
        "fact_payment staff_key missing": warehouse["fact_payment"]["staff_key"].isna().sum(),
        "fact_payment payment_date_key missing": warehouse["fact_payment"]["payment_date_key"].isna().sum(),
        "bridge_film_actor film_key missing": warehouse["bridge_film_actor"]["film_key"].isna().sum(),
        "bridge_film_actor actor_key missing": warehouse["bridge_film_actor"]["actor_key"].isna().sum(),
        "bridge_film_category film_key missing": warehouse["bridge_film_category"]["film_key"].isna().sum(),
        "bridge_film_category category_key missing": warehouse["bridge_film_category"]["category_key"].isna().sum(),
    }
    for name, failed_count in fk_checks.items():
        add(name, int(failed_count))

    add("negative payment amounts", (warehouse["fact_payment"]["payment_amount"] < 0).sum())
    add("invalid rental durations", (warehouse["fact_rental"]["actual_rental_duration_days"] < 0).sum())
    add(
        "payments without rentals",
        (~sources["payment"]["rental_id"].isin(sources["rental"]["rental_id"])).sum(),
    )
    add(
        "rentals without inventory",
        (~sources["rental"]["inventory_id"].isin(sources["inventory"]["inventory_id"])).sum(),
    )
    add(
        "films without categories",
        (~sources["film"]["film_id"].isin(sources["film_category"]["film_id"])).sum(),
    )
    add(
        "films without actors",
        (~sources["film"]["film_id"].isin(sources["film_actor"]["film_id"])).sum(),
    )

    return pd.DataFrame(rows)
