from __future__ import annotations

from ._core import *

def create_database(target_path: Path, schema_path: Path) -> sqlite3.Connection:
    """
    Create a fresh SQLite warehouse database from schema SQL.

    Args:
        target_path: Path to the SQLite DB file to create/reset.
        schema_path: Path to SQL DDL script used for schema initialization.

    Returns:
        sqlite3.Connection: Open connection with schema applied.

    Raises:
        FileNotFoundError: If schema file path is invalid.
        sqlite3.Error: If database creation or schema execution fails.

    How it works:
        Deletes existing target DB, reads DDL script, opens SQLite connection,
        enables FK pragma, and executes schema script.
    """
    if target_path.exists():
        target_path.unlink()
    schema_sql = schema_path.read_text(encoding="utf-8")
    conn = sqlite3.connect(target_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(schema_sql)
    return conn
