from __future__ import annotations

from ._core import *

def read_sql_text(path: Path) -> str:
    """
    Read SQL dump text from disk.

    Args:
        path: Path to SQL/text dump file.

    Returns:
        str: File content decoded as UTF-8 with tolerant error handling.

    Raises:
        FileNotFoundError: If path does not exist.

    How it works:
        Validates file existence and reads text with `errors="ignore"` for resilience.
    """
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {path}")
    return path.read_text(encoding="utf-8", errors="ignore")
