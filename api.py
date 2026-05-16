from __future__ import annotations

import base64
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import llm_sql_runner
import utils
from etl import run_etl
from extract import run_extract
from load import run_load
from transform import run_transform


DEFAULT_SOURCE_PATH = "data/source/sakila_dump.sql"
DEFAULT_SCHEMA_PATH = "sql/01_create_dw_schema.sql"
DEFAULT_TARGET_PATH = "artifacts/runtime/warehouse_api.db"
DEFAULT_OUTPUT_DIR = "artifacts/runtime/api_output"


SAMPLE_QUERIES: dict[str, str] = {
    "revenue_by_month": """
        SELECT
            d.year_number,
            d.month_number,
            d.month_name,
            ROUND(SUM(fp.payment_amount), 2) AS total_revenue,
            COUNT(*) AS payment_transactions
        FROM fact_payment fp
        JOIN dim_date d ON fp.payment_date_key = d.date_key
        GROUP BY d.year_number, d.month_number, d.month_name
        ORDER BY d.year_number, d.month_number
    """,
    "top_rented_films": """
        SELECT
            f.title,
            COUNT(*) AS total_rentals
        FROM fact_rental fr
        JOIN dim_film f ON fr.film_key = f.film_key
        GROUP BY f.title
        ORDER BY total_rentals DESC
        LIMIT 10
    """,
    "late_rental_rate": """
        SELECT
            ROUND(100.0 * SUM(is_late) / COUNT(*), 2) AS late_rental_rate_percent,
            SUM(is_late) AS late_rentals,
            COUNT(*) AS total_rentals
        FROM fact_rental
    """,
    "store_performance": """
        SELECT
            s.store_id,
            s.city,
            s.country,
            COUNT(DISTINCT fr.rental_fact_key) AS rentals,
            ROUND(SUM(fp.payment_amount), 2) AS revenue
        FROM dim_store s
        LEFT JOIN fact_rental fr ON s.store_key = fr.store_key
        LEFT JOIN fact_payment fp ON fr.rental_fact_key = fp.rental_fact_key
        GROUP BY s.store_id, s.city, s.country
        ORDER BY revenue DESC
    """,
}

STATIC_NL_QUERY_PROMPTS: list[str] = [
    "Top 10 films by total rentals with rental counts.",
    "Monthly revenue trend by year and month.",
    "Late rental rate percentage and total late rentals.",
    "Store performance by rentals and revenue.",
    "Top 20 customers by lifetime value.",
    "Revenue by film category ranked descending.",
    "Staff payment processing performance by revenue.",
]

STATIC_NL_VIZ_PROMPTS: list[str] = [
    "Show monthly revenue trend as a bar chart.",
    "Show top rented films as a bar chart.",
    "Show revenue by category as a bar chart.",
    "Show store performance revenue as a bar chart.",
    "Show late rental counts by month as a line chart.",
]

VALIDATION_CATALOG: dict[str, list[str]] = {
    "source_validation": [
        "missing customer_id",
        "missing rental_date",
        "invalid payment amounts",
        "duplicate rows",
    ],
    "transformation_validation": [
        "return_date >= rental_date",
        "payment_amount >= 0",
        "valid foreign key mappings",
        "no orphan records",
    ],
    "warehouse_validation": [
        "fact rows reference valid dimension keys",
        "surrogate keys generated correctly",
        "no null required keys",
    ],
    "business_rule_validation": [
        "late returns detection",
        "missing return dates",
        "many-to-many handling",
        "date key creation",
        "historical consistency",
    ],
}


class PipelineRequest(BaseModel):
    source_path: str = Field(default=DEFAULT_SOURCE_PATH)
    schema_path: str = Field(default=DEFAULT_SCHEMA_PATH)
    target_path: str = Field(default=DEFAULT_TARGET_PATH)
    output_dir: str = Field(default=DEFAULT_OUTPUT_DIR)
    snapshot_date: str | None = Field(
        default=None,
        description="YYYY-MM-DD (example: 2026-05-16). Use null or omit for today UTC.",
        examples=["2026-05-16"],
    )


class TransformRequest(PipelineRequest):
    clean_id: str = Field(
        description="Required clean session id returned by /clean. Transform uses cleaned data from cache.",
    )


class LoadRequest(PipelineRequest):
    transform_id: str = Field(
        description="Required transform session id returned by /transform. Load uses transformed data from cache.",
    )


class ExportCSVRequest(PipelineRequest):
    transform_id: str = Field(
        description="Required transform session id returned by /transform. Exports transformed tables from cache.",
    )

class CleanRequest(PipelineRequest):
    extract_id: str = Field(
        description="Required extract session id returned by /extract. Clean uses extracted data from cache.",
    )


class ValidateExtractRequest(BaseModel):
    extract_id: str = Field(description="Extract stage id returned by /extract.")


class ValidateTransformRequest(BaseModel):
    transform_id: str = Field(description="Transform stage id returned by /transform.")


class ResetWorkspaceRequest(BaseModel):
    output_dir: str = Field(default=DEFAULT_OUTPUT_DIR)
    delete_default_target: bool = Field(
        default=True,
        description="Delete default warehouse file `artifacts/runtime/warehouse_api.db` if present.",
    )
    delete_pycache: bool = Field(
        default=True,
        description="Delete project `__pycache__` folder if present.",
    )


