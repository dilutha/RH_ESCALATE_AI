"""Explanations of the EXPERIMENTAL next-day ML model (permutation importance and SHAP).

These describe how the experimental model behaves. Because the model has not demonstrated predictive
skill, importances must not be read as established operational drivers of escalation. Explanations
of the primary occupancy rule are produced by src/rule_engine.py (rule_explanation).

SHAP is applied model-agnostically to the full pipeline's predict_proba on the original feature
space, so explanations refer to the engineered features rather than one-hot/scaled columns and the
same code works for every candidate model. SHAP values are additive contributions to a class
probability relative to the background expectation; they are neither probabilities nor causal effects.
"""
from __future__ import annotations

import logging

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import shap
from sklearn.inspection import permutation_importance

from src.config import ESCALATION_CLASSES, RANDOM_SEED
from src.feature_engineering import FEATURES

logger = logging.getLogger(__name__)


def global_permutation_importance(pipeline, X: pd.DataFrame, y: np.ndarray, n_repeats: int = 50) -> pd.DataFrame:
    """Permutation importance on held-out data for two scorers, in long format."""
    frames = []
    for scoring, label in (("neg_log_loss", "permutation_log_loss"), ("f1_macro", "permutation_f1_macro")):
        result = permutation_importance(
            pipeline, X, y, scoring=scoring, n_repeats=n_repeats, random_state=RANDOM_SEED, n_jobs=1
        )
        frame = pd.DataFrame({
            "feature": X.columns,
            "importance": result.importances_mean,
            "importance_std": result.importances_std,
            "method": label,
        })
        frame["rank"] = frame["importance"].rank(ascending=False, method="first").astype(int)
        frames.append(frame.sort_values("rank"))
    return pd.concat(frames, ignore_index=True)


def shap_explanation(pipeline, background: pd.DataFrame, X: pd.DataFrame, max_background: int = 60) -> shap.Explanation:
    """Compute SHAP values for each class probability; result shape (rows, features, classes)."""
    background = background[FEATURES].sample(min(max_background, len(background)), random_state=RANDOM_SEED)
    # Rolling features are NaN for the first days; the pipeline imputes them, the masker needs finite values.
    background = background.fillna(background.median(numeric_only=True))

    def predict_proba(values: np.ndarray) -> np.ndarray:
        return pipeline.predict_proba(pd.DataFrame(values, columns=FEATURES))

    explainer = shap.PermutationExplainer(predict_proba, shap.maskers.Independent(background.to_numpy()),
                                          seed=RANDOM_SEED)
    data = X[FEATURES].fillna(background.median(numeric_only=True))
    explanation = explainer(data.to_numpy(), max_evals=2 * len(FEATURES) + 1 + 200, silent=True)
    explanation.feature_names = FEATURES
    return explanation


def local_explanations_table(explanation: shap.Explanation, meta: pd.DataFrame, predicted: np.ndarray, top_n: int = 5) -> pd.DataFrame:
    """Long table of the SHAP contributions towards each row's predicted class.

    The class axis of the SHAP array follows pipeline.classes_ (== ESCALATION_CLASSES); the predicted
    class is mapped to its column index explicitly rather than assumed.
    """
    class_index = {c: i for i, c in enumerate(ESCALATION_CLASSES)}
    rows = []
    for r in range(explanation.values.shape[0]):
        cls = int(predicted[r])
        contrib = explanation.values[r, :, class_index[cls]]
        order = np.argsort(-np.abs(contrib))
        for rank, j in enumerate(order, start=1):
            rows.append({
                "prediction_date": meta["prediction_date"].iloc[r],
                "target_date": meta["target_date"].iloc[r],
                "hospital": meta["hospital"].iloc[r],
                "explained_class": cls,
                "base_value": float(explanation.base_values[r, class_index[cls]]),
                "feature": FEATURES[j],
                "feature_value": float(explanation.data[r, j]),
                "shap_value": float(contrib[j]),
                "direction": "raises probability" if contrib[j] > 0 else "lowers probability",
                "abs_rank": rank,
                "is_top_contributor": rank <= top_n,
            })
    return pd.DataFrame(rows)


def explanation_summaries(local: pd.DataFrame, n: int = 3) -> pd.DataFrame:
    """One-line text summary per prediction: strongest positive and negative contributors."""
    def summarise(group: pd.DataFrame) -> str:
        pos = group[group["shap_value"] > 0].nlargest(n, "shap_value")
        neg = group[group["shap_value"] < 0].nsmallest(n, "shap_value")
        fmt = lambda g: ", ".join(f"{f} ({v:+.3f})" for f, v in zip(g["feature"], g["shap_value"])) or "none"
        return f"Towards level {group['explained_class'].iloc[0]}: {fmt(pos)} | Against: {fmt(neg)}"

    return (
        local.groupby(["prediction_date", "hospital"], sort=False)
        .apply(summarise, include_groups=False)
        .rename("explanation_summary")
        .reset_index()
    )


def plot_feature_importance(importance: pd.DataFrame, path, top_n: int = 15) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 6))
    for ax, (method, group) in zip(axes, importance.groupby("method", sort=False)):
        top = group.nsmallest(top_n, "rank")
        ax.barh(top["feature"], top["importance"], xerr=top["importance_std"], color="#4c72b0", alpha=0.85)
        ax.axvline(0, color="grey", lw=1)
        ax.invert_yaxis()
        ax.set_title(method.replace("_", " "))
        ax.set_xlabel("Mean score decrease when permuted (test period)")
    fig.suptitle("EXPERIMENTAL ML - permutation importance (model behaviour, not operational causality)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_shap_summary(explanation: shap.Explanation, path) -> None:
    mean_abs = np.abs(explanation.values).mean(axis=0)
    frame = pd.DataFrame(mean_abs, index=FEATURES, columns=[f"Level {c}" for c in ESCALATION_CLASSES])
    frame = frame.loc[frame.sum(axis=1).sort_values(ascending=False).index[:15]]
    ax = frame.plot.barh(stacked=True, figsize=(9, 6), color=sns.color_palette("YlOrRd", len(ESCALATION_CLASSES)))
    ax.invert_yaxis()
    ax.set_xlabel("Mean |SHAP value| (contribution to class probability)")
    ax.set_title("EXPERIMENTAL ML - SHAP mean |contribution| by class (model behaviour only)")
    plt.tight_layout()
    plt.savefig(path, dpi=150)
    plt.close()


def plot_shap_beeswarm(explanation: shap.Explanation, class_label: int, path) -> None:
    idx = ESCALATION_CLASSES.index(class_label)
    shap.plots.beeswarm(explanation[:, :, idx], max_display=15, show=False)
    plt.title(f"SHAP values for P(level {class_label}) - held-out predictions")
    plt.tight_layout()
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()


def plot_local_waterfall(explanation: shap.Explanation, row: int, class_label: int, title: str, path) -> None:
    idx = ESCALATION_CLASSES.index(class_label)
    shap.plots.waterfall(explanation[row, :, idx], max_display=10, show=False)
    plt.title(title, fontsize=10)
    plt.tight_layout()
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close()
