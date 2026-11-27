"""Scenario simulation.

Primary: rule-based occupancy/capacity stress tests (run_rule_scenarios), evaluated with the
transparent occupancy rule.

Experimental: model-based stress tests (run_scenarios) of the next-day ML model. That model has not
demonstrated predictive skill, so its scenario outputs describe model behaviour only and must not be
used as evidence for operational recommendations.

ML scenarios modify a copy of the raw operational inputs and rebuild every engineered feature with the
same feature-engineering code used for training. They show how the selected model and the decision
rules respond to changed inputs; they are not forecasts of actual hospital outcomes.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.config import ESCALATION_CLASSES, ESCALATION_RULES, ML_COMPONENT, RULE_COMPONENT, RULE_SCENARIOS, SCENARIOS
from src.decision_engine import PROBA_COLUMNS, make_decisions
from src.feature_engineering import FEATURES, build_features
from src.rule_engine import apply_rules, classify_occupancy

DEMAND_COLUMNS = ["attendances", "ambulance_arrivals", "admissions"]

ASSUMPTIONS = (
    "Stress applied to every day of the record (sustained condition). "
    "Demand: attendances, ambulance arrivals and admissions scaled by the same factor (constant admission "
    "conversion); bed occupancy and waits held at observed values. "
    "Capacity: beds_open reduced; beds_occupied capped at the reduced beds_open (excess recorded as "
    "displaced_patients); occupancy and headroom recomputed. "
    "Today's escalation level re-derived with the occupancy rule engine so it stays consistent "
    "with the modified occupancy. Hypothetical model-based stress test, not an outcome forecast."
)


def apply_scenario(operational: pd.DataFrame, demand_increase: float, bed_reduction: float,
                   rules: list[dict] = ESCALATION_RULES) -> pd.DataFrame:
    """Return a modified copy of the raw operational data for one scenario."""
    if not (0 <= bed_reduction < 1) or demand_increase < -1:
        raise ValueError("Invalid scenario parameters")
    out = operational.copy()
    for col in DEMAND_COLUMNS:
        out[col] = np.round(out[col] * (1 + demand_increase)).astype(int)
    out["beds_open"] = np.round(out["beds_open"] * (1 - bed_reduction)).astype(int)
    capped = np.minimum(out["beds_occupied"], out["beds_open"])
    out["displaced_patients"] = out["beds_occupied"] - capped
    out["beds_occupied"] = capped
    occupancy = (out["beds_occupied"] / out["beds_open"]).round(3)
    out["bed_occupancy_rate"] = occupancy
    out["escalation_level"] = classify_occupancy(occupancy, rules)[0].astype(int)
    return out


def _predict(model, features: pd.DataFrame) -> pd.DataFrame:
    proba = model.predict_proba(features[FEATURES])
    out = pd.DataFrame(proba, columns=PROBA_COLUMNS, index=features.index)
    out["predicted_class"] = np.asarray(model.classes_)[proba.argmax(axis=1)].astype(int)
    out["confidence"] = proba.max(axis=1)
    return out


def run_scenarios(model, operational: pd.DataFrame, thresholds: dict, period: pd.Series | None = None,
                  scenarios: dict = SCENARIOS, rules: list[dict] = ESCALATION_RULES) -> pd.DataFrame:
    """Run every scenario through the same trained model and decision rules."""
    key = ["prediction_date", "hospital"]
    results = []
    baseline = None
    for scenario_id, spec in scenarios.items():
        modified = apply_scenario(operational, spec["demand_increase"], spec["bed_reduction"], rules)
        features = build_features(modified)
        preds = _predict(model, features)
        frame = pd.concat([features, preds], axis=1)
        frame = make_decisions(frame, thresholds)
        # Occupancy is recomputed from beds here (unrounded) so the rule sees the same value as the rule engine.
        frame["rule_escalation_level"] = classify_occupancy(frame["beds_occupied"] / frame["beds_open"], rules)[0].astype(int)
        cols = key + ["target_date", "attendances", "ambulance_arrivals", "admissions", "beds_open", "beds_occupied",
                      "displaced_patients", "bed_occupancy_rate", "bed_headroom", "rule_escalation_level",
                      *PROBA_COLUMNS, "predicted_class", "confidence", "advisory_status", "recommended_action"]
        frame = frame[cols]
        if baseline is None:
            baseline = frame.set_index(key)
        joined = frame.set_index(key)
        b = baseline.loc[joined.index]
        result = joined.rename(columns={c: f"scenario_{c}" for c in [*PROBA_COLUMNS, "predicted_class", "confidence",
                                                                        "advisory_status", "recommended_action",
                                                                        "rule_escalation_level"]})
        for c in PROBA_COLUMNS:
            result[f"baseline_{c}"] = b[c].to_numpy()
            result[f"delta_{c}"] = result[f"scenario_{c}"] - result[f"baseline_{c}"]
        result["baseline_predicted_class"] = b["predicted_class"].to_numpy()
        result["baseline_advisory_status"] = b["advisory_status"].to_numpy()
        result["baseline_rule_escalation_level"] = b["rule_escalation_level"].to_numpy()
        result["predicted_class_change"] = result["scenario_predicted_class"] - result["baseline_predicted_class"]
        result["advisory_changed"] = result["scenario_advisory_status"] != result["baseline_advisory_status"]
        result.insert(0, "scenario_id", scenario_id)
        result.insert(1, "scenario_group", scenario_id.split("_")[0])
        result.insert(2, "scenario_name", spec["name"])
        result.insert(3, "demand_increase_pct", spec["demand_increase"] * 100)
        result.insert(4, "bed_reduction_pct", spec["bed_reduction"] * 100)
        results.append(result.reset_index())

    out = pd.concat(results, ignore_index=True)
    out["assumptions"] = ASSUMPTIONS
    out["scenario_type"] = "experimental model sensitivity (not operational evidence)"
    out["component"] = ML_COMPONENT
    if period is not None:
        out["period"] = out["prediction_date"].map(period).fillna("forecast")
    return out


def summarise_scenarios(results: pd.DataFrame) -> pd.DataFrame:
    grouped = results.groupby(["scenario_id", "scenario_group", "scenario_name", "demand_increase_pct", "bed_reduction_pct"], sort=False)
    summary = grouped.agg(
        n_days=("prediction_date", "count"),
        mean_occupancy=("bed_occupancy_rate", "mean"),
        mean_displaced_patients=("displaced_patients", "mean"),
        pct_days_rule_level_3=("scenario_rule_escalation_level", lambda s: (s == 3).mean() * 100),
        **{f"mean_{c}": (f"scenario_{c}", "mean") for c in PROBA_COLUMNS},
        mean_delta_prob_level_3=("delta_prob_level_3", "mean"),
        pct_days_predicted_level_3=("scenario_predicted_class", lambda s: (s == 3).mean() * 100),
        pct_days_high_advisory=("scenario_advisory_status", lambda s: (s == "HIGH").mean() * 100),
        pct_days_advisory_changed=("advisory_changed", lambda s: s.mean() * 100),
    )
    return summary.reset_index().round(4)


def plot_scenarios(summary: pd.DataFrame, path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(16, 5), sharey=True)
    labels = summary["scenario_name"]
    colours = summary["scenario_group"].map({"S0": "#7f7f7f", "S1": "#4c72b0", "S2": "#dd8452", "S3": "#c44e52"})
    panels = [
        ("mean_prob_level_3", "Mean model P(next-day level 3)", 1),
        ("pct_days_high_advisory", "% days with HIGH advisory (model)", 100),
        ("pct_days_rule_level_3", "% days at rule level 3 (same-day occupancy rule)", 100),
    ]
    for ax, (col, title, xmax) in zip(axes, panels):
        ax.barh(labels, summary[col], color=colours)
        ax.set_title(title, fontsize=10)
        ax.set_xlim(0, xmax)
    axes[0].invert_yaxis()
    fig.suptitle("EXPERIMENTAL ML scenario sensitivity - model behaviour only, not operational evidence")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


# --- Primary rule-based scenarios -----------------------------------------------------------

RULE_SCENARIO_ASSUMPTIONS = (
    "Hypothetical stress test of the occupancy rule, not a forecast or causal estimate. "
    "Occupancy increase: occupied beds raised by the stated percentage points of the day's original "
    "bed capacity. Capacity reduction: beds_open reduced by the stated percentage (rounded to whole "
    "beds) with occupied beds held constant. Occupancy is recalculated as scenario occupied / scenario "
    "open beds; values above 1.0 mean the bed requirement exceeds capacity (capacity_shortfall_beds)."
)


def apply_rule_scenario(operational: pd.DataFrame, occupancy_increase_pp: float, capacity_reduction_pct: float) -> pd.DataFrame:
    """Return a modified copy of the bed inputs for one rule scenario (raw data untouched)."""
    if occupancy_increase_pp < 0 or not (0 <= capacity_reduction_pct < 100):
        raise ValueError("Invalid rule scenario parameters")
    out = operational.copy()
    extra = np.round(out["beds_open"] * occupancy_increase_pp / 100).astype(int)
    out["beds_occupied"] = out["beds_occupied"] + extra
    out["beds_open"] = np.round(out["beds_open"] * (1 - capacity_reduction_pct / 100)).astype(int)
    out["bed_occupancy_rate"] = out["beds_occupied"] / out["beds_open"]
    return out


def run_rule_scenarios(operational: pd.DataFrame, rules: list[dict], boundaries: pd.DataFrame | None = None,
                       scenarios: dict | None = None) -> pd.DataFrame:
    """Evaluate every rule scenario day by day against the historical baseline."""
    scenarios = scenarios or RULE_SCENARIOS
    baseline = apply_rules(operational, rules, boundaries)
    frames = []
    for scenario_id, spec in scenarios.items():
        modified = apply_rule_scenario(operational, spec["occupancy_increase_pp"], spec["capacity_reduction_pct"])
        triggers = apply_rules(modified, rules, boundaries, allow_over_capacity=True)
        frame = pd.DataFrame({
            "scenario_id": scenario_id,
            "scenario_group": scenario_id.split("_")[0],
            "scenario_name": spec["name"],
            "occupancy_increase_pp": spec["occupancy_increase_pp"],
            "capacity_reduction_pct": spec["capacity_reduction_pct"],
            "date": operational["date"],
            "hospital": operational["hospital"],
            "original_beds_occupied": operational["beds_occupied"],
            "original_beds_open": operational["beds_open"],
            "original_occupancy": baseline["occupancy_rate"],
            "scenario_beds_occupied": modified["beds_occupied"],
            "scenario_beds_open": modified["beds_open"],
            "scenario_occupancy": triggers["occupancy_rate"],
            "capacity_shortfall_beds": (modified["beds_occupied"] - modified["beds_open"]).clip(lower=0),
            "original_recorded_escalation_level": operational["escalation_level"],
            "original_rule_escalation_level": baseline["rule_escalation_level"],
            "scenario_rule_escalation_level": triggers["rule_escalation_level"],
            "scenario_rule_id": triggers["rule_id"],
            "scenario_threshold_applied": triggers["threshold_applied"],
            "scenario_advisory_status": triggers["advisory_status"],
            "scenario_recommendation": triggers["recommendation"],
            "scenario_data_quality_status": triggers["data_quality_status"],
        })
        frame["level_change"] = frame["scenario_rule_escalation_level"] - frame["original_rule_escalation_level"]
        frame["rule_transition"] = (frame["original_rule_escalation_level"].astype(str) + "->"
                                    + frame["scenario_rule_escalation_level"].astype(str))
        frame["escalated"] = frame["level_change"] > 0
        frames.append(frame)
    out = pd.concat(frames, ignore_index=True)
    out["scenario_type"] = "hypothetical rule stress test"
    out["assumptions"] = RULE_SCENARIO_ASSUMPTIONS
    out["component"] = RULE_COMPONENT
    return out
