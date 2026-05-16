from __future__ import annotations

from ._core import *

from .clean_text_value import clean_text_value

def title_case(value):
    """
    Title-case a cleaned text value.

    Args:
        value: Raw value from source data.

    Returns:
        str | None: Title-cased string or None for null-like input.

    Raises:
        None explicitly.

    How it works:
        Delegates null-safe normalization to `clean_text_value` then applies `.title()`.
    """
    value = clean_text_value(value)
    if value is None:
        return None
    return value.title()
