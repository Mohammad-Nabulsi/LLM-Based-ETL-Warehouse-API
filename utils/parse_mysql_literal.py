from __future__ import annotations

from ._core import *

def parse_mysql_literal(token: str):
    """
    Convert a MySQL literal token into a Python scalar.

    Args:
        token: Raw token string extracted from tuple parsing.

    Returns:
        object: Parsed Python value (None/int/float/str).

    Raises:
        None explicitly.

    How it works:
        Handles NULL, quoted strings with escape translation, integer/float regex
        numeric parsing, and returns fallback raw token when unknown.
    """
    token = token.strip()
    if token.upper() == "NULL":
        return None
    if token.startswith("_binary"):
        return None
    if token.startswith("'") and token.endswith("'"):
        raw = token[1:-1]
        escape_map = {
            "0": "\x00", "'": "'", '"': '"', "b": "\b", "n": "\n",
            "r": "\r", "t": "\t", "Z": "\x1A", "\\": "\\",
        }
        output: List[str] = []
        i = 0
        while i < len(raw):
            if raw[i] == "\\" and i + 1 < len(raw):
                output.append(escape_map.get(raw[i + 1], raw[i + 1]))
                i += 2
            else:
                output.append(raw[i])
                i += 1
        return "".join(output)
    if re.fullmatch(r"[+-]?\d+", token):
        return int(token)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\d*\.\d+)(?:[eE][+-]?\d+)?", token):
        return float(token)
    return token
