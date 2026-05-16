from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from openai import OpenAI


ALLOWED_SQL_PREFIXES = ("select", "with")
LOCAL_KEY_FILE = "OPENAI_API_KEY.txt"
FORBIDDEN_SQL_PATTERNS = (
    r"\binsert\b",
    r"\bupdate\b",
    r"\bdelete\b",
    r"\bdrop\b",
    r"\balter\b",
    r"\bcreate\b",
    r"\battach\b",
    r"\bdetach\b",
    r"\bpragma\b",
    r"\breindex\b",
    r"\bvacuum\b",
)


@dataclass
class LLMQueryResult:
    sql: str
    rows: list[dict[str, Any]]
    row_count: int
    columns: list[str]
    model: str
    explanation: str


@dataclass
class LLMVisualizationResult:
    sql: str
    rows: list[dict[str, Any]]
    row_count: int
    columns: list[str]
    model: str
    explanation: str
    chart_type: str
    x_column: str
    y_column: str
    title: str
    chart_path: str


def _extract_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise ValueError("Model response is not valid JSON.")
        return json.loads(match.group(0))


def _normalize_sql(sql: str) -> str:
    s = sql.strip().rstrip(";").strip()
    if not s:
        raise ValueError("Empty SQL generated.")
    lowered = s.lower()
    if not lowered.startswith(ALLOWED_SQL_PREFIXES):
        raise ValueError("Only SELECT/CTE queries are allowed.")
    for pattern in FORBIDDEN_SQL_PATTERNS:
        if re.search(pattern, lowered):
            raise ValueError(f"Disallowed SQL detected: {pattern}")
    return s


def _resolve_api_key(api_key: str | None) -> str:
    file_key = ""
    key_path = Path.cwd() / LOCAL_KEY_FILE
    if key_path.exists():
        file_key = key_path.read_text(encoding="utf-8", errors="ignore").strip()
    key = (api_key or os.getenv("OPENAI_API_KEY") or file_key or "").strip()
    if not key:
        raise ValueError(
            "OpenAI API key is missing. Set OPENAI_API_KEY environment variable "
            f"or place your key in {LOCAL_KEY_FILE}."
        )
    return key


def get_schema_metadata(target_path: Path) -> dict[str, Any]:
    if not target_path.exists():
        raise FileNotFoundError(f"SQLite DB not found: {target_path}")
    schema: dict[str, Any] = {}
    with sqlite3.connect(target_path) as conn:
        tables = pd.read_sql_query(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name",
            conn,
        )
        for table in tables["name"].tolist():
            cols = pd.read_sql_query(f"PRAGMA table_info({table})", conn)
            schema[table] = [
                {"name": row["name"], "type": row["type"], "notnull": int(row["notnull"]), "pk": int(row["pk"])}
                for _, row in cols.iterrows()
            ]
    return schema


def _build_sql_prompt(question: str, schema: dict[str, Any]) -> str:
    return (
        "You are an expert SQLite analytics assistant.\n"
        "Task: generate one safe read-only SQLite query based on the user question and schema.\n"
        "Rules:\n"
        "1) Output ONLY JSON.\n"
        "2) JSON format: {\"sql\":\"...\",\"explanation\":\"...\"}\n"
        "3) SQL must be a single SELECT (or WITH...SELECT) query.\n"
        "4) Do not use INSERT/UPDATE/DELETE/DDL/PRAGMA.\n"
        "5) Use only listed tables and columns.\n\n"
        f"Schema:\n{json.dumps(schema, ensure_ascii=True)}\n\n"
        f"User question:\n{question}\n"
    )


