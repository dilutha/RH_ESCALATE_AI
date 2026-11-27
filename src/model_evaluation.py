"""Evaluation metrics, tables and figures for candidate models."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
    precision_score,
    recall_score,
)

from src.config import ESCALATION_CLASSES, HIGH_ESCALATION_CLASS, ML_STATUS_LABEL, SKILL_P_VALUE

MODEL_LABELS = {
    "persistence_baseline": "Persistence baseline",
    "majority_class_reference": "Majority-class reference",
    "logistic_regression": "Logistic Regression",
    "random_forest": "Random Forest",
    "hist_gradient_boosting": "HistGradientBoosting",
}


def compute_metrics(y_true, y_pred) -> dict:
    """Overall metrics. Ordinal MAE is valid because levels are verified ordinal."""
    labels = ESCALATION_CLASSES
    high_true = np.asarray(y_true) == HIGH_ESCALATION_CLASS
    high_pred = np.asarray(y_pred) == HIGH_ESCALATION_CLASS
    n_neg = int((~high_true).sum())
    return {
        "n_observations": len(y_true),
        "accuracy": accuracy_score(y_true, y_pred),
        "balanced_accuracy": balanced_accuracy_score(y_true, y_pred),
        "precision_macro": precision_score(y_true, y_pred, labels=labels, average="macro", zero_division=0),
        "recall_macro": recall_score(y_true, y_pred, labels=labels, average="macro", zero_division=0),
        "f1_macro": f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0),
        "f1_weighted": f1_score(y_true, y_pred, labels=labels, average="weighted", zero_division=0),
        "ordinal_mae": float(np.mean(np.abs(np.asarray(y_true) - np.asarray(y_pred)))),
        "high_level_recall": recall_score(high_true, high_pred, zero_division=0),
        "high_level_precision": precision_score(high_true, high_pred, zero_division=0),
        "high_level_false_alert_rate": float((high_pred & ~high_true).sum() / n_neg) if n_neg else np.nan,
    }


def per_class_metrics(y_true, y_pred) -> pd.DataFrame:
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=ESCALATION_CLASSES, zero_division=0)
    return pd.DataFrame({"escalation_class": ESCALATION_CLASSES, "precision": p, "recall": r, "f1": f, "support": s})


def confusion_long(y_true, y_pred) -> pd.DataFrame:
    cm = confusion_matrix(y_true, y_pred, labels=ESCALATION_CLASSES)
    return pd.DataFrame(
        [(a, p, int(cm[i, j])) for i, a in enumerate(ESCALATION_CLASSES) for j, p in enumerate(ESCALATION_CLASSES)],
        columns=["actual_class", "predicted_class", "count"],
    )


def text_report(y_true, y_pred) -> str:
    return classification_report(y_true, y_pred, labels=ESCALATION_CLASSES, zero_division=0)


def evaluate_models(predictions: dict[str, tuple[np.ndarray, np.ndarray]], dataset: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Evaluate {model_name: (y_true, y_pred)} on one dataset; returns overall, per-class and confusion tables."""
    overall, per_class, confusion = [], [], []
    for name, (y_true, y_pred) in predictions.items():
        overall.append({"model_name": name, "dataset": dataset, **compute_metrics(y_true, y_pred)})
        per_class.append(per_class_metrics(y_true, y_pred).assign(model_name=name, dataset=dataset))
        confusion.append(confusion_long(y_true, y_pred).assign(model_name=name, dataset=dataset))
    return pd.DataFrame(overall), pd.concat(per_class, ignore_index=True), pd.concat(confusion, ignore_index=True)


