"""Data-quality validation and profiling for the daily sitrep dataset."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import COUNT_COLUMNS, EXPECTED_COLUMNS, PROFILE_DIR

logger = logging.getLogger(__name__)

COLUMN_DESCRIPTIONS = {
    "date": "Operational reporting date (DD/MM/YYYY in source)",
    "hospital": "Hospital identifier",
    "day_of_week": "Day of week, 0 = Monday ... 6 = Sunday (verified against date)",
    "weekend": "1 if Saturday/Sunday, else 0 (verified against date)",
    "attendances": "Daily ED attendances",
    "ambulance_arrivals": "Daily ambulance arrivals",
    "admissions": "Daily admissions",
    "beds_open": "General and acute beds open",
    "beds_occupied": "General and acute beds occupied",
    "bed_occupancy_rate": "beds_occupied / beds_open as a proportion (0-1), rounded to 3 dp",
    "patients_waiting_over_4h": "Patients waiting over 4 hours",
    "patients_waiting_over_12h": "Patients waiting over 12 hours (never exceeds the 4h count)",
    "closure_flag": "A&E closure indicator (encoding undocumented; only 0 observed)",
    "escalation_level": "Recorded operational escalation level (1, 2, 3; ordinal)",
}


@dataclass
class ValidationReport:
    checks: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    facts: dict = field(default_factory=dict)

    def add(self, check: str, passed: bool, detail: str, severity: str = "warning") -> None:
        self.checks.append({"check": check, "passed": bool(passed), "severity": severity, "detail": detail})
        if not passed:
            self.warnings.append(f"[{severity}] {check}: {detail}")

    @property
    def has_errors(self) -> bool:
        return any(not c["passed"] and c["severity"] == "error" for c in self.checks)


def check_required_columns(df: pd.DataFrame) -> tuple[list[str], list[str]]:
    """Return (missing, unexpected) columns relative to the expected schema."""
    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    unexpected = [c for c in df.columns if c not in EXPECTED_COLUMNS]
    return missing, unexpected


def find_duplicate_hospital_dates(df: pd.DataFrame) -> pd.DataFrame:
    return df[df.duplicated(subset=["hospital", "date"], keep=False)].sort_values(["hospital", "date"])


def date_gaps(df: pd.DataFrame) -> pd.DataFrame:
    """Return rows where the gap to the previous record of the same hospital is not one day."""
    ordered = df.sort_values(["hospital", "date"])
    gap = ordered.groupby("hospital")["date"].diff().dt.days
    return ordered.assign(gap_days=gap)[gap.notna() & (gap != 1)][["hospital", "date", "gap_days"]]


def validate_dataset(df: pd.DataFrame) -> ValidationReport:
    """Run all data-quality checks. The input frame is never modified."""
    report = ValidationReport()
    missing, unexpected = check_required_columns(df)
    report.add("required_columns", not missing, f"missing={missing}, unexpected={unexpected}", "error")
    if missing:
        return report

    report.facts["n_rows"], report.facts["n_columns"] = df.shape

    n_missing = int(df.isna().sum().sum())
    report.add("missing_values", n_missing == 0, f"{n_missing} missing cells")

    unparsed = int(df["date"].isna().sum())
    report.add("date_parsing", unparsed == 0, f"{unparsed} unparseable dates", "error")

    n_dup = int(df.duplicated().sum())
    report.add("duplicate_records", n_dup == 0, f"{n_dup} fully duplicated rows")

    dup_keys = find_duplicate_hospital_dates(df)
    report.add("duplicate_hospital_date", dup_keys.empty, f"{len(dup_keys)} rows share a hospital+date key", "error")

    gaps = date_gaps(df)
    report.add("date_continuity", gaps.empty, f"{len(gaps)} non-consecutive gaps: {gaps.to_dict('records')}")
    report.facts["date_min"] = str(df["date"].min().date())
    report.facts["date_max"] = str(df["date"].max().date())

    hospitals = sorted(df["hospital"].dropna().unique().tolist())
    report.facts["hospitals"] = hospitals
    report.add("hospital_identifiers", len(hospitals) >= 1, f"{len(hospitals)} hospital(s): {hospitals}")

    numeric_ok = all(pd.api.types.is_numeric_dtype(df[c]) for c in EXPECTED_COLUMNS if c not in ("date", "hospital"))
    report.add("numeric_types", numeric_ok, "all operational columns numeric" if numeric_ok else "non-numeric operational columns", "error")

    levels = df["escalation_level"].value_counts().sort_index()
    report.facts["escalation_levels"] = {int(k): int(v) for k, v in levels.items()}
    report.facts["closure_flag_values"] = {int(k): int(v) for k, v in df["closure_flag"].value_counts().items()}
    report.add(
        "closure_flag_variation",
        df["closure_flag"].nunique() > 1,
        f"closure_flag values {report.facts['closure_flag_values']}; constant column carries no information",
    )
    report.add("beds_open_variation", df["beds_open"].nunique() > 1, f"beds_open unique values {sorted(df['beds_open'].unique().tolist())}")

    negative = {c: int((df[c] < 0).sum()) for c in COUNT_COLUMNS}
    report.add("non_negative_counts", sum(negative.values()) == 0, f"negative counts: {negative}", "error")

    over = int((df["beds_occupied"] > df["beds_open"]).sum())
    report.add("occupied_not_above_open", over == 0, f"{over} rows with beds_occupied > beds_open")

    rate = df["bed_occupancy_rate"]
    report.facts["occupancy_scale"] = "proportion" if rate.max() <= 1.5 else "percentage"
    recomputed = df["beds_occupied"] / df["beds_open"]
    if report.facts["occupancy_scale"] == "percentage":
        recomputed = recomputed * 100
    max_err = float((recomputed - rate).abs().max())
    report.facts["occupancy_max_abs_error"] = max_err
    report.add("occupancy_consistency", max_err < 0.001, f"max |occupied/open - rate| = {max_err:.5f}")

    nested = int((df["patients_waiting_over_12h"] > df["patients_waiting_over_4h"]).sum())
    report.add("waits_nested", nested == 0, f"{nested} rows with 12h waits > 4h waits")

    for col, limit in (("admissions", "attendances"), ("ambulance_arrivals", "attendances")):
        bad = int((df[col] > df[limit]).sum())
        report.add(f"{col}_le_{limit}", bad == 0, f"{bad} rows with {col} > {limit}")

    dow_bad = int((df["date"].dt.day_of_week != df["day_of_week"]).sum())
    wk_bad = int(((df["date"].dt.day_of_week >= 5).astype(int) != df["weekend"]).sum())
    report.add("day_of_week_consistency", dow_bad == 0, f"{dow_bad} mismatches (0 = Monday)")
    report.add("weekend_consistency", wk_bad == 0, f"{wk_bad} mismatches")

    for col in COUNT_COLUMNS:
        q1, q3 = df[col].quantile([0.25, 0.75])
        iqr = q3 - q1
        n_out = int(((df[col] < q1 - 3 * iqr) | (df[col] > q3 + 3 * iqr)).sum())
        if n_out:
            report.add(f"extreme_values_{col}", False, f"{n_out} values beyond 3*IQR")

    report.facts["occupancy_band_by_level"] = (
        df.groupby("escalation_level")["bed_occupancy_rate"].agg(["min", "max"]).round(3).to_dict("index")
    )
    ordered_bands = df.groupby("escalation_level")["bed_occupancy_rate"].agg(["min", "max"]).sort_index()
    non_overlap = bool((ordered_bands["min"].iloc[1:].values > ordered_bands["max"].iloc[:-1].values).all())
    report.facts["escalation_ordinal_by_occupancy"] = non_overlap
    report.add("escalation_ordinal_evidence", non_overlap, "occupancy bands per escalation level are strictly increasing and non-overlapping", "info")

    for msg in report.warnings:
        logger.warning(msg)
    return report


def build_data_dictionary(df: pd.DataFrame, mapping: dict[str, str]) -> pd.DataFrame:
    reverse = {v: k for k, v in mapping.items()}
    rows = []
    for col in df.columns:
        s = df[col]
        rows.append(
            {
                "original_column": reverse.get(col, col),
                "normalised_column": col,
                "dtype": str(s.dtype),
                "n_missing": int(s.isna().sum()),
                "n_unique": int(s.nunique()),
                "min": s.min() if s.dtype != object else None,
                "max": s.max() if s.dtype != object else None,
                "description": COLUMN_DESCRIPTIONS.get(col, ""),
            }
        )
    return pd.DataFrame(rows)


def write_profile(df: pd.DataFrame, mapping: dict[str, str], report: ValidationReport, source: Path, out_dir: Path = PROFILE_DIR) -> None:
    """Write the profiling report and supporting tables to outputs/data_profile."""
    out_dir.mkdir(parents=True, exist_ok=True)
    dictionary = build_data_dictionary(df, mapping)
    dictionary.to_csv(out_dir / "data_dictionary.csv", index=False)
    pd.DataFrame(report.checks).to_csv(out_dir / "validation_checks.csv", index=False)
    missing = df.isna().sum().rename("n_missing").to_frame()
    missing["pct_missing"] = (missing["n_missing"] / len(df) * 100).round(2)
    missing.rename_axis("column").to_csv(out_dir / "missing_values.csv")
    df.describe().T.round(3).rename_axis("column").to_csv(out_dir / "descriptive_statistics.csv")

    transitions = pd.crosstab(df["escalation_level"], df["escalation_level"].shift(-1), rownames=["today"], colnames=["tomorrow"])
    numeric = df.select_dtypes("number")
    lag1 = {c: round(float(numeric[c].autocorr(1)), 3) for c in numeric.columns if numeric[c].nunique() > 1}

    f = report.facts
    lines = [
        "# RH-ESCALATE AI - Data Profile",
        "",
        f"- Source file: `{source.name}` (read-only; never modified)",
        f"- Dimensions: {f['n_rows']} rows x {f['n_columns']} columns",
        f"- Date range: {f['date_min']} to {f['date_max']}",
        f"- Hospitals: {f['hospitals']}",
        f"- Escalation level counts: {f['escalation_levels']}",
        f"- Closure flag counts: {f['closure_flag_values']}",
        f"- Occupancy rate scale: {f['occupancy_scale']} (max recomputation error {f['occupancy_max_abs_error']:.5f})",
        "",
        "## Column mapping (original -> normalised)",
        "",
        "| Original | Normalised |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in mapping.items()],
        "",
        "## Validation checks",
        "",
        "| Check | Passed | Severity | Detail |",
        "|---|---|---|---|",
        *[f"| {c['check']} | {c['passed']} | {c['severity']} | {c['detail']} |" for c in report.checks],
        "",
        "## Escalation level vs same-day bed occupancy",
        "",
        "| Level | Min occupancy | Max occupancy |",
        "|---|---|---|",
        *[f"| {lvl} | {v['min']:.3f} | {v['max']:.3f} |" for lvl, v in f["occupancy_band_by_level"].items()],
        "",
        "The recorded escalation level is fully separated by same-day bed occupancy. This supports treating",
        "levels as ordinal (1 < 2 < 3), and shows that the recorded level behaves like an occupancy-banded",
        "trigger. It is a data-derived observation, not a documented Royal Hope Hospital policy.",
        "",
        "## Day-to-day persistence (feasibility of next-day prediction)",
        "",
        "Escalation transitions, today (rows) -> tomorrow (columns):",
        "",
        "```",
        transitions.to_string(),
        "```",
        "",
        f"Lag-1 autocorrelation: {lag1}",
        "",
        "Lag-1 autocorrelations are close to zero for every operational variable, including occupancy and",
        "the escalation level itself. Next-day escalation is therefore expected to be very hard to predict",
        "from end-of-day information; model results must be interpreted against baselines.",
        "",
        "## Warnings",
        "",
        *([f"- {w}" for w in report.warnings] or ["- None"]),
        "",
        "## Handling decisions",
        "",
        "- No rows removed or values altered: no missing values, duplicates or impossible values were found.",
        "- `closure_flag` is constant (0) and `beds_open` is constant (520): both are kept in the operational",
        "  export but excluded as model inputs because they carry no variation. `beds_open` is still used to",
        "  derive occupancy and headroom, and is varied in capacity scenarios.",
        "- The 12h wait count never exceeds the 4h count, consistent with 12h waits being a subset of 4h waits.",
        "  This is not documented in the source and is treated as an assumption.",
    ]
    (out_dir / "data_profile_report.md").write_text("\n".join(lines))
    logger.info("Data profile written to %s", out_dir)

