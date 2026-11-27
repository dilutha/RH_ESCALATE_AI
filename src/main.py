"""End-to-end RH-ESCALATE AI pipeline. Run with: python -m src.main

Hybrid DSS: the occupancy-based rule engine is the primary operational component; the next-day ML
forecaster is retained as an experimental, non-operational component with its evaluation preserved.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from datetime import datetime

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from src import config
from src.data_loader import load_dataset
from src.data_validation import validate_dataset, write_profile
from src.decision_engine import PROBA_COLUMNS, decision_performance, make_decisions, tune_decision_thresholds
from src.eda import generate_eda_figures
from src.explainability import (
    explanation_summaries,
    global_permutation_importance,
    local_explanations_table,
    plot_feature_importance,
    plot_local_waterfall,
    plot_shap_beeswarm,
    plot_shap_summary,
    shap_explanation,
)
from src.export_results import save_model, write_powerbi_tables
from src.feature_engineering import CATEGORICAL_FEATURES, FEATURES, NUMERIC_FEATURES, build_features
from src.model_evaluation import (
    MODEL_LABELS,
    assess_predictive_skill,
    evaluate_models,
    plot_actual_vs_predicted,
    plot_confusion_matrices,
    plot_model_comparison,
    text_report,
)
from src.model_training import (
    BASELINES,
    ML_MODELS,
    chronological_split,
    refit,
    select_best_model,
    split_xy,
    tune_candidates,
)
from src.preprocessing import clean_operational_data
from src.rule_engine import apply_rules, identify_boundaries, rules_table
from src.rule_evaluation import (
    evaluate_rule_engine,
    plot_occupancy_capacity_sensitivity,
    plot_rule_scenarios,
    plot_threshold_sensitivity,
    scenario_summary as rule_scenario_summary,
)
from src.scenario_simulator import ASSUMPTIONS, plot_scenarios, run_rule_scenarios, run_scenarios, summarise_scenarios

logger = logging.getLogger("rh_escalate")
TARGET = config.TARGET_COLUMN


def setup_logging() -> None:
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        handlers=[logging.FileHandler(config.LOGS_DIR / "pipeline.log", mode="w"), logging.StreamHandler(sys.stdout)],
        force=True,
    )
    for noisy in ("matplotlib", "shap", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def prediction_frame(model, part: pd.DataFrame, model_name: str, period: str, fit_scope: str) -> pd.DataFrame:
    """Predictions with class probabilities and the inputs the decision engine needs."""
    if list(model.classes_) != config.ESCALATION_CLASSES:
        raise ValueError(f"{model_name} classes {model.classes_} differ from {config.ESCALATION_CLASSES}")
    proba = model.predict_proba(part[FEATURES])
    out = part[["prediction_date", "target_date", "hospital", "current_escalation_level", *config.CRITICAL_INPUTS]].copy()
    out = out.loc[:, ~out.columns.duplicated()]
    out["period"] = period
    out["model_name"] = model_name
    out["model_fit_scope"] = fit_scope
    out["actual_class"] = part[TARGET].astype("Int64")
    out[PROBA_COLUMNS] = proba
    out["predicted_class"] = np.asarray(config.ESCALATION_CLASSES)[proba.argmax(axis=1)]
    if model_name in BASELINES:
        out["predicted_class"] = model.predict(part[FEATURES])
    out["confidence"] = proba.max(axis=1)
    return out.reset_index(drop=True)


def permutation_p_value(y_true: np.ndarray, y_pred: np.ndarray, n: int = 2000) -> float:
    """Share of label shuffles whose macro-F1 is >= the observed one (chance-level check)."""
    rng = np.random.default_rng(config.RANDOM_SEED)
    observed = f1_score(y_true, y_pred, average="macro", zero_division=0)
    null = [f1_score(rng.permutation(y_true), y_pred, average="macro", zero_division=0) for _ in range(n)]
    return float((np.sum(np.array(null) >= observed) + 1) / (n + 1))


def run_pipeline() -> dict:
    start = time.time()
    setup_logging()
    for d in (config.PROCESSED_DIR, config.POWERBI_DIR, config.FIGURES_DIR, config.EVALUATION_DIR, config.MODELS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    fig_dir, eval_dir = config.FIGURES_DIR, config.EVALUATION_DIR

    logger.info("1. Loading dataset")
    raw, mapping, source = load_dataset()

    logger.info("2. Validating dataset")
    report = validate_dataset(raw)
    write_profile(raw, mapping, report, source)
    if report.has_errors:
        raise RuntimeError(f"Blocking data-quality errors: {report.warnings}")

    logger.info("3-4. Preprocessing and feature engineering")
    operational = clean_operational_data(raw)
    features = build_features(operational)
    modelling = features[features[TARGET].notna()].reset_index(drop=True)
    forecast_rows = features[features[TARGET].isna() & (features["prediction_date"] == features["prediction_date"].max())]
    features.to_csv(config.PROCESSED_DIR / "model_features.csv", index=False)

    logger.info("5. PRIMARY DSS - occupancy-based escalation rule engine")
    rules = config.ESCALATION_RULES
    boundaries = identify_boundaries(operational)
    thresholds_table = rules_table(rules, boundaries)
    if not thresholds_table["threshold_consistent_with_history"].dropna().astype(bool).all():
        raise RuntimeError("Configured rule thresholds contradict the historical record")
    by_beds = (operational.assign(exact_occupancy=operational["beds_occupied"] / operational["beds_open"])
               .groupby(["beds_open", "beds_occupied", "exact_occupancy", "escalation_level"]).size()
               .rename("n_days").reset_index())
    by_beds.to_csv(eval_dir / "rule_boundary_verification_by_beds.csv", index=False)
    boundaries.to_csv(eval_dir / "rule_boundary_verification.csv", index=False)
    triggers = apply_rules(operational, rules, boundaries, reference=operational)
    rule_scenarios = run_rule_scenarios(operational, rules, boundaries)
    rule_eval = evaluate_rule_engine(operational, triggers, rules, boundaries, rule_scenarios)
    rule_scen_summary = rule_scenario_summary(rule_scenarios)
    rule_scen_summary.to_csv(eval_dir / "rule_scenario_summary.csv", index=False)
    plot_threshold_sensitivity(rule_eval, fig_dir / "fig19_rule_threshold_sensitivity.png")
    plot_occupancy_capacity_sensitivity(rule_eval, fig_dir / "fig20_rule_occupancy_capacity_sensitivity.png")
    plot_rule_scenarios(rule_scen_summary, fig_dir / "fig21_rule_scenarios.png")
    logger.info("Rule triggers: %s | agreement with recorded level %.3f (consistency check, not validation)",
                triggers["rule_id"].value_counts().to_dict(), triggers["agrees_with_recorded_level"].mean())
    rule_cuts = {f"{r['escalation_level']}_to_{r['escalation_level'] + 1}": r["upper_inclusive"] for r in rules[:-1]}
    generate_eda_figures(operational, rule_cuts, fig_dir)

    logger.info("6. EXPERIMENTAL ML - chronological split")
    split = chronological_split(modelling)
    train, val, test = (split["parts"][k] for k in ("train", "validation", "test"))
    train_val = pd.concat([train, val])
    period_by_date = pd.Series(split["period"].to_numpy(), index=modelling["prediction_date"])

    logger.info("6. Training and tuning candidate models (training period only)")
    tuned = tune_candidates(train)

    logger.info("7. Validation-period comparison")
    X_val, y_val = split_xy(val)
    val_frames = {name: prediction_frame(r["estimator"], val, name, "validation", "train") for name, r in tuned.items()}
    val_overall, val_class, val_cm = evaluate_models(
        {n: (y_val, f["predicted_class"].to_numpy()) for n, f in val_frames.items()}, "validation")

    logger.info("8. Selecting best model")
    selected, selection_info = select_best_model(val_overall)
    val_proba = val_frames[selected][PROBA_COLUMNS].to_numpy()
    thresholds = tune_decision_thresholds(y_val, val_proba)
    logger.info("Decision thresholds: %s", thresholds)

    logger.info("9. Refitting on train+validation and evaluating on the unseen test period")
    final_models = {name: refit(r["estimator"], train_val) for name, r in tuned.items()}
    X_test, y_test = split_xy(test)
    test_frames = {name: prediction_frame(m, test, name, "test", "train+validation") for name, m in final_models.items()}
    test_overall, test_class, test_cm = evaluate_models(
        {n: (y_test, f["predicted_class"].to_numpy()) for n, f in test_frames.items()}, "test")
    forecast_frames = {name: prediction_frame(m, forecast_rows, name, "forecast", "train+validation")
                       for name, m in final_models.items()}

    overall = pd.concat([val_overall, test_overall], ignore_index=True)
    per_class = pd.concat([val_class, test_class], ignore_index=True)
    confusion = pd.concat([val_cm, test_cm], ignore_index=True)
    best_model = final_models[selected]
    p_value = permutation_p_value(y_test, test_frames[selected]["predicted_class"].to_numpy())
    logger.info("Selected model test macro-F1 permutation p-value: %.3f", p_value)
    cv_scores = {n: tuned[n]["cv_f1_macro_mean"] for n in ML_MODELS}
    governance = assess_predictive_skill(overall, selected, p_value, cv_scores)
    logger.info("ML governance: skill demonstrated=%s, approved for operations=%s",
                governance["predictive_skill_demonstrated"], governance["approved_for_operational_use"])

    with open(eval_dir / "classification_reports.txt", "w") as fh:
        for name in tuned:
            for dataset, frames, y in (("validation", val_frames, y_val), ("test", test_frames, y_test)):
                fh.write(f"=== {MODEL_LABELS[name]} - {dataset} ===\n{text_report(y, frames[name]['predicted_class'])}\n")
    plot_confusion_matrices(confusion, "validation", fig_dir / "fig10_confusion_matrices_validation.png")
    plot_confusion_matrices(confusion, "test", fig_dir / "fig11_confusion_matrices_test.png")
    plot_model_comparison(overall, fig_dir / "fig12_model_comparison.png")
    selected_oos = pd.concat([val_frames[selected], test_frames[selected]])
    plot_actual_vs_predicted(selected_oos, MODEL_LABELS[selected], fig_dir / "fig13_actual_vs_predicted.png")

    logger.info("10. Explainability")
    importance = global_permutation_importance(best_model, X_test, y_test)
    plot_feature_importance(importance, fig_dir / "fig14_permutation_importance.png")
    # Local explanations cover the unseen test period plus the latest forward forecast.
    explained = pd.concat([test, forecast_rows], ignore_index=True)
    explanation = shap_explanation(best_model, train_val, explained)
    explained_pred = best_model.predict(explained[FEATURES])
    local = local_explanations_table(explanation, explained, explained_pred)
    # Sanity check: SHAP values plus base value must reconstruct the explained probability.
    recon = explanation.values.sum(axis=1) + explanation.base_values
    shap_additivity_error = float(np.abs(recon - best_model.predict_proba(explained[FEATURES])).max())
    test_pred = test_frames[selected]["predicted_class"].to_numpy()
    logger.info("SHAP additivity max error: %.2e", shap_additivity_error)
    plot_shap_summary(explanation, fig_dir / "fig15_shap_summary.png")
    plot_shap_beeswarm(explanation, config.HIGH_ESCALATION_CLASS, fig_dir / "fig16_shap_beeswarm_level3.png")
    conf = test_frames[selected]["confidence"].to_numpy()
    for cls in config.ESCALATION_CLASSES:
        rows = np.flatnonzero(test_pred == cls)
        if rows.size:
            r = rows[np.argmax(conf[rows])]
            date = test["target_date"].iloc[r].date()
            plot_local_waterfall(explanation, r, cls, f"Why level {cls} was predicted for {date} (P = {conf[r]:.2f})",
                                 fig_dir / f"fig17_local_explanation_level{cls}.png")

    logger.info("11. Decision rules")
    selected_frames = pd.concat([val_frames[selected], test_frames[selected], forecast_frames[selected]], ignore_index=True)
    decisions = make_decisions(selected_frames, thresholds)
    decisions = decisions.merge(explanation_summaries(local), on=["prediction_date", "hospital"], how="left")
    decisions["high_threshold"] = thresholds["high"]["threshold"]
    decisions["elevated_threshold"] = thresholds["elevated"]["threshold"]
    decision_perf = pd.concat([
        decision_performance(decisions[decisions["period"] == p]).assign(dataset=p) for p in ("validation", "test")
    ], ignore_index=True)
    decision_perf.to_csv(eval_dir / "decision_rule_performance.csv", index=False)

    logger.info("12. Scenario simulation")
    scenarios = run_scenarios(best_model, operational, thresholds, period=period_by_date)
    scenario_summary = summarise_scenarios(scenarios).assign(component=config.ML_COMPONENT,
                                                             operational_status=config.ML_STATUS_LABEL)
    plot_scenarios(scenario_summary, fig_dir / "fig18_scenario_comparison.png")
    scenario_summary.to_csv(eval_dir / "scenario_summary.csv", index=False)

    logger.info("13. Model persistence")
    test_sel = test_overall.set_index("model_name").loc[selected]
    val_sel = val_overall.set_index("model_name").loc[selected]
    metric_keys = ["accuracy", "balanced_accuracy", "f1_macro", "f1_weighted", "ordinal_mae", "high_level_recall"]
    metadata = {
        "project": "RH-ESCALATE AI",
        "component": config.ML_COMPONENT,
        "operational_status": config.ML_STATUS_LABEL,
        "selected_model": selected,
        "best_evaluated_candidate": selected,
        "ml_governance": governance,
        "model_version": config.MODEL_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "source_dataset": source.name,
        "training_date_range": split["ranges"]["train"][:2],
        "validation_date_range": split["ranges"]["validation"][:2],
        "test_date_range": split["ranges"]["test"][:2],
        "final_fit_date_range": [split["ranges"]["train"][0], split["ranges"]["validation"][1]],
        "n_observations": {k: v[2] for k, v in split["ranges"].items()},
        "feature_names": FEATURES,
        "numeric_features": NUMERIC_FEATURES,
        "categorical_features": CATEGORICAL_FEATURES,
        "target_definition": "Recorded escalation_level on target_date = prediction_date + 1 calendar day, "
                             "using only data available at the end of prediction_date.",
        "class_labels": config.ESCALATION_CLASSES,
        "class_ordering": "Ordinal 1 < 2 < 3, verified by non-overlapping same-day occupancy bands",
        "hyperparameters": tuned[selected]["params"],
        "selection": selection_info,
        "validation_metrics": {k: float(val_sel[k]) for k in metric_keys},
        "test_metrics": {k: float(test_sel[k]) for k in metric_keys},
        "test_f1_macro_permutation_p_value": p_value,
        "decision_thresholds": thresholds,
        "primary_dss_reference": "models/rule_engine_config.json (occupancy rule is the operational component)",
        "shap_additivity_max_error": shap_additivity_error,
        "random_seed": config.RANDOM_SEED,
        "preprocessing": "Median imputation for numeric features (fitted on training data within the pipeline), "
                         "standard scaling for logistic regression, one-hot encoding of target_day_of_week with "
                         "handle_unknown='ignore'. Rolling features use trailing calendar windows per hospital.",
        "assumptions": [
            "Escalation levels and recommended actions are data-derived DSS guidance, not official hospital policy.",
            "The 12h wait count is assumed to be a subset of the 4h count (consistent with data, undocumented).",
            "closure_flag and beds_open are constant and therefore excluded as model inputs.",
            "Thresholds assume a missed escalation is costlier than a false alert (F-beta, beta = 2).",
            ASSUMPTIONS,
        ],
    }
    save_model(best_model, metadata)
    rule_config = {
        "component": config.RULE_COMPONENT,
        "status": "Primary operational DSS component (advisory; human decision retained)",
        "rules": rules,
        "data_quality_rule": config.DATA_QUALITY_RULE_ID,
        "occupancy_definition": "beds_occupied / beds_open (unrounded; reported 3-dp rate used only if bed counts are missing)",
        "historical_boundaries": boundaries.to_dict("records"),
        "agreement_with_recorded_levels": float(triggers["agrees_with_recorded_level"].mean()),
        "agreement_caveat": "Recorded levels are a deterministic function of same-day occupancy; agreement is a "
                            "consistency check and does not validate decision-policy effectiveness.",
        "waiting_time_role": "Context only (historical percentiles); waits do not change the rule classification.",
    }
    (config.MODELS_DIR / "rule_engine_config.json").write_text(json.dumps(rule_config, indent=2, default=str))

    logger.info("14. Power BI exports")
    op = add_export_indicators(features, triggers["rule_escalation_level"], period_by_date)
    predictions = pd.concat([*val_frames.values(), *test_frames.values(), *forecast_frames.values()], ignore_index=True)
    predictions["model_label"] = predictions["model_name"].map(MODEL_LABELS)
    predictions["is_selected_model"] = predictions["model_name"] == selected
    predictions["is_correct"] = (predictions["predicted_class"] == predictions["actual_class"]).astype("boolean")
    pred_cols = ["prediction_date", "target_date", "hospital", "period", "model_name", "model_label", "is_selected_model",
                 "model_fit_scope", "current_escalation_level", "actual_class", "predicted_class", "confidence", "is_correct"]
    probabilities = predictions.melt(
        id_vars=["prediction_date", "target_date", "hospital", "period", "model_name", "is_selected_model"],
        value_vars=PROBA_COLUMNS, var_name="escalation_class", value_name="probability")
    probabilities["escalation_class"] = probabilities["escalation_class"].str[-1].astype(int)

    decision_cols = ["prediction_date", "target_date", "hospital", "period", "model_name", "current_escalation_level",
                     "actual_class", "predicted_class", *PROBA_COLUMNS, "prob_level_2_or_above", "confidence",
                     "advisory_status", "advisory_rank", "recommended_action", "data_quality_status",
                     "low_confidence_flag", "human_review_note", "decision_basis", "high_threshold", "elevated_threshold", "explanation_summary"]

    comparison = overall.copy()
    comparison["model_label"] = comparison["model_name"].map(MODEL_LABELS)
    comparison["model_type"] = np.where(comparison["model_name"].isin(ML_MODELS), "machine learning", "baseline")
    comparison["is_selected_model"] = comparison["model_name"] == selected
    comparison["cv_f1_macro_mean"] = comparison["model_name"].map(lambda n: tuned[n]["cv_f1_macro_mean"])
    comparison["cv_f1_macro_std"] = comparison["model_name"].map(lambda n: tuned[n]["cv_f1_macro_std"])
    comparison["hyperparameters"] = comparison["model_name"].map(lambda n: str(tuned[n]["params"]))

    metric_cols = [c for c in overall.columns if c not in ("model_name", "dataset")]
    evaluation = pd.concat([
        overall.melt(id_vars=["model_name", "dataset"], value_vars=metric_cols, var_name="metric").assign(escalation_class=pd.NA),
        per_class.melt(id_vars=["model_name", "dataset", "escalation_class"], value_vars=["precision", "recall", "f1", "support"],
                       var_name="metric"),
        decision_perf.melt(id_vars=["advisory_tier", "dataset"], var_name="metric")
        .assign(model_name=f"{selected}_decision_rules",
                metric=lambda d: "advisory_" + d["advisory_tier"].str.lower() + "_" + d["metric"])
        .drop(columns="advisory_tier"),
    ], ignore_index=True)[["model_name", "dataset", "escalation_class", "metric", "value"]]

    confusion_export = confusion.assign(model_label=lambda d: d["model_name"].map(MODEL_LABELS),
                                        is_selected_model=lambda d: d["model_name"] == selected)
    importance_export = importance.assign(model_name=selected)
    local_export = local.assign(model_name=selected)

    ml_tables = {
        "predictions.csv": predictions[pred_cols],
        "prediction_probabilities.csv": probabilities,
        "decisions.csv": decisions[decision_cols],
        "model_comparison.csv": comparison,
        "evaluation_metrics.csv": evaluation,
        "confusion_matrix.csv": confusion_export,
        "feature_importance.csv": importance_export,
        "local_explanations.csv": local_export,
        "scenario_results.csv": scenarios,
        "scenario_summary.csv": scenario_summary,
    }
    for name, frame in ml_tables.items():
        ml_tables[name] = frame.assign(component=config.ML_COMPONENT, operational_status=config.ML_STATUS_LABEL)
    rule_tables = {
        "rule_based_triggers.csv": triggers,
        "rule_thresholds.csv": thresholds_table,
        "rule_scenario_results.csv": rule_scenarios,
        "rule_evaluation_summary.csv": rule_eval,
    }
    tables = {"operational_data.csv": op, **rule_tables, **ml_tables}
    write_powerbi_tables(tables)
    comparison.to_csv(eval_dir / "model_comparison.csv", index=False)

    summary = {
        "selected_model": selected,
        "split": split["ranges"],
        "selection": selection_info,
        "test_metrics": metadata["test_metrics"],
        "test_permutation_p_value": p_value,
        "thresholds": {k: thresholds[k]["threshold"] for k in ("high", "elevated")},
        "rule_triggers": triggers["rule_id"].value_counts().to_dict(),
        "governance": governance,
        "runtime_seconds": round(time.time() - start, 1),
    }
    print_summary(overall, summary)
    return summary


def add_export_indicators(features: pd.DataFrame, rule_level: pd.Series, period_by_date: pd.Series) -> pd.DataFrame:
    cols = ["date", "hospital", "day_of_week", "weekend", "attendances", "ambulance_arrivals", "admissions", "beds_open",
            "beds_occupied", "bed_occupancy_rate", "bed_headroom", "patients_waiting_over_4h", "patients_waiting_over_12h",
            "closure_flag", "escalation_level", "admission_rate", "ambulance_share", "wait_12h_share",
            "attendances_7d_mean", "occupancy_7d_mean", TARGET]
    op = features[cols].copy()
    op.insert(2, "day_name", op["date"].dt.day_name())
    op.insert(3, "month", op["date"].dt.strftime("%Y-%m"))
    op["rule_escalation_level"] = rule_level.to_numpy()
    op["period"] = op["date"].map(period_by_date).fillna("forecast")
    return op


def print_summary(overall: pd.DataFrame, summary: dict) -> None:
    cols = ["model_name", "dataset", "accuracy", "balanced_accuracy", "f1_macro", "ordinal_mae", "high_level_recall"]
    logger.info("Model comparison:\n%s", overall[cols].round(3).to_string(index=False))
    sel = summary["selection"]
    logger.info("Selected model: %s | beats baselines on validation: %s (margin %.3f)",
                summary["selected_model"], sel["beats_baselines_on_validation"], sel["margin_over_best_baseline"])
    logger.info("Selected model test metrics: %s", {k: round(v, 3) for k, v in summary["test_metrics"].items()})
    logger.info("Test macro-F1 permutation p-value: %.3f", summary["test_permutation_p_value"])
    gov = summary["governance"]
    logger.info("ML predictive skill demonstrated: %s | approved for operational use: %s",
                gov["predictive_skill_demonstrated"], gov["approved_for_operational_use"])
    logger.info("Primary rule-engine triggers: %s", summary["rule_triggers"])
    logger.info("Pipeline finished in %.1fs", summary["runtime_seconds"])


if __name__ == "__main__":
    run_pipeline()
