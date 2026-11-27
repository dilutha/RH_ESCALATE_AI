import json

import numpy as np
import pandas as pd
import pytest
from sklearn.base import clone

from src.config import ESCALATION_CLASSES, MODELS_DIR, POWERBI_DIR, TARGET_COLUMN
from src.data_loader import load_dataset
from src.export_results import load_model
from src.feature_engineering import FEATURES, build_features
from src.model_training import (
    PersistenceBaseline,
    candidate_models,
    chronological_split,
    expanding_window_splits,
    split_xy,
)
from src.preprocessing import clean_operational_data


@pytest.fixture(scope="module")
def modelling():
    raw, _, _ = load_dataset()
    feats = build_features(clean_operational_data(raw))
    return feats[feats[TARGET_COLUMN].notna()].reset_index(drop=True)


def test_chronological_split_is_ordered_and_disjoint(modelling):
    split = chronological_split(modelling)
    train, val, test = (split["parts"][k] for k in ("train", "validation", "test"))
    assert train["prediction_date"].max() < val["prediction_date"].min()
    assert val["prediction_date"].max() < test["prediction_date"].min()
    assert len(train) + len(val) + len(test) == len(modelling)
    # The final test target date must not fall inside the training period.
    assert train["target_date"].max() <= val["prediction_date"].min()


def test_expanding_window_folds_only_look_forward(modelling):
    for train_idx, val_idx in expanding_window_splits(modelling["prediction_date"]):
        assert modelling["prediction_date"].iloc[train_idx].max() < modelling["prediction_date"].iloc[val_idx].min()


@pytest.mark.parametrize("name", ["logistic_regression", "random_forest", "hist_gradient_boosting"])
def test_candidate_models_train_and_predict(modelling, name):
    split = chronological_split(modelling)
    X, y = split_xy(split["parts"]["train"])
    pipeline = clone(candidate_models()[name][0]).fit(X, y)
    X_test, _ = split_xy(split["parts"]["test"])
    proba = pipeline.predict_proba(X_test)
    assert list(pipeline.classes_) == ESCALATION_CLASSES
    assert proba.shape == (len(X_test), 3)
    assert np.allclose(proba.sum(axis=1), 1)


def test_unseen_category_handled(modelling):
    X, y = split_xy(modelling)
    pipeline = clone(candidate_models()["logistic_regression"][0]).fit(X, y)
    X_new = X.head(2).copy()
    X_new["target_day_of_week"] = 99
    assert pipeline.predict(X_new).shape == (2,)


def test_persistence_baseline_copies_current_level(modelling):
    X, y = split_xy(modelling)
    model = PersistenceBaseline().fit(X, y)
    assert (model.predict(X) == X["current_escalation_level"].to_numpy()).all()


EXPECTED_EXPORTS = {
    "operational_data.csv": {"date", "hospital", "bed_occupancy_rate", "escalation_level", "rule_escalation_level"},
    "predictions.csv": {"prediction_date", "target_date", "hospital", "model_name", "actual_class", "predicted_class", "confidence"},
    "prediction_probabilities.csv": {"prediction_date", "hospital", "model_name", "escalation_class", "probability"},
    "decisions.csv": {"prediction_date", "target_date", "predicted_class", "advisory_status", "recommended_action", "data_quality_status"},
    "model_comparison.csv": {"model_name", "dataset", "accuracy", "balanced_accuracy", "f1_macro", "is_selected_model"},
    "evaluation_metrics.csv": {"model_name", "dataset", "escalation_class", "metric", "value"},
    "confusion_matrix.csv": {"model_name", "dataset", "actual_class", "predicted_class", "count"},
    "feature_importance.csv": {"feature", "importance", "rank", "method"},
    "local_explanations.csv": {"prediction_date", "hospital", "explained_class", "feature", "shap_value"},
    "scenario_results.csv": {"scenario_id", "assumptions", "prediction_date", "scenario_predicted_class",
                             "baseline_predicted_class", "delta_prob_level_3", "scenario_advisory_status"},
    "rule_based_triggers.csv": {"date", "hospital", "beds_open", "beds_occupied", "occupancy_rate", "rule_id",
                                "rule_escalation_level", "threshold_applied", "advisory_status", "recommendation",
                                "data_quality_status", "rule_explanation", "patients_waiting_over_4h"},
    "rule_thresholds.csv": {"rule_id", "escalation_level", "lower_threshold_exclusive", "upper_threshold_inclusive",
                            "condition", "recommendation"},
    "rule_scenario_results.csv": {"scenario_id", "date", "hospital", "original_beds_occupied", "original_beds_open",
                                  "original_occupancy", "scenario_beds_occupied", "scenario_beds_open",
                                  "scenario_occupancy", "original_recorded_escalation_level",
                                  "scenario_rule_escalation_level", "rule_transition", "scenario_advisory_status"},
    "rule_evaluation_summary.csv": {"evaluation_area", "measure", "variant", "escalation_level", "value", "unit"},
}

