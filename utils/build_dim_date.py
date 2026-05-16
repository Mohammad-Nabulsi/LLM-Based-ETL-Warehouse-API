from __future__ import annotations

from ._core import *

def build_dim_date(sources: Dict[str, pd.DataFrame], snapshot_date: pd.Timestamp) -> pd.DataFrame:
    """
    Create a conformed date dimension from all source date fields.

    Args:
        sources: Cleaned source tables containing datetime columns.
        snapshot_date: Additional date to guarantee inventory snapshot coverage.

    Returns:
        pandas.DataFrame: `dim_date` with date_key and calendar attributes.

    Raises:
        None explicitly.

    How it works:
        Collects all configured date columns, normalizes to calendar dates,
        deduplicates/sorts, then derives date attributes and YYYYMMDD keys.
    """
    date_values = []
    for table, cols in DATE_COLUMNS.items():
        for col in cols:
            if col in sources[table].columns:
                date_values.extend(pd.to_datetime(sources[table][col], errors="coerce").dropna().dt.normalize().tolist())
    date_values.append(snapshot_date.normalize())
    if not date_values:
        date_values = [pd.Timestamp.utcnow().normalize()]
    dates = pd.Series(pd.to_datetime(date_values)).dropna().drop_duplicates().sort_values()
    dim_date = pd.DataFrame({"full_date": dates.dt.strftime("%Y-%m-%d")})
    dt = pd.to_datetime(dim_date["full_date"])
    dim_date.insert(0, "date_key", dt.dt.strftime("%Y%m%d").astype(int))
    dim_date["day_of_month"] = dt.dt.day
    dim_date["month_number"] = dt.dt.month
    dim_date["month_name"] = dt.dt.month_name()
    dim_date["quarter_number"] = dt.dt.quarter
    dim_date["year_number"] = dt.dt.year
    dim_date["week_of_year"] = dt.dt.isocalendar().week.astype(int)
    dim_date["day_name"] = dt.dt.day_name()
    dim_date["is_weekend"] = dt.dt.dayofweek.isin([5, 6]).astype(int)
    return dim_date
