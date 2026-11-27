"""Exploratory analysis figures, shared by the pipeline and the EDA notebook."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from src.config import ESCALATION_CLASSES, FIGURES_DIR

LEVEL_PALETTE = {1: "#59a14f", 2: "#f28e2b", 3: "#e15759"}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _save(fig, name: str, out_dir: Path) -> Path:
    path = out_dir / name
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


def demand_timeseries(df, out_dir):
    fig, axes = plt.subplots(3, 1, figsize=(12, 8), sharex=True)
    for ax, col, label in zip(axes, ["attendances", "ambulance_arrivals", "admissions"],
                              ["ED attendances", "Ambulance arrivals", "Admissions"]):
        ax.plot(df["date"], df[col], color="#9aa9c4", lw=1, label="Daily")
        ax.plot(df["date"], df[col].rolling(7).mean(), color="#1f3b73", lw=2, label="7-day mean")
        ax.set_ylabel(label)
    axes[0].legend(loc="upper right")
    axes[0].set_title("Daily ED demand, Nov 2024 - Apr 2025")
    return _save(fig, "fig01_demand_timeseries.png", out_dir)


def occupancy_timeseries(df, cuts, out_dir):
    fig, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    ax = axes[0]
    ax.plot(df["date"], df["bed_occupancy_rate"], color="#bbbbbb", lw=1, zorder=1)
    for level in ESCALATION_CLASSES:
        s = df[df["escalation_level"] == level]
        ax.scatter(s["date"], s["bed_occupancy_rate"], color=LEVEL_PALETTE[level], s=18, label=f"Level {level}", zorder=2)
    for name, cut in cuts.items():
        ax.axhline(cut, ls="--", color="grey", lw=1)
        ax.text(df["date"].iloc[-1], cut, f" {cut:.3f}", va="center", fontsize=8)
    ax.set_ylabel("Bed occupancy rate")
    ax.set_title("Bed occupancy coloured by recorded escalation level (dashed: rule thresholds)")
    ax.legend(loc="upper right", ncol=3)
    axes[1].plot(df["date"], df["beds_open"], label="Beds open", color="#1f3b73")
    axes[1].plot(df["date"], df["beds_occupied"], label="Beds occupied", color="#e15759")
    axes[1].set_ylabel("Beds")
    axes[1].legend(loc="lower right")
    return _save(fig, "fig02_occupancy_escalation_timeseries.png", out_dir)


def escalation_distribution(df, out_dir):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    counts = df["escalation_level"].value_counts().sort_index()
    axes[0].bar(counts.index.astype(str), counts.values, color=[LEVEL_PALETTE[l] for l in counts.index])
    axes[0].set_xlabel("Escalation level")
    axes[0].set_ylabel("Days")
    axes[0].set_title("Escalation level frequency")
    monthly = pd.crosstab(df["date"].dt.to_period("M"), df["escalation_level"], normalize="index")
    monthly.plot.bar(stacked=True, ax=axes[1], color=[LEVEL_PALETTE[l] for l in monthly.columns], width=0.8)
    axes[1].set_ylabel("Share of days")
    axes[1].set_xlabel("Month")
    axes[1].set_title("Monthly escalation mix")
    axes[1].legend(title="Level", bbox_to_anchor=(1, 1))
    return _save(fig, "fig03_escalation_distribution.png", out_dir)


def escalation_by_weekday(df, out_dir):
    table = pd.crosstab(df["day_of_week"], df["escalation_level"], normalize="index")
    table.index = [DAY_NAMES[i] for i in table.index]
    fig, ax = plt.subplots(figsize=(8, 4))
    table.plot.bar(stacked=True, ax=ax, color=[LEVEL_PALETTE[l] for l in table.columns], width=0.75)
    ax.set_ylabel("Share of days")
    ax.set_xlabel("")
    ax.set_title("Escalation level mix by day of week")
    ax.legend(title="Level", bbox_to_anchor=(1, 1))
    ax.tick_params(axis="x", rotation=0)
    return _save(fig, "fig04_escalation_by_weekday.png", out_dir)


def occupancy_by_level(df, cuts, out_dir):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    sns.stripplot(data=df, x="escalation_level", y="bed_occupancy_rate", hue="escalation_level",
                  palette=LEVEL_PALETTE, legend=False, jitter=0.25, ax=ax)
    for cut in cuts.values():
        ax.axhline(cut, ls="--", color="grey", lw=1)
    ax.set_xlabel("Recorded escalation level (same day)")
    ax.set_ylabel("Bed occupancy rate")
    ax.set_title("Same-day occupancy fully separates escalation levels")
    return _save(fig, "fig05_occupancy_by_level.png", out_dir)


def waiting_by_level(df, out_dir):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, col, label in zip(axes, ["patients_waiting_over_4h", "patients_waiting_over_12h"], ["> 4 hours", "> 12 hours"]):
        sns.boxplot(data=df, x="escalation_level", y=col, hue="escalation_level", palette=LEVEL_PALETTE, legend=False, ax=ax)
        ax.set_xlabel("Recorded escalation level (same day)")
        ax.set_ylabel(f"Patients waiting {label}")
        ax.set_title(f"Patients waiting {label} by escalation level")
    return _save(fig, "fig06_waiting_by_level.png", out_dir)


def demand_vs_capacity(df, out_dir):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), sharey=True)
    for ax, col, label in zip(axes, ["attendances", "admissions"], ["ED attendances", "Admissions"]):
        sns.scatterplot(data=df, x=col, y="bed_occupancy_rate", hue="escalation_level", palette=LEVEL_PALETTE, ax=ax, s=30)
        r = df[col].corr(df["bed_occupancy_rate"])
        ax.set_title(f"{label} vs occupancy (r = {r:.2f})")
        ax.set_xlabel(label)
        ax.set_ylabel("Bed occupancy rate")
        ax.legend(title="Level")
    return _save(fig, "fig07_demand_vs_capacity.png", out_dir)


def correlation_heatmap(df, out_dir):
    cols = ["attendances", "ambulance_arrivals", "admissions", "beds_occupied", "bed_occupancy_rate",
            "patients_waiting_over_4h", "patients_waiting_over_12h", "weekend", "escalation_level"]
    frame = df[cols].copy()
    frame["next_day_escalation"] = df["escalation_level"].shift(-1)
    corr = frame.corr()[["escalation_level", "next_day_escalation"]].drop(["escalation_level", "next_day_escalation"])
    fig, ax = plt.subplots(figsize=(6, 5))
    sns.heatmap(corr, annot=True, fmt=".2f", cmap="RdBu_r", center=0, vmin=-1, vmax=1, ax=ax)
    ax.set_xticklabels(["Same-day level", "Next-day level"])
    ax.set_title("Correlation of today's indicators with\nsame-day vs next-day escalation")
    return _save(fig, "fig08_same_vs_next_day_correlation.png", out_dir)


def persistence_diagnostics(df, out_dir):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    trans = pd.crosstab(df["escalation_level"], df["escalation_level"].shift(-1), normalize="index")
    sns.heatmap(trans, annot=True, fmt=".2f", cmap="Blues", ax=axes[0], cbar=False)
    axes[0].set_xlabel("Tomorrow's level")
    axes[0].set_ylabel("Today's level")
    axes[0].set_title("Escalation transition probabilities")
    cols = ["attendances", "ambulance_arrivals", "admissions", "bed_occupancy_rate",
            "patients_waiting_over_4h", "patients_waiting_over_12h", "escalation_level"]
    ac = pd.Series({c: df[c].autocorr(1) for c in cols})
    band = 1.96 / np.sqrt(len(df))
    axes[1].barh(ac.index, ac.values, color="#4c72b0")
    axes[1].axvspan(-band, band, color="grey", alpha=0.2, label="95% noise band")
    axes[1].set_xlim(-0.5, 0.5)
    axes[1].set_xlabel("Lag-1 autocorrelation")
    axes[1].set_title("Day-to-day persistence of each indicator")
    axes[1].legend(loc="lower right")
    return _save(fig, "fig09_persistence_diagnostics.png", out_dir)


def generate_eda_figures(df: pd.DataFrame, cuts: dict, out_dir: Path = FIGURES_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", context="notebook")
    return [
        demand_timeseries(df, out_dir),
        occupancy_timeseries(df, cuts, out_dir),
        escalation_distribution(df, out_dir),
        escalation_by_weekday(df, out_dir),
        occupancy_by_level(df, cuts, out_dir),
        waiting_by_level(df, out_dir),
        demand_vs_capacity(df, out_dir),
        correlation_heatmap(df, out_dir),
        persistence_diagnostics(df, out_dir),
    ]
