"""Dataset discovery, loading and column-name normalisation."""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

from src.config import DATE_FORMAT, RAW_DIR

logger = logging.getLogger(__name__)

SUPPORTED_SUFFIXES = (".csv", ".xlsx", ".xls")


def discover_dataset(raw_dir: Path = RAW_DIR) -> Path:
    """Return the single supported dataset file in the raw data directory."""
    candidates = sorted(p for p in raw_dir.iterdir() if p.suffix.lower() in SUPPORTED_SUFFIXES)
    if not candidates:
        raise FileNotFoundError(f"No CSV/XLSX dataset found in {raw_dir}")
    if len(candidates) > 1:
        logger.warning("Multiple datasets found, using %s: %s", candidates[0].name, [c.name for c in candidates])
    return candidates[0]


def normalise_column_name(name: str) -> str:
    name = re.sub(r"[^0-9a-zA-Z]+", "_", str(name).strip().lower())
    return name.strip("_")


def normalise_columns(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """Normalise column names and return the original -> normalised mapping."""
    mapping = {col: normalise_column_name(col) for col in df.columns}
    if len(set(mapping.values())) != len(mapping):
        raise ValueError(f"Column normalisation produced duplicate names: {mapping}")
    return df.rename(columns=mapping), mapping


def read_raw(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path)
    return pd.read_excel(path)


def parse_dates(df: pd.DataFrame, column: str = "date") -> pd.DataFrame:
    """Parse UK-format dates strictly; unparseable values become NaT and are reported by validation."""
    out = df.copy()
    out[column] = pd.to_datetime(out[column], format=DATE_FORMAT, errors="coerce")
    return out


def load_dataset(path: Path | None = None) -> tuple[pd.DataFrame, dict[str, str], Path]:
    """Load the raw dataset with normalised column names and parsed dates (raw file untouched)."""
    path = path or discover_dataset()
    raw = read_raw(path)
    df, mapping = normalise_columns(raw)
    if "date" in df.columns:
        df = parse_dates(df)
    logger.info("Loaded %s: %d rows x %d columns", path.name, *df.shape)
    return df, mapping, path
