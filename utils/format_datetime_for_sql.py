from __future__ import annotations

from ._core import *

def format_datetime_for_sql(df: pd.DataFrame) -> pd.DataFrame:
    """
    Convert datetime columns to SQLite-ready text values.

    Args:
        df: DataFrame that may include datetime columns.

    Returns:
        pandas.DataFrame: Copy with datetime columns formatted as `%Y-%m-%d %H:%M:%S`.

    Raises:
        None explicitly.

    How it works:
        Detects datetime dtypes, formats values, and preserves nulls as None.
    """
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].dt.strftime("%Y-%m-%d %H:%M:%S")
            out[col] = out[col].where(out[col].notna(), None)
    return out
