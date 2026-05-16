from __future__ import annotations

from pathlib import Path

import pandas as pd

import utils


def run_extract(source_path: Path) -> tuple[dict[str, pd.DataFrame], dict[str, int]]:
    raw_sources = utils.extract_sources(source_path)
    utils.validate_required_columns(raw_sources)
    source_counts = {table: int(len(df)) for table, df in raw_sources.items()}
    cleaned_sources = utils.clean_sources(raw_sources)
    return cleaned_sources, source_counts