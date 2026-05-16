from __future__ import annotations

from ._core import *

def map_keys(dimensions: Dict[str, pd.DataFrame]) -> Dict[str, Dict[int, int]]:
    """
    Build natural-key to surrogate-key lookup dictionaries.

    Args:
        dimensions: Built dimension tables keyed by dimension name.

    Returns:
        dict[str, dict[int, int]]: Maps for customer/staff/store/film/actor/category.

    Raises:
        KeyError: If expected dimension columns are missing.

    How it works:
        Uses `zip` over natural and surrogate key columns for each dimension.
    """
    return {
        "customer": dict(zip(dimensions["dim_customer"]["customer_id"], dimensions["dim_customer"]["customer_key"])),
        "staff": dict(zip(dimensions["dim_staff"]["staff_id"], dimensions["dim_staff"]["staff_key"])),
        "store": dict(zip(dimensions["dim_store"]["store_id"], dimensions["dim_store"]["store_key"])),
        "film": dict(zip(dimensions["dim_film"]["film_id"], dimensions["dim_film"]["film_key"])),
        "actor": dict(zip(dimensions["dim_actor"]["actor_id"], dimensions["dim_actor"]["actor_key"])),
        "category": dict(zip(dimensions["dim_category"]["category_id"], dimensions["dim_category"]["category_key"])),
    }
