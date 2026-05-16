from __future__ import annotations

from ._core import *

def make_date_key(series: pd.Series) -> pd.Series:
    """
    Generate nullable YYYYMMDD integer date keys.

    Args:
        series: Series containing datetime-like or string values.

    Returns:
        pandas.Series: Nullable Int64 series of YYYYMMDD keys.

    Raises:
        None explicitly.

    How it works:
        Coerces to datetimes, formats as `YYYYMMDD`, numeric-casts, then returns
        pandas nullable integer dtype.
    """
    as_dt = pd.to_datetime(series, errors="coerce")
    keys = pd.to_numeric(as_dt.dt.strftime("%Y%m%d"), errors="coerce")
    return keys.astype("Int64")