def plot_confusion_matrices(confusion: pd.DataFrame, dataset: str, path) -> None:
    subset = confusion[confusion["dataset"] == dataset]
    models = list(dict.fromkeys(subset["model_name"]))
    fig, axes = plt.subplots(1, len(models), figsize=(3.6 * len(models), 3.6))
    for ax, name in zip(np.atleast_1d(axes), models):
        cm = subset[subset["model_name"] == name].pivot(index="actual_class", columns="predicted_class", values="count")
        sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", cbar=False, ax=ax)
        ax.set_title(MODEL_LABELS.get(name, name), fontsize=10)
        ax.set_xlabel("Predicted level")
        ax.set_ylabel("Actual level")
    fig.suptitle(f"EXPERIMENTAL next-day ML - confusion matrices, {dataset} period")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_model_comparison(metrics: pd.DataFrame, path) -> None:
    long = metrics.melt(id_vars=["model_name", "dataset"], value_vars=["f1_macro", "balanced_accuracy"], var_name="metric")
    long["model"] = long["model_name"].map(MODEL_LABELS)
    g = sns.catplot(data=long, x="model", y="value", hue="dataset", col="metric", kind="bar", height=4, aspect=1.4,
                    palette=["#4c72b0", "#dd8452"])
    for ax in g.axes.flat:
        ax.axhline(1 / len(ESCALATION_CLASSES), ls="--", color="grey", lw=1)
        ax.tick_params(axis="x", rotation=30)
        ax.set_xlabel("")
    g.set_titles("{col_name}")
    g.figure.suptitle("EXPERIMENTAL next-day ML - validation vs test (dashed = 1/3 chance level)", y=1.03)
    g.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(g.figure)


def plot_actual_vs_predicted(frame: pd.DataFrame, model_label: str, path) -> None:
    fig, ax = plt.subplots(figsize=(11, 3.8))
    ax.step(frame["target_date"], frame["actual_class"], where="mid", label="Actual", color="black", lw=1.5)
    ax.plot(frame["target_date"], frame["predicted_class"], "o", label=f"Predicted ({model_label})", color="#c44e52", alpha=0.8)
    ax.set_yticks(ESCALATION_CLASSES)
    ax.set_xlabel("Target date")
    ax.set_ylabel("Escalation level")
    ax.set_title("EXPERIMENTAL next-day ML - actual vs predicted (validation + test periods)")
    ax.legend(loc="upper left")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def assess_predictive_skill(overall: pd.DataFrame, selected: str, p_value: float, cv_scores: dict,
                            p_threshold: float = SKILL_P_VALUE) -> dict:
    """Governance assessment separating 'best evaluated candidate' from 'demonstrated skill'.

    Skill requires every criterion to hold. Operational approval is never granted from retrospective
    metrics alone: even a skilful model would need prospective validation and governance sign-off.
    """
    def best_baseline(dataset: str, metric: str) -> float:
        rows = overall[(overall["dataset"] == dataset) & overall["model_name"].isin(["persistence_baseline", "majority_class_reference"])]
        return float(rows[metric].max())

    def model_metric(dataset: str, metric: str) -> float:
        return float(overall[(overall["dataset"] == dataset) & (overall["model_name"] == selected)][metric].iloc[0])

    cv_best = max(cv_scores, key=cv_scores.get)
    criteria = {
        f"test_macro_f1_permutation_p_below_{p_threshold}": p_value < p_threshold,
        "validation_balanced_accuracy_above_best_baseline":
            model_metric("validation", "balanced_accuracy") > best_baseline("validation", "balanced_accuracy"),
        "test_balanced_accuracy_above_best_baseline":
            model_metric("test", "balanced_accuracy") > best_baseline("test", "balanced_accuracy"),
        "selection_consistent_between_cv_and_validation": cv_best == selected,
    }
    skill = all(criteria.values())
    return {
        "best_evaluated_candidate": selected,
        "skill_criteria": {k: bool(v) for k, v in criteria.items()},
        "test_permutation_p_value": p_value,
        "best_candidate_by_training_cv": cv_best,
        "predictive_skill_demonstrated": skill,
        "approved_for_operational_use": False,
        "operational_status": ML_STATUS_LABEL,
        "approval_rationale": (
            "Predictive skill not demonstrated: not all skill criteria were met on chronological validation/test data."
            if not skill else
            "Retrospective skill criteria met, but operational approval requires prospective validation and governance sign-off."
        ),
    }
