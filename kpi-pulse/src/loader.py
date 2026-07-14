"""Data loading layer — CSV or SQL, selected via config."""

import pandas as pd


def load_data(source_cfg: dict) -> pd.DataFrame:
    """Load the source dataset defined in the config's `source` block."""
    stype = source_cfg.get("type", "csv").lower()

    if stype == "csv":
        df = pd.read_csv(source_cfg["path"])
    elif stype == "sql":
        # Lazy import so CSV-only users don't need SQLAlchemy installed
        from sqlalchemy import create_engine

        engine = create_engine(source_cfg["connection"])
        df = pd.read_sql(source_cfg["query"], engine)
    else:
        raise ValueError(f"Unsupported source type: {stype}")

    date_col = source_cfg.get("date_column", "date")
    if date_col not in df.columns:
        raise ValueError(f"Date column '{date_col}' not found in data")

    df[date_col] = pd.to_datetime(df[date_col])
    return df.rename(columns={date_col: "date"}).sort_values("date")