class QueryRequest(BaseModel):
    target_path: str = Field(default=DEFAULT_TARGET_PATH)
    query_name: str
    limit: int = Field(default=20, ge=1, le=200)


class WarehouseRequest(BaseModel):
    target_path: str = Field(default=DEFAULT_TARGET_PATH)


class VisualizationRequest(BaseModel):
    target_path: str = Field(default=DEFAULT_TARGET_PATH)
    output_dir: str = Field(default=DEFAULT_OUTPUT_DIR)


class AskLLMQueryRequest(BaseModel):
    question: str = Field(default="", description="Natural language question to convert into SQL. Used when prompt_index = -1.")
    prompt_index: int = Field(
        default=-1,
        ge=-1,
        description="Select a static prompt index (0..n-1). Use -1 to use custom 'question'.",
    )
    target_path: str = Field(default=DEFAULT_TARGET_PATH)
    model: str = Field(default="gpt-5-mini", description="OpenAI model id.")
    limit: int = Field(default=200, ge=1, le=2000)


class AskLLMVizRequest(AskLLMQueryRequest):
    output_dir: str = Field(default=DEFAULT_OUTPUT_DIR)


app = FastAPI(
    title="Sakila ETL API",
    version="1.0.0",
    description="ETL service with checks, warehouse endpoints, query execution, and visual outputs.",
    openapi_tags=[
        {"name": "System", "description": "Health and API coverage."},
        {"name": "ETL Pipeline", "description": "Extract, clean, transform, load, and export stages."},
        {"name": "Validation", "description": "Validation catalog and executable validation suite."},
        {"name": "Warehouse", "description": "Warehouse metadata and static SQL queries."},
        {"name": "LLM SQL", "description": "Natural language to SQL query and visualization endpoints."},
        {"name": "Visualization", "description": "Rendered charts and image endpoints."},
    ],
)


EXTRACT_CACHE: dict[str, dict[str, Any]] = {}
CLEAN_CACHE: dict[str, dict[str, Any]] = {}
TRANSFORM_CACHE: dict[str, dict[str, Any]] = {}


def _now_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    return p if p.is_absolute() else (Path.cwd() / p).resolve()


def _is_within(base: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except Exception:
        return False


def _snapshot(snapshot_date: str | None) -> pd.Timestamp:
    if snapshot_date is None:
        return pd.Timestamp.utcnow().normalize()

    raw = snapshot_date.strip()
    if not raw or raw.lower() in {"string", "null"}:
        return pd.Timestamp.utcnow().normalize()

    try:
        return pd.to_datetime(raw, format="%Y-%m-%d", errors="raise").normalize()
    except Exception as exc:
        raise ValueError("snapshot_date must be YYYY-MM-DD (example: 2026-05-16), or null/omitted.") from exc


def _json_records(df: pd.DataFrame, limit: int = 10) -> list[dict[str, Any]]:
    out = df.head(limit).copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].dt.strftime("%Y-%m-%d %H:%M:%S")
    out = out.where(pd.notna(out), None)
    return out.to_dict(orient="records")


def _check_rows(name: str, failed_count: int, details: str) -> dict[str, Any]:
    return {
        "check_name": name,
        "status": "PASS" if int(failed_count) == 0 else "FAIL",
        "failed_count": int(failed_count),
        "details": details,
    }


def _extract_stage(source_path: Path) -> tuple[dict[str, pd.DataFrame], dict[str, int], list[dict[str, Any]]]:
    raw_sources = utils.extract_sources(source_path)
    source_counts = {table: int(len(df)) for table, df in raw_sources.items()}

    missing_tables = [table for table in utils.REQUIRED_TABLES if table not in raw_sources]
    missing_columns = []
    for table, cols in utils.REQUIRED_COLUMNS.items():
        source_cols = set(raw_sources[table].columns) if table in raw_sources else set()
        missing_columns.extend([f"{table}.{col}" for col in cols if col not in source_cols])

    checks = [
        _check_rows(
            "required tables present",
            len(missing_tables),
            f"missing_tables={missing_tables}" if missing_tables else "all required tables found",
        ),
        _check_rows(
            "required columns present",
            len(missing_columns),
            f"missing_columns={missing_columns[:20]}" if missing_columns else "all required columns found",
        ),
    ]

    return raw_sources, source_counts, checks


def _quality_summary(quality_checks: pd.DataFrame) -> dict[str, Any]:
    status_counts = quality_checks["status"].value_counts().to_dict()
    failed_checks = quality_checks[quality_checks["status"] == "FAIL"].copy()
    return {
        "status_counts": status_counts,
        "failed_checks_preview": _json_records(
            failed_checks[["check_name", "failed_count", "details"]], limit=10
        ),
    }


