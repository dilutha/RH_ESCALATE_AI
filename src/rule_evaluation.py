"""Operational evaluation of the occupancy-based escalation rule.

Because the recorded escalation levels are themselves a deterministic function of same-day
occupancy, retrospective agreement between the rule and the record is a consistency check, not an
independent validation of the rule as a decision policy. The evaluation therefore concentrates on
alert burden, threshold sensitivity and robustness to occupancy and capacity changes.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.config import ESCALATION_CLASSES, RULE_COMPONENT, THRESHOLD_SHIFTS_PP
from src.rule_engine import apply_rules, shift_rules
from src.scenario_simulator import apply_rule_scenario

LEVEL_COLOURS = {1: "#59a14f", 2: "#f28e2b", 3: "#e15759"}
AGREEMENT_NOTE = ("Consistency check only: recorded levels are a deterministic function of same-day occupancy, "
                  "so agreement does not independently validate the rule or show it improves outcomes.")


def _row(area, measure, value, unit="", variant="", level=None, note=""):
    return {"evaluation_area": area, "measure": measure, "variant": variant, "escalation_level": level,
            "value": float(value) if value is not None and not pd.isna(value) else np.nan, "unit": unit, "note": note}


def _runs(flags: pd.Series) -> list[int]:
    """Lengths of consecutive True runs (assumes consecutive daily records)."""
    groups = (flags != flags.shift()).cumsum()
    return flags.groupby(groups).agg(["first", "size"]).query("first")["size"].tolist()


def alert_burden(triggers: pd.DataFrame) -> list[dict]:
    t = triggers.sort_values("date")
    level = t["rule_escalation_level"].astype(float)
    high = level >= 3
    elevated = level >= 2
    n = len(t)
    weeks = n / 7
    runs = _runs(high)
    rows = [
        _row("alert_burden", "days_high_alert", high.sum(), "days"),
        _row("alert_burden", "pct_days_high_alert", high.mean() * 100, "%"),
        _row("alert_burden", "pct_days_elevated_or_high", elevated.mean() * 100, "%"),
        _row("alert_burden", "high_alerts_per_week", high.sum() / weeks, "alerts/week"),
        _row("alert_burden", "elevated_or_high_alerts_per_week", elevated.sum() / weeks, "alerts/week"),
        _row("alert_burden", "high_alert_episodes", len(runs), "episodes",
             note="An episode is a run of consecutive HIGH days; each onset would prompt a new management review."),
        _row("alert_burden", "mean_high_episode_length", np.mean(runs) if runs else 0, "days"),
        _row("alert_burden", "longest_high_episode", max(runs) if runs else 0, "days"),
        _row("alert_burden", "pct_days_level_changed_from_previous_day", (level.diff().iloc[1:] != 0).mean() * 100, "%",
             note="High day-to-day volatility: the same-day trigger changes level on most days."),
    ]
    month = t["date"].dt.strftime("%Y-%m")
    for m, pct in high.groupby(month).mean().items():
        rows.append(_row("alert_burden", "pct_days_high_alert_by_month", pct * 100, "%", variant=m))
    return rows


def threshold_sensitivity(operational: pd.DataFrame, rules: list[dict]) -> list[dict]:
    rows = []
    for shift in THRESHOLD_SHIFTS_PP:
        triggers = apply_rules(operational, shift_rules(rules, shift))
        variant = f"thresholds {shift:+d} pp"
        for level in ESCALATION_CLASSES:
            rows.append(_row("threshold_sensitivity", "pct_days_at_level",
                             (triggers["rule_escalation_level"] == level).mean() * 100, "%", variant, level))
        rows.append(_row("threshold_sensitivity", "high_alerts_per_week",
                         (triggers["rule_escalation_level"] >= 3).sum() / (len(triggers) / 7), "alerts/week", variant))
        rows.append(_row("threshold_sensitivity", "pct_agreement_with_recorded_level",
                         triggers["agrees_with_recorded_level"].mean() * 100, "%", variant,
                         note=AGREEMENT_NOTE if shift == 0 else ""))
    return rows


def occupancy_and_capacity_sensitivity(operational: pd.DataFrame, rules: list[dict], max_step: int = 10) -> list[dict]:
    rows = []
    for step in range(0, max_step + 1):
        for kind, kwargs in (("occupancy_increase", {"occupancy_increase_pp": step, "capacity_reduction_pct": 0}),
                             ("capacity_reduction", {"occupancy_increase_pp": 0, "capacity_reduction_pct": step})):
            triggers = apply_rules(apply_rule_scenario(operational, **kwargs), rules, allow_over_capacity=True)
            unit = "pp" if kind == "occupancy_increase" else "%"
            for level in ESCALATION_CLASSES:
                rows.append(_row(f"{kind}_sensitivity", "pct_days_at_level",
                                 (triggers["rule_escalation_level"] == level).mean() * 100, "%",
                                 f"{kind.split('_')[0]} {step:+d} {unit}" if kind == "occupancy_increase" else f"capacity -{step} %",
                                 level))
    return rows


def margins_and_capacity_transitions(triggers: pd.DataFrame) -> list[dict]:
    rows = []
    level = triggers["rule_escalation_level"].astype(float)
    for lvl in (1, 2):
        sub = triggers[level == lvl]
        rows += [
            _row("margin_to_next_level", "median_beds_to_next_level", sub[f"beds_to_level_{lvl + 1}"].median(), "beds", level=lvl),
            _row("margin_to_next_level", "pct_days_within_5_beds_of_next_level",
                 (sub[f"beds_to_level_{lvl + 1}"] <= 5).mean() * 100, "%", level=lvl),
            _row("margin_to_next_level", "median_margin_to_next_threshold_pp", sub["margin_to_next_threshold_pp"].median(), "pp", level=lvl),
        ]
    for target in (2, 3):
        sub = triggers[level < target][f"capacity_cut_beds_to_level_{target}"]
        open_ = triggers.loc[level < target, "beds_open"]
        for stat in ("min", "median", "max"):
            rows.append(_row("capacity_reduction_to_transition", f"{stat}_beds_closed_to_reach_level_{target}",
                             getattr(sub, stat)(), "beds", level=target,
                             note="Occupied beds held constant; computed over days below the target level."))
        rows.append(_row("capacity_reduction_to_transition", f"median_pct_capacity_cut_to_reach_level_{target}",
                         (sub / open_ * 100).median(), "%", level=target))
    return rows


def scenario_summary(rule_scenarios: pd.DataFrame) -> pd.DataFrame:
    g = rule_scenarios.groupby(["scenario_id", "scenario_group", "scenario_name", "occupancy_increase_pp",
                                "capacity_reduction_pct"], sort=False)
    summary = g.agg(
        n_days=("date", "count"),
        mean_original_occupancy=("original_occupancy", "mean"),
        mean_scenario_occupancy=("scenario_occupancy", "mean"),
        days_over_capacity=("capacity_shortfall_beds", lambda s: (s > 0).sum()),
        mean_capacity_shortfall_beds=("capacity_shortfall_beds", "mean"),
        **{f"pct_days_level_{l}": ("scenario_rule_escalation_level", lambda s, l=l: (s == l).mean() * 100)
           for l in ESCALATION_CLASSES},
        pct_days_escalated=("escalated", lambda s: s.mean() * 100),
        days_transition_1_to_2=("rule_transition", lambda s: (s == "1->2").sum()),
        days_transition_1_to_3=("rule_transition", lambda s: (s == "1->3").sum()),
        days_transition_2_to_3=("rule_transition", lambda s: (s == "2->3").sum()),
    ).reset_index()
    summary["component"] = RULE_COMPONENT
    return summary.round(4)


def evaluate_rule_engine(operational: pd.DataFrame, triggers: pd.DataFrame, rules: list[dict],
                         boundaries: pd.DataFrame, rule_scenarios: pd.DataFrame) -> pd.DataFrame:
    """Long-format operational evaluation (rule_evaluation_summary.csv)."""
    rows = []
    for level, n in operational["escalation_level"].value_counts().sort_index().items():
        rows.append(_row("historical_distribution", "days_recorded_at_level", n, "days", level=int(level)))
        rows.append(_row("historical_distribution", "pct_days_recorded_at_level", n / len(operational) * 100, "%", level=int(level)))
    for (rule_id, level), n in triggers.groupby(["rule_id", "rule_escalation_level"]).size().items():
        rows.append(_row("rule_triggers", "days_triggered", n, "days", variant=rule_id, level=int(level)))
    rows.append(_row("rule_triggers", "days_data_quality_review", (triggers["advisory_status"] == "DATA QUALITY REVIEW").sum(), "days"))
    rows.append(_row("comparison_with_recorded_rule", "pct_agreement_with_recorded_level",
                     triggers["agrees_with_recorded_level"].mean() * 100, "%", note=AGREEMENT_NOTE))
    rows.append(_row("comparison_with_recorded_rule", "days_disagreeing_with_recorded_level",
                     (~triggers["agrees_with_recorded_level"].fillna(False)).sum(), "days"))
    for b in boundaries.itertuples():
        rows.append(_row("boundary_uncertainty", "unidentified_interval_width_pp", b.uncertainty_interval_width_pp, "pp",
                         variant=b.transition,
                         note=f"Cut-point lies in ({b.highest_observed_lower_level_occupancy:.5f}, "
                              f"{b.lowest_observed_upper_level_occupancy:.5f}); no observations inside."))
    rows.append(_row("boundary_uncertainty", "days_in_uncertainty_zone", triggers["in_boundary_uncertainty_zone"].sum(), "days"))
    rows += alert_burden(triggers)
    rows += threshold_sensitivity(operational, rules)
    rows += occupancy_and_capacity_sensitivity(operational, rules)
    rows += margins_and_capacity_transitions(triggers)
    for r in scenario_summary(rule_scenarios).itertuples():
        for level in ESCALATION_CLASSES:
            rows.append(_row("scenario_summary", "pct_days_at_level", getattr(r, f"pct_days_level_{level}"), "%",
                             r.scenario_id, level))
        rows.append(_row("scenario_summary", "pct_days_escalated_vs_baseline", r.pct_days_escalated, "%", r.scenario_id))
    out = pd.DataFrame(rows)
    out["escalation_level"] = out["escalation_level"].astype("Int64")
    out["component"] = RULE_COMPONENT
    return out


def plot_threshold_sensitivity(evaluation: pd.DataFrame, path) -> None:
    sub = evaluation[(evaluation["evaluation_area"] == "threshold_sensitivity") & (evaluation["measure"] == "pct_days_at_level")]
    table = sub.pivot(index="variant", columns="escalation_level", values="value").reindex(
        [f"thresholds {s:+d} pp" for s in THRESHOLD_SHIFTS_PP])
    ax = table.plot.barh(stacked=True, figsize=(9, 4), color=[LEVEL_COLOURS[l] for l in table.columns])
    ax.set_xlabel("% of historical days")
    ax.set_ylabel("")
    ax.set_title("Rule threshold sensitivity: share of days per escalation level")
    ax.legend(title="Level", bbox_to_anchor=(1, 1))
    plt.tight_layout()
    plt.savefig(path, dpi=150)
    plt.close()


def plot_occupancy_capacity_sensitivity(evaluation: pd.DataFrame, path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 4), sharey=True)
    for ax, area, xlabel in zip(axes, ["occupancy_increase_sensitivity", "capacity_reduction_sensitivity"],
                                ["Occupancy increase (percentage points of capacity)", "Capacity reduction (% of beds open)"]):
        sub = evaluation[(evaluation["evaluation_area"] == area)]
        table = sub.pivot(index="variant", columns="escalation_level", values="value")
        steps = table.index.str.extract(r"([+-]?\d+)")[0].astype(int).abs().to_numpy()
        table = table.iloc[np.argsort(steps)]
        x = np.sort(steps)
        ax.stackplot(x, *[table[l] for l in ESCALATION_CLASSES], colors=[LEVEL_COLOURS[l] for l in ESCALATION_CLASSES],
                     labels=[f"Level {l}" for l in ESCALATION_CLASSES], alpha=0.9)
        ax.set_xlabel(xlabel)
        ax.set_xlim(0, x.max())
        ax.set_ylim(0, 100)
    axes[0].set_ylabel("% of historical days")
    axes[1].legend(loc="lower right")
    fig.suptitle("Rule sensitivity to occupancy and capacity changes (hypothetical stress test)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_rule_scenarios(summary: pd.DataFrame, path) -> None:
    table = summary.set_index("scenario_name")[[f"pct_days_level_{l}" for l in ESCALATION_CLASSES]]
    ax = table.plot.barh(stacked=True, figsize=(10, 5), color=[LEVEL_COLOURS[l] for l in ESCALATION_CLASSES])
    ax.invert_yaxis()
    ax.set_xlabel("% of historical days")
    ax.set_ylabel("")
    ax.legend([f"Level {l}" for l in ESCALATION_CLASSES], bbox_to_anchor=(1, 1))
    ax.set_title("Rule-based scenarios: escalation mix (hypothetical stress tests, not forecasts)")
    plt.tight_layout()
    plt.savefig(path, dpi=150)
    plt.close()
