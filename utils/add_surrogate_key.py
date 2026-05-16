from __future__ import annotations

from ._core import *

def add_surrogate_key(df: pd.DataFrame, key_name: str) -> pd.DataFrame:
    """
    Add a sequential surrogate key to a DataFrame.

    Args:
        df: Input DataFrame whose rows need stable warehouse keys.
        key_name: Name of the surrogate key column to insert at position 0.

    Returns:
        pandas.DataFrame: Copy of the input with a 1-based integer surrogate key.

    Raises:
        None explicitly.

    How it works:
        Creates a defensive copy, resets index to avoid gaps, and inserts a range
        from 1..N as the first column.
    """
    out = df.copy().reset_index(drop=True)
    out.insert(0, key_name, range(1, len(out) + 1))
    return out