def _warehouse_table_counts(target_path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    with sqlite3.connect(target_path) as conn:
        for table in utils.LOAD_ORDER:
            counts[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    return counts


def _render_and_encode_plot(save_path: Path) -> str:
    image_bytes = save_path.read_bytes()
    return base64.b64encode(image_bytes).decode("utf-8")


def _new_extract_id() -> str:
    return f"extract_{uuid.uuid4().hex[:12]}"


def _new_transform_id() -> str:
    return f"transform_{uuid.uuid4().hex[:12]}"


def _new_clean_id() -> str:
    return f"clean_{uuid.uuid4().hex[:12]}"


def _resolve_sources_for_clean(req: CleanRequest) -> tuple[dict[str, pd.DataFrame], dict[str, int], str]:
    extract_state = EXTRACT_CACHE.get(req.extract_id)
    if extract_state is None:
        raise HTTPException(
            status_code=404,
            detail=f"extract_id '{req.extract_id}' not found. Run /extract first.",
        )
    return extract_state["raw_sources"], extract_state["source_counts"], extract_state["source_path"]


def _resolve_sources_for_transform(req: TransformRequest) -> tuple[dict[str, pd.DataFrame], dict[str, int], str]:
    clean_state = CLEAN_CACHE.get(req.clean_id)
    if clean_state is None:
        raise HTTPException(
            status_code=404,
            detail=f"clean_id '{req.clean_id}' not found. Run /clean first.",
        )
    return clean_state["sources"], clean_state["source_counts"], clean_state["source_path"]


def _resolve_transform_for_load(req: LoadRequest) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict[str, int], str, str]:
    state = TRANSFORM_CACHE.get(req.transform_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"transform_id '{req.transform_id}' not found. Run /transform first.",
        )
    return (
        state["warehouse"],
        state["quality_checks"],
        state["source_counts"],
        state["source_path"],
        "transform_id",
    )


def _resolve_llm_question(custom_question: str, prompt_index: int, prompt_pool: list[str], prompt_kind: str) -> tuple[str, int]:
    if prompt_index == -1:
        question = (custom_question or "").strip()
        if not question:
            raise HTTPException(status_code=400, detail=f"Custom question is required when {prompt_kind} prompt_index = -1.")
        return question, -1
    if prompt_index < -1 or prompt_index >= len(prompt_pool):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid {prompt_kind} prompt_index={prompt_index}. Allowed range is -1 or 0..{len(prompt_pool)-1}.",
        )
    return prompt_pool[prompt_index], prompt_index


def _extract_quality_failed_count(quality_checks: pd.DataFrame, name: str) -> int:
    rows = quality_checks[quality_checks["check_name"] == name]
    if rows.empty:
        return 0
    return int(rows.iloc[0]["failed_count"])


def _source_validation_checks(raw_sources: dict[str, pd.DataFrame]) -> list[dict[str, Any]]:
    invalid_payment_amounts = pd.to_numeric(raw_sources["payment"]["amount"], errors="coerce")
    return [
        _check_rows("missing customer_id", int(raw_sources["rental"]["customer_id"].isna().sum()), "table=rental, column=customer_id"),
        _check_rows("missing rental_date", int(raw_sources["rental"]["rental_date"].isna().sum()), "table=rental, column=rental_date"),
        _check_rows(
            "invalid payment amounts",
            int((invalid_payment_amounts < 0).sum() + invalid_payment_amounts.isna().sum()),
            "table=payment, invalid if negative or non-numeric",
        ),
        _check_rows(
            "duplicate rows",
            int(sum(df.duplicated().sum() for df in raw_sources.values())),
            "sum of duplicates across source tables",
        ),
    ]


def _transformation_validation_checks(
    sources: dict[str, pd.DataFrame],
    warehouse: dict[str, pd.DataFrame],
    quality_checks: pd.DataFrame,
) -> list[dict[str, Any]]:
    rental_dates = sources["rental"][["rental_date", "return_date"]].copy()
    date_order_invalid = int(
        ((rental_dates["return_date"].notna()) & (rental_dates["rental_date"].notna()) & (rental_dates["return_date"] < rental_dates["rental_date"])).sum()
    )
    fk_failures = int(
        sum(
            _extract_quality_failed_count(quality_checks, name)
            for name in [
                "fact_rental customer_key missing",
                "fact_rental staff_key missing",
                "fact_rental store_key missing",
                "fact_rental film_key missing",
                "fact_payment customer_key missing",
                "fact_payment staff_key missing",
                "bridge_film_actor film_key missing",
                "bridge_film_actor actor_key missing",
                "bridge_film_category film_key missing",
                "bridge_film_category category_key missing",
            ]
        )
    )
    orphan_failures = int(
        _extract_quality_failed_count(quality_checks, "payments without rentals")
        + _extract_quality_failed_count(quality_checks, "rentals without inventory")
    )
    return [
        _check_rows("return_date >= rental_date", date_order_invalid, "table=rental"),
        _check_rows("payment_amount >= 0", int((warehouse["fact_payment"]["payment_amount"] < 0).sum()), "table=fact_payment"),
        _check_rows("valid foreign key mappings", fk_failures, "missing mapped surrogate keys"),
        _check_rows("no orphan records", orphan_failures, "orphan payments/rentals checks"),
    ]


