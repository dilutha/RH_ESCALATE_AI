"""Primary DSS component: transparent occupancy-based escalation rules.

The rule maps bed occupancy (beds_occupied / beds_open) to an escalation level using configurable
thresholds. Thresholds and recommendations are proposed DSS guidance consistent with the recorded
history; they are not documented Royal Hope Hospital policy.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import DATA_QUALITY_RULE_ID, ESCALATION_RULES, OCCUPANCY_RATE_TOLERANCE, RULE_COMPONENT

# Occupancy is rounded to 10 dp before comparison so that, e.g., 494/520 compares as exactly 0.95.
_COMPARISON_DP = 10
_EPS = 1e-9


def validate_rules(rules: list[dict] = ESCALATION_RULES) -> None:
    """Rules must be contiguous, increasing and cover [0, inf) with no gaps or overlaps."""
    if rules[0]["lower_exclusive"] is not None or rules[-1]["upper_inclusive"] is not None:
        raise ValueError("First rule must be unbounded below and last rule unbounded above")
    for lower, upper in zip(rules[:-1], rules[1:]):
        if lower["upper_inclusive"] != upper["lower_exclusive"]:
            raise ValueError(f"Gap or overlap between {lower['rule_id']} and {upper['rule_id']}")
        if upper["escalation_level"] <= lower["escalation_level"]:
            raise ValueError("Escalation levels must increase with occupancy")


def shift_rules(rules: list[dict], shift_pp: float) -> list[dict]:
    """Return a copy of the rules with every threshold moved by shift_pp percentage points."""
    shifted = []
    for rule in rules:
        r = dict(rule)
        for key in ("lower_exclusive", "upper_inclusive"):
            if r[key] is not None:
                r[key] = round(r[key] + shift_pp / 100, 6)
        shifted.append(r)
    return shifted


def classify_occupancy(occupancy, rules: list[dict] = ESCALATION_RULES) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised rule lookup returning (escalation_level, rule_id); NaN occupancy gives NaN / None."""
    occ = np.round(np.asarray(occupancy, dtype=float), _COMPARISON_DP)
    cuts = [r["upper_inclusive"] for r in rules[:-1]]
    idx = np.searchsorted(cuts, occ, side="left")  # occ == cut stays in the lower rule (upper bound inclusive)
    levels = np.array([r["escalation_level"] for r in rules])[np.clip(idx, 0, len(rules) - 1)].astype(float)
    ids = np.array([r["rule_id"] for r in rules], dtype=object)[np.clip(idx, 0, len(rules) - 1)]
    missing = np.isnan(occ)
    levels[missing] = np.nan
    ids[missing] = None
    return levels, ids


def identify_boundaries(history: pd.DataFrame) -> pd.DataFrame:
    """Occupancy interval within which each historical level transition must lie.

    Uses exact occupancy (beds_occupied / beds_open). Raises if levels overlap, because then no
    single-threshold rule is consistent with the record.
    """
    occ = history["beds_occupied"] / history["beds_open"]
    stats = occ.groupby(history["escalation_level"]).agg(["min", "max", "count"]).sort_index()
    rows = []
    for lower, upper in zip(stats.index[:-1], stats.index[1:]):
        lo_max, up_min = stats.loc[lower, "max"], stats.loc[upper, "min"]
        if up_min <= lo_max:
            raise ValueError(f"Levels {lower} and {upper} overlap in occupancy")
        rows.append({
            "transition": f"{lower}_to_{upper}",
            "lower_level": int(lower),
            "upper_level": int(upper),
            "highest_observed_lower_level_occupancy": float(lo_max),
            "lowest_observed_upper_level_occupancy": float(up_min),
            "uncertainty_interval_width_pp": float((up_min - lo_max) * 100),
        })
    return pd.DataFrame(rows)


def rules_table(rules: list[dict], boundaries: pd.DataFrame) -> pd.DataFrame:
    """Rule definitions with the historical evidence for each threshold (rule_thresholds.csv)."""
    rows = []
    for rule in rules:
        lower, upper = rule["lower_exclusive"], rule["upper_inclusive"]
        condition = (f"{lower:.3f} < occupancy" if lower is not None else "") + (
            " and " if lower is not None and upper is not None else "") + (
            f"occupancy <= {upper:.3f}" if upper is not None else "")
        row = {**{k: rule[k] for k in ("rule_id", "escalation_level", "advisory_status", "recommendation")},
               "lower_threshold_exclusive": lower, "upper_threshold_inclusive": upper, "condition": condition,
               "rule_source": "Data-derived DSS guidance consistent with recorded levels (not official policy)",
               "component": RULE_COMPONENT}
        b = boundaries[boundaries["upper_level"] == rule["escalation_level"]]
        if not b.empty and lower is not None:
            b = b.iloc[0]
            row["historical_interval_low"] = b["highest_observed_lower_level_occupancy"]
            row["historical_interval_high"] = b["lowest_observed_upper_level_occupancy"]
            row["threshold_consistent_with_history"] = bool(
                b["highest_observed_lower_level_occupancy"] <= lower < b["lowest_observed_upper_level_occupancy"])
        rows.append(row)
    rows.append({"rule_id": DATA_QUALITY_RULE_ID, "escalation_level": None, "advisory_status": "DATA QUALITY REVIEW",
                 "recommendation": "No automated classification: verify sitrep inputs and assess escalation manually.",
                 "condition": "critical bed inputs missing or invalid",
                 "rule_source": "Safety rule: invalid inputs never produce a low-risk classification",
                 "component": RULE_COMPONENT})
    return pd.DataFrame(rows)


