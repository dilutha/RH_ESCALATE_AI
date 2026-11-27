import numpy as np
import pandas as pd

from src.decision_engine import (
    PROBA_COLUMNS,
    data_quality_status,
    decision_performance,
    make_decisions,
    tune_decision_thresholds,
    tune_threshold,
)

THRESHOLDS = {"high": {"threshold": 0.5}, "elevated": {"threshold": 0.6}}
FALLBACK = {"high": {"threshold": None}, "elevated": {"threshold": None}}


def forecast_rows(probas, predicted=None, **overrides):
    rows = []
    for i, p in enumerate(probas):
        row = {"attendances": 400, "ambulance_arrivals": 120, "admissions": 90, "beds_open": 520, "beds_occupied": 480,
               "patients_waiting_over_4h": 160, "patients_waiting_over_12h": 9, "escalation_level": 2,
               **dict(zip(PROBA_COLUMNS, p))}
        row["predicted_class"] = predicted[i] if predicted else int(np.argmax(p)) + 1
        row["confidence"] = max(p)
        rows.append(row)
    df = pd.DataFrame(rows)
    for col, values in overrides.items():
        df[col] = values
    return df


def test_advisory_tiers_follow_thresholds():
    df = forecast_rows([(0.8, 0.1, 0.1), (0.3, 0.4, 0.3), (0.1, 0.3, 0.6)])
    out = make_decisions(df, THRESHOLDS)
    assert out["advisory_status"].tolist() == ["ROUTINE", "ELEVATED", "HIGH"]
    assert out["recommended_action"].notna().all()
    assert (out["data_quality_status"] == "VALID").all()


def test_missing_critical_input_never_gives_routine():
    df = forecast_rows([(0.95, 0.03, 0.02)], beds_occupied=[np.nan])
    out = make_decisions(df, THRESHOLDS)
    assert out["advisory_status"].iloc[0] == "DATA QUALITY REVIEW"
    assert out["data_quality_status"].iloc[0].startswith("INVALID")


def test_invalid_values_are_flagged():
    df = forecast_rows([(0.9, 0.05, 0.05)] * 3, beds_occupied=[530, 480, 480], escalation_level=[2, 7, 2],
                       attendances=[400, 400, -1])
    statuses = data_quality_status(df)
    assert "beds_occupied>beds_open" in statuses.iloc[0]
    assert "unknown escalation_level" in statuses.iloc[1]
    assert "attendances<0" in statuses.iloc[2]


def test_low_confidence_flagged():
    out = make_decisions(forecast_rows([(0.4, 0.35, 0.25)]), THRESHOLDS)
    assert bool(out["low_confidence_flag"].iloc[0])


def test_fallback_uses_predicted_class():
    df = forecast_rows([(0.2, 0.3, 0.5), (0.5, 0.3, 0.2)], predicted=[3, 1])
    out = make_decisions(df, FALLBACK)
    assert out["advisory_status"].tolist() == ["HIGH", "ROUTINE"]


def test_threshold_tuning_finds_separating_threshold():
    event = np.array([0, 0, 0, 1, 1, 0, 1, 0])
    score = np.array([0.1, 0.2, 0.15, 0.7, 0.8, 0.3, 0.75, 0.25])
    result = tune_threshold(event, score)
    assert 0.3 <= result["threshold"] <= 0.7
    assert result["recall"] == 1.0 and result["precision"] == 1.0


def test_threshold_falls_back_when_no_signal():
    event = np.array([1, 0, 1, 0, 1, 0])
    score = np.full(6, 0.4)
    assert tune_threshold(event, score)["threshold"] is None


def test_tune_decision_thresholds_structure():
    y = np.array([1, 2, 3, 1, 3, 2])
    proba = np.array([[0.8, 0.1, 0.1], [0.2, 0.6, 0.2], [0.1, 0.2, 0.7], [0.7, 0.2, 0.1], [0.1, 0.1, 0.8], [0.2, 0.5, 0.3]])
    result = tune_decision_thresholds(y, proba)
    assert {"high", "elevated", "beta"} <= set(result)
    assert result["high"]["threshold"] is not None


def test_decision_performance_counts():
    df = pd.DataFrame({"actual_class": [3, 1, 3, 2], "advisory_status": ["HIGH", "HIGH", "ROUTINE", "ELEVATED"]})
    perf = decision_performance(df).set_index("advisory_tier")
    assert perf.loc["HIGH", "recall"] == 0.5
    assert perf.loc["HIGH", "missed_events"] == 1
    assert perf.loc["ELEVATED_OR_HIGH", "n_alerts"] == 3