def _warehouse_validation_checks(warehouse: dict[str, pd.DataFrame], quality_checks: pd.DataFrame) -> list[dict[str, Any]]:
    fact_fk_failures = int(
        sum(
            _extract_quality_failed_count(quality_checks, name)
            for name in [
                "fact_rental customer_key missing",
                "fact_rental staff_key missing",
                "fact_rental store_key missing",
                "fact_rental film_key missing",
                "fact_rental rental_date_key missing",
                "fact_payment customer_key missing",
                "fact_payment staff_key missing",
                "fact_payment payment_date_key missing",
            ]
        )
    )
    surrogate_duplicate_failures = int(
        sum(
            _extract_quality_failed_count(quality_checks, name)
            for name in [
                "duplicate surrogate keys in dim_customer.customer_key",
                "duplicate surrogate keys in dim_staff.staff_key",
                "duplicate surrogate keys in dim_store.store_key",
                "duplicate surrogate keys in dim_film.film_key",
                "duplicate surrogate keys in dim_actor.actor_key",
                "duplicate surrogate keys in dim_category.category_key",
                "duplicate surrogate keys in dim_language.language_key",
                "duplicate surrogate keys in fact_rental.rental_fact_key",
                "duplicate surrogate keys in fact_payment.payment_fact_key",
                "duplicate surrogate keys in fact_inventory_snapshot.inventory_snapshot_key",
            ]
        )
    )
    required_key_nulls = int(
        warehouse["fact_rental"]["customer_key"].isna().sum()
        + warehouse["fact_rental"]["staff_key"].isna().sum()
        + warehouse["fact_rental"]["store_key"].isna().sum()
        + warehouse["fact_rental"]["film_key"].isna().sum()
        + warehouse["fact_payment"]["customer_key"].isna().sum()
        + warehouse["fact_payment"]["staff_key"].isna().sum()
    )
    return [
        _check_rows("fact rows reference valid dimension keys", fact_fk_failures, "fact FK checks"),
        _check_rows("surrogate keys generated correctly", surrogate_duplicate_failures, "duplicate surrogate key checks"),
        _check_rows("no null required keys", required_key_nulls, "required fact FK columns"),
    ]


def _business_rule_validation_checks(
    sources: dict[str, pd.DataFrame],
    warehouse: dict[str, pd.DataFrame],
) -> list[dict[str, Any]]:
    late_logic_failures = int(
        (
            (warehouse["fact_rental"]["is_late"] == 1) & ((warehouse["fact_rental"]["late_days"].fillna(0)) <= 0)
        ).sum()
    )
    missing_return_dates = int(sources["rental"]["return_date"].isna().sum())
    film_actor_dupes = int(warehouse["bridge_film_actor"][["film_key", "actor_key"]].duplicated().sum())
    film_category_dupes = int(warehouse["bridge_film_category"][["film_key", "category_key"]].duplicated().sum())
    date_key_failures = int(
        warehouse["fact_rental"]["rental_date_key"].isna().sum()
        + warehouse["fact_payment"]["payment_date_key"].isna().sum()
    )
    dim_date_keys = set(warehouse["dim_date"]["date_key"].dropna().astype(int).tolist())
    rental_date_missing_dim = int(
        (~warehouse["fact_rental"]["rental_date_key"].dropna().astype(int).isin(dim_date_keys)).sum()
    )
    payment_date_missing_dim = int(
        (~warehouse["fact_payment"]["payment_date_key"].dropna().astype(int).isin(dim_date_keys)).sum()
    )
    return [
        _check_rows("late returns detection", late_logic_failures, "is_late should match late_days > 0"),
        _check_rows("missing return dates", missing_return_dates, "open rentals without return date"),
        _check_rows("many-to-many handling", film_actor_dupes + film_category_dupes, "duplicate pairs in bridge tables"),
        _check_rows("date key creation", date_key_failures, "missing date keys in facts"),
        _check_rows("historical consistency", rental_date_missing_dim + payment_date_missing_dim, "fact date keys missing in dim_date"),
    ]


def _run_required_validation_suite(source_path: Path, snapshot_date: pd.Timestamp) -> dict[str, Any]:
    raw_sources = utils.extract_sources(source_path)
    sources, _ = run_extract(source_path)
    warehouse, quality_checks = run_transform(sources, snapshot_date, _now_timestamp())
    source_validation = _source_validation_checks(raw_sources)
    transformation_validation = _transformation_validation_checks(sources, warehouse, quality_checks)
    warehouse_validation = _warehouse_validation_checks(warehouse, quality_checks)
    business_rule_validation = _business_rule_validation_checks(sources, warehouse)

    all_checks = source_validation + transformation_validation + warehouse_validation + business_rule_validation
    pass_count = sum(1 for c in all_checks if c["status"] == "PASS")
    fail_count = len(all_checks) - pass_count
    return {
        "source_validation": source_validation,
        "transformation_validation": transformation_validation,
        "warehouse_validation": warehouse_validation,
        "business_rule_validation": business_rule_validation,
        "summary": {"total_checks": len(all_checks), "pass": pass_count, "fail": fail_count},
    }


def _clear_runtime_state() -> None:
    EXTRACT_CACHE.clear()
    CLEAN_CACHE.clear()
    TRANSFORM_CACHE.clear()


