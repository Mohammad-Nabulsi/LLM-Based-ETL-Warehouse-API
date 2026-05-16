from __future__ import annotations

from ._core import *

from .parse_table import parse_table
from .read_sql_text import read_sql_text
from .sanitize_staff_picture_blobs import sanitize_staff_picture_blobs

def extract_sources(source_path: Path) -> Dict[str, pd.DataFrame]:
    """
    Extract all required Sakila source tables from a dump file.

    Args:
        source_path: Path to SQL dump file containing CREATE/INSERT statements.

    Returns:
        dict[str, pandas.DataFrame]: Parsed source tables keyed by table name.

    Raises:
        FileNotFoundError: If source file is missing.
        ValueError: If table parsing fails or schema fragments are missing.

    How it works:
        Reads dump text, sanitizes problematic staff blob payloads, then parses each
        required table in `REQUIRED_TABLES`.
    """
    logging.info("Reading source dump: %s", source_path)
    sql_text = sanitize_staff_picture_blobs(read_sql_text(source_path))
    sources = {}
    for table in REQUIRED_TABLES:
        logging.info("Extracting table: %s", table)
        sources[table] = parse_table(sql_text, table)
    return sources
