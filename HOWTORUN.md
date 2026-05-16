# HOW TO RUN

## 1. Paths (current hierarchy)

- Source dump: `data/source/sakila_dump.sql`
- Schema SQL: `sql/01_create_dw_schema.sql`
- Sample queries: `sql/02_sample_bi_queries.sql`
- Runtime outputs: `artifacts/runtime/`
- Report: `docs/report/report.docx`

## 2. Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

For LLM endpoints, set key either by:
- environment variable `OPENAI_API_KEY`, or
- file `OPENAI_API_KEY.txt` in project root (copy `OPENAI_API_KEY.txt.example`).

## 3. Run CLI ETL

```bash
python etl.py --source data/source/sakila_dump.sql --schema sql/01_create_dw_schema.sql --target artifacts/runtime/sakila_dw.db --output-dir artifacts/runtime/api_output --snapshot-date 2026-05-16
```

## 4. Run API

```bash
uvicorn api:app --reload --host 127.0.0.1 --port 8000
```

Swagger UI:
- `http://127.0.0.1:8000/docs`

## 5. API pipeline order

1. `POST /extract` -> returns `extract_id`
2. `POST /clean` with `extract_id` -> returns `clean_id`
3. `POST /transform` with `clean_id` -> returns `transform_id`
4. `POST /validate/extract` with `extract_id`
5. `POST /validate/transform` with `transform_id`
6. `POST /load` with `transform_id`
7. `POST /export/csv` with `transform_id`

Validation reference endpoint:
- `GET /validations/catalog`

## 6. Query and visualization

- Static SQL:
  - `GET /queries/list`
  - `POST /queries/run`
  - `POST /queries/run-all`
- LLM SQL:
  - `GET /llm/prompts`
  - `POST /llm/ask-query`
  - `POST /llm/ask-query-visualization`
  - `GET /llm/ask-query-visualization/image?chart_path=...`
- Built-in charts:
  - `POST /visualizations/quality-checks`
  - `POST /visualizations/warehouse-counts`

## 7. Reset workspace outputs

Use:
- `POST /admin/reset-workspace`

This removes runtime-generated outputs and clears in-memory stage IDs.

## 8. Important notes

- Do not commit `OPENAI_API_KEY.txt`.
- `sql/01_create_dw_schema.sql` is still used by load/ETL to create schema.
- You do not need a separate "create warehouse endpoint"; `/load` and `/etl/run` create/load it in pipeline flow.
