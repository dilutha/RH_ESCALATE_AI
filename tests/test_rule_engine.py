import numpy as np
import pandas as pd
import pytest

from src.config import DATA_QUALITY_RULE_ID, ESCALATION_RULES, RULE_COMPONENT
from src.data_loader import load_dataset
from src.preprocessing import clean_operational_data
from src.rule_engine import (
    apply_rules,
    classify_occupancy,
    identify_boundaries,
    rules_table,
    shift_rules,
    validate_rules,
)


def records(beds_occupied, beds_open=520, **extra):
    n = len(beds_occupied)
    df = pd.DataFrame({
        "date": pd.date_range("2025-01-01", periods=n),
        "hospital": "H",
        "beds_open": beds_open if np.ndim(beds_open) else [beds_open] * n,
        "beds_occupied": beds_occupied,
        "patients_waiting_over_4h": 150,
        "patients_waiting_over_12h": 8,
    })
    df["bed_occupancy_rate"] = (df["beds_occupied"] / df["beds_open"]).round(3)
    for col, values in extra.items():
        df[col] = values
    return df


@pytest.mark.parametrize("occupancy,level", [
    (0.0, 1), (0.919, 1), (0.92, 1),            # 0.92 itself is the inclusive upper bound of level 1
    (0.9200001, 2), (0.935, 2), (0.95, 2),      # 0.95 itself was recorded as level 2 (494/520)
    (0.9500001, 3), (0.999, 3), (1.0, 3),
])
def test_exact_threshold_boundaries(occupancy, level):
    levels, ids = classify_occupancy([occupancy])
    assert levels[0] == level
    assert ids[0] == ESCALATION_RULES[level - 1]["rule_id"]


def test_bed_count_boundaries_match_history():
    # 478/520 = 0.91923 (L1), 479/520 = 0.92115 (L2), 494/520 = 0.95 (L2), 495/520 = 0.95192 (L3)
    out = apply_rules(records([478, 479, 494, 495]))
    assert out["rule_escalation_level"].tolist() == [1, 2, 2, 3]


def test_values_between_observed_thresholds_flagged_not_dropped():
    history = records([478, 479, 494, 495], escalation_level=[1, 2, 2, 3])
    boundaries = identify_boundaries(history)
    # 0.9195 and 0.9505 lie inside the unobserved intervals: still classified, but flagged.
    probe = records([9195, 9505, 9300], beds_open=10000)
    out = apply_rules(probe, boundaries=boundaries)
    assert out["rule_escalation_level"].tolist() == [1, 3, 2]
    assert out["in_boundary_uncertainty_zone"].tolist() == [True, True, False]


def test_missing_bed_inputs_give_data_quality_review():
    df = records([480, 480])
    df.loc[0, "beds_occupied"] = np.nan
    df.loc[0, "bed_occupancy_rate"] = np.nan
    out = apply_rules(df)
    assert out.loc[0, "rule_id"] == DATA_QUALITY_RULE_ID
    assert out.loc[0, "advisory_status"] == "DATA QUALITY REVIEW"
    assert pd.isna(out.loc[0, "rule_escalation_level"])
    assert out.loc[0, "data_quality_status"] == "INVALID"
    assert out.loc[1, "rule_id"] == "R2_ELEVATED"


def test_reported_rate_used_only_when_bed_counts_missing():
    df = records([480])
    df[["beds_open", "beds_occupied"]] = np.nan
    df["bed_occupancy_rate"] = 0.96
    out = apply_rules(df)
    assert out.loc[0, "rule_escalation_level"] == 3
    assert out.loc[0, "data_quality_status"] == "WARNING"
    assert out.loc[0, "occupancy_source"] == "reported bed_occupancy_rate"


@pytest.mark.parametrize("beds_open,beds_occupied,issue", [
    (0, 100, "beds_open <= 0"),
    (-5, 100, "beds_open <= 0"),
    (520, -1, "beds_occupied < 0"),
    (520, 530, "beds_occupied > beds_open"),
])
def test_invalid_capacity_inputs_never_low_risk(beds_open, beds_occupied, issue):
    out = apply_rules(records([beds_occupied], beds_open=beds_open))
    assert out.loc[0, "advisory_status"] == "DATA QUALITY REVIEW"
    assert issue in out.loc[0, "data_quality_issues"]


