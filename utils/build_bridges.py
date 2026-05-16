from __future__ import annotations

from ._core import *

def build_bridges(sources: Dict[str, pd.DataFrame], maps: Dict[str, Dict[int, int]]) -> Dict[str, pd.DataFrame]:
    """
    Build many-to-many bridge tables between films and actors/categories.

    Args:
        sources: Cleaned OLTP source tables keyed by table name.
        maps: Natural-to-surrogate key maps for film, actor, and category.

    Returns:
        dict[str, pandas.DataFrame]: `bridge_film_actor` and `bridge_film_category`.

    Raises:
        None explicitly.

    How it works:
        Deduplicates source link rows, maps natural keys to surrogate keys, drops
        unmapped links, and keeps both surrogate and natural identifiers.
    """
    logging.info("Building bridge tables")
    bridge_film_actor = sources["film_actor"][["film_id", "actor_id"]].drop_duplicates().copy()
    bridge_film_actor["film_key"] = bridge_film_actor["film_id"].map(maps["film"])
    bridge_film_actor["actor_key"] = bridge_film_actor["actor_id"].map(maps["actor"])
    bridge_film_actor = bridge_film_actor.dropna(subset=["film_key", "actor_key"])
    bridge_film_actor = bridge_film_actor[["film_key", "actor_key", "film_id", "actor_id"]]

    bridge_film_category = sources["film_category"][["film_id", "category_id"]].drop_duplicates().copy()
    bridge_film_category["film_key"] = bridge_film_category["film_id"].map(maps["film"])
    bridge_film_category["category_key"] = bridge_film_category["category_id"].map(maps["category"])
    bridge_film_category = bridge_film_category.dropna(subset=["film_key", "category_key"])
    bridge_film_category = bridge_film_category[["film_key", "category_key", "film_id", "category_id"]]

    return {
        "bridge_film_actor": bridge_film_actor.astype({"film_key": int, "actor_key": int}),
        "bridge_film_category": bridge_film_category.astype({"film_key": int, "category_key": int}),
    }
