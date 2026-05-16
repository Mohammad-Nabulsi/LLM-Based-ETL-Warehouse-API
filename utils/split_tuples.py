from __future__ import annotations

from ._core import *

def split_tuples(values_sql: str) -> List[str]:
    """
    Split a VALUES payload into tuple bodies.

    Args:
        values_sql: Raw VALUES segment that may contain multiple tuples.

    Returns:
        list[str]: Tuple strings without outer parentheses.

    Raises:
        None explicitly.

    How it works:
        Tracks nesting depth and quote/escape state to emit complete tuples safely.
    """
    tuples: List[str] = []
    buffer: List[str] = []
    depth = 0
    in_string = False
    escaped = False

    for char in values_sql:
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
        elif char == "(":
            if depth == 0:
                buffer = []
            else:
                buffer.append(char)
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                tuples.append("".join(buffer))
                buffer = []
            else:
                buffer.append(char)
        elif depth > 0:
            buffer.append(char)
    return tuples
