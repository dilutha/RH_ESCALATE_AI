"""Cleaning, derived operational indicators and next-day target construction."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from src.config import ESCALATION_CLASSES, TARGET_COLUMN

logger = logging.getLogger(__name__)


def clean_operational_data(df: pd.DataFrame) -> pd.DataFrame:
    """Sort by hospital/date and enforce types. Values are not altered."""
    out = df.copy()
    out["hospital"] = out["hospital"].astype(str).str.strip()
    out = out.sort_values(["hospital", "date"]).reset_index(drop=True)
    return out


def add_operational_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Add same-day indicators derived from the documented column definitions.

    Occupancy is recomputed from beds_occupied / beds_open so that scenario changes to either
    input propagate consistently. The recomputed value matches the source column to 3 dp.
    """
    out = df.copy()
    beds_open = out["beds_open"].where(out["beds_open"] > 0)
    out["bed_occupancy_rate"] = (out["beds_occupied"] / beds_open).round(3)
    out["bed_headroom"] = out["beds_open"] - out["beds_occupied"]
    attendances = out["attendances"].where(out["attendances"] > 0)
    out["admission_rate"] = out["admissions"] / attendances
    out["ambulance_share"] = out["ambulance_arrivals"] / attendances
    waits_4h = out["patients_waiting_over_4h"].where(out["patients_waiting_over_4h"] > 0)
    out["wait_12h_share"] = out["patients_waiting_over_12h"] / waits_4h
    return out


def derive_occupancy_bands(df: pd.DataFrame) -> dict[str, float]:
    """Derive descriptive midpoint cut-points separating consecutive escalation levels.

    Descriptive profiling only. The operational classification uses the configured rules in
    src/rule_engine.py, whose boundary conventions are verified against the bed-level record.

    Cut-points are midpoints between the highest occupancy of a level and the lowest occupancy of
    the next level. Raises if the levels overlap, because then no single band rule exists.
    """
    bands = df.groupby("escalation_level")["bed_occupancy_rate"].agg(["min", "max"]).sort_index()
    cuts = {}
    for lower, upper in zip(bands.index[:-1], bands.index[1:]):
        lo_max, up_min = bands.loc[lower, "max"], bands.loc[upper, "min"]
        if up_min <= lo_max:
            raise ValueError(f"Occupancy ranges of levels {lower} and {upper} overlap")
        cuts[f"{lower}_to_{upper}"] = round(float((lo_max + up_min) / 2), 4)
    return cuts


def apply_occupancy_bands(occupancy: pd.Series, cuts: dict[str, float]) -> pd.Series:
    """Map occupancy to the data-derived escalation band (1, 2, 3...)."""
    thresholds = sorted(cuts.values())
    band = np.searchsorted(thresholds, occupancy.to_numpy(), side="right") + ESCALATION_CLASSES[0]
    return pd.Series(band, index=occupancy.index, name="occupancy_band_level").where(occupancy.notna())


def add_next_day_target(df: pd.DataFrame) -> pd.DataFrame:
    """Add prediction_date, target_date and the next-day escalation target.

    A target is only created when the next record of the same hospital is exactly one calendar
    day later. Rows followed by a reporting gap (or the final row) get a missing target.
    """
    out = df.sort_values(["hospital", "date"]).copy()
    grouped = out.groupby("hospital", sort=False)
    next_date = grouped["date"].shift(-1)
    next_level = grouped["escalation_level"].shift(-1)
    is_next_day = (next_date - out["date"]) == pd.Timedelta(days=1)

    out["prediction_date"] = out["date"]
    out["target_date"] = out["date"] + pd.Timedelta(days=1)
    out[TARGET_COLUMN] = next_level.where(is_next_day).astype("Int64")
    n_invalid = int((~is_next_day & next_date.notna()).sum())
    if n_invalid:
        logger.warning("%d rows followed by a reporting gap were given no next-day target", n_invalid)
    return out.reset_index(drop=True)
