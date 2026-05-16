# Unified ETL Warehouse API

This repository delivers a complete, reproducible data engineering workflow: it ingests a normalized OLTP SQL dump, cleans and validates source data, transforms it into a dimensional warehouse model (dimensions, bridge tables, and fact tables), loads the result into SQLite, and exposes every stage through a FastAPI service with stage-by-stage IDs, validation endpoints, query execution, and visualization support.

## Project Structure

- `api.py` FastAPI/Uvicorn service
- `etl.py` CLI ETL entrypoint
- `extract.py`, `transform.py`, `load.py` ETL stage modules
- `utils/` transformation and validation helpers
- `sql/01_create_dw_schema.sql` warehouse schema
- `sql/02_sample_bi_queries.sql` sample BI queries
- `data/source/sakila_dump.sql` source dump
- `docs/report/report.docx` report
- `docs/report/report_update_2026-05-16.md` addendum for hierarchy/path updates
- `artifacts/runtime/` generated runtime outputs
- `OPENAI_API_KEY.txt.example` template for local key setup (do not commit real key file)

## Run ETL (CLI)

```bash
python etl.py --source data/source/sakila_dump.sql --schema sql/01_create_dw_schema.sql --target artifacts/runtime/sakila_dw.db --output-dir artifacts/runtime/api_output --snapshot-date 2026-05-16
```

## Run API

```bash
uvicorn api:app --reload --host 127.0.0.1 --port 8000
```

Open docs at `http://127.0.0.1:8000/docs`.

## Main API Flow

1. `POST /extract` -> `extract_id`
2. `POST /clean` (requires `extract_id`) -> `clean_id`
3. `POST /transform` (requires `clean_id`) -> `transform_id`
4. `POST /validate/extract` / `POST /validate/transform`
5. `POST /load` (requires `transform_id`)
6. `POST /export/csv` (requires `transform_id`)

## Validation API

- `GET /validations/catalog` check definitions by category
- `POST /validate/extract` run source/structure checks on `extract_id`
- `POST /validate/transform` run transformation/warehouse/business checks on `transform_id`

## LLM Query API

- `GET /llm/prompts` static prompt sets for query and visualization
- `POST /llm/ask-query` natural language -> SQL -> execute
- `POST /llm/ask-query-visualization` natural language -> SQL -> execute -> chart
- `GET /llm/ask-query-visualization/image?chart_path=...` render generated chart image

## Runtime Cleanup

`POST /admin/reset-workspace` clears:
- `artifacts/runtime/api_output`
- `artifacts/runtime/warehouse_api.db`
- in-memory pipeline stage caches

## Security Note

Put your real API key only in local `OPENAI_API_KEY.txt` or env var `OPENAI_API_KEY`.
