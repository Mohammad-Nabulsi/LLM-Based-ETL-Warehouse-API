from __future__ import annotations

from ._core import *

from .add_surrogate_key import add_surrogate_key
from .build_dim_date import build_dim_date
from .build_geography import build_geography

def build_dimensions(sources: Dict[str, pd.DataFrame], snapshot_date: pd.Timestamp) -> Dict[str, pd.DataFrame]:
    """
    Build all conformed dimension tables for the warehouse.

    Args:
        sources: Cleaned OLTP source tables.
        snapshot_date: Snapshot date used by dependent date logic.

    Returns:
        dict[str, pandas.DataFrame]: Dimension tables keyed by dimension name.

    Raises:
        None explicitly.

    How it works:
        Enriches core entities using geography and language lookups, derives full
        names, and assigns surrogate keys to each dimension.
    """
    logging.info("Building dimensions")
    geo = build_geography(sources["address"], sources["city"], sources["country"])

    dim_customer = sources["customer"].merge(geo, on="address_id", how="left")
    dim_customer["full_name"] = (dim_customer["first_name"].fillna("") + " " + dim_customer["last_name"].fillna("")).str.strip()
    dim_customer = add_surrogate_key(dim_customer[[
        "customer_id", "first_name", "last_name", "full_name", "email", "active", "create_date",
        "address", "address2", "district", "city", "country", "postal_code", "phone", "last_update",
    ]], "customer_key")

    dim_staff = sources["staff"].merge(geo, on="address_id", how="left")
    dim_staff["full_name"] = (dim_staff["first_name"].fillna("") + " " + dim_staff["last_name"].fillna("")).str.strip()
    dim_staff = add_surrogate_key(dim_staff[[
        "staff_id", "first_name", "last_name", "full_name", "email", "username", "active", "store_id",
        "address", "address2", "district", "city", "country", "postal_code", "phone", "last_update",
    ]], "staff_key")

    dim_store = sources["store"].merge(geo, on="address_id", how="left")
    dim_store = add_surrogate_key(dim_store[[
        "store_id", "manager_staff_id", "address", "address2", "district", "city", "country",
        "postal_code", "phone", "last_update",
    ]], "store_key")

    dim_language = add_surrogate_key(
        sources["language"][["language_id", "name", "last_update"]].rename(columns={"name": "language_name"}),
        "language_key",
    )

    language_lookup = dim_language[["language_id", "language_key", "language_name"]]
    dim_film = sources["film"].merge(language_lookup, on="language_id", how="left")
    dim_film = add_surrogate_key(dim_film[[
        "film_id", "title", "description", "release_year", "language_key", "language_id", "language_name",
        "original_language_id", "rental_duration", "rental_rate", "length", "replacement_cost",
        "rating", "special_features", "last_update",
    ]], "film_key")

    dim_actor = sources["actor"].copy()
    dim_actor["full_name"] = (dim_actor["first_name"].fillna("") + " " + dim_actor["last_name"].fillna("")).str.strip()
    dim_actor = add_surrogate_key(dim_actor[["actor_id", "first_name", "last_name", "full_name", "last_update"]], "actor_key")

    dim_category = add_surrogate_key(
        sources["category"][["category_id", "name", "last_update"]].rename(columns={"name": "category_name"}),
        "category_key",
    )

    dim_date = build_dim_date(sources, snapshot_date)

    return {
        "dim_date": dim_date,
        "dim_customer": dim_customer,
        "dim_staff": dim_staff,
        "dim_store": dim_store,
        "dim_language": dim_language,
        "dim_film": dim_film,
        "dim_actor": dim_actor,
        "dim_category": dim_category,
    }