@app.get("/health", tags=["System"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/admin/reset-workspace", tags=["System"])
def reset_workspace(req: ResetWorkspaceRequest) -> dict[str, Any]:
    project_root = Path.cwd().resolve()
    output_dir = _resolve(req.output_dir)
    removed_paths: list[str] = []
    skipped_paths: list[str] = []

    if output_dir.exists():
        if not _is_within(project_root, output_dir):
            raise HTTPException(status_code=400, detail=f"Refusing to delete path outside project: {output_dir}")
        shutil.rmtree(output_dir)
        removed_paths.append(str(output_dir))
    else:
        skipped_paths.append(str(output_dir))

    if req.delete_default_target:
        default_db = (project_root / DEFAULT_TARGET_PATH).resolve()
        if default_db.exists():
            if not _is_within(project_root, default_db):
                raise HTTPException(status_code=400, detail=f"Refusing to delete path outside project: {default_db}")
            default_db.unlink()
            removed_paths.append(str(default_db))
        else:
            skipped_paths.append(str(default_db))

    if req.delete_pycache:
        pycache_dirs = [
            (project_root / "__pycache__").resolve(),
            (project_root / "utils" / "__pycache__").resolve(),
        ]
        for pycache_dir in pycache_dirs:
            if pycache_dir.exists():
                if not _is_within(project_root, pycache_dir):
                    raise HTTPException(status_code=400, detail=f"Refusing to delete path outside project: {pycache_dir}")
                shutil.rmtree(pycache_dir)
                removed_paths.append(str(pycache_dir))
            else:
                skipped_paths.append(str(pycache_dir))

    _clear_runtime_state()
    return {
        "status": "reset_complete",
        "removed_paths": removed_paths,
        "skipped_paths": skipped_paths,
        "runtime_caches_cleared": True,
    }


@app.get("/pipeline/coverage", tags=["System"])
def pipeline_coverage() -> dict[str, Any]:
    return {
        "coverage": [
            {"step": 1, "name": "Read OLTP source tables", "status": "present", "api": ["/extract"]},
            {"step": 2, "name": "Clean data + checks", "status": "present", "api": ["/clean"]},
            {"step": 3, "name": "Build dimensions", "status": "present", "api": ["/transform"]},
            {"step": 4, "name": "Enrich dimensions via joins", "status": "present", "api": ["/transform"]},
            {"step": 5, "name": "Build bridge tables", "status": "present", "api": ["/transform"]},
            {"step": 6, "name": "Build fact tables", "status": "present", "api": ["/transform"]},
            {"step": 7, "name": "Calculate measures", "status": "present", "api": ["/transform"]},
            {"step": 8, "name": "Map FKs to surrogate keys", "status": "present", "api": ["/transform"]},
            {"step": 9, "name": "Generate dim_date", "status": "present", "api": ["/transform"]},
            {"step": 10, "name": "Load and output warehouse tables", "status": "present", "api": ["/load", "/export/csv"]},
        ],
        "visualizations": [
            "/visualizations/quality-checks",
            "/visualizations/warehouse-counts",
            "/visualizations/quality-checks/image",
            "/visualizations/warehouse-counts/image",
            "/llm/ask-query-visualization",
            "/llm/ask-query-visualization/image",
        ],
        "llm_query_endpoints": [
            "/llm/prompts",
            "/llm/ask-query",
            "/llm/ask-query-visualization",
        ],
        "validation_endpoints": [
            "/validations/catalog",
            "/validations/run",
            "/validate/extract",
            "/validate/transform",
        ],
        "stage_flow": [
            "/extract -> returns extract_id",
            "/clean (requires extract_id) -> returns clean_id",
            "/transform (requires clean_id) -> returns transform_id",
            "/load (requires transform_id)",
            "/export/csv (requires transform_id)",
        ],
        "admin_endpoints": [
            "/admin/reset-workspace",
        ],
    }


@app.get("/llm/prompts", tags=["LLM SQL"])
def list_llm_prompts() -> dict[str, Any]:
    return {
        "query_prompts": [{"index": i, "prompt": p} for i, p in enumerate(STATIC_NL_QUERY_PROMPTS)],
        "visualization_prompts": [{"index": i, "prompt": p} for i, p in enumerate(STATIC_NL_VIZ_PROMPTS)],
        "usage": "Pass prompt_index in /llm/ask-query or /llm/ask-query-visualization. Use -1 for custom question.",
    }


@app.get("/queries/nl-static", tags=["Warehouse"])
def list_static_nl_queries() -> dict[str, Any]:
    return {"project_nl_queries": [{"index": i, "prompt": p} for i, p in enumerate(STATIC_NL_QUERY_PROMPTS)]}


@app.get("/validations/catalog", tags=["Validation"])
def validation_catalog() -> dict[str, Any]:
    return VALIDATION_CATALOG


@app.post("/validate/extract", tags=["Validation"])
def validate_extract(req: ValidateExtractRequest) -> dict[str, Any]:
    state = EXTRACT_CACHE.get(req.extract_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"extract_id '{req.extract_id}' not found. Run /extract first.")
    raw_sources = state["raw_sources"]
    return {
        "extract_id": req.extract_id,
        "source_path": state["source_path"],
        "checks": {
            "source_validation": _source_validation_checks(raw_sources),
            "required_structure_checks": state["checks"],
        },
    }


@app.post("/validate/transform", tags=["Validation"])
def validate_transform(req: ValidateTransformRequest) -> dict[str, Any]:
    state = TRANSFORM_CACHE.get(req.transform_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"transform_id '{req.transform_id}' not found. Run /transform first.")

    sources = state["sources"]
    warehouse = state["warehouse"]
    quality_checks = state["quality_checks"]
    return {
        "transform_id": req.transform_id,
        "clean_id": state.get("clean_id"),
        "source_path": state["source_path"],
        "snapshot_date": state["snapshot_date"],
        "checks": {
            "transformation_validation": _transformation_validation_checks(sources, warehouse, quality_checks),
            "warehouse_validation": _warehouse_validation_checks(warehouse, quality_checks),
            "business_rule_validation": _business_rule_validation_checks(sources, warehouse),
        },
    }


@app.post("/validations/run", tags=["Validation"])
def run_validations(req: PipelineRequest) -> dict[str, Any]:
    try:
        source_path = _resolve(req.source_path)
        snapshot_date = _snapshot(req.snapshot_date)
        return {
            "source_path": str(source_path),
            "snapshot_date": snapshot_date.strftime("%Y-%m-%d"),
            "results": _run_required_validation_suite(source_path, snapshot_date),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Validation run failed: {exc}") from exc


@app.post("/extract", tags=["ETL Pipeline"])
def extract_endpoint(req: PipelineRequest) -> dict[str, Any]:
    try:
        source_path = _resolve(req.source_path)
        raw_sources, source_counts, extract_checks = _extract_stage(source_path)
        extract_id = _new_extract_id()
        EXTRACT_CACHE[extract_id] = {
            "raw_sources": raw_sources,
            "source_counts": source_counts,
            "checks": extract_checks,
            "source_path": str(source_path),
            "created_at": _now_timestamp(),
        }
        return {
            "stage": "extract",
            "extract_id": extract_id,
            "source_path": str(source_path),
            "source_counts": source_counts,
            "sample_rows": {
                "rental": _json_records(raw_sources["rental"], limit=3),
                "payment": _json_records(raw_sources["payment"], limit=3),
                "film": _json_records(raw_sources["film"], limit=3),
            },
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Extract failed: {exc}") from exc


@app.post("/clean", tags=["ETL Pipeline"])
def clean_endpoint(req: CleanRequest) -> dict[str, Any]:
    try:
        raw_sources, source_counts, source_path_text = _resolve_sources_for_clean(req)
        source_path = Path(source_path_text)
        utils.validate_required_columns(raw_sources)
        cleaned_sources = utils.clean_sources(raw_sources)
        clean_id = _new_clean_id()

        CLEAN_CACHE[clean_id] = {
            "sources": cleaned_sources,
            "source_counts": source_counts,
            "source_path": str(source_path),
            "extract_id": req.extract_id,
            "created_at": _now_timestamp(),
        }

        clean_checks = []
        for table, raw_df in raw_sources.items():
            clean_df = cleaned_sources[table]
            clean_checks.append(
                {
                    "table": table,
                    "raw_rows": int(len(raw_df)),
                    "clean_rows": int(len(clean_df)),
                    "duplicates_removed": int(len(raw_df) - len(clean_df)),
                }
            )

        return {
            "stage": "clean",
            "clean_id": clean_id,
            "extract_id": req.extract_id,
            "source_path": str(source_path),
            "source_counts": source_counts,
            "table_cleaning_stats": clean_checks,
            "sample_rows": {
                "customer": _json_records(cleaned_sources["customer"], limit=3),
                "film": _json_records(cleaned_sources["film"], limit=3),
                "payment": _json_records(cleaned_sources["payment"], limit=3),
            },
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Clean failed: {exc}") from exc


@app.post("/transform", tags=["ETL Pipeline"])
def transform_endpoint(req: TransformRequest) -> dict[str, Any]:
    try:
        snapshot_date = _snapshot(req.snapshot_date)
        sources, source_counts, source_path_text = _resolve_sources_for_transform(req)
        warehouse, quality_checks = run_transform(sources, snapshot_date, _now_timestamp())
        warehouse_counts = {table: int(len(df)) for table, df in warehouse.items()}
        transform_id = _new_transform_id()
        TRANSFORM_CACHE[transform_id] = {
            "warehouse": warehouse,
            "quality_checks": quality_checks,
            "sources": sources,
            "source_counts": source_counts,
            "source_path": source_path_text,
            "clean_id": req.clean_id,
            "snapshot_date": snapshot_date.strftime("%Y-%m-%d"),
            "created_at": _now_timestamp(),
        }
        return {
            "stage": "transform",
            "transform_input_mode": "clean_id",
            "transform_id": transform_id,
            "clean_id": req.clean_id,
            "source_path": source_path_text,
            "snapshot_date": snapshot_date.strftime("%Y-%m-%d"),
            "source_counts": source_counts,
            "warehouse_counts": warehouse_counts,
            "quality_summary": _quality_summary(quality_checks),
            "checks_preview": _json_records(quality_checks, limit=15),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Transform failed: {exc}") from exc


@app.post("/load", tags=["ETL Pipeline"])
def load_endpoint(req: LoadRequest) -> dict[str, Any]:
    try:
        schema_path = _resolve(req.schema_path)
        target_path = _resolve(req.target_path)
        output_dir = _resolve(req.output_dir)
        run_timestamp = _now_timestamp()
        target_path.parent.mkdir(parents=True, exist_ok=True)
        warehouse, quality_checks, source_counts, source_path_text, load_input_mode = _resolve_transform_for_load(req)
        source_path = Path(source_path_text)
        warehouse_counts = run_load(
            target_path=target_path,
            schema_path=schema_path,
            source_path=source_path,
            run_timestamp=run_timestamp,
            warehouse=warehouse,
            quality_checks=quality_checks,
        )

        output_dir.mkdir(parents=True, exist_ok=True)
        quality_report_path = output_dir / "data_quality_report.csv"
        quality_checks.to_csv(quality_report_path, index=False)

        load_checks = [
            _check_rows(
                "warehouse tables loaded",
                sum(1 for count in warehouse_counts.values() if count == 0),
                "all warehouse tables have rows" if all(count > 0 for count in warehouse_counts.values()) else "one or more tables are empty",
            ),
            _check_rows(
                "quality checks failed",
                int((quality_checks["status"] == "FAIL").sum()),
                "see quality report for details",
            ),
        ]

        return {
            "stage": "load",
            "load_input_mode": load_input_mode,
            "transform_id": req.transform_id,
            "source_counts": source_counts,
            "warehouse_counts": warehouse_counts,
            "target_path": str(target_path),
            "quality_report": str(quality_report_path),
            "checks": load_checks,
            "quality_summary": _quality_summary(quality_checks),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Load failed: {exc}") from exc


@app.post("/etl/run", tags=["ETL Pipeline"])
def etl_single_point(req: PipelineRequest) -> dict[str, Any]:
    try:
        source_path = _resolve(req.source_path)
        schema_path = _resolve(req.schema_path)
        target_path = _resolve(req.target_path)
        output_dir = _resolve(req.output_dir)
        snapshot_date = _snapshot(req.snapshot_date)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)

        result = run_etl(
            source_path=source_path,
            target_path=target_path,
            schema_path=schema_path,
            output_dir=output_dir,
            snapshot_date=snapshot_date,
        )
        return {
            "stage": "etl",
            "status": "success",
            "source_path": str(source_path),
            "target_path": str(target_path),
            "output_dir": str(output_dir),
            "snapshot_date": snapshot_date.strftime("%Y-%m-%d"),
            "source_counts": result.source_counts,
            "warehouse_counts": result.warehouse_counts,
            "quality_summary": _quality_summary(result.quality_checks),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"ETL failed: {exc}") from exc


@app.post("/export/csv", tags=["ETL Pipeline"])
def export_csv_endpoint(req: ExportCSVRequest) -> dict[str, Any]:
    try:
        output_dir = _resolve(req.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        state = TRANSFORM_CACHE.get(req.transform_id)
        if state is None:
            raise HTTPException(
                status_code=404,
                detail=f"transform_id '{req.transform_id}' not found. Run /transform first.",
            )
        warehouse = state["warehouse"]
        input_mode = "transform_id"

        exported_files: dict[str, str] = {}
        for table in utils.LOAD_ORDER:
            csv_path = output_dir / f"{table}.csv"
            warehouse[table].to_csv(csv_path, index=False)
            exported_files[table] = str(csv_path)

        checks = [
            _check_rows(
                "required csv files generated",
                int(sum(1 for table in utils.LOAD_ORDER if not (output_dir / f"{table}.csv").exists())),
                f"expected={len(utils.LOAD_ORDER)} files",
            )
        ]

        return {
            "stage": "export_csv",
            "input_mode": input_mode,
            "transform_id": req.transform_id,
            "output_dir": str(output_dir),
            "exported_files": exported_files,
            "checks": checks,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"CSV export failed: {exc}") from exc


@app.post("/warehouse/overview", tags=["Warehouse"])
def warehouse_overview(req: WarehouseRequest) -> dict[str, Any]:
    try:
        target_path = _resolve(req.target_path)
        if not target_path.exists():
            raise HTTPException(status_code=404, detail=f"Warehouse DB not found: {target_path}")
        return {
            "target_path": str(target_path),
            "table_counts": _warehouse_table_counts(target_path),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Warehouse overview failed: {exc}") from exc


@app.get("/queries/list", tags=["Warehouse"])
def list_queries() -> dict[str, list[str]]:
    return {"queries": sorted(SAMPLE_QUERIES.keys())}


@app.post("/queries/run", tags=["Warehouse"])
def run_query(req: QueryRequest) -> dict[str, Any]:
    query = SAMPLE_QUERIES.get(req.query_name)
    if query is None:
        raise HTTPException(status_code=404, detail=f"Unknown query '{req.query_name}'. Use /queries/list.")

    target_path = _resolve(req.target_path)
    if not target_path.exists():
        raise HTTPException(status_code=404, detail=f"Warehouse DB not found: {target_path}")

    try:
        with sqlite3.connect(target_path) as conn:
            df = pd.read_sql_query(query, conn).head(req.limit)
        return {
            "query_name": req.query_name,
            "target_path": str(target_path),
            "row_count": int(len(df)),
            "columns": list(df.columns),
            "rows": _json_records(df, limit=req.limit),
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Query execution failed: {exc}") from exc


@app.post("/queries/run-all", tags=["Warehouse"])
def run_all_queries(req: WarehouseRequest) -> dict[str, Any]:
    target_path = _resolve(req.target_path)
    if not target_path.exists():
        raise HTTPException(status_code=404, detail=f"Warehouse DB not found: {target_path}")

    out: dict[str, Any] = {}
    try:
        with sqlite3.connect(target_path) as conn:
            for name, query in SAMPLE_QUERIES.items():
                df = pd.read_sql_query(query, conn).head(10)
                out[name] = {
                    "row_count": int(len(df)),
                    "columns": list(df.columns),
                    "rows": _json_records(df, limit=10),
                }
        return {"target_path": str(target_path), "results": out}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Run all queries failed: {exc}") from exc


@app.post("/llm/ask-query", tags=["LLM SQL"])
def ask_llm_query(req: AskLLMQueryRequest) -> dict[str, Any]:
    try:
        target_path = _resolve(req.target_path)
        resolved_question, selected_prompt_index = _resolve_llm_question(
            custom_question=req.question,
            prompt_index=req.prompt_index,
            prompt_pool=STATIC_NL_QUERY_PROMPTS,
            prompt_kind="query",
        )
        result = llm_sql_runner.ask_llm_and_run_query(
            target_path=target_path,
            question=resolved_question,
            api_key=None,
            model=req.model,
            limit=req.limit,
        )
        return {
            "question": resolved_question,
            "prompt_index": selected_prompt_index,
            "target_path": str(target_path),
            "model": result.model,
            "sql": result.sql,
            "explanation": result.explanation,
            "row_count": result.row_count,
            "columns": result.columns,
            "rows": result.rows,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"ask-query failed: {exc}") from exc


@app.post("/llm/ask-query-visualization", tags=["LLM SQL"])
def ask_llm_query_visualization(req: AskLLMVizRequest) -> dict[str, Any]:
    try:
        target_path = _resolve(req.target_path)
        output_dir = _resolve(req.output_dir)
        resolved_question, selected_prompt_index = _resolve_llm_question(
            custom_question=req.question,
            prompt_index=req.prompt_index,
            prompt_pool=STATIC_NL_VIZ_PROMPTS,
            prompt_kind="visualization",
        )
        result = llm_sql_runner.ask_llm_and_render_visualization(
            target_path=target_path,
            question=resolved_question,
            output_dir=output_dir,
            api_key=None,
            model=req.model,
            limit=req.limit,
        )
        return {
            "question": resolved_question,
            "prompt_index": selected_prompt_index,
            "target_path": str(target_path),
            "model": result.model,
            "sql": result.sql,
            "explanation": result.explanation,
            "row_count": result.row_count,
            "columns": result.columns,
            "rows": result.rows,
            "chart_type": result.chart_type,
            "x_column": result.x_column,
            "y_column": result.y_column,
            "title": result.title,
            "chart_path": result.chart_path,
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"ask-query-visualization failed: {exc}") from exc


@app.get("/llm/ask-query-visualization/image", tags=["LLM SQL"])
def ask_llm_query_visualization_image(chart_path: str) -> FileResponse:
    path = _resolve(chart_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Chart not found: {path}")
    return FileResponse(path=path, media_type="image/png", filename=path.name)


@app.post("/visualizations/quality-checks", tags=["Visualization"])
def quality_checks_visualization(req: VisualizationRequest) -> dict[str, Any]:
    try:
        target_path = _resolve(req.target_path)
        output_dir = _resolve(req.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        chart_path = output_dir / "quality_status_chart.png"
        if not target_path.exists():
            raise HTTPException(status_code=404, detail=f"Warehouse DB not found: {target_path}")

        with sqlite3.connect(target_path) as conn:
            df = pd.read_sql_query(
                """
                SELECT status, COUNT(*) AS count
                FROM etl_quality_checks
                GROUP BY status
                ORDER BY status
                """,
                conn,
            )
        if df.empty:
            raise HTTPException(status_code=404, detail="No data found in etl_quality_checks.")

        plt.figure(figsize=(6, 4))
        plt.bar(df["status"], df["count"], color=["#2E8B57" if x == "PASS" else "#D9534F" for x in df["status"]])
        plt.title("Quality Check Status Counts")
        plt.xlabel("Status")
        plt.ylabel("Count")
        plt.tight_layout()
        plt.savefig(chart_path, dpi=120)
        plt.close()

        return {
            "chart_path": str(chart_path),
            "image_base64": _render_and_encode_plot(chart_path),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Quality visualization failed: {exc}") from exc


@app.get("/visualizations/quality-checks/image", tags=["Visualization"])
def quality_checks_image(
    target_path: str = DEFAULT_TARGET_PATH,
    output_dir: str = DEFAULT_OUTPUT_DIR,
) -> FileResponse:
    req = VisualizationRequest(target_path=target_path, output_dir=output_dir)
    result = quality_checks_visualization(req)
    chart_path = Path(result["chart_path"])
    return FileResponse(path=chart_path, media_type="image/png", filename=chart_path.name)


@app.post("/visualizations/warehouse-counts", tags=["Visualization"])
def warehouse_counts_visualization(req: VisualizationRequest) -> dict[str, Any]:
    try:
        target_path = _resolve(req.target_path)
        output_dir = _resolve(req.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        chart_path = output_dir / "warehouse_table_counts.png"
        if not target_path.exists():
            raise HTTPException(status_code=404, detail=f"Warehouse DB not found: {target_path}")

        counts = _warehouse_table_counts(target_path)
        labels = list(counts.keys())
        values = list(counts.values())

        plt.figure(figsize=(10, 5))
        plt.bar(labels, values, color="#1f77b4")
        plt.title("Warehouse Table Row Counts")
        plt.xlabel("Table")
        plt.ylabel("Rows")
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()
        plt.savefig(chart_path, dpi=120)
        plt.close()

        return {
            "chart_path": str(chart_path),
            "image_base64": _render_and_encode_plot(chart_path),
            "table_counts": counts,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Warehouse visualization failed: {exc}") from exc


@app.get("/visualizations/warehouse-counts/image", tags=["Visualization"])
def warehouse_counts_image(
    target_path: str = DEFAULT_TARGET_PATH,
    output_dir: str = DEFAULT_OUTPUT_DIR,
) -> FileResponse:
    req = VisualizationRequest(target_path=target_path, output_dir=output_dir)
    result = warehouse_counts_visualization(req)
    chart_path = Path(result["chart_path"])
    return FileResponse(path=chart_path, media_type="image/png", filename=chart_path.name)