def assess_input_quality(df: pd.DataFrame, allow_over_capacity: bool = False) -> pd.DataFrame:
    """Return occupancy used by the rule, its source and a VALID / WARNING / INVALID status.

    INVALID inputs receive no classification. WARNING inputs are classified but flagged.
    `allow_over_capacity` is only used by hypothetical scenarios, where occupied beds may exceed
    the reduced capacity by design.
    """
    open_ = pd.to_numeric(df.get("beds_open"), errors="coerce")
    occupied = pd.to_numeric(df.get("beds_occupied"), errors="coerce")
    reported = pd.to_numeric(df.get("bed_occupancy_rate", pd.Series(np.nan, index=df.index)), errors="coerce")
    computed = occupied / open_.where(open_ > 0)

    occupancy = computed.copy()
    source = pd.Series(np.where(computed.notna(), "beds_occupied / beds_open", None), index=df.index, dtype=object)
    use_reported = computed.isna() & open_.isna() & occupied.isna() & reported.notna()
    occupancy[use_reported] = reported[use_reported]
    source[use_reported] = "reported bed_occupancy_rate"

    statuses, issues_out = [], []
    for i in df.index:
        errors, warnings = [], []
        o, c = open_[i], occupied[i]
        if pd.isna(o) or pd.isna(c):
            if use_reported[i]:
                warnings.append("bed counts missing; reported occupancy rate used")
            else:
                errors.append("beds_open/beds_occupied missing")
        if pd.notna(o) and o <= 0:
            errors.append("beds_open <= 0")
        if pd.notna(c) and c < 0:
            errors.append("beds_occupied < 0")
        if pd.notna(c) and pd.notna(o) and o > 0 and c > o and not allow_over_capacity:
            errors.append("beds_occupied > beds_open")
        if pd.notna(occupancy[i]) and (occupancy[i] < 0 or (occupancy[i] > 1 and not allow_over_capacity)):
            errors.append("occupancy outside [0, 1]")
        if pd.notna(reported[i]) and pd.notna(computed[i]) and abs(reported[i] - computed[i]) > OCCUPANCY_RATE_TOLERANCE:
            warnings.append("reported occupancy rate inconsistent with bed counts; bed counts used")
        for col in ("patients_waiting_over_4h", "patients_waiting_over_12h"):
            if col in df.columns and pd.isna(df.at[i, col]):
                warnings.append(f"{col} missing (context only)")
        if {"patients_waiting_over_4h", "patients_waiting_over_12h"} <= set(df.columns):
            w4, w12 = df.at[i, "patients_waiting_over_4h"], df.at[i, "patients_waiting_over_12h"]
            if pd.notna(w4) and pd.notna(w12) and w12 > w4:
                warnings.append("12h waits exceed 4h waits")
        statuses.append("INVALID" if errors else "WARNING" if warnings else "VALID")
        issues_out.append("; ".join(errors + warnings))

    occupancy[np.array(statuses) == "INVALID"] = np.nan
    return pd.DataFrame({"occupancy_rate": occupancy, "occupancy_source": source,
                         "data_quality_status": statuses, "data_quality_issues": issues_out}, index=df.index)


def _beds_to_exceed(threshold: float, beds_open: pd.Series, beds_occupied: pd.Series) -> pd.Series:
    """Additional occupied beds needed for occupancy to exceed `threshold` (0 if already above)."""
    needed = np.floor(threshold * beds_open + _EPS) + 1
    return (needed - beds_occupied).clip(lower=0)


def _capacity_cut_to_exceed(threshold: float, beds_open: pd.Series, beds_occupied: pd.Series) -> pd.Series:
    """Beds that must close (occupied held constant) for occupancy to exceed `threshold`."""
    max_open = np.ceil(beds_occupied / threshold - _EPS) - 1
    return (beds_open - max_open).clip(lower=0)


