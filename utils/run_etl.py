from __future__ import annotations

from ._core import *

from .build_bridges import build_bridges
from .build_dimensions import build_dimensions
from .build_facts import build_facts
from .build_quality_checks import build_quality_checks
from .clean_sources import clean_sources
from .create_database import create_database
from .extract_sources import extract_sources
from .load_warehouse import load_warehouse
from .map_keys import map_keys
from .validate_required_columns import validate_required_columns

def run_etl(source_path: Path, target_path: Path, schema_path: Path, output_dir: Path, snapshot_date: pd.Timestamp) -> ETLResult:
    """
    Execute full ETL: extract, validate, transform, load, and export reports.

    Args:
        source_path: SQL dump input path.
        target_path: SQLite output DB path.
        schema_path: Schema SQL path.
        output_dir: Directory for CSV/JSON run artifacts.
        snapshot_date: Snapshot date used for inventory fact.

    Returns:
        ETLResult: Aggregated run metadata, quality checks, and row counts.

    Raises:
        Propagates parsing, validation, transform, and load exceptions.

    How it works:
        Runs source parsing and validation, builds warehouse tables, loads SQLite,
        writes quality/summary artifacts, and returns structured run result.
    """
    run_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw_sources = extract_sources(source_path)
    validate_required_columns(raw_sources)
    source_counts = {table: int(len(df)) for table, df in raw_sources.items()}
    sources = clean_sources(raw_sources)

    dimensions = build_dimensions(sources, snapshot_date)
    maps = map_keys(dimensions)
    bridges = build_bridges(sources, maps)
    facts = build_facts(sources, dimensions, maps, snapshot_date)
    warehouse = {**dimensions, **bridges, **facts}

    quality_checks = build_quality_checks(sources, warehouse, run_timestamp)
    conn = create_database(target_path, schema_path)
    try:
        warehouse_counts = load_warehouse(conn, warehouse, quality_checks, source_path, target_path, run_timestamp)
    finally:
        conn.close()

    output_dir.mkdir(parents=True, exist_ok=True)
    quality_checks.to_csv(output_dir / "data_quality_report.csv", index=False)
    summary = {
        "run_timestamp": run_timestamp,
        "source_path": str(source_path),
        "target_path": str(target_path),
        "schema_path": str(schema_path),
        "snapshot_date": snapshot_date.strftime("%Y-%m-%d"),
        "source_counts": source_counts,
        "warehouse_counts": warehouse_counts,
        "quality_status_counts": quality_checks["status"].value_counts().to_dict(),
        "load_order": LOAD_ORDER,
    }
    (output_dir / "etl_run_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    logging.info("ETL complete. Target DB: %s", target_path)
    logging.info("Quality report: %s", output_dir / "data_quality_report.csv")
    return ETLResult(source_counts, warehouse_counts, quality_checks, run_timestamp)
