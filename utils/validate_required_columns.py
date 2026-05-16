from __future__ import annotations

from ._core import *
from pydantic import BaseModel, ValidationError, model_validator


class SourcesContractModel(BaseModel):
    """Validate required table presence in extracted source mappings."""

    required_tables: list[str]
    available_tables: list[str]

    @model_validator(mode="after")
    def ensure_required_tables_exist(self) -> "SourcesContractModel":
        missing_tables = sorted(set(self.required_tables) - set(self.available_tables))
        if missing_tables:
            raise ValueError(f"Missing required source tables: {missing_tables}")
        return self


class TableColumnsContractModel(BaseModel):
    """Validate required column presence for one extracted source table."""

    table_name: str
    required_columns: list[str]
    available_columns: list[str]

    @model_validator(mode="after")
    def ensure_required_columns_exist(self) -> "TableColumnsContractModel":
        missing_columns = [col for col in self.required_columns if col not in self.available_columns]
        if missing_columns:
            raise ValueError(
                f"Table `{self.table_name}` is missing required columns: {missing_columns}"
            )
        return self

def validate_required_columns(sources: Dict[str, pd.DataFrame]) -> None:
    """
    Validate required table and column contracts for extracted sources.

    Args:
        sources: Mapping of extracted source DataFrames keyed by table name.

    Returns:
        None.

    Raises:
        ValueError: If required tables or required columns are missing.

    How it works:
        Uses Pydantic contract models to validate table presence first, then
        validates required columns for each table before ETL transformation.
    """
    try:
        SourcesContractModel(
            required_tables=list(REQUIRED_COLUMNS.keys()),
            available_tables=list(sources.keys()),
        )

        for table_name, required_cols in REQUIRED_COLUMNS.items():
            TableColumnsContractModel(
                table_name=table_name,
                required_columns=required_cols,
                available_columns=list(sources[table_name].columns),
            )
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc
