from __future__ import annotations

from ._core import *

from .format_datetime_for_sql import format_datetime_for_sql

def load_warehouse(conn: sqlite3.Connection, warehouse: Dict[str, pd.DataFrame], quality_checks: pd.DataFrame, source_path: Path, target_path: Path, run_timestamp: str) -> Dict[str, int]:
    """
    Load warehouse tables and ETL audit outputs into SQLite.

    Args:
        conn: Open SQLite connection.
        warehouse: Built warehouse tables keyed by table name.
        quality_checks: DataFrame of quality check results.
        source_path: Original source dump path used for this run.
        target_path: SQLite target path for audit metadata.
        run_timestamp: UTC run timestamp used in audit records.

    Returns:
        dict[str, int]: Row counts loaded for each table in `LOAD_ORDER`.

    Raises:
        sqlite3.Error: If any SQL write operation fails.

    How it works:
        Temporarily disables FK checks for load-order constraints, loads tables in
        required order, validates FK state, writes quality/audit records, and commits.
    """
    logging.info("Loading warehouse tables")
    # The assignment load order places dim_language after dim_film. Because dim_film
    # has a language FK, we load with FK enforcement temporarily disabled, then run
    # SQLite's foreign_key_check after all dependencies are present.
    conn.execute("PRAGMA foreign_keys = OFF")
    for table in LOAD_ORDER:
        df = format_datetime_for_sql(warehouse[table])
        logging.info("Loading %-28s rows=%s", table, len(df))
        df.to_sql(table, conn, if_exists="append", index=False)

    fk_issues = conn.execute("PRAGMA foreign_key_check").fetchall()
    if fk_issues:
        logging.warning("Foreign key check returned %s issue(s). First issue: %s", len(fk_issues), fk_issues[0])
    conn.execute("PRAGMA foreign_keys = ON")

    quality_checks.to_sql("etl_quality_checks", conn, if_exists="append", index=False)
    audit = pd.DataFrame([{
        "run_timestamp": run_timestamp,
        "source_path": str(source_path),
        "target_path": str(target_path),
        "status": "SUCCESS" if (quality_checks["status"] == "FAIL").sum() == 0 else "SUCCESS_WITH_DQ_WARNINGS",
        "source_table_count": len(REQUIRED_TABLES),
        "warehouse_table_count": len(LOAD_ORDER),
        "notes": "Automated ETL run from Sakila MySQL dump",
    }])
    audit.to_sql("etl_audit_run", conn, if_exists="append", index=False)
    conn.commit()

    return {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in LOAD_ORDER}
