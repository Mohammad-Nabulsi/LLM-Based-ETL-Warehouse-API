from __future__ import annotations

from ._core import *

def build_geography(address: pd.DataFrame, city: pd.DataFrame, country: pd.DataFrame) -> pd.DataFrame:
    """
    Build a denormalized geography lookup from address, city, and country.

    Args:
        address: Address table DataFrame.
        city: City table DataFrame.
        country: Country table DataFrame.

    Returns:
        pandas.DataFrame: Geography-enriched address attributes keyed by address_id.

    Raises:
        None explicitly.

    How it works:
        Left-joins address->city->country and keeps only reporting-relevant columns.
    """
    geo = (
        address.merge(city[["city_id", "city", "country_id"]], on="city_id", how="left")
        .merge(country[["country_id", "country"]], on="country_id", how="left")
    )
    keep = ["address_id", "address", "address2", "district", "city", "country", "postal_code", "phone"]
    return geo[keep]