def apply_rules(df: pd.DataFrame, rules: list[dict] = ESCALATION_RULES, boundaries: pd.DataFrame | None = None,
                reference: pd.DataFrame | None = None, allow_over_capacity: bool = False) -> pd.DataFrame:
    """Apply the escalation rule to operational records and return one trigger row per record.

    `boundaries` (from identify_boundaries) flags occupancies in historically unidentified intervals.
    `reference` supplies the historical distribution used to express waits as percentiles (context only;
    waits do not change the rule classification).
    """
    validate_rules(rules)
    quality = assess_input_quality(df, allow_over_capacity)
    levels, ids = classify_occupancy(quality["occupancy_rate"], rules)
    by_id = {r["rule_id"]: r for r in rules}

    out = pd.DataFrame({"date": df["date"], "hospital": df["hospital"],
                        "beds_open": df.get("beds_open"), "beds_occupied": df.get("beds_occupied"),
                        "reported_occupancy_rate": df.get("bed_occupancy_rate")}, index=df.index)
    out = out.join(quality)
    for col in ("patients_waiting_over_4h", "patients_waiting_over_12h"):
        out[col] = df.get(col)
        if reference is not None and col in df.columns:
            ref = reference[col].dropna().to_numpy()
            out[col.replace("patients_waiting_over_", "wait_") + "_historical_percentile"] = df[col].map(
                lambda v: float((ref <= v).mean() * 100) if pd.notna(v) else np.nan)

    out["rule_id"] = np.where(pd.isna(ids), DATA_QUALITY_RULE_ID, ids)
    out["rule_escalation_level"] = pd.Series(levels, index=df.index).astype("Int64")
    out["lower_threshold"] = out["rule_id"].map(lambda r: by_id[r]["lower_exclusive"] if r in by_id else None).astype(float)
    out["upper_threshold"] = out["rule_id"].map(lambda r: by_id[r]["upper_inclusive"] if r in by_id else None).astype(float)
    out["threshold_applied"] = [_threshold_text(by_id.get(r)) for r in out["rule_id"]]
    out["advisory_status"] = out["rule_id"].map(lambda r: by_id[r]["advisory_status"] if r in by_id else "DATA QUALITY REVIEW")
    out["recommendation"] = out["rule_id"].map(
        lambda r: by_id[r]["recommendation"] if r in by_id else
        "No automated classification: verify sitrep inputs and assess escalation manually.")

    occ = out["occupancy_rate"].astype(float)
    lower, upper = out["lower_threshold"], out["upper_threshold"]
    out["margin_above_lower_threshold_pp"] = ((occ - lower) * 100).round(3)
    out["margin_to_next_threshold_pp"] = ((upper - occ) * 100).round(3)
    open_ = pd.to_numeric(out["beds_open"], errors="coerce")
    occupied = pd.to_numeric(out["beds_occupied"], errors="coerce")
    for rule in rules[:-1]:
        nxt = rule["escalation_level"] + 1
        out[f"beds_to_level_{nxt}"] = _beds_to_exceed(rule["upper_inclusive"], open_, occupied)
        out[f"capacity_cut_beds_to_level_{nxt}"] = _capacity_cut_to_exceed(rule["upper_inclusive"], open_, occupied)

    out["in_boundary_uncertainty_zone"] = False
    if boundaries is not None:
        for b in boundaries.itertuples():
            out["in_boundary_uncertainty_zone"] |= (occ > b.highest_observed_lower_level_occupancy) & (
                occ < b.lowest_observed_upper_level_occupancy)
    out["rule_explanation"] = [_explain(r) for r in out.itertuples()]
    out["component"] = RULE_COMPONENT
    if "escalation_level" in df.columns:
        out["recorded_escalation_level"] = df["escalation_level"]
        out["agrees_with_recorded_level"] = out["rule_escalation_level"] == out["recorded_escalation_level"]
    return out


def _threshold_text(rule: dict | None) -> str:
    if rule is None:
        return "none (data quality rule)"
    lower, upper = rule["lower_exclusive"], rule["upper_inclusive"]
    if lower is None:
        return f"occupancy <= {upper:.3f}"
    if upper is None:
        return f"occupancy > {lower:.3f}"
    return f"{lower:.3f} < occupancy <= {upper:.3f}"


def _explain(row) -> str:
    if row.rule_id == DATA_QUALITY_RULE_ID:
        return f"No classification issued: {row.data_quality_issues}."
    beds = f" ({int(row.beds_occupied)}/{int(row.beds_open)} beds)" if pd.notna(row.beds_occupied) and pd.notna(row.beds_open) else ""
    text = f"Occupancy {row.occupancy_rate:.4f}{beds} satisfies {row.threshold_applied} -> Level {row.rule_escalation_level} ({row.rule_id})"
    if pd.notna(row.lower_threshold):
        text += f"; {row.margin_above_lower_threshold_pp:+.2f} pp above the {row.lower_threshold:.3f} threshold"
    if pd.notna(row.upper_threshold):
        text += f"; {row.margin_to_next_threshold_pp:.2f} pp below the next threshold ({row.upper_threshold:.3f})"
    if row.in_boundary_uncertainty_zone:
        text += "; occupancy lies in a historically unobserved boundary interval"
    return text + "."
