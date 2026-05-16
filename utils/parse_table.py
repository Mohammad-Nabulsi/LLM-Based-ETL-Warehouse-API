from __future__ import annotations

from ._core import *

from .iter_insert_values import iter_insert_values
from .parse_columns import parse_columns
from .parse_mysql_literal import parse_mysql_literal
from .parse_staff_tuple import parse_staff_tuple
from .split_fields import split_fields
from .split_tuples import split_tuples

def parse_table(sql_text: str, table: str) -> pd.DataFrame:
    """
    Parse one source table into a DataFrame.

    Args:
        sql_text: Full SQL dump text.
        table: Table name to parse.

    Returns:
        pandas.DataFrame: Parsed rows using source column order.

    Raises:
        ValueError: On column-count mismatches or malformed tuples.

    How it works:
        Reads table columns, iterates VALUES tuples, applies staff-specific parser
        when needed, and converts tokens to Python scalars.
    """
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
