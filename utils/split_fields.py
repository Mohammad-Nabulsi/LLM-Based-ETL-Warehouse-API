from __future__ import annotations

from ._core import *

def split_fields(tuple_sql: str) -> List[str]:
    """
    Split a tuple body into field tokens.

    Args:
        tuple_sql: Tuple text without surrounding parentheses.

    Returns:
        list[str]: Ordered field tokens.

    Raises:
        None explicitly.

    How it works:
        Walks characters while tracking quote/escape state to ignore commas inside
        string literals.
    """
    fields: List[str] = []
    buffer: List[str] = []
    in_string = False
    escaped = False

    for char in tuple_sql:
        if in_string:
            buffer.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "'":
                in_string = False
            continue

        if char == "'":
            in_string = True
            buffer.append(char)
        elif char == ",":
            fields.append("".join(buffer).strip())
            buffer = []
        else:
            buffer.append(char)
    fields.append("".join(buffer).strip())
    return fields
