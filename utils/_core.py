#!/usr/bin/env python3
"""
Sakila OLTP SQL Dump -> Analytics Data Warehouse ETL
=====================================================

This script reads a MySQL Sakila-style OLTP dump file, extracts the required
source tables, transforms them into a dimensional model, creates a SQLite data
warehouse, loads dimensions/bridges/facts in dependency order, and writes data
quality audit outputs.

Expected OLTP source tables:
    rental, payment, customer, film, inventory, store, staff, address, city,
    country, category, film_category, language, actor, film_actor

Main outputs:
    - SQLite warehouse database, default: sakila_dw.db
    - data_quality_report.csv
    - etl_run_summary.json

Example:
    python etl.py --source sakila_dump.sql --target sakila_dw.db --output-dir output

Dependencies:
    pandas

Notes:
    - The target DDL is SQLite-based for easy local execution.
    - The parser is designed for MySQL dump INSERT statements produced by
      mysqldump. It handles quoted strings, escaped characters, NULLs, numerics,
      and ignores binary/blob literals such as _binary '...' because they are not
      needed for this dimensional model.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import pandas as pd

REQUIRED_TABLES = [
    "rental", "payment", "customer", "film", "inventory", "store", "staff",
    "address", "city", "country", "category", "film_category", "language",
    "actor", "film_actor",
]

LOAD_ORDER = [
    "dim_date", "dim_customer", "dim_staff", "dim_store", "dim_film",
    "dim_actor", "dim_category", "dim_language", "bridge_film_actor",
    "bridge_film_category", "fact_rental", "fact_payment",
    "fact_inventory_snapshot",
]

DATE_COLUMNS = {
    "rental": ["rental_date", "return_date", "last_update"],
    "payment": ["payment_date", "last_update"],
    "customer": ["create_date", "last_update"],
    "film": ["last_update"],
    "inventory": ["last_update"],
    "store": ["last_update"],
    "staff": ["last_update"],
    "address": ["last_update"],
    "city": ["last_update"],
    "country": ["last_update"],
    "category": ["last_update"],
    "film_category": ["last_update"],
    "language": ["last_update"],
    "actor": ["last_update"],
    "film_actor": ["last_update"],
}

REQUIRED_COLUMNS = {
    "rental": ["rental_id", "rental_date", "inventory_id", "customer_id", "return_date", "staff_id"],
    "payment": ["payment_id", "customer_id", "staff_id", "rental_id", "amount", "payment_date"],
    "customer": ["customer_id", "store_id", "first_name", "last_name", "email", "address_id", "active", "create_date"],
    "film": ["film_id", "title", "description", "release_year", "language_id", "rental_duration", "rental_rate"],
    "inventory": ["inventory_id", "film_id", "store_id"],
    "store": ["store_id", "manager_staff_id", "address_id"],
    "staff": ["staff_id", "first_name", "last_name", "address_id", "email", "store_id", "active", "username"],
    "address": ["address_id", "address", "district", "city_id", "postal_code", "phone"],
    "city": ["city_id", "city", "country_id"],
    "country": ["country_id", "country"],
    "category": ["category_id", "name"],
    "film_category": ["film_id", "category_id"],
    "language": ["language_id", "name"],
    "actor": ["actor_id", "first_name", "last_name"],
    "film_actor": ["actor_id", "film_id"],
}

@dataclass
class ETLResult:
    source_counts: Dict[str, int]
    warehouse_counts: Dict[str, int]
    quality_checks: pd.DataFrame
    run_timestamp: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Sakila rental analytics data warehouse from a MySQL dump.")
    parser.add_argument("--source", required=True, help="Path to the Sakila MySQL dump .sql/.txt file.")
    parser.add_argument("--target", default="sakila_dw.db", help="Output SQLite DW database path.")
    parser.add_argument("--schema", default=None, help="Path to sql/01_create_dw_schema.sql. Defaults to script directory/sql.")
    parser.add_argument("--output-dir", default="output", help="Directory for data quality and summary outputs.")
    parser.add_argument("--snapshot-date", default=None, help="Snapshot date for inventory fact, YYYY-MM-DD. Defaults to today UTC.")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args()


def read_sql_text(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"Source file not found: {path}")
    return path.read_text(encoding="utf-8", errors="ignore")


def replace_binary_literals(sql_text: str) -> str:
    """Replace MySQL _binary '...' literals with NULL to stabilize parsing.

    Some Sakila dumps include binary image/blob payloads (for example in staff.picture)
    that can contain complex escaped content. The warehouse model does not need blob
    columns, so we safely normalize those literals to NULL before tuple parsing.
    """
    out: List[str] = []
    i = 0
    n = len(sql_text)
    while i < n:
        if sql_text.startswith("_binary '", i):
            out.append("NULL")
            i += len("_binary '")
            escaped = False
            while i < n:
                ch = sql_text[i]
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == "'":
                    i += 1
                    break
                i += 1
            continue
        out.append(sql_text[i])
        i += 1
    return "".join(out)


def sanitize_staff_picture_blobs(sql_text: str) -> str:
    """Replace staff.picture binary literal payloads with NULL.

    The staff table stores an image blob that is not needed for this DW.
    We target only patterns where a binary literal is immediately followed by
    an email-like value, which matches staff.picture -> staff.email.
    """
    marker = "INSERT INTO `staff` VALUES "
    end_marker = "\n/*!40000 ALTER TABLE `staff` ENABLE KEYS */"
    start = sql_text.find(marker)
    if start == -1:
        return sql_text
    end = sql_text.find(end_marker, start)
    if end == -1:
        return sql_text

    staff_block = sql_text[start:end]
    pattern = re.compile(r"_binary\s+'.*?'\s*,\s*'([^']+@[^']+)'", flags=re.S)
    sanitized_staff_block = pattern.sub(r"NULL,'\1'", staff_block)
    return sql_text[:start] + sanitized_staff_block + sql_text[end:]


def parse_columns(sql_text: str, table: str) -> List[str]:
    pattern = r"CREATE TABLE `" + re.escape(table) + r"` \((.*?)\) ENGINE="
    match = re.search(pattern, sql_text, flags=re.S)
    if not match:
        raise ValueError(f"Could not find CREATE TABLE block for `{table}`.")
    columns: List[str] = []
    for line in match.group(1).splitlines():
        line = line.strip()
        if line.startswith("`"):
            columns.append(line.split("`", 2)[1])
    return columns


def iter_insert_values(sql_text: str, table: str) -> Iterable[str]:
    """Yield raw VALUES sections for INSERT statements, ending at semicolons outside quotes."""
    marker = f"INSERT INTO `{table}` VALUES "
    start = 0
    while True:
        idx = sql_text.find(marker, start)
        if idx == -1:
            break
        pos = idx + len(marker)
        in_string = False
        escaped = False
        end = pos
        while end < len(sql_text):
            char = sql_text[end]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == "'":
                    in_string = False
            else:
                if char == "'":
                    in_string = True
                elif char == ";":
                    break
            end += 1
        yield sql_text[pos:end]
        start = end + 1


def split_tuples(values_sql: str) -> List[str]:
    tuples: List[str] = []
    buffer: List[str] = []
    depth = 0
    in_string = False
    escaped = False

    for char in values_sql:
        if in_string:
            buffer.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "'":
                in_string = False
            continue

        if char == "'":
            in_string = True
            buffer.append(char)
        elif char == "(":
            if depth == 0:
                buffer = []
            else:
                buffer.append(char)
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                tuples.append("".join(buffer))
                buffer = []
            else:
                buffer.append(char)
        elif depth > 0:
            buffer.append(char)
    return tuples


def split_fields(tuple_sql: str) -> List[str]:
    fields: List[str] = []
    buffer: List[str] = []
    in_string = False
    escaped = False

    for char in tuple_sql:
        if in_string:
            buffer.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "'":
                in_string = False
            continue

        if char == "'":
            in_string = True
            buffer.append(char)
        elif char == ",":
            fields.append("".join(buffer).strip())
            buffer = []
        else:
            buffer.append(char)
    fields.append("".join(buffer).strip())
    return fields


def split_fields_limited(tuple_sql: str, comma_splits: int) -> List[str]:
    """Split tuple fields by comma outside quoted strings up to N splits.

    Returns at most comma_splits + 1 elements where the last element contains
    the unsplit remainder.
    """
    fields: List[str] = []
    buffer: List[str] = []
    in_string = False
    escaped = False
    splits_done = 0

    for idx, char in enumerate(tuple_sql):
        if in_string:
            buffer.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "'":
                in_string = False
            continue

        if char == "'":
            in_string = True
            buffer.append(char)
        elif char == "," and splits_done < comma_splits:
            fields.append("".join(buffer).strip())
            buffer = []
            splits_done += 1
            if splits_done == comma_splits:
                remainder = tuple_sql[idx + 1 :].strip()
                fields.append(remainder)
                return fields
        else:
            buffer.append(char)

    fields.append("".join(buffer).strip())
    return fields


def parse_staff_tuple(tuple_sql: str) -> List[object]:
    """Parse a staff tuple while tolerating arbitrary binary blob picture data."""
    head_match = re.match(
        r"^\s*(?P<staff_id>[+-]?\d+)\s*,\s*"
        r"(?P<first_name>'[^']*'|NULL)\s*,\s*"
        r"(?P<last_name>'[^']*'|NULL)\s*,\s*"
        r"(?P<address_id>[+-]?\d+|NULL)\s*,",
        tuple_sql,
        flags=re.S,
    )
    tail_match = re.search(
        r",\s*(?P<email>'[^']*@[^']*'|NULL)\s*,\s*"
        r"(?P<store_id>[+-]?\d+|NULL)\s*,\s*"
        r"(?P<active>[+-]?\d+|NULL)\s*,\s*"
        r"(?P<username>'[^']*'|NULL)\s*,\s*"
        r"(?P<password>'[^']*'|NULL)\s*,\s*"
        r"(?P<last_update>'\d{4}-\d{2}-\d{2} [^']*'|NULL)\s*$",
        tuple_sql,
        flags=re.S,
    )
    if not head_match or not tail_match:
        raise ValueError(f"Could not parse staff tuple. Raw tuple starts: {tuple_sql[:200]}")

    tokens = [
        head_match.group("staff_id"),
        head_match.group("first_name"),
        head_match.group("last_name"),
        head_match.group("address_id"),
        "NULL",  # picture blob intentionally dropped from analytical model
        tail_match.group("email"),
        tail_match.group("store_id"),
        tail_match.group("active"),
        tail_match.group("username"),
        tail_match.group("password"),
        tail_match.group("last_update"),
    ]
    return [parse_mysql_literal(token) for token in tokens]


def parse_mysql_literal(token: str):
    token = token.strip()
    if token.upper() == "NULL":
        return None
    if token.startswith("_binary"):
        return None
    if token.startswith("'") and token.endswith("'"):
        raw = token[1:-1]
        escape_map = {
            "0": "\x00", "'": "'", '"': '"', "b": "\b", "n": "\n",
            "r": "\r", "t": "\t", "Z": "\x1A", "\\": "\\",
        }
        output: List[str] = []
        i = 0
        while i < len(raw):
            if raw[i] == "\\" and i + 1 < len(raw):
                output.append(escape_map.get(raw[i + 1], raw[i + 1]))
                i += 2
            else:
                output.append(raw[i])
                i += 1
        return "".join(output)
    if re.fullmatch(r"[+-]?\d+", token):
        return int(token)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\d*\.\d+)(?:[eE][+-]?\d+)?", token):
        return float(token)
    return token


def parse_table(sql_text: str, table: str) -> pd.DataFrame:
    columns = parse_columns(sql_text, table)
    rows: List[List[object]] = []
    for values_sql in iter_insert_values(sql_text, table):
        for tuple_sql in split_tuples(values_sql):
            if table == "staff":
                row = parse_staff_tuple(tuple_sql)
                if len(row) != len(columns):
                    raise ValueError(
                        f"Column mismatch in `staff`: expected {len(columns)}, got {len(row)}. "
                        f"First fields: {row[:5]}"
                    )
                rows.append(row)
            else:
                fields = split_fields(tuple_sql)
                if len(fields) != len(columns):
                    raise ValueError(
                        f"Column mismatch in `{table}`: expected {len(columns)}, got {len(fields)}. "
                        f"First fields: {fields[:5]}"
                    )
                rows.append([parse_mysql_literal(field) for field in fields])
    return pd.DataFrame(rows, columns=columns)


def extract_sources(source_path: Path) -> Dict[str, pd.DataFrame]:
    logging.info("Reading source dump: %s", source_path)
    sql_text = sanitize_staff_picture_blobs(read_sql_text(source_path))
    sources = {}
    for table in REQUIRED_TABLES:
        logging.info("Extracting table: %s", table)
        sources[table] = parse_table(sql_text, table)
    return sources


def validate_required_columns(sources: Dict[str, pd.DataFrame]) -> None:
    for table, required_cols in REQUIRED_COLUMNS.items():
        missing = [col for col in required_cols if col not in sources[table].columns]
        if missing:
            raise ValueError(f"Table `{table}` is missing required columns: {missing}")


def clean_text_value(value):
    if pd.isna(value):
        return None
    return str(value).strip()


def title_case(value):
    value = clean_text_value(value)
    if value is None:
        return None
    return value.title()


def clean_sources(sources: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    logging.info("Cleaning source data")
    cleaned: Dict[str, pd.DataFrame] = {}
    for table, df in sources.items():
        cdf = df.copy().drop_duplicates().reset_index(drop=True)
        for col in cdf.columns:
            if cdf[col].dtype == object:
                cdf[col] = cdf[col].map(clean_text_value)
        for col in DATE_COLUMNS.get(table, []):
            if col in cdf.columns:
                cdf[col] = pd.to_datetime(cdf[col], errors="coerce")
        cleaned[table] = cdf

    # Standardize display casing for names/titles while preserving IDs.
    for table in ["actor", "customer", "staff"]:
        for col in ["first_name", "last_name"]:
            if col in cleaned[table].columns:
                cleaned[table][col] = cleaned[table][col].map(title_case)
    cleaned["film"]["title"] = cleaned["film"]["title"].map(title_case)
    cleaned["category"]["name"] = cleaned["category"]["name"].map(title_case)
    cleaned["language"]["name"] = cleaned["language"]["name"].map(title_case)

    # Numeric conversions.
    numeric_columns = {
        "payment": ["amount"],
        "film": ["rental_duration", "rental_rate", "length", "replacement_cost", "release_year"],
    }
    for table, cols in numeric_columns.items():
        for col in cols:
            if col in cleaned[table].columns:
                cleaned[table][col] = pd.to_numeric(cleaned[table][col], errors="coerce")

    return cleaned


def add_surrogate_key(df: pd.DataFrame, key_name: str) -> pd.DataFrame:
    out = df.copy().reset_index(drop=True)
    out.insert(0, key_name, range(1, len(out) + 1))
    return out


def format_datetime_for_sql(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].dt.strftime("%Y-%m-%d %H:%M:%S")
            out[col] = out[col].where(out[col].notna(), None)
    return out


def nullable_int(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").astype("Int64")


def make_date_key(series: pd.Series) -> pd.Series:
    as_dt = pd.to_datetime(series, errors="coerce")
    keys = pd.to_numeric(as_dt.dt.strftime("%Y%m%d"), errors="coerce")
    return keys.astype("Int64")


def build_geography(address: pd.DataFrame, city: pd.DataFrame, country: pd.DataFrame) -> pd.DataFrame:
    geo = (
        address.merge(city[["city_id", "city", "country_id"]], on="city_id", how="left")
        .merge(country[["country_id", "country"]], on="country_id", how="left")
    )
    keep = ["address_id", "address", "address2", "district", "city", "country", "postal_code", "phone"]
    return geo[keep]


def build_dim_date(sources: Dict[str, pd.DataFrame], snapshot_date: pd.Timestamp) -> pd.DataFrame:
    date_values = []
    for table, cols in DATE_COLUMNS.items():
        for col in cols:
            if col in sources[table].columns:
                date_values.extend(pd.to_datetime(sources[table][col], errors="coerce").dropna().dt.normalize().tolist())
    date_values.append(snapshot_date.normalize())
    if not date_values:
        date_values = [pd.Timestamp.utcnow().normalize()]
    dates = pd.Series(pd.to_datetime(date_values)).dropna().drop_duplicates().sort_values()
    dim_date = pd.DataFrame({"full_date": dates.dt.strftime("%Y-%m-%d")})
    dt = pd.to_datetime(dim_date["full_date"])
    dim_date.insert(0, "date_key", dt.dt.strftime("%Y%m%d").astype(int))
    dim_date["day_of_month"] = dt.dt.day
    dim_date["month_number"] = dt.dt.month
    dim_date["month_name"] = dt.dt.month_name()
    dim_date["quarter_number"] = dt.dt.quarter
    dim_date["year_number"] = dt.dt.year
    dim_date["week_of_year"] = dt.dt.isocalendar().week.astype(int)
    dim_date["day_name"] = dt.dt.day_name()
    dim_date["is_weekend"] = dt.dt.dayofweek.isin([5, 6]).astype(int)
    return dim_date


def build_dimensions(sources: Dict[str, pd.DataFrame], snapshot_date: pd.Timestamp) -> Dict[str, pd.DataFrame]:
    logging.info("Building dimensions")
    geo = build_geography(sources["address"], sources["city"], sources["country"])

    dim_customer = sources["customer"].merge(geo, on="address_id", how="left")
    dim_customer["full_name"] = (dim_customer["first_name"].fillna("") + " " + dim_customer["last_name"].fillna("")).str.strip()
    dim_customer = add_surrogate_key(dim_customer[[
        "customer_id", "first_name", "last_name", "full_name", "email", "active", "create_date",
        "address", "address2", "district", "city", "country", "postal_code", "phone", "last_update",
    ]], "customer_key")

    dim_staff = sources["staff"].merge(geo, on="address_id", how="left")
    dim_staff["full_name"] = (dim_staff["first_name"].fillna("") + " " + dim_staff["last_name"].fillna("")).str.strip()
    dim_staff = add_surrogate_key(dim_staff[[
        "staff_id", "first_name", "last_name", "full_name", "email", "username", "active", "store_id",
        "address", "address2", "district", "city", "country", "postal_code", "phone", "last_update",
    ]], "staff_key")

    dim_store = sources["store"].merge(geo, on="address_id", how="left")
    dim_store = add_surrogate_key(dim_store[[
        "store_id", "manager_staff_id", "address", "address2", "district", "city", "country",
        "postal_code", "phone", "last_update",
    ]], "store_key")

    dim_language = add_surrogate_key(
        sources["language"][["language_id", "name", "last_update"]].rename(columns={"name": "language_name"}),
        "language_key",
    )

    language_lookup = dim_language[["language_id", "language_key", "language_name"]]
    dim_film = sources["film"].merge(language_lookup, on="language_id", how="left")
    dim_film = add_surrogate_key(dim_film[[
        "film_id", "title", "description", "release_year", "language_key", "language_id", "language_name",
        "original_language_id", "rental_duration", "rental_rate", "length", "replacement_cost",
        "rating", "special_features", "last_update",
    ]], "film_key")

    dim_actor = sources["actor"].copy()
    dim_actor["full_name"] = (dim_actor["first_name"].fillna("") + " " + dim_actor["last_name"].fillna("")).str.strip()
    dim_actor = add_surrogate_key(dim_actor[["actor_id", "first_name", "last_name", "full_name", "last_update"]], "actor_key")

    dim_category = add_surrogate_key(
        sources["category"][["category_id", "name", "last_update"]].rename(columns={"name": "category_name"}),
        "category_key",
    )

    dim_date = build_dim_date(sources, snapshot_date)

    return {
        "dim_date": dim_date,
        "dim_customer": dim_customer,
        "dim_staff": dim_staff,
        "dim_store": dim_store,
        "dim_language": dim_language,
        "dim_film": dim_film,
        "dim_actor": dim_actor,
        "dim_category": dim_category,
    }


def map_keys(dimensions: Dict[str, pd.DataFrame]) -> Dict[str, Dict[int, int]]:
    return {
        "customer": dict(zip(dimensions["dim_customer"]["customer_id"], dimensions["dim_customer"]["customer_key"])),
        "staff": dict(zip(dimensions["dim_staff"]["staff_id"], dimensions["dim_staff"]["staff_key"])),
        "store": dict(zip(dimensions["dim_store"]["store_id"], dimensions["dim_store"]["store_key"])),
        "film": dict(zip(dimensions["dim_film"]["film_id"], dimensions["dim_film"]["film_key"])),
        "actor": dict(zip(dimensions["dim_actor"]["actor_id"], dimensions["dim_actor"]["actor_key"])),
        "category": dict(zip(dimensions["dim_category"]["category_id"], dimensions["dim_category"]["category_key"])),
    }


def build_bridges(sources: Dict[str, pd.DataFrame], maps: Dict[str, Dict[int, int]]) -> Dict[str, pd.DataFrame]:
    logging.info("Building bridge tables")
    bridge_film_actor = sources["film_actor"][["film_id", "actor_id"]].drop_duplicates().copy()
    bridge_film_actor["film_key"] = bridge_film_actor["film_id"].map(maps["film"])
    bridge_film_actor["actor_key"] = bridge_film_actor["actor_id"].map(maps["actor"])
    bridge_film_actor = bridge_film_actor.dropna(subset=["film_key", "actor_key"])
    bridge_film_actor = bridge_film_actor[["film_key", "actor_key", "film_id", "actor_id"]]

    bridge_film_category = sources["film_category"][["film_id", "category_id"]].drop_duplicates().copy()
    bridge_film_category["film_key"] = bridge_film_category["film_id"].map(maps["film"])
    bridge_film_category["category_key"] = bridge_film_category["category_id"].map(maps["category"])
    bridge_film_category = bridge_film_category.dropna(subset=["film_key", "category_key"])
    bridge_film_category = bridge_film_category[["film_key", "category_key", "film_id", "category_id"]]

    return {
        "bridge_film_actor": bridge_film_actor.astype({"film_key": int, "actor_key": int}),
        "bridge_film_category": bridge_film_category.astype({"film_key": int, "category_key": int}),
    }


def build_facts(
    sources: Dict[str, pd.DataFrame],
    dimensions: Dict[str, pd.DataFrame],
    maps: Dict[str, Dict[int, int]],
    snapshot_date: pd.Timestamp,
) -> Dict[str, pd.DataFrame]:
    logging.info("Building fact tables")
    inventory = sources["inventory"][["inventory_id", "film_id", "store_id"]].drop_duplicates()
    film_expected = dimensions["dim_film"][["film_id", "rental_duration"]].rename(
        columns={"rental_duration": "expected_rental_duration_days"}
    )

    rental = sources["rental"].merge(inventory, on="inventory_id", how="left")
    rental = rental.merge(film_expected, on="film_id", how="left")
    rental["customer_key"] = rental["customer_id"].map(maps["customer"])
    rental["staff_key"] = rental["staff_id"].map(maps["staff"])
    rental["store_key"] = rental["store_id"].map(maps["store"])
    rental["film_key"] = rental["film_id"].map(maps["film"])
    rental["rental_date_key"] = make_date_key(rental["rental_date"])
    rental["return_date_key"] = make_date_key(rental["return_date"])
    duration_days = (rental["return_date"] - rental["rental_date"]).dt.total_seconds() / 86400
    rental["actual_rental_duration_days"] = duration_days.round(2)
    rental["late_days"] = (rental["actual_rental_duration_days"] - rental["expected_rental_duration_days"]).clip(lower=0).round(2)
    rental.loc[rental["actual_rental_duration_days"].isna(), "late_days"] = None
    rental["is_late"] = (rental["late_days"].fillna(0) > 0).astype(int)
    rental["rental_count"] = 1
    fact_rental = add_surrogate_key(rental[[
        "rental_id", "customer_key", "staff_key", "store_key", "film_key", "rental_date_key",
        "return_date_key", "inventory_id", "rental_date", "return_date", "rental_count",
        "actual_rental_duration_days", "expected_rental_duration_days", "late_days", "is_late",
    ]], "rental_fact_key")

    rental_fact_lookup = fact_rental[["rental_id", "rental_fact_key"]]
    payment = sources["payment"].merge(rental[["rental_id", "inventory_id", "film_id", "store_id"]], on="rental_id", how="left")
    payment = payment.merge(rental_fact_lookup, on="rental_id", how="left")
    payment["customer_key"] = payment["customer_id"].map(maps["customer"])
    payment["staff_key"] = payment["staff_id"].map(maps["staff"])
    payment["store_key"] = payment["store_id"].map(maps["store"])
    payment["film_key"] = payment["film_id"].map(maps["film"])
    payment["payment_date_key"] = make_date_key(payment["payment_date"])
    payment["payment_count"] = 1
    payment["payment_amount"] = pd.to_numeric(payment["amount"], errors="coerce")
    fact_payment = add_surrogate_key(payment[[
        "payment_id", "rental_fact_key", "rental_id", "customer_key", "staff_key", "store_key",
        "film_key", "payment_date_key", "payment_date", "payment_count", "payment_amount",
    ]], "payment_fact_key")

    snapshot_date_key = int(snapshot_date.strftime("%Y%m%d"))
    inventory_snapshot = (
        inventory.groupby(["store_id", "film_id"], as_index=False)
        .agg(inventory_count=("inventory_id", "count"))
    )
    inventory_snapshot["snapshot_date_key"] = snapshot_date_key
    inventory_snapshot["store_key"] = inventory_snapshot["store_id"].map(maps["store"])
    inventory_snapshot["film_key"] = inventory_snapshot["film_id"].map(maps["film"])
    fact_inventory_snapshot = add_surrogate_key(inventory_snapshot[[
        "snapshot_date_key", "store_key", "film_key", "store_id", "film_id", "inventory_count",
    ]], "inventory_snapshot_key")

    return {
        "fact_rental": fact_rental,
        "fact_payment": fact_payment,
        "fact_inventory_snapshot": fact_inventory_snapshot,
    }


def build_quality_checks(
    sources: Dict[str, pd.DataFrame],
    warehouse: Dict[str, pd.DataFrame],
    run_timestamp: str,
) -> pd.DataFrame:
    logging.info("Running data quality checks")
    rows: List[Dict[str, object]] = []

    def add(check_name: str, failed_count: int, details: str = "") -> None:
        rows.append({
            "run_timestamp": run_timestamp,
            "check_name": check_name,
            "status": "PASS" if failed_count == 0 else "FAIL",
            "failed_count": int(failed_count),
            "details": details,
        })

    row_count_pairs = [
        ("source rental rows vs fact_rental rows", len(sources["rental"]), len(warehouse["fact_rental"])),
        ("source payment rows vs fact_payment rows", len(sources["payment"]), len(warehouse["fact_payment"])),
        ("source customer rows vs dim_customer rows", len(sources["customer"]), len(warehouse["dim_customer"])),
        ("source staff rows vs dim_staff rows", len(sources["staff"]), len(warehouse["dim_staff"])),
        ("source store rows vs dim_store rows", len(sources["store"]), len(warehouse["dim_store"])),
        ("source film rows vs dim_film rows", len(sources["film"]), len(warehouse["dim_film"])),
        ("source actor rows vs dim_actor rows", len(sources["actor"]), len(warehouse["dim_actor"])),
        ("source category rows vs dim_category rows", len(sources["category"]), len(warehouse["dim_category"])),
        ("source language rows vs dim_language rows", len(sources["language"]), len(warehouse["dim_language"])),
    ]
    for name, source_count, target_count in row_count_pairs:
        add(name, 0 if source_count == target_count else abs(source_count - target_count), f"source={source_count}, target={target_count}")

    surrogate_keys = {
        "dim_customer": "customer_key",
        "dim_staff": "staff_key",
        "dim_store": "store_key",
        "dim_film": "film_key",
        "dim_actor": "actor_key",
        "dim_category": "category_key",
        "dim_language": "language_key",
        "fact_rental": "rental_fact_key",
        "fact_payment": "payment_fact_key",
        "fact_inventory_snapshot": "inventory_snapshot_key",
    }
    for table, key in surrogate_keys.items():
        duplicate_count = warehouse[table][key].duplicated().sum()
        add(f"duplicate surrogate keys in {table}.{key}", duplicate_count)

    fk_checks = {
        "fact_rental customer_key missing": warehouse["fact_rental"]["customer_key"].isna().sum(),
        "fact_rental staff_key missing": warehouse["fact_rental"]["staff_key"].isna().sum(),
        "fact_rental store_key missing": warehouse["fact_rental"]["store_key"].isna().sum(),
        "fact_rental film_key missing": warehouse["fact_rental"]["film_key"].isna().sum(),
        "fact_rental rental_date_key missing": warehouse["fact_rental"]["rental_date_key"].isna().sum(),
        "fact_payment customer_key missing": warehouse["fact_payment"]["customer_key"].isna().sum(),
        "fact_payment staff_key missing": warehouse["fact_payment"]["staff_key"].isna().sum(),
        "fact_payment payment_date_key missing": warehouse["fact_payment"]["payment_date_key"].isna().sum(),
        "bridge_film_actor film_key missing": warehouse["bridge_film_actor"]["film_key"].isna().sum(),
        "bridge_film_actor actor_key missing": warehouse["bridge_film_actor"]["actor_key"].isna().sum(),
        "bridge_film_category film_key missing": warehouse["bridge_film_category"]["film_key"].isna().sum(),
        "bridge_film_category category_key missing": warehouse["bridge_film_category"]["category_key"].isna().sum(),
    }
    for name, failed_count in fk_checks.items():
        add(name, int(failed_count))

    add("negative payment amounts", (warehouse["fact_payment"]["payment_amount"] < 0).sum())
    add("invalid rental durations", (warehouse["fact_rental"]["actual_rental_duration_days"] < 0).sum())
    add(
        "payments without rentals",
        (~sources["payment"]["rental_id"].isin(sources["rental"]["rental_id"])).sum(),
    )
    add(
        "rentals without inventory",
        (~sources["rental"]["inventory_id"].isin(sources["inventory"]["inventory_id"])).sum(),
    )
    add(
        "films without categories",
        (~sources["film"]["film_id"].isin(sources["film_category"]["film_id"])).sum(),
    )
    add(
        "films without actors",
        (~sources["film"]["film_id"].isin(sources["film_actor"]["film_id"])).sum(),
    )

    return pd.DataFrame(rows)


def create_database(target_path: Path, schema_path: Path) -> sqlite3.Connection:
    if target_path.exists():
        target_path.unlink()
    schema_sql = schema_path.read_text(encoding="utf-8")
    conn = sqlite3.connect(target_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(schema_sql)
    return conn


def load_warehouse(conn: sqlite3.Connection, warehouse: Dict[str, pd.DataFrame], quality_checks: pd.DataFrame, source_path: Path, target_path: Path, run_timestamp: str) -> Dict[str, int]:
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


def run_etl(source_path: Path, target_path: Path, schema_path: Path, output_dir: Path, snapshot_date: pd.Timestamp) -> ETLResult:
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
