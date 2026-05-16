from __future__ import annotations

from ._core import *

def sanitize_staff_picture_blobs(sql_text: str) -> str:
    """
    Sanitize staff picture blob literals in SQL dump text.

    Args:
        sql_text: Raw SQL dump text containing `INSERT INTO staff` blocks.

    Returns:
        str: SQL text with `staff.picture` binary literals replaced by NULL.

    Raises:
        None explicitly.

    How it works:
        Locates the staff INSERT block boundaries and applies targeted regex
        replacement only within that block to preserve other table content.
    """
    marker = "INSERT INTO `staff` VALUES "
    end_marker = "\n/*!40000 ALTER TABLE `staff` ENABLE KEYS */"
    start = sql_text.find(marker)
    if start == -1:
        return sql_text
    end = sql_text.find(end_marker, start)
    if end == -1:
        return sql_text

    staff_block = sql_text[start:end]
    pattern = re.compile(r"_binary\s+'.*?'\s*,\s*'([^']+@[^']+)'", flags=re.S)
    sanitized_staff_block = pattern.sub(r"NULL,'\1'", staff_block)
    return sql_text[:start] + sanitized_staff_block + sql_text[end:]
