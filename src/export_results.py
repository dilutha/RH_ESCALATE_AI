"""Power BI-ready exports, data dictionary, model persistence and metadata."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib
import pandas as pd

from src.config import ML_COMPONENT, MODELS_DIR, POWERBI_DIR, RULE_COMPONENT

logger = logging.getLogger(__name__)

FILE_DESCRIPTIONS = {
    "operational_data.csv": "Cleaned daily operational records with derived indicators and the rule-based level (one row per hospital-date).",
    "rule_based_triggers.csv": "PRIMARY DSS. Daily occupancy-rule classification: occupancy, rule applied, threshold, advisory, recommendation, data quality and rule explanation.",
    "rule_thresholds.csv": "PRIMARY DSS. Configured rule definitions with the historical occupancy interval supporting each threshold.",
    "rule_scenario_results.csv": "PRIMARY DSS. Hypothetical occupancy/capacity stress tests of the rule, one row per scenario x day.",
    "rule_evaluation_summary.csv": "PRIMARY DSS. Long-format operational evaluation: level distribution, alert burden, threshold/occupancy/capacity sensitivity, scenario summary.",
    "predictions.csv": "EXPERIMENTAL ML. Out-of-sample next-day predictions for every candidate model (validation, test) plus the latest forward forecast.",
    "prediction_probabilities.csv": "EXPERIMENTAL ML. Long format: one row per prediction x model x escalation class with the class probability.",
    "decisions.csv": "EXPERIMENTAL ML. Decision-engine output for the selected model: advisory status, recommended action, oversight flags and explanation.",
    "model_comparison.csv": "EXPERIMENTAL ML. Overall performance of every candidate model on validation and test periods.",
    "evaluation_metrics.csv": "EXPERIMENTAL ML. Long format: every metric by model, dataset and (where applicable) escalation class.",
    "confusion_matrix.csv": "EXPERIMENTAL ML. Long format confusion matrices: actual class x predicted class counts per model and dataset.",
    "feature_importance.csv": "EXPERIMENTAL ML. Global importance of each feature for the selected model, by method.",
    "local_explanations.csv": "EXPERIMENTAL ML. SHAP contributions of every feature to the predicted class probability for each test-period prediction and the latest forward forecast.",
    "scenario_results.csv": "EXPERIMENTAL ML. Scenario stress tests: inputs, baseline vs scenario probabilities, predictions and advisories per day.",
    "scenario_summary.csv": "EXPERIMENTAL ML. One row per scenario summarising average probabilities, alert rates and occupancy bands.",
}

COLUMN_DESCRIPTIONS = {
    "date": "Operational reporting date",
    "prediction_date": "Date whose end-of-day data is used to make the forecast (day t)",
    "target_date": "Date being forecast (day t+1)",
    "hospital": "Hospital identifier",
    "day_of_week": "Day of week of `date` (0 = Monday)",
    "day_name": "Day name of `date`",
    "weekend": "1 if Saturday/Sunday",
    "month": "Calendar month (YYYY-MM)",
    "attendances": "ED attendances",
    "ambulance_arrivals": "Ambulance arrivals",
    "admissions": "Admissions",
    "beds_open": "Beds open",
    "beds_occupied": "Beds occupied",
    "bed_occupancy_rate": "beds_occupied / beds_open (proportion 0-1)",
    "bed_headroom": "beds_open - beds_occupied",
    "patients_waiting_over_4h": "Patients waiting over 4 hours",
    "patients_waiting_over_12h": "Patients waiting over 12 hours",
    "closure_flag": "A&E closure indicator (only 0 observed)",
    "escalation_level": "Recorded escalation level (1-3, ordinal)",
    "admission_rate": "admissions / attendances",
    "ambulance_share": "ambulance_arrivals / attendances",
    "wait_12h_share": "patients_waiting_over_12h / patients_waiting_over_4h",
    "attendances_7d_mean": "Trailing 7-day mean of attendances (including the current day)",
    "occupancy_7d_mean": "Trailing 7-day mean of bed occupancy rate (including the current day)",
    "next_day_escalation": "Recorded escalation level on the following calendar day (blank if unavailable)",
    "period": "Chronological partition: train, validation, test or forecast",
    "model_name": "Model identifier",
    "model_label": "Readable model name",
    "model_type": "machine learning or baseline",
    "is_selected_model": "True for the model selected for deployment",
    "model_fit_scope": "Data the model was fitted on when producing the prediction",
    "actual_class": "Actual next-day escalation level (blank for forward forecasts)",
    "predicted_class": "Predicted next-day escalation level",
    "confidence": "Maximum class probability",
    "is_correct": "predicted_class == actual_class",
    "escalation_class": "Escalation level the row refers to",
    "probability": "Predicted probability of escalation_class",
    "prob_level_1": "Predicted probability of level 1",
    "prob_level_2": "Predicted probability of level 2",
    "prob_level_3": "Predicted probability of level 3",
    "prob_level_2_or_above": "Predicted probability of level 2 or 3",
    "current_escalation_level": "Recorded escalation level on the prediction date",
    "advisory_status": "ROUTINE / ELEVATED / HIGH / DATA QUALITY REVIEW",
    "advisory_rank": "Numeric order of advisory_status (0 = data quality review, 3 = high)",
    "recommended_action": "Proposed DSS guidance (not official hospital policy)",
    "data_quality_status": "VALID, or the list of missing/invalid critical inputs",
    "low_confidence_flag": "True when confidence is below the low-confidence threshold",
    "human_review_note": "Human-oversight message accompanying the advisory",
    "explanation_summary": "Top SHAP contributors for and against the predicted class (test period only)",
    "high_threshold": "Validation-tuned threshold on P(level 3) for a HIGH advisory (blank = predicted-class fallback)",
    "elevated_threshold": "Validation-tuned threshold on P(level >= 2) for an ELEVATED advisory (blank = predicted-class fallback)",
    "decision_basis": "Rule used for the advisory: probability thresholds or predicted-class fallback",
    "dataset": "validation or test",
    "metric": "Metric name",
    "value": "Metric value",
    "count": "Number of observations",
    "n_observations": "Number of observations evaluated",
    "accuracy": "Accuracy",
    "balanced_accuracy": "Mean per-class recall",
    "precision_macro": "Unweighted mean of per-class precision",
    "recall_macro": "Unweighted mean of per-class recall",
    "f1_macro": "Unweighted mean of per-class F1",
    "f1_weighted": "Support-weighted mean of per-class F1",
    "ordinal_mae": "Mean absolute difference between actual and predicted level",
    "high_level_recall": "Share of actual level-3 days predicted as level 3",
    "high_level_precision": "Share of level-3 predictions that were correct",
    "high_level_false_alert_rate": "Share of non-level-3 days predicted as level 3",
    "cv_f1_macro_mean": "Mean macro-F1 across expanding-window CV folds in the training period",
    "cv_f1_macro_std": "Std of macro-F1 across CV folds",
    "hyperparameters": "Selected hyper-parameters",
    "feature": "Engineered feature name",
    "importance": "Mean decrease in score when the feature is permuted",
    "importance_std": "Std of importance across permutation repeats",
    "rank": "Rank within method (1 = most important)",
    "method": "Importance method",
    "explained_class": "Class whose probability is explained (the predicted class)",
    "base_value": "Expected probability of explained_class over the background data",
    "feature_value": "Feature value for this prediction",
    "shap_value": "Additive contribution to the explained class probability (not a probability, not causal)",
    "direction": "Whether the feature raises or lowers the explained class probability",
    "abs_rank": "Rank by absolute contribution within the prediction",
    "is_top_contributor": "True for the five largest absolute contributors",
    "scenario_id": "Scenario identifier",
    "scenario_group": "S0 baseline, S1 demand surge, S2 capacity reduction, S3 combined",
    "scenario_name": "Readable scenario name",
    "demand_increase_pct": "Percentage increase applied to attendances, ambulance arrivals and admissions",
    "bed_reduction_pct": "Percentage reduction applied to beds_open",
    "displaced_patients": "Occupied beds exceeding the reduced capacity (scenario only)",
    "assumptions": "Scenario assumptions",
    "n_days": "Number of prediction days",
    "mean_occupancy": "Mean scenario occupancy rate",
    "mean_displaced_patients": "Mean displaced patients per day",
    "pct_days_predicted_level_3": "% of days the model predicts next-day level 3",
    "pct_days_high_advisory": "% of days with a HIGH advisory",
    "pct_days_advisory_changed": "% of days whose advisory differs from baseline",
    "mean_delta_prob_level_3": "Mean change in P(level 3) versus baseline",
    "advisory_changed": "Scenario advisory differs from baseline advisory",
    "predicted_class_change": "Scenario predicted level minus baseline predicted level",
    "precision": "Precision",
    "recall": "Recall",
    "f1": "F1-score",
    "support": "Number of actual observations of the class",
}


FILE_COMPONENTS = {
    "operational_data.csv": "shared",
    **{f: RULE_COMPONENT for f in FILE_DESCRIPTIONS if f.startswith("rule_")},
}
SECTION_TITLES = {
    "shared": "Shared operational data",
    RULE_COMPONENT: "Primary operational DSS - occupancy rule engine",
    ML_COMPONENT: "Experimental ML forecasting component (not approved for operational decisions)",
}

COLUMN_DESCRIPTIONS.update({
    "component": "operational_rule_engine (primary DSS) or experimental_ml",
    "operational_status": "Governance status of the output; experimental ML outputs are not approved for operational decisions",
    "reported_occupancy_rate": "Occupancy rate as reported in the source (rounded to 3 dp)",
    "occupancy_rate": "Occupancy used by the rule: beds_occupied / beds_open, unrounded",
    "occupancy_source": "Which inputs produced occupancy_rate",
    "data_quality_issues": "Details of errors/warnings found in the inputs (blank if none)",
    "wait_4h_historical_percentile": "Percentile of 4h waits within the historical record (context only)",
    "wait_12h_historical_percentile": "Percentile of 12h waits within the historical record (context only)",
    "rule_id": "Identifier of the rule that fired (R0 = data quality rule)",
    "rule_escalation_level": "Escalation level assigned by the occupancy rule (blank if data quality review)",
    "lower_threshold": "Exclusive lower occupancy threshold of the rule that fired",
    "upper_threshold": "Inclusive upper occupancy threshold of the rule that fired",
    "threshold_applied": "Readable condition satisfied by the occupancy",
    "recommendation": "Proposed management recommendation (DSS guidance, not official policy)",
    "margin_above_lower_threshold_pp": "Occupancy minus lower threshold, percentage points",
    "margin_to_next_threshold_pp": "Upper threshold minus occupancy, percentage points",
    "beds_to_level_2": "Additional occupied beds needed to reach level 2 (0 if already at or above)",
    "beds_to_level_3": "Additional occupied beds needed to reach level 3 (0 if already at level 3)",
    "capacity_cut_beds_to_level_2": "Beds that would have to close (occupied held constant) to reach level 2",
    "capacity_cut_beds_to_level_3": "Beds that would have to close (occupied held constant) to reach level 3",
    "in_boundary_uncertainty_zone": "Occupancy lies in an interval where the historical data do not identify the cut-point",
    "rule_explanation": "Plain-language explanation of the occupancy value and threshold that produced the level",
    "recorded_escalation_level": "Escalation level recorded in the source data",
    "agrees_with_recorded_level": "Rule level equals recorded level (consistency check, not validation)",
    "lower_threshold_exclusive": "Rule applies when occupancy is strictly above this value",
    "upper_threshold_inclusive": "Rule applies when occupancy is at or below this value",
    "condition": "Readable rule condition",
    "rule_source": "Origin and status of the rule",
    "historical_interval_low": "Highest occupancy observed at the level below this rule",
    "historical_interval_high": "Lowest occupancy observed at this rule's level",
    "threshold_consistent_with_history": "Threshold separates every historical observation correctly",
    "occupancy_increase_pp": "Occupied beds added, in percentage points of the day's original capacity",
    "capacity_reduction_pct": "Percentage of beds_open removed (occupied beds held constant)",
    "original_beds_occupied": "Historical beds occupied",
    "original_beds_open": "Historical beds open",
    "original_occupancy": "Historical occupancy (beds_occupied / beds_open)",
    "capacity_shortfall_beds": "Scenario occupied beds exceeding scenario beds open (0 if within capacity)",
    "original_recorded_escalation_level": "Escalation level recorded in the source data",
    "original_rule_escalation_level": "Rule level under historical conditions",
    "level_change": "Scenario rule level minus original rule level",
    "rule_transition": "Original -> scenario rule level",
    "escalated": "Scenario rule level is higher than the original rule level",
    "scenario_type": "Nature of the scenario (hypothetical stress test / experimental model sensitivity)",
    "evaluation_area": "Evaluation question addressed",
    "measure": "Measure name",
    "variant": "Variant (rule, threshold shift, scenario, month...)",
    "unit": "Unit of value",
    "note": "Interpretation caveat",
    "pct_days_rule_level_3": "% of days at rule level 3 under the scenario",
})


def _describe(column: str) -> str:
    if column in COLUMN_DESCRIPTIONS:
        return COLUMN_DESCRIPTIONS[column]
    for prefix, text in (("scenario_", "Scenario value of "), ("baseline_", "Baseline (S0) value of "), ("delta_", "Scenario minus baseline: "), ("mean_", "Mean of ")):
        if column.startswith(prefix):
            base = column[len(prefix):]
            return text + COLUMN_DESCRIPTIONS.get(base, base)
    if column.endswith(("_3d_mean", "_7d_mean")):
        return f"Trailing calendar-window mean of {column.rsplit('_', 2)[0]} (including the current day)"
    return ""


def write_powerbi_tables(tables: dict[str, pd.DataFrame], out_dir: Path = POWERBI_DIR) -> pd.DataFrame:
    """Write tables as UTF-8 CSV with ISO dates and return the generated data dictionary."""
    out_dir.mkdir(parents=True, exist_ok=True)
    dictionary = []
    for filename, frame in tables.items():
        frame = frame.copy()
        for col in frame.columns:
            if pd.api.types.is_datetime64_any_dtype(frame[col]):
                frame[col] = frame[col].dt.strftime("%Y-%m-%d")
        frame.to_csv(out_dir / filename, index=False, float_format="%.6g")
        component = FILE_COMPONENTS.get(filename, ML_COMPONENT)
        for col in frame.columns:
            description = _describe(col)
            if not description:
                logger.warning("No data-dictionary description for %s.%s", filename, col)
            dictionary.append({
                "file": filename,
                "component": component,
                "column": col,
                "dtype": str(tables[filename][col].dtype),
                "description": description,
            })
        logger.info("Exported %s (%d rows)", filename, len(frame))
    dictionary = pd.DataFrame(dictionary)
    dictionary.to_csv(out_dir / "data_dictionary.csv", index=False)
    _write_dictionary_markdown(dictionary, tables, out_dir / "data_dictionary.md")
    return dictionary


def _write_dictionary_markdown(dictionary: pd.DataFrame, tables: dict[str, pd.DataFrame], path: Path) -> None:
    lines = [
        "# RH-ESCALATE AI - Power BI data dictionary",
        "",
        "All files are UTF-8 CSV with ISO dates (YYYY-MM-DD). Join keys: `hospital` with `date`, or with",
        "`prediction_date` / `target_date`. `model_name`, `scenario_id` and `escalation_class` are shared",
        "dimension keys across tables.",
        "",
        "Files are grouped by component. Rule-engine files are the primary operational outputs. Experimental",
        "ML files carry `component = experimental_ml` and an `operational_status` stating they are not approved",
        "for operational decisions; they document model evaluation and behaviour only.",
        "",
    ]
    for component in ("shared", RULE_COMPONENT, ML_COMPONENT):
        lines += [f"# {SECTION_TITLES[component]}", ""]
        for filename, group in dictionary[dictionary["component"] == component].groupby("file", sort=False):
            lines += [f"## {filename}", "", FILE_DESCRIPTIONS.get(filename, ""), "", f"Rows: {len(tables[filename])}", "",
                      "| Column | Type | Description |", "|---|---|---|"]
            lines += [f"| {r.column} | {r.dtype} | {r.description} |" for r in group.itertuples()]
            lines.append("")
    path.write_text("\n".join(lines))


def save_model(pipeline, metadata: dict, models_dir: Path = MODELS_DIR) -> tuple[Path, Path]:
    models_dir.mkdir(parents=True, exist_ok=True)
    model_path = models_dir / "best_model.joblib"
    meta_path = models_dir / "model_metadata.json"
    joblib.dump(pipeline, model_path)
    meta_path.write_text(json.dumps(metadata, indent=2, default=str))
    logger.info("Saved model to %s and metadata to %s", model_path, meta_path)
    return model_path, meta_path


def load_model(models_dir: Path = MODELS_DIR):
    return joblib.load(models_dir / "best_model.joblib")
