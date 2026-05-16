from __future__ import annotations

from pathlib import Path

import pandas as pd

import utils


def run_load(
    target_path: Path,
    schema_path: Path,
    source_path: Path,
    run_timestamp: str,
    warehouse: dict[str, pd.DataFrame],
    quality_checks: pd.DataFrame,
) -> dict[str, int]:
    conn = utils.create_database(target_path, schema_path)
    try:
        warehouse_counts = utils.load_warehouse(
            conn,
            warehouse,
            quality_checks,
            source_path,
            target_path,
            run_timestamp,
        )
    finally:
        conn.close()
    return warehouse_counts