from __future__ import annotations

from ._core import *

def nullable_int(series: pd.Series) -> pd.Series:
    """
    Cast a series to pandas nullable integer dtype.

    Args:
        series: Input series containing integer-like values.

    Returns:
        pandas.Series: Nullable `Int64` series.

    Raises:
        None explicitly.

    How it works:
        Numeric-coerces invalid values to NaN then casts to nullable integers.
    """
    return pd.to_numeric(series, errors="coerce").astype("Int64")
