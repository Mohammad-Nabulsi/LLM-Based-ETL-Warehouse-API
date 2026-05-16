from __future__ import annotations

from ._core import *

def replace_binary_literals(sql_text: str) -> str:
    """
    Replace generic MySQL `_binary` literals with NULL.

    Args:
        sql_text: SQL text potentially containing `_binary '...'` values.

    Returns:
        str: SQL text with binary literal payloads normalized to NULL.

    Raises:
        None explicitly.

    How it works:
        Scans character-by-character with quote/escape tracking and swaps each
        `_binary` string literal segment with the token `NULL`.
    """
    out: List[str] = []
    i = 0
    n = len(sql_text)
    while i < n:
        if sql_text.startswith("_binary '", i):
            out.append("NULL")
            i += len("_binary '")
            escaped = False
            while i < n:
                ch = sql_text[i]
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == "'":
                    i += 1
                    break
                i += 1
            continue
        out.append(sql_text[i])
        i += 1
    return "".join(out)
