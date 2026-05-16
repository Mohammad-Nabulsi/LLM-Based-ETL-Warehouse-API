from __future__ import annotations

from ._core import *

def parse_args() -> argparse.Namespace:
    """
    Parse command-line arguments for ETL execution.

    Args:
        None.

    Returns:
        argparse.Namespace: Parsed and validated CLI options.

    Raises:
        SystemExit: If CLI arguments are invalid.

    How it works:
        Defines ETL CLI parameters and delegates parsing to `argparse`.
    """
    parser = argparse.ArgumentParser(description="Build Sakila rental analytics data warehouse from a MySQL dump.")
    parser.add_argument("--source", required=True, help="Path to the Sakila MySQL dump .sql/.txt file.")
    parser.add_argument("--target", default="sakila_dw.db", help="Output SQLite DW database path.")
    parser.add_argument("--schema", default=None, help="Path to sql/01_create_dw_schema.sql. Defaults to script directory/sql.")
    parser.add_argument("--output-dir", default="output", help="Directory for data quality and summary outputs.")
    parser.add_argument("--snapshot-date", default=None, help="Snapshot date for inventory fact, YYYY-MM-DD. Defaults to today UTC.")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args()
