from __future__ import annotations

from ._core import *

def clean_text_value(value):
    """
    Normalize one scalar text-like value.

    Args:
        value: Any scalar value from a DataFrame cell.

    Returns:
        str | None: Trimmed string, or None for pandas-missing values.

    Raises:
        None explicitly.

    How it works:
        Uses `pd.isna` to preserve null semantics, otherwise stringifies and strips.
    """
    if pd.isna(value):
        return None
    return str(value).strip()
