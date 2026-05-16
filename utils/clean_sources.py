from __future__ import annotations

from ._core import *

def clean_sources(sources: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    """
    Clean and standardize all extracted source tables.

    Args:
        sources: Raw source DataFrames produced by SQL parsing.

    Returns:
        dict[str, pandas.DataFrame]: Cleaned tables preserving source table names.

    Raises:
        None explicitly.

    How it works:
        Deduplicates rows, trims text, parses configured dates, standardizes casing,
        and coerces selected numeric columns used in transformations.
    """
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
