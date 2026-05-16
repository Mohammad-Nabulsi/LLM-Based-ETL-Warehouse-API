from __future__ import annotations

from ._core import *

from .parse_mysql_literal import parse_mysql_literal

def parse_staff_tuple(tuple_sql: str) -> List[object]:
    """
    Parse one staff tuple while ignoring blob image payload.

    Args:
        tuple_sql: Raw tuple text for a `staff` INSERT row.

    Returns:
        list[object]: Parsed row values aligned with `staff` table columns.

    Raises:
        ValueError: If head/tail token extraction fails.

    How it works:
        Matches deterministic fields at tuple head and tail, replaces picture blob
        with NULL, then delegates token conversion via `parse_mysql_literal`.
    """
    head_match = re.match(
        r"^\s*(?P<staff_id>[+-]?\d+)\s*,\s*"
        r"(?P<first_name>'[^']*'|NULL)\s*,\s*"
        r"(?P<last_name>'[^']*'|NULL)\s*,\s*"
        r"(?P<address_id>[+-]?\d+|NULL)\s*,",
        tuple_sql,
        flags=re.S,
    )
    tail_match = re.search(
        r",\s*(?P<email>'[^']*@[^']*'|NULL)\s*,\s*"
        r"(?P<store_id>[+-]?\d+|NULL)\s*,\s*"
        r"(?P<active>[+-]?\d+|NULL)\s*,\s*"
        r"(?P<username>'[^']*'|NULL)\s*,\s*"
        r"(?P<password>'[^']*'|NULL)\s*,\s*"
        r"(?P<last_update>'\d{4}-\d{2}-\d{2} [^']*'|NULL)\s*$",
        tuple_sql,
        flags=re.S,
    )
    if not head_match or not tail_match:
        raise ValueError(f"Could not parse staff tuple. Raw tuple starts: {tuple_sql[:200]}")

    tokens = [
        head_match.group("staff_id"),
        head_match.group("first_name"),
        head_match.group("last_name"),
        head_match.group("address_id"),
        "NULL",  # picture blob intentionally dropped from analytical model
        tail_match.group("email"),
        tail_match.group("store_id"),
        tail_match.group("active"),
        tail_match.group("username"),
        tail_match.group("password"),
        tail_match.group("last_update"),
    ]
    return [parse_mysql_literal(token) for token in tokens]
