"""Advisory layer for the EXPERIMENTAL next-day ML forecast.

These advisories describe what the experimental model would recommend. The model has not
demonstrated predictive skill, so they are not operational recommendations; the operational
advisory comes from the occupancy rule engine (src/rule_engine.py).

The advisory tiers and recommended actions are proposed DSS guidance derived from the dataset's
three recorded escalation levels. They are not documented Royal Hope Hospital policy.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import CRITICAL_INPUTS, ESCALATION_CLASSES, HIGH_ESCALATION_CLASS, LOW_CONFIDENCE_THRESHOLD, THRESHOLD_BETA

PROBA_COLUMNS = [f"prob_level_{c}" for c in ESCALATION_CLASSES]

ADVISORIES = {
    "ROUTINE": (1, "Continue routine operational monitoring."),
    "ELEVATED": (2, "Review operational demand and available bed capacity; prepare flow actions for the next day."),
    "HIGH": (3, "Request a management escalation review; confirm escalation readiness and capacity plans for the next day."),
    "DATA QUALITY REVIEW": (0, "Forecast withheld: critical inputs missing or invalid. Verify the sitrep data and assess escalation manually."),
}


def fbeta(y_true: np.ndarray, y_alert: np.ndarray, beta: float = THRESHOLD_BETA) -> float:
    tp = np.sum(y_true & y_alert)
    fp = np.sum(~y_true & y_alert)
    fn = np.sum(y_true & ~y_alert)
    denom = (1 + beta**2) * tp + beta**2 * fn + fp
    return float((1 + beta**2) * tp / denom) if denom else 0.0


def tune_threshold(event: np.ndarray, score: np.ndarray, beta: float = THRESHOLD_BETA) -> dict:
    """Pick the alert threshold that maximises F-beta on validation data.

    Only thresholds that do not alert on every day are considered, and the winner must beat the
    trivial 'always alert' policy. Otherwise the threshold is None and the decision engine falls
    back to the model's predicted class, so a model without discriminative power cannot turn into
    a permanent alarm. Ties are broken towards the higher threshold (fewer alerts).
    """
    event = np.asarray(event, dtype=bool)
    always_alert = fbeta(event, np.ones_like(event), beta)
    candidates = np.round(np.arange(0.05, 0.951, 0.01), 2)
    candidates = candidates[[(score >= t).mean() < 1.0 for t in candidates]]
    result = {"threshold": None, "f_beta": None, "always_alert_f_beta": always_alert,
              "alert_rate": None, "recall": None, "precision": None, "fallback": "predicted class"}
    if candidates.size == 0:
        return result
    scores = np.array([fbeta(event, score >= t, beta) for t in candidates])
    if scores.max() <= always_alert:
        return result
    best = candidates[np.flatnonzero(scores == scores.max())[-1]]
    alerts = score >= best
    result.update({
        "threshold": float(best),
        "f_beta": float(scores.max()),
        "alert_rate": float(alerts.mean()),
        "recall": float((alerts & event).sum() / event.sum()) if event.sum() else np.nan,
        "precision": float((alerts & event).sum() / alerts.sum()) if alerts.sum() else np.nan,
        "fallback": None,
    })
    return result


def tune_decision_thresholds(y_val: np.ndarray, proba_val: np.ndarray) -> dict:
    """Thresholds for HIGH (P(level 3)) and ELEVATED (P(level >= 2)) advisories from validation data."""
    y_val = np.asarray(y_val)
    p_high = proba_val[:, ESCALATION_CLASSES.index(HIGH_ESCALATION_CLASS)]
    p_elevated = proba_val[:, ESCALATION_CLASSES.index(2):].sum(axis=1)
    return {
        "high": tune_threshold(y_val >= HIGH_ESCALATION_CLASS, p_high),
        "elevated": tune_threshold(y_val >= 2, p_elevated),
        "beta": THRESHOLD_BETA,
        "tuned_on": "validation period (model trained on training period only)",
    }


def data_quality_status(inputs: pd.DataFrame) -> pd.Series:
    """'VALID' or a description of the missing/invalid critical inputs for each row."""
    statuses = []
    for _, row in inputs.iterrows():
        issues = [c for c in CRITICAL_INPUTS if c in row.index and pd.isna(row[c])]
        issues += [f"{c}<0" for c in CRITICAL_INPUTS if c in row.index and pd.notna(row[c]) and row[c] < 0]
        if pd.notna(row.get("beds_open")) and row["beds_open"] <= 0:
            issues.append("beds_open<=0")
        if pd.notna(row.get("beds_occupied")) and pd.notna(row.get("beds_open")) and row["beds_occupied"] > row["beds_open"]:
            issues.append("beds_occupied>beds_open")
        if pd.notna(row.get("escalation_level")) and row["escalation_level"] not in ESCALATION_CLASSES:
            issues.append("unknown escalation_level")
        statuses.append("VALID" if not issues else "INVALID: " + "; ".join(issues))
    return pd.Series(statuses, index=inputs.index, name="data_quality_status")


def make_decisions(forecasts: pd.DataFrame, thresholds: dict) -> pd.DataFrame:
    """Add advisory status, recommended action and oversight flags to forecast rows.

    `forecasts` must contain PROBA_COLUMNS, predicted_class, confidence and the critical raw inputs
    of the prediction date. A threshold of None means 'use the predicted class' (see tune_threshold).
    """
    out = forecasts.copy()
    out["data_quality_status"] = data_quality_status(out)
    valid = out["data_quality_status"].eq("VALID") & out[PROBA_COLUMNS].notna().all(axis=1)

    p_high = out[f"prob_level_{HIGH_ESCALATION_CLASS}"]
    p_elevated = out[[f"prob_level_{c}" for c in ESCALATION_CLASSES if c >= 2]].sum(axis=1)
    out["prob_level_2_or_above"] = p_elevated

    high_t, elevated_t = thresholds["high"]["threshold"], thresholds["elevated"]["threshold"]
    predicted = out["predicted_class"]
    is_high = p_high >= high_t if high_t is not None else predicted >= HIGH_ESCALATION_CLASS
    is_elevated = p_elevated >= elevated_t if elevated_t is not None else predicted >= 2
    status = np.select(
        [~valid, is_high, is_elevated],
        ["DATA QUALITY REVIEW", "HIGH", "ELEVATED"],
        default="ROUTINE",
    )
    out["advisory_status"] = status
    out["decision_basis"] = (
        f"HIGH: {'P(level 3) >= ' + str(high_t) if high_t is not None else 'predicted class (threshold fallback)'}; "
        f"ELEVATED: {'P(level >= 2) >= ' + str(elevated_t) if elevated_t is not None else 'predicted class (threshold fallback)'}"
    )
    out["advisory_rank"] = out["advisory_status"].map(lambda s: ADVISORIES[s][0])
    out["recommended_action"] = out["advisory_status"].map(lambda s: ADVISORIES[s][1])
    out["low_confidence_flag"] = valid & (out["confidence"] < LOW_CONFIDENCE_THRESHOLD)
    note = np.where(
        ~valid, "Manual assessment required (no automated decision).",
        np.where(out["low_confidence_flag"], "Low model confidence.", "Model output only."),
    )
    out["human_review_note"] = pd.Series(note, index=out.index) + (
        " EXPERIMENTAL forecast - not for operational decisions; use the rule-based advisory.")
    return out


def decision_performance(decisions: pd.DataFrame) -> pd.DataFrame:
    """Alert behaviour of the advisory tiers against the actual next-day level (rows with actuals only)."""
    known = decisions[decisions["actual_class"].notna()]
    rows = []
    for tier, event_level in (("HIGH", HIGH_ESCALATION_CLASS), ("ELEVATED_OR_HIGH", 2)):
        alerted = known["advisory_status"].isin(["HIGH"] if tier == "HIGH" else ["HIGH", "ELEVATED"]).to_numpy()
        event = (known["actual_class"].astype(int) >= event_level).to_numpy()
        rows.append({
            "advisory_tier": tier,
            "n_observations": len(known),
            "n_events": int(event.sum()),
            "n_alerts": int(alerted.sum()),
            "recall": float((alerted & event).sum() / event.sum()) if event.sum() else np.nan,
            "precision": float((alerted & event).sum() / alerted.sum()) if alerted.sum() else np.nan,
            "false_alert_rate": float((alerted & ~event).sum() / (~event).sum()) if (~event).sum() else np.nan,
            "missed_events": int((~alerted & event).sum()),
        })
    return pd.DataFrame(rows)
