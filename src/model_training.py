"""Chronological splitting, candidate models and hyper-parameter tuning."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.config import CV_SPLITS, ESCALATION_CLASSES, RANDOM_SEED, SPLIT_FRACTIONS, TARGET_COLUMN
from src.feature_engineering import CATEGORICAL_FEATURES, FEATURES, NUMERIC_FEATURES

logger = logging.getLogger(__name__)

ML_MODELS = ["logistic_regression", "random_forest", "hist_gradient_boosting"]
BASELINES = ["persistence_baseline", "majority_class_reference"]
# Order used to break ties in favour of the more interpretable model.
INTERPRETABILITY_ORDER = ["logistic_regression", "random_forest", "hist_gradient_boosting"]


class PersistenceBaseline(ClassifierMixin, BaseEstimator):
    """Predicts tomorrow's escalation level as today's recorded level."""

    def __init__(self, level_column: str = "current_escalation_level"):
        self.level_column = level_column

    def fit(self, X, y):
        self.classes_ = np.array(ESCALATION_CLASSES)
        return self

    def predict(self, X):
        return X[self.level_column].to_numpy().astype(int)

    def predict_proba(self, X):
        pred = self.predict(X)
        return (pred[:, None] == self.classes_[None, :]).astype(float)


def chronological_split(frame: pd.DataFrame, fractions: dict[str, float] = SPLIT_FRACTIONS) -> dict:
    """Split rows by common calendar-date boundaries into train / validation / test.

    Boundaries are computed on unique prediction dates, so with several hospitals the same
    calendar day can never appear in two partitions.
    """
    dates = np.sort(frame["prediction_date"].unique())
    n = len(dates)
    n_train = int(round(n * fractions["train"]))
    n_val = int(round(n * fractions["validation"]))
    train_end, val_end = dates[n_train - 1], dates[n_train + n_val - 1]

    period = np.where(
        frame["prediction_date"] <= train_end, "train",
        np.where(frame["prediction_date"] <= val_end, "validation", "test"),
    )
    parts = {name: frame[period == name].copy() for name in ("train", "validation", "test")}
    ranges = {
        name: (str(part["prediction_date"].min().date()), str(part["prediction_date"].max().date()), len(part))
        for name, part in parts.items()
    }
    logger.info("Chronological split: %s", ranges)
    return {"parts": parts, "ranges": ranges, "period": pd.Series(period, index=frame.index)}


def expanding_window_splits(dates: pd.Series, n_splits: int = CV_SPLITS) -> list[tuple[np.ndarray, np.ndarray]]:
    """Expanding-window folds on unique calendar dates (each fold validates on the next block)."""
    unique = np.sort(dates.unique())
    blocks = np.array_split(unique, n_splits + 1)
    positions = np.arange(len(dates))
    folds = []
    for k in range(1, n_splits + 1):
        train_dates = np.concatenate(blocks[:k])
        folds.append((positions[dates.isin(train_dates).to_numpy()], positions[dates.isin(blocks[k]).to_numpy()]))
    return folds


def _preprocessor(scale: bool) -> ColumnTransformer:
    numeric_steps = [("impute", SimpleImputer(strategy="median"))]
    if scale:
        numeric_steps.append(("scale", StandardScaler()))
    return ColumnTransformer(
        [
            ("numeric", Pipeline(numeric_steps), NUMERIC_FEATURES),
            ("categorical", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL_FEATURES),
        ]
    )


def candidate_models() -> dict[str, tuple[Pipeline, dict]]:
    """Return each ML candidate pipeline with its (deliberately small) tuning grid."""
    return {
        "logistic_regression": (
            Pipeline([
                ("preprocess", _preprocessor(scale=True)),
                ("model", LogisticRegression(class_weight="balanced", max_iter=5000, random_state=RANDOM_SEED)),
            ]),
            {"model__C": [0.01, 0.1, 1.0]},
        ),
        "random_forest": (
            Pipeline([
                ("preprocess", _preprocessor(scale=False)),
                ("model", RandomForestClassifier(
                    n_estimators=300, class_weight="balanced_subsample", random_state=RANDOM_SEED, n_jobs=-1,
                )),
            ]),
            {"model__max_depth": [3, 6, None], "model__min_samples_leaf": [3, 8]},
        ),
        "hist_gradient_boosting": (
            Pipeline([
                ("preprocess", _preprocessor(scale=False)),
                ("model", HistGradientBoostingClassifier(
                    class_weight="balanced", max_iter=150, early_stopping=False, random_state=RANDOM_SEED,
                )),
            ]),
            {"model__learning_rate": [0.03, 0.1], "model__max_depth": [2, 3], "model__min_samples_leaf": [10]},
        ),
    }


def baseline_models() -> dict[str, BaseEstimator]:
    return {
        "persistence_baseline": PersistenceBaseline(),
        "majority_class_reference": DummyClassifier(strategy="most_frequent"),
    }


def split_xy(part: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    return part[FEATURES], part[TARGET_COLUMN].astype(int).to_numpy()


def tune_candidates(train: pd.DataFrame) -> dict[str, dict]:
    """Tune every ML candidate with expanding-window CV on the training period only."""
    X, y = split_xy(train)
    folds = expanding_window_splits(train["prediction_date"].reset_index(drop=True))
    results = {}
    for name, (pipeline, grid) in candidate_models().items():
        search = GridSearchCV(pipeline, grid, cv=folds, scoring="f1_macro", n_jobs=1, error_score="raise")
        search.fit(X, y)
        cv = search.cv_results_
        best = search.best_index_
        results[name] = {
            "estimator": search.best_estimator_,
            "params": search.best_params_,
            "cv_f1_macro_mean": float(cv["mean_test_score"][best]),
            "cv_f1_macro_std": float(cv["std_test_score"][best]),
        }
        logger.info("%s tuned: %s (CV macro-F1 %.3f +/- %.3f)", name, search.best_params_,
                    results[name]["cv_f1_macro_mean"], results[name]["cv_f1_macro_std"])
    for name, model in baseline_models().items():
        results[name] = {"estimator": clone(model).fit(X, y), "params": {}, "cv_f1_macro_mean": None, "cv_f1_macro_std": None}
    return results


def refit(estimator: BaseEstimator, frame: pd.DataFrame) -> BaseEstimator:
    """Refit a fresh copy of an estimator (same hyper-parameters) on the given frame."""
    X, y = split_xy(frame)
    return clone(estimator).fit(X, y)


def select_best_model(validation_metrics: pd.DataFrame) -> tuple[str, dict]:
    """Choose the ML model with the best validation macro-F1, ties broken by balanced accuracy
    and then interpretability. Baselines are compared but cannot be the deployed model."""
    ml = validation_metrics[validation_metrics["model_name"].isin(ML_MODELS)].copy()
    ml["interpretability_rank"] = ml["model_name"].map({m: i for i, m in enumerate(INTERPRETABILITY_ORDER)})
    ml = ml.sort_values(["f1_macro", "balanced_accuracy", "interpretability_rank"], ascending=[False, False, True])
    best = ml.iloc[0]
    baselines = validation_metrics[validation_metrics["model_name"].isin(BASELINES)]
    best_baseline = baselines.sort_values("f1_macro", ascending=False).iloc[0]
    margin = float(best["f1_macro"] - best_baseline["f1_macro"])
    info = {
        "selected_model": best["model_name"],
        "selection_metric": "validation macro-F1 (ties: balanced accuracy, interpretability)",
        "validation_f1_macro": float(best["f1_macro"]),
        "best_baseline": best_baseline["model_name"],
        "best_baseline_validation_f1_macro": float(best_baseline["f1_macro"]),
        "margin_over_best_baseline": margin,
        "beats_baselines_on_validation": margin > 0,
    }
    logger.info("Selected %s (validation macro-F1 %.3f; margin over best baseline %.3f)",
                best["model_name"], best["f1_macro"], margin)
    return best["model_name"], info
