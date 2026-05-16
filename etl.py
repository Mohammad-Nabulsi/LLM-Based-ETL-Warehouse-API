from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

import utils
from extract import run_extract
from load import run_load
from transform import run_transform


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Sakila rental analytics data warehouse from a MySQL dump.")
    parser.add_argument("--source", required=True, help="Path to the Sakila MySQL dump .sql/.txt file.")
    parser.add_argument("--target", default="sakila_dw.db", help="Output SQLite DW database path.")
    parser.add_argument("--schema", default=None, help="Path to sql/01_create_dw_schema.sql. Defaults to script directory/sql.")
    parser.add_argument("--output-dir", default="output", help="Directory for data quality and summary outputs.")
    parser.add_argument("--snapshot-date", default=None, help="Snapshot date for inventory fact, YYYY-MM-DD. Defaults to today UTC.")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args()


def run_etl(source_path: Path, target_path: Path, schema_path: Path, output_dir: Path, snapshot_date: pd.Timestamp) -> utils.ETLResult:
    run_timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    sources, source_counts = run_extract(source_path)
    warehouse, quality_checks = run_transform(sources, snapshot_date, run_timestamp)
    warehouse_counts = run_load(target_path, schema_path, source_path, run_timestamp, warehouse, quality_checks)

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
        "load_order": utils.LOAD_ORDER,
    }
    (output_dir / "etl_run_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    logging.info("ETL complete. Target DB: %s", target_path)
    logging.info("Quality report: %s", output_dir / "data_quality_report.csv")

    return utils.ETLResult(source_counts, warehouse_counts, quality_checks, run_timestamp)


def main() -> None:
    args = parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s: %(message)s")
    script_dir = Path(__file__).resolve().parent
    schema_path = Path(args.schema) if args.schema else script_dir / "sql" / "01_create_dw_schema.sql"
    source_path = Path(args.source)
    target_path = Path(args.target)
    output_dir = Path(args.output_dir)
    snapshot_date = pd.to_datetime(args.snapshot_date).normalize() if args.snapshot_date else pd.Timestamp.utcnow().normalize()

    result = run_etl(source_path, target_path, schema_path, output_dir, snapshot_date)
    print(json.dumps({
        "status": "success",
        "target_db": str(target_path),
        "quality_report": str(output_dir / "data_quality_report.csv"),
        "summary": str(output_dir / "etl_run_summary.json"),
        "quality_status_counts": result.quality_checks["status"].value_counts().to_dict(),
    }, indent=2))


if __name__ == "__main__":
    main()