RULE_FILES = [f for f in EXPECTED_EXPORTS if f.startswith("rule_")]
ML_FILES = [f for f in EXPECTED_EXPORTS if f != "operational_data.csv" and not f.startswith("rule_")]

needs_pipeline = pytest.mark.skipif(not (MODELS_DIR / "best_model.joblib").exists(),
                                    reason="run `python -m src.main` first")


@needs_pipeline
@pytest.mark.parametrize("filename,columns", EXPECTED_EXPORTS.items())
def test_powerbi_export_schema(filename, columns):
    df = pd.read_csv(POWERBI_DIR / filename)
    assert columns <= set(df.columns)
    assert len(df) > 0
    for col in {"date", "prediction_date", "target_date"} & set(df.columns):
        pd.to_datetime(df[col], format="%Y-%m-%d")


@needs_pipeline
def test_data_dictionary_covers_all_exports():
    dictionary = pd.read_csv(POWERBI_DIR / "data_dictionary.csv")
    assert set(EXPECTED_EXPORTS) <= set(dictionary["file"])
    assert dictionary["description"].notna().all()


@needs_pipeline
def test_saved_model_loads_and_predicts(modelling):
    model = load_model()
    metadata = json.loads((MODELS_DIR / "model_metadata.json").read_text())
    assert metadata["feature_names"] == FEATURES
    assert metadata["class_labels"] == ESCALATION_CLASSES
    proba = model.predict_proba(modelling[FEATURES].tail(5))
    assert proba.shape == (5, 3)
    # Reproducibility: saved model predictions match the exported test predictions.
    preds = pd.read_csv(POWERBI_DIR / "predictions.csv", parse_dates=["prediction_date"])
    exported = preds[preds["is_selected_model"] & (preds["period"] == "test")].set_index("prediction_date")
    rows = modelling.set_index("prediction_date").loc[exported.index]
    assert (model.predict(rows[FEATURES]) == exported["predicted_class"].to_numpy()).all()


@needs_pipeline
def test_rule_and_ml_outputs_are_separated():
    ml_only_columns = {"model_name", "predicted_class", "confidence", "probability", "shap_value", "importance"}
    for filename in RULE_FILES:
        df = pd.read_csv(POWERBI_DIR / filename)
        assert (df["component"] == "operational_rule_engine").all(), filename
        assert not ml_only_columns & set(df.columns), filename
    for filename in ML_FILES + ["scenario_summary.csv"]:
        df = pd.read_csv(POWERBI_DIR / filename)
        assert (df["component"] == "experimental_ml").all(), filename
        assert df["operational_status"].str.startswith("EXPERIMENTAL").all(), filename
    dictionary = pd.read_csv(POWERBI_DIR / "data_dictionary.csv")
    components = dictionary.drop_duplicates("file").set_index("file")["component"]
    assert set(components[RULE_FILES]) == {"operational_rule_engine"}
    assert set(components[ML_FILES]) == {"experimental_ml"}


@needs_pipeline
def test_rule_exports_have_consistent_types_and_keys():
    triggers = pd.read_csv(POWERBI_DIR / "rule_based_triggers.csv", parse_dates=["date"])
    operational = pd.read_csv(POWERBI_DIR / "operational_data.csv", parse_dates=["date"])
    assert triggers[["date", "hospital"]].equals(operational[["date", "hospital"]])
    assert not triggers.duplicated(["date", "hospital"]).any()
    assert set(triggers["rule_escalation_level"].dropna().astype(int)) <= {1, 2, 3}
    assert (operational["rule_escalation_level"] == triggers["rule_escalation_level"]).all()
    scenarios = pd.read_csv(POWERBI_DIR / "rule_scenario_results.csv")
    assert not scenarios.duplicated(["scenario_id", "date", "hospital"]).any()
    assert {"S0", "S1_02", "S2_02", "S3_02_02"} <= set(scenarios["scenario_id"])


@needs_pipeline
def test_ml_metadata_reports_governance_status():
    metadata = json.loads((MODELS_DIR / "model_metadata.json").read_text())
    gov = metadata["ml_governance"]
    assert gov["best_evaluated_candidate"] == metadata["selected_model"]
    assert isinstance(gov["predictive_skill_demonstrated"], bool)
    assert gov["approved_for_operational_use"] is False
    assert gov["predictive_skill_demonstrated"] == all(gov["skill_criteria"].values())