def test_invalid_reported_occupancy_flagged():
    df = records([480])
    df[["beds_open", "beds_occupied"]] = np.nan
    df["bed_occupancy_rate"] = 1.7
    out = apply_rules(df)
    assert out.loc[0, "advisory_status"] == "DATA QUALITY REVIEW"
    assert "occupancy outside [0, 1]" in out.loc[0, "data_quality_issues"]


def test_inconsistent_reported_rate_warns_and_uses_bed_counts():
    df = records([500], bed_occupancy_rate=[0.90])
    out = apply_rules(df)
    assert out.loc[0, "data_quality_status"] == "WARNING"
    assert out.loc[0, "rule_escalation_level"] == 3


def test_over_capacity_allowed_only_for_scenarios():
    df = records([530])
    assert apply_rules(df)["advisory_status"].iloc[0] == "DATA QUALITY REVIEW"
    assert apply_rules(df, allow_over_capacity=True)["rule_escalation_level"].iloc[0] == 3


def test_rule_output_consistency():
    out = apply_rules(records(list(range(450, 515))))
    by_id = {r["rule_id"]: r for r in ESCALATION_RULES}
    for row in out.itertuples():
        rule = by_id[row.rule_id]
        assert row.rule_escalation_level == rule["escalation_level"]
        assert row.advisory_status == rule["advisory_status"]
        assert row.recommendation == rule["recommendation"]
        if rule["lower_exclusive"] is not None:
            assert row.occupancy_rate > rule["lower_exclusive"]
        if rule["upper_inclusive"] is not None:
            assert row.occupancy_rate <= rule["upper_inclusive"] + 1e-12
        assert f"Level {row.rule_escalation_level}" in row.rule_explanation
    assert (out["component"] == RULE_COMPONENT).all()
    # Beds-to-next-level is exact: adding that many beds crosses the threshold, one fewer does not.
    row = out[out["beds_occupied"] == 480].iloc[0]
    assert apply_rules(records([480 + int(row.beds_to_level_3)]))["rule_escalation_level"].iloc[0] == 3
    assert apply_rules(records([480 + int(row.beds_to_level_3) - 1]))["rule_escalation_level"].iloc[0] == 2


def test_capacity_cut_to_transition_is_exact():
    out = apply_rules(records([478]))
    cut = int(out["capacity_cut_beds_to_level_3"].iloc[0])
    assert apply_rules(records([478], beds_open=520 - cut))["rule_escalation_level"].iloc[0] == 3
    assert apply_rules(records([478], beds_open=520 - cut + 1))["rule_escalation_level"].iloc[0] == 2


def test_waits_are_context_only():
    a = apply_rules(records([480], patients_waiting_over_4h=[100]))
    b = apply_rules(records([480], patients_waiting_over_4h=[400]))
    assert a["rule_escalation_level"].iloc[0] == b["rule_escalation_level"].iloc[0]


def test_rule_configuration_validation():
    validate_rules(ESCALATION_RULES)
    broken = [dict(r) for r in ESCALATION_RULES]
    broken[1]["lower_exclusive"] = 0.93
    with pytest.raises(ValueError):
        validate_rules(broken)
    shifted = shift_rules(ESCALATION_RULES, 1)
    assert shifted[0]["upper_inclusive"] == pytest.approx(0.93)
    assert ESCALATION_RULES[0]["upper_inclusive"] == 0.92  # original untouched


def test_configured_thresholds_consistent_with_real_history():
    raw, _, _ = load_dataset()
    operational = clean_operational_data(raw)
    boundaries = identify_boundaries(operational)
    table = rules_table(ESCALATION_RULES, boundaries)
    assert table["threshold_consistent_with_history"].dropna().astype(bool).all()
    out = apply_rules(operational, boundaries=boundaries)
    assert (out["rule_escalation_level"] == operational["escalation_level"]).all()
    assert not out["in_boundary_uncertainty_zone"].any()
