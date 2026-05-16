from __future__ import annotations

from ._core import *

def split_fields_limited(tuple_sql: str, comma_splits: int) -> List[str]:
    """
    Split tuple text with a capped number of comma splits.

    Args:
        tuple_sql: Tuple text without outer parentheses.
        comma_splits: Maximum number of top-level comma splits to apply.

    Returns:
        list[str]: Up to `comma_splits + 1` segments.

    Raises:
        None explicitly.

    How it works:
        Performs stateful parsing like `split_fields` but stops after the configured
        split count and keeps the remainder intact.
    """
    fields: List[str] = []
    buffer: List[str] = []
    in_string = False
    escaped = False
    splits_done = 0

    for idx, char in enumerate(tuple_sql):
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
        elif char == "," and splits_done < comma_splits:
            fields.append("".join(buffer).strip())
            buffer = []
            splits_done += 1
            if splits_done == comma_splits:
                remainder = tuple_sql[idx + 1 :].strip()
                fields.append(remainder)
                return fields
        else:
            buffer.append(char)

    fields.append("".join(buffer).strip())
    return fields
