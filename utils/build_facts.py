from __future__ import annotations

from ._core import *

from .add_surrogate_key import add_surrogate_key
from .make_date_key import make_date_key

def build_facts(
    sources: Dict[str, pd.DataFrame],
    dimensions: Dict[str, pd.DataFrame],
    maps: Dict[str, Dict[int, int]],
    snapshot_date: pd.Timestamp,
) -> Dict[str, pd.DataFrame]:
    """
    Build all fact tables and derived analytic measures.

    Args:
        sources: Cleaned source tables.
        dimensions: Built dimensions used for key lookups and attributes.
        maps: Natural-to-surrogate key maps.
        snapshot_date: Date used for inventory snapshot fact rows.

    Returns:
        dict[str, pandas.DataFrame]: `fact_rental`, `fact_payment`, and
        `fact_inventory_snapshot`.

    Raises:
        None explicitly.

    How it works:
        Joins operational entities, maps surrogate keys, derives date keys and
        measures (durations, late flags, counts, amounts), and materializes fact
        grains defined by the model.
    """
    logging.info("Building fact tables")
    inventory = sources["inventory"][["inventory_id", "film_id", "store_id"]].drop_duplicates()
    film_expected = dimensions["dim_film"][["film_id", "rental_duration"]].rename(
        columns={"rental_duration": "expected_rental_duration_days"}
    )

    rental = sources["rental"].merge(inventory, on="inventory_id", how="left")
    rental = rental.merge(film_expected, on="film_id", how="left")
    rental["customer_key"] = rental["customer_id"].map(maps["customer"])
    rental["staff_key"] = rental["staff_id"].map(maps["staff"])
    rental["store_key"] = rental["store_id"].map(maps["store"])
    rental["film_key"] = rental["film_id"].map(maps["film"])
    rental["rental_date_key"] = make_date_key(rental["rental_date"])
    rental["return_date_key"] = make_date_key(rental["return_date"])
    duration_days = (rental["return_date"] - rental["rental_date"]).dt.total_seconds() / 86400
    rental["actual_rental_duration_days"] = duration_days.round(2)
    rental["late_days"] = (rental["actual_rental_duration_days"] - rental["expected_rental_duration_days"]).clip(lower=0).round(2)
    rental.loc[rental["actual_rental_duration_days"].isna(), "late_days"] = None
    rental["is_late"] = (rental["late_days"].fillna(0) > 0).astype(int)
    rental["rental_count"] = 1
    fact_rental = add_surrogate_key(rental[[
        "rental_id", "customer_key", "staff_key", "store_key", "film_key", "rental_date_key",
        "return_date_key", "inventory_id", "rental_date", "return_date", "rental_count",
        "actual_rental_duration_days", "expected_rental_duration_days", "late_days", "is_late",
    ]], "rental_fact_key")

    rental_fact_lookup = fact_rental[["rental_id", "rental_fact_key"]]
    payment = sources["payment"].merge(rental[["rental_id", "inventory_id", "film_id", "store_id"]], on="rental_id", how="left")
    payment = payment.merge(rental_fact_lookup, on="rental_id", how="left")
    payment["customer_key"] = payment["customer_id"].map(maps["customer"])
    payment["staff_key"] = payment["staff_id"].map(maps["staff"])
    payment["store_key"] = payment["store_id"].map(maps["store"])
    payment["film_key"] = payment["film_id"].map(maps["film"])
    payment["payment_date_key"] = make_date_key(payment["payment_date"])
    payment["payment_count"] = 1
    payment["payment_amount"] = pd.to_numeric(payment["amount"], errors="coerce")
    fact_payment = add_surrogate_key(payment[[
        "payment_id", "rental_fact_key", "rental_id", "customer_key", "staff_key", "store_key",
        "film_key", "payment_date_key", "payment_date", "payment_count", "payment_amount",
    ]], "payment_fact_key")

    snapshot_date_key = int(snapshot_date.strftime("%Y%m%d"))
    inventory_snapshot = (
        inventory.groupby(["store_id", "film_id"], as_index=False)
        .agg(inventory_count=("inventory_id", "count"))
    )
    inventory_snapshot["snapshot_date_key"] = snapshot_date_key
    inventory_snapshot["store_key"] = inventory_snapshot["store_id"].map(maps["store"])
    inventory_snapshot["film_key"] = inventory_snapshot["film_id"].map(maps["film"])
    fact_inventory_snapshot = add_surrogate_key(inventory_snapshot[[
        "snapshot_date_key", "store_key", "film_key", "store_id", "film_id", "inventory_count",
    ]], "inventory_snapshot_key")

    return {
        "fact_rental": fact_rental,
        "fact_payment": fact_payment,
        "fact_inventory_snapshot": fact_inventory_snapshot,
    }