def _build_viz_prompt(question: str, schema: dict[str, Any]) -> str:
    return (
        "You are an expert SQLite analytics assistant.\n"
        "Task: generate one safe read-only SQLite query and a simple chart plan.\n"
        "Rules:\n"
        "1) Output ONLY JSON.\n"
        "2) JSON format: "
        "{\"sql\":\"...\",\"explanation\":\"...\",\"chart_type\":\"bar|line\",\"x_column\":\"...\",\"y_column\":\"...\",\"title\":\"...\"}\n"
        "3) SQL must be a single SELECT (or WITH...SELECT) query.\n"
        "4) Do not use INSERT/UPDATE/DELETE/DDL/PRAGMA.\n"
        "5) Use only listed tables and columns.\n"
        "6) Returned SQL should include columns that match x_column and y_column.\n\n"
        f"Schema:\n{json.dumps(schema, ensure_ascii=True)}\n\n"
        f"User question:\n{question}\n"
    )


def _call_llm(prompt: str, model: str, api_key: str) -> dict[str, Any]:
    client = OpenAI(api_key=api_key)
    response = client.responses.create(
        model=model,
        input=prompt,
    )
    text = (response.output_text or "").strip()
    if not text:
        raise ValueError("LLM returned empty output.")
    return _extract_json_object(text)


def _query_sqlite(target_path: Path, sql: str, limit: int) -> pd.DataFrame:
    safe_sql = _normalize_sql(sql)
    wrapped = f"SELECT * FROM ({safe_sql}) AS q LIMIT {int(limit)}"
    with sqlite3.connect(target_path) as conn:
        return pd.read_sql_query(wrapped, conn)


def ask_llm_and_run_query(
    *,
    target_path: Path,
    question: str,
    api_key: str | None,
    model: str = "gpt-5-mini",
    limit: int = 200,
) -> LLMQueryResult:
    schema = get_schema_metadata(target_path)
    payload = _call_llm(_build_sql_prompt(question, schema), model=model, api_key=_resolve_api_key(api_key))

    sql = _normalize_sql(str(payload.get("sql", "")))
    explanation = str(payload.get("explanation", "")).strip()
    df = _query_sqlite(target_path, sql, limit=limit)
    df = df.where(pd.notna(df), None)
    return LLMQueryResult(
        sql=sql,
        rows=df.to_dict(orient="records"),
        row_count=int(len(df)),
        columns=list(df.columns),
        model=model,
        explanation=explanation,
    )


def ask_llm_and_render_visualization(
    *,
    target_path: Path,
    question: str,
    output_dir: Path,
    api_key: str | None,
    model: str = "gpt-5-mini",
    limit: int = 200,
) -> LLMVisualizationResult:
    schema = get_schema_metadata(target_path)
    payload = _call_llm(_build_viz_prompt(question, schema), model=model, api_key=_resolve_api_key(api_key))

    sql = _normalize_sql(str(payload.get("sql", "")))
    explanation = str(payload.get("explanation", "")).strip()
    chart_type = str(payload.get("chart_type", "bar")).strip().lower()
    if chart_type not in {"bar", "line"}:
        chart_type = "bar"
    x_column = str(payload.get("x_column", "")).strip()
    y_column = str(payload.get("y_column", "")).strip()
    title = str(payload.get("title", question)).strip() or question

    df = _query_sqlite(target_path, sql, limit=limit)
    if x_column not in df.columns or y_column not in df.columns:
        raise ValueError(f"Visualization columns missing in result. x='{x_column}', y='{y_column}', columns={list(df.columns)}")

    output_dir.mkdir(parents=True, exist_ok=True)
    chart_path = output_dir / "llm_query_visualization.png"
    plt.figure(figsize=(10, 5))
    if chart_type == "line":
        plt.plot(df[x_column], df[y_column])
    else:
        plt.bar(df[x_column], df[y_column])
    plt.title(title)
    plt.xlabel(x_column)
    plt.ylabel(y_column)
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()
    plt.savefig(chart_path, dpi=120)
    plt.close()

    df = df.where(pd.notna(df), None)
    return LLMVisualizationResult(
        sql=sql,
        rows=df.to_dict(orient="records"),
        row_count=int(len(df)),
        columns=list(df.columns),
        model=model,
        explanation=explanation,
        chart_type=chart_type,
        x_column=x_column,
        y_column=y_column,
        title=title,
        chart_path=str(chart_path),
    )
