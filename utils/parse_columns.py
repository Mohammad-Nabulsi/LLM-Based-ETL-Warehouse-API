from __future__ import annotations

from ._core import *

def parse_columns(sql_text: str, table: str) -> List[str]:
    """
    Extract column names from a table CREATE statement.

    Args:
        sql_text: Full SQL dump text.
        table: Table name whose CREATE TABLE block will be parsed.

    Returns:
        list[str]: Ordered source column names.

    Raises:
        ValueError: If CREATE TABLE block cannot be found.

    How it works:
        Regex-locates the CREATE block and collects lines beginning with backticked
        column definitions.
    """
    pattern = r"CREATE TABLE `" + re.escape(table) + r"` \((.*?)\) ENGINE="
    match = re.search(pattern, sql_text, flags=re.S)
    if not match:
        raise ValueError(f"Could not find CREATE TABLE block for `{table}`.")
    columns: List[str] = []
    for line in match.group(1).splitlines():
        line = line.strip()
        if line.startswith("`"):
            columns.append(line.split("`", 2)[1])
    return columns
