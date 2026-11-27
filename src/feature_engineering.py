"""Leakage-safe feature engineering for next-day escalation prediction.

Every feature for prediction date t uses only records dated t or earlier for the same hospital.
Rolling windows are calendar-based ('3D', '7D'), so a reporting gap shortens the window instead of
silently pulling in older records.
"""
from __future__ import annotations

import pandas as pd

from src.preprocessing import add_next_day_target, add_operational_indicators

NUMERIC_FEATURES = [
    "attendances",
    "ambulance_arrivals",
    "admissions",
    "bed_occupancy_rate",
    "bed_headroom",
    "patients_waiting_over_4h",
    "patients_waiting_over_12h",
    "current_escalation_level",
    "admission_rate",
    "ambulance_share",
    "wait_12h_share",
    "attendances_3d_mean",
    "attendances_7d_mean",
    "ambulance_3d_mean",
    "ambulance_7d_mean",
    "occupancy_3d_mean",
    "occupancy_7d_mean",
    "occupancy_change_1d",
    "occupancy_trend",
    "wait_4h_3d_mean",
    "wait_4h_change_1d",
    "high_escalation_days_7d",
]
CATEGORICAL_FEATURES = ["target_day_of_week"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

ROLLING_SPECS = {
    "attendances_3d_mean": ("attendances", "3D"),
    "attendances_7d_mean": ("attendances", "7D"),
    "ambulance_3d_mean": ("ambulance_arrivals", "3D"),
    "ambulance_7d_mean": ("ambulance_arrivals", "7D"),
    "occupancy_3d_mean": ("bed_occupancy_rate", "3D"),
    "occupancy_7d_mean": ("bed_occupancy_rate", "7D"),
    "wait_4h_3d_mean": ("patients_waiting_over_4h", "3D"),
}


def _rolling_mean(df: pd.DataFrame, column: str, window: str) -> pd.Series:
    """Trailing calendar-window mean per hospital, requiring a full window of daily records."""
    min_periods = int(window.rstrip("D"))
    rolled = (
        df.set_index("date")
        .groupby("hospital", sort=False)[column]
        .rolling(window, min_periods=min_periods)
        .mean()
    )
    return pd.Series(rolled.to_numpy(), index=df.index)


def _previous_day(df: pd.DataFrame, column: str) -> pd.Series:
    """Value from exactly one calendar day earlier for the same hospital (NaN across gaps)."""
    prev = df[["hospital", "date", column]].copy()
    prev["date"] = prev["date"] + pd.Timedelta(days=1)
    merged = df[["hospital", "date"]].merge(prev, on=["hospital", "date"], how="left")
    return pd.Series(merged[column].to_numpy(), index=df.index)


def build_features(operational: pd.DataFrame) -> pd.DataFrame:
    """Build the modelling frame: one row per prediction date with features, target and dates.

    Expects a cleaned operational frame (one row per hospital-date). Derived indicators are
    recomputed here so that scenario-modified inputs are rebuilt with identical logic.
    """
    df = add_operational_indicators(operational).sort_values(["hospital", "date"]).reset_index(drop=True)
    df["current_escalation_level"] = df["escalation_level"]

    for name, (column, window) in ROLLING_SPECS.items():
        df[name] = _rolling_mean(df, column, window)

    df["occupancy_change_1d"] = df["bed_occupancy_rate"] - _previous_day(df, "bed_occupancy_rate")
    df["wait_4h_change_1d"] = df["patients_waiting_over_4h"] - _previous_day(df, "patients_waiting_over_4h")
    df["occupancy_trend"] = df["occupancy_3d_mean"] - df["occupancy_7d_mean"]

    df["is_high_escalation"] = (df["escalation_level"] >= 3).astype(float)
    df["high_escalation_days_7d"] = _rolling_mean(df, "is_high_escalation", "7D") * 7
    df = df.drop(columns="is_high_escalation")

    df = add_next_day_target(df)
    # Calendar attributes of the target date are known in advance, so they are not leakage.
    df["target_day_of_week"] = df["target_date"].dt.day_of_week
    return df
