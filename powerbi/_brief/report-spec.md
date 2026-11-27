# RH-ESCALATE AI – Power BI dashboard specification

An Explainable Machine Learning-Based Emergency Department Escalation Trigger Decision Support
System for Royal Hope Hospital (Coursework Option 1 – Escalation Trigger DSS).

Status: implemented as PBIP (PBIR report + TMDL semantic model) in `powerbi/RH_ESCALATE_AI/`.
The user's brief explicitly asked for implementation without stopping at a plan; this file
records the spec that was built.

## 1. Sources (read-only, produced by `python -m src.main`)

All files live in `data/powerbi/` and are located through the Power Query parameter
`ProjectRoot` (repository root, trailing backslash). Nothing in the source files is changed.

| Model table | Source | Grain | Component |
|---|---|---|---|
| Operational Daily | operational_data.csv | hospital × date (180) | shared operational |
| Rule Triggers | rule_based_triggers.csv | hospital × date (180) | PRIMARY rule engine |
| Rule Definitions | rule_thresholds.csv | rule_id (4) | PRIMARY rule engine |
| Rule Scenario Results | rule_scenario_results.csv | scenario × date (1,800) | PRIMARY rule engine (hypothetical) |
| Rule Evaluation | rule_evaluation_summary.csv | long format (175) | PRIMARY rule engine |
| ML Predictions | predictions.csv | prediction × model (275) | EXPERIMENTAL |
| ML Prediction Probabilities | prediction_probabilities.csv | prediction × model × class (825) | EXPERIMENTAL |
| ML Model Comparison | model_comparison.csv | model × dataset (10) | EXPERIMENTAL |
| ML Evaluation Metrics | evaluation_metrics.csv | long format (258) | EXPERIMENTAL |
| ML Confusion Matrix | confusion_matrix.csv | model × dataset × actual × predicted (90) | EXPERIMENTAL |
| ML Feature Importance | feature_importance.csv | feature × method (46) | EXPERIMENTAL |
| ML SHAP Explanations | local_explanations.csv | prediction × feature (644) | EXPERIMENTAL |
| ML Scenario Summary | scenario_summary.csv | scenario (10) | EXPERIMENTAL (model sensitivity) |
| ML Governance | models/model_metadata.json | 1 row | EXPERIMENTAL governance (permutation p-value, approval status) |

Not imported (documented, not needed by the six pages): `decisions.csv` (ML advisory output –
omitted so ML advisories can never be mistaken for operational alerts), `scenario_results.csv`
(day-level ML sensitivity; the summary is used instead), `data_dictionary.*`.

Verified types: `bed_occupancy_rate`, `occupancy_rate`, thresholds and probabilities are
proportions 0–1, so they use a `0.0%` format with no multiplication. Rule Evaluation `value` is
stored in the unit given by its `unit` column (%, days, beds, pp, alerts/week, episodes), so
percentages there are already 0–100 and are shown with a "%" suffix, not re-scaled.

## 2. Model design

- `Date` – DAX calculated table spanning the earliest operational date to the latest ML target
  date; marked as date table. Relationships (one-to-many, single direction) to
  Operational Daily[Date], Rule Triggers[Date] and Rule Scenario Results[Date].
- `Rule Definitions` 1→* `Rule Triggers` on Rule ID.
- `ML Models` (derived from model names present in the ML outputs) 1→* each ML table on
  Model Name. `ML Dataset` (validation/test, derived) 1→* Model Comparison, Evaluation Metrics,
  Confusion Matrix.
- ML tables are deliberately **not** related to `Date`: ML rows carry a prediction date (day t)
  and a target date (day t+1); joining either to the operational calendar would let operational
  date slicers silently mix forecast and reporting dates. Both dates stay as separate columns.
- `Rule Evaluation` and `ML Governance` are standalone lookup tables read by measures.
- All measures live in `_Measures`, grouped in display folders. Technical columns
  (component, operational_status text duplicates, sort keys, raw flags) are hidden.

## 3. Escalation logic

The dashboard never recomputes escalation levels. Levels, rule IDs, thresholds applied,
advisory status, recommendations, explanations, margins, data-quality status and boundary
uncertainty flags are read from `rule_based_triggers.csv`. The 92 % / 95 % reference lines are
read from `rule_thresholds.csv`. Colour mapping uses the rule engine's `advisory_status` text.

## 4. Pages (1280 × 720, shared header, page navigator, consistent grid)

1. **Executive Overview** – KPIs (average occupancy, reporting days, high days, elevated-or-high
   days, average attendances), latest-historical-record advisory panel, occupancy trend with
   92 %/95 % references, historical escalation distribution, weekly operational pressure, recent
   records table, date slicer. Labelled "historical record – not live status".
2. **Operational Analytics** – attendances / ambulance arrivals / admissions trend, beds open vs
   occupied, occupancy with 7-day mean, 4 h and 12 h waits, day-of-week comparison, date,
   hospital and month slicers.
3. **Escalation Trigger Centre** (primary DSS) – recommendation panel from rule outputs, rule
   definitions R0–R3, occupancy vs thresholds, weekly escalation mix, occupancy vs level scatter,
   daily rule log with boundary/data-quality indicators.
4. **Experimental AI & Explainability** – amber banner "EXPERIMENTAL – NOT APPROVED FOR
   OPERATIONAL DECISIONS", selected-model test metrics and permutation p-value from pipeline
   outputs, model comparison table, confusion matrix, per-class metrics, permutation importance,
   mean |SHAP| and top local contributors, skill assessment text.
5. **Scenario Simulation** – rule stress tests S0–S3: 100 % stacked level distribution, high-day
   change vs baseline, days exceeding capacity, scenario assumptions; small experimental ML
   sensitivity table, clearly separated.
6. **Evaluation & Robustness** – alert burden (per week, episodes, duration, volatility),
   high-alert share by month, threshold sensitivity, distance to next level, ML performance
   (experimental), limitations including the circularity of 100 % rule agreement.

## 5. Design system

Navy `#1F3A5F` header, white cards on light grey `#F3F5F8` canvas, Segoe UI. Routine green
`#2E7D32`, elevated amber `#F2A900`, high red `#C62828`, experimental warning orange
`#E07B00` on `#FFF4E5`. Titles 12 pt semibold navy, 16 px grid gutters.
