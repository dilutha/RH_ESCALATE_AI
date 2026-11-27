import numpy as np
import pandas as pd
import pytest

from src.config import TARGET_COLUMN
from src.feature_engineering import FEATURES, build_features
from src.preprocessing import add_next_day_target, apply_occupancy_bands, derive_occupancy_bands
from tests.conftest import make_operational


def test_next_day_target_is_following_day_level(operational):
    out = add_next_day_target(operational)
    assert (out["target_date"] - out["prediction_date"]).eq(pd.Timedelta(days=1)).all()
    assert out[TARGET_COLUMN].iloc[:-1].tolist() == operational["escalation_level"].iloc[1:].tolist()
    assert pd.isna(out[TARGET_COLUMN].iloc[-1])


def test_no_target_across_reporting_gap(operational):
    gapped = operational.drop(index=10).reset_index(drop=True)
    out = add_next_day_target(gapped)
    row = out[out["prediction_date"] == operational["date"].iloc[9]]
    assert pd.isna(row[TARGET_COLUMN].iloc[0])
    assert out[TARGET_COLUMN].notna().sum() == len(gapped) - 2


def test_target_never_crosses_hospitals():
    a = make_operational(10, "A")
    b = make_operational(10, "B", seed=1)
    out = add_next_day_target(pd.concat([a, b]))
    last_a = out[(out["hospital"] == "A")].iloc[-1]
    assert pd.isna(last_a[TARGET_COLUMN])


def test_features_complete_and_rolling_windows_correct(operational):
    feats = build_features(operational)
    assert set(FEATURES) <= set(feats.columns)
    row = feats.iloc[10]
    expected = operational["attendances"].iloc[4:11].mean()
    assert row["attendances_7d_mean"] == pytest.approx(expected)
    assert pd.isna(feats["attendances_7d_mean"].iloc[5])  # incomplete window
    assert feats["target_day_of_week"].iloc[0] == (operational["date"].iloc[0] + pd.Timedelta(days=1)).day_of_week


def test_rolling_window_does_not_bridge_gaps(operational):
    gapped = operational.drop(index=8).reset_index(drop=True)
    feats = build_features(gapped)
    # Window ending on day index 10 (original) lacks day 8, so a full 7-day window is impossible.
    row = feats[feats["prediction_date"] == operational["date"].iloc[10]]
    assert pd.isna(row["attendances_7d_mean"].iloc[0])
    assert pd.isna(feats.loc[feats["prediction_date"] == operational["date"].iloc[9], "occupancy_change_1d"].iloc[0])


def test_no_future_leakage(operational):
    """Changing every value after day t must leave all features of day t unchanged."""
    base = build_features(operational)
    t = 15
    future = operational.copy()
    cols = ["attendances", "ambulance_arrivals", "admissions", "beds_occupied", "patients_waiting_over_4h",
            "patients_waiting_over_12h", "escalation_level"]
    future.loc[t + 1:, cols] = future.loc[t + 1:, cols] * 2 + 7
    changed = build_features(future)
    pd.testing.assert_frame_equal(base.loc[:t, FEATURES], changed.loc[:t, FEATURES])
    # The target of day t is day t+1's level, so it is the only day-t column allowed to change.
    assert changed.loc[t, TARGET_COLUMN] == future.loc[t + 1, "escalation_level"]


def test_occupancy_bands_recover_levels(operational):
    cuts = derive_occupancy_bands(operational)
    bands = apply_occupancy_bands(operational["bed_occupancy_rate"], cuts)
    assert (bands == operational["escalation_level"]).all()


def test_overlapping_bands_raise(operational):
    bad = operational.copy()
    bad.loc[0, ["bed_occupancy_rate", "escalation_level"]] = [0.99, 1]
    with pytest.raises(ValueError):
        derive_occupancy_bands(bad)
