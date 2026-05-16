from __future__ import annotations

from ._core import *

from .parse_args import parse_args
from .run_etl import run_etl

def main() -> None:
    """
    Run the command-line ETL entrypoint.

    Args:
        None.

    Returns:
        None.

    Raises:
        Propagates exceptions from parsing, ETL orchestration, or I/O.

    How it works:
        Parses CLI args, resolves paths/defaults, runs ETL, and prints JSON summary.
    """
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
