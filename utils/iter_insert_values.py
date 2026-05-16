from __future__ import annotations

from ._core import *

def iter_insert_values(sql_text: str, table: str) -> Iterable[str]:
    """
    Iterate raw VALUES payloads for table INSERT statements.

    Args:
        sql_text: Full SQL dump text.
        table: Source table name to scan for INSERT statements.

    Yields:
        str: Raw VALUES section for each INSERT statement of the table.

    Raises:
        None explicitly.

    How it works:
        Scans by marker and tracks quote/escape state so semicolons inside strings
        do not terminate parsing.
    """
    marker = f"INSERT INTO `{table}` VALUES "
    start = 0
    while True:
        idx = sql_text.find(marker, start)
        if idx == -1:
            break
        pos = idx + len(marker)
        in_string = False
        escaped = False
        end = pos
        while end < len(sql_text):
            char = sql_text[end]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == "'":
                    in_string = False
            else:
                if char == "'":
                    in_string = True
                elif char == ";":
                    break
            end += 1
        yield sql_text[pos:end]
        start = end + 1
