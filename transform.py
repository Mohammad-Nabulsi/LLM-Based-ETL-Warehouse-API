from __future__ import annotations

import pandas as pd

import utils


def run_transform(
    sources: dict[str, pd.DataFrame],
    snapshot_date: pd.Timestamp,
    run_timestamp: str,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    dimensions = utils.build_dimensions(sources, snapshot_date)
    maps = utils.map_keys(dimensions)
    bridges = utils.build_bridges(sources, maps)
    facts = utils.build_facts(sources, dimensions, maps, snapshot_date)
    warehouse = {**dimensions, **bridges, **facts}
    quality_checks = utils.build_quality_checks(sources, warehouse, run_timestamp)
    return warehouse, quality_checks