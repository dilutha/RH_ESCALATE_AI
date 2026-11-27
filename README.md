# RH-ESCALATE AI

**A hybrid rule-based and explainable machine learning decision support system for Emergency Department escalation at Royal Hope Hospital.**

7BUIS033W Applied AI and Industrial Decision Support Systems, University of Westminster. Coursework Option 1: Escalation Trigger DSS.

This repository contains the Python stage of the system: data validation, the occupancy-based escalation rule engine, the experimental next-day ML forecaster, explainability, scenario simulation and Power BI-ready exports. The Power BI dashboard will be developed separately.

## 1. Architecture

```
                 Royal Hope daily sitrep (data/raw, read-only)
                                   │
                    validation + data profile (src/data_validation.py)
                                   │
          ┌────────────────────────┴─────────────────────────┐
          ▼                                                  ▼
 PRIMARY DSS - operational                       EXPERIMENTAL - non-operational
 Occupancy rule engine                           Next-day ML forecaster
 src/rule_engine.py                              src/model_training.py, model_evaluation.py
  • configurable thresholds                       • persistence, LR, RF, HGB
  • data-quality safeguards                       • chronological validation (preserved results)
  • exact rule explanations                       • SHAP + permutation importance
  • rule scenarios S0–S3                          • ML scenarios (model behaviour only)
  • operational evaluation                        • governance: skill not demonstrated,
    (src/rule_evaluation.py)                        not approved for operational use
          │                                                  │
          └───────────────► data/powerbi/ ◄──────────────────┘
               rule_*.csv  (component = operational_rule_engine)
               ML files    (component = experimental_ml, operational_status = EXPERIMENTAL …)
```

Only the rule engine produces operational advisories. The ML forecaster is kept as an evaluated experimental component. Its outputs are labelled as non-operational in every exported record and in the model metadata.

## 2. Why the architecture changed

The original design made next-day ML prediction the source of recommendations. The data does not support that design:

| Evidence | Result |
|---|---|
| Recorded escalation vs same-day occupancy | Matches on 100% of days. The level is a deterministic function of same-day occupancy. |
| Day-to-day persistence | Lag-1 autocorrelation is about 0 for occupancy (−0.001), escalation (−0.03) and every other indicator. |
| Best next-day model (Random Forest), 27-day test | Accuracy 0.48, balanced accuracy 0.40, macro-F1 0.33. |
| Label-permutation test, test macro-F1 | p ≈ 0.23, so not distinguishable from chance. |
| Model selection stability | Training-period CV picks HistGradientBoosting; the validation period picks Random Forest. |
| Validation balanced accuracy | 0.31, below the majority-class reference (0.33). |

**Why next-day prediction failed.** Escalation is decided by today's occupancy, and occupancy carries no memory from one day to the next. End-of-day information therefore says almost nothing about tomorrow's level. The 27-day test window also gives the evaluation little statistical power. The results are kept exactly as produced and are not re-tuned. The test-period results are a single, pre-registered evaluation.

**Why the rule became primary.** The occupancy relationship is exact, transparent and auditable. A rule can be explained completely for every individual decision and checked against inputs. A same-day ML classifier is deliberately *not* used, because it would only reproduce the label from the variable that defines it.

## 3. Primary DSS: occupancy-based escalation rule

### Verified historical relationship

Occupancy is `beds_occupied / beds_open` (beds open = 520 on every day). Checking every occupied-bed count against the recorded level shows:

- the level never decreases as occupied beds increase;
- no bed count appears at two levels;
- each pair of adjacent levels has exactly one transition.

| Transition | Highest lower-level observation | Lowest upper-level observation | Unobserved interval |
|---|---|---|---|
| 1 → 2 | 478 beds = 0.91923 (L1) | 479 beds = 0.92115 (L2) | 0.19 pp |
| 2 → 3 | 494 beds = **0.95000 (L2)** | 495 beds = 0.95192 (L3) | 0.19 pp |

### Rule definition (`src/config.py → ESCALATION_RULES`)

| Rule | Condition | Level | Advisory | Recommendation (proposed DSS guidance) |
|---|---|---|---|---|
| R1_ROUTINE | occupancy ≤ 0.92 | 1 | ROUTINE | Continue routine monitoring of occupancy and ED flow |
| R2_ELEVATED | 0.92 < occupancy ≤ 0.95 | 2 | ELEVATED | Review demand and bed capacity; prioritise discharges and flow |
| R3_HIGH | occupancy > 0.95 | 3 | HIGH | Request management escalation review; confirm capacity plans |
| R0_DATA_QUALITY | critical inputs missing/invalid | – | DATA QUALITY REVIEW | No automated classification; verify data and assess manually |

How the thresholds were set:
- **Choice of values.** The thresholds are the simplest round values inside the unobserved intervals.
- **The 0.95 boundary.** Its inclusive upper bound is identified by the data, because 494/520 = 0.95 exactly was recorded as Level 2.
- **The 0.92 boundary.** Here the inequality direction cannot be identified (no integer bed count gives exactly 0.92). The same convention is used and stated as an assumption.
- **Uncertainty zones.** Gaps are not filled silently. An occupancy that falls inside an unobserved interval is still classified but flagged `in_boundary_uncertainty_zone`. No historical day falls in these zones.
- **Comparison precision.** Rules compare *unrounded* occupancy, so that a scenario value such as 0.9504 is not rounded down into Level 2.

Each trigger record contains:
- the occupancy and its source, and the rule, threshold and advisory applied;
- the margins to both thresholds;
- the occupied beds needed to reach the next level, and the bed closures that would move the day to Level 2 or 3;
- 4h/12h waits as historical percentiles (context only; waits do not change the level);
- a plain-language explanation, e.g. *"Occupancy 0.9692 (504/520 beds) satisfies occupancy > 0.950 → Level 3 (R3_HIGH); +1.92 pp above the 0.950 threshold."*

**Input safeguards.** The following inputs give `DATA QUALITY REVIEW` and never a low-risk level:
- missing bed counts (unless a valid reported rate is available, which gives a WARNING);
- beds open ≤ 0, or negative occupied beds;
- occupied beds above beds open;
- occupancy outside [0, 1].

A reported rate that disagrees with the bed counts produces a WARNING, and the bed counts are used.

## 4. Operational evaluation (`rule_evaluation_summary.csv`, notebook 08)

| Question | Finding (180 historical days) |
|---|---|
| Days per recorded level | L1 86 (47.8%), L2 49 (27.2%), L3 45 (25.0%) |
| Rule triggers | R1 86, R2 49, R3 45, data-quality reviews 0 |
| Management alert burden | HIGH on 25% of days (1.75/week); ELEVATED-or-HIGH on 52% (3.66/week) |
| Alert pattern | 36 HIGH episodes, mean 1.25 days, longest 3; the level changes on 63% of days |
| Threshold changes ±1 pp | HIGH alerts 1.05–2.33/week (Level-3 share 15%–33%) |
| Threshold changes ±2 pp | HIGH alerts 0.39–3.03/week (Level-3 share 6%–43%) |
| Sensitivity to occupancy | Level-3 share 25% → 42% (+2 pp) → 74% (+5 pp) → 100% (≥ +8 pp) |
| Distance to next level | Median 11.5 beds (L1 → L2), 10 beds (L2 → L3); about 23% of days are within 5 beds |
| Capacity cut causing a transition | To reach L3: median 22 beds (4.2% of capacity), minimum 1, maximum 38 |
| Agreement with recorded rule | 100% (see limitation below) |

**Why retrospective agreement does not validate the policy.** The recorded levels are themselves a deterministic function of same-day occupancy, and the thresholds were chosen to be consistent with them. 100% agreement is therefore guaranteed by construction and is circular. The dataset contains no independent outcomes (such as harm, 12-hour breaches or handover delays following escalation) and no record of the actions taken at each level. So the effectiveness of escalating at these thresholds cannot be assessed, and no causal claim about operational improvement can be made.

The defensible claims are narrower:
- the rule is transparent, reproducible and consistent with recorded practice;
- it is safe against invalid inputs;
- its alert burden and sensitivity are quantified.

## 5. Scenario simulation

### Primary: rule-based stress tests (`rule_scenario_results.csv`)

| ID | Change | L1 / L2 / L3 % of days | Days over capacity |
|---|---|---|---|
| S0 | Historical baseline | 47.8 / 27.2 / 25.0 | 0 |
| S1_02 / S1_05 / S1_10 | Occupied beds +2 / +5 / +10 pp of capacity | 26.1/32.2/41.7 · 0/26.1/73.9 · 0/0/100 | 0 · 45 · 133 |
| S2_02 / S2_05 / S2_10 | Beds open −2 / −5 / −10 %, occupied held constant | 27.2/31.1/41.7 · 0/27.2/72.8 · 0/0/100 | 0 · 45 · 133 |
| S3_02_02 / S3_05_05 / S3_10_10 | Combined | 2.8/35.6/61.7 · 0/0/100 · 0/0/100 | 23 · 133 · 180 |

How the stress tests work:
- **Recalculation.** Occupancy is recalculated from the scenario bed counts.
- **Over capacity.** Values above 1.0 are kept and reported as `capacity_shortfall_beds`, because a bed requirement above capacity is the point of the stress test.
- **Per-day detail.** Each day records original and scenario beds, occupancy, the original recorded level, the scenario rule level, the transition (e.g. `1->3`) and the advisory.

A +k pp occupancy rise and a k% capacity cut have almost identical effects at 92–95% occupancy, which is arithmetically expected. These are hypothetical tests of how the *rule* responds. They are not forecasts and not estimates of causal impact.

### Experimental: ML scenarios (`scenario_results.csv`)

The original demand-surge, capacity and combined ML scenarios are retained and labelled `experimental_ml`. The model *lowers* P(Level 3) under demand surges and barely reacts to capacity loss. This is counterintuitive, consistent with a model that has fitted noise, and must not be used as evidence for recommendations. Demand surges are also not calibrated occupancy forecasts, because same-day attendances and occupancy are only weakly related (r = 0.13).

## 6. Experimental ML forecasting component

How the forecaster is built:
- **Target.** Y(t+1) = f(X(t)). Targets are created only when the next record is the same hospital and exactly one calendar day later.
- **Features.** 22 numeric features plus 1 categorical, all leakage-safe: same-day indicators, trailing calendar-window means, 1-day changes, and the target day of week.
- **Split.** Chronological on common dates. Train 01/11/2024–05/03/2025 (125 days), validation 06/03–01/04/2025 (27), test 02/04–28/04/2025 (27).
- **Models.**
  - persistence baseline;
  - majority-class reference;
  - Logistic Regression, Random Forest and HistGradientBoosting, each a full sklearn pipeline with class weighting and expanding-window CV tuning.
- **Selection and testing.** Models are selected on validation macro-F1, refit on train+validation, and evaluated once on the test period.
- **Governance (`models/model_metadata.json → ml_governance`).**
  - Best evaluated candidate: Random Forest.
  - Skill criteria: permutation p < 0.05, beating both baselines on balanced accuracy in validation and in test, and consistent selection between CV and validation. Only one of the four is met (test balanced accuracy).
  - `predictive_skill_demonstrated = false`; `approved_for_operational_use = false`. Approval would require demonstrated skill plus prospective validation and governance sign-off.
  - Every ML export row carries `component = experimental_ml` and `operational_status = EXPERIMENTAL - NOT APPROVED FOR OPERATIONAL DECISIONS`.

## 7. Explainability

1. **Rule explainability (primary).** This is exact and complete. Each classification names the occupancy value, the bed counts, the rule and the threshold that produced it, and how far the day is from the next threshold.
2. **ML explainability (experimental).** It covers:
   - permutation importance on the test period, using log-loss and macro-F1;
   - model-agnostic SHAP on the full pipeline, with an additivity check (error about 1e-16).

   These describe how the *experimental model* behaves. Importances are small and unstable, so they must not be read as operational drivers or causes of escalation. SHAP values are contributions to a probability; they are neither probabilities nor causal effects.

## 8. Power BI-ready exports (`data/powerbi/`)

| Component | File | Contents |
|---|---|---|
| Shared | operational_data.csv | Daily records, derived indicators, rule level, period |
| **Primary rule engine** | rule_based_triggers.csv | Daily classification, threshold, advisory, recommendation, data quality, explanation |
| | rule_thresholds.csv | Rule definitions and supporting historical intervals |
| | rule_scenario_results.csv | Scenario × day bed counts, occupancy, transitions, advisories |
| | rule_evaluation_summary.csv | Long-format operational evaluation |
| Experimental ML | predictions.csv, prediction_probabilities.csv, decisions.csv | Out-of-sample forecasts, class probabilities, experimental advisories |
| | model_comparison.csv, evaluation_metrics.csv, confusion_matrix.csv | Preserved evaluation results |
| | feature_importance.csv, local_explanations.csv | Model-behaviour explanations |
| | scenario_results.csv, scenario_summary.csv | Experimental ML scenarios |

The files share these conventions:
- **Format.** Dates are ISO (YYYY-MM-DD), and every file includes `hospital` and a date key (`date`, `prediction_date` / `target_date`).
- **Labels.** Every rule and ML file carries a `component` column.
- **Dictionary.** `data_dictionary.md` / `.csv` describe each column, grouped by component.

## 9. Project structure

```
src/
  config.py              paths, schema, rule thresholds, scenarios, governance constants
  data_loader.py         discovery, column normalisation, date parsing
  data_validation.py     quality checks + data profile
  preprocessing.py       derived indicators, next-day target
  rule_engine.py         PRIMARY: occupancy rules, input safeguards, explanations
  rule_evaluation.py     PRIMARY: alert burden, sensitivity, capacity transitions
  scenario_simulator.py  rule scenarios (primary) + ML scenarios (experimental)
  feature_engineering.py leakage-safe features (experimental ML)
  model_training.py      chronological split, candidates, tuning, selection
  model_evaluation.py    metrics, plots, predictive-skill governance
  explainability.py      permutation importance, SHAP (experimental ML)
  decision_engine.py     experimental ML advisory layer
  eda.py, export_results.py, main.py
notebooks/  01 profiling · 02 EDA · 03 features · 04 model comparison · 05 explainability
            06 scenarios · 07 ML evaluation · 08 rule-based DSS (primary)
models/     best_model.joblib, model_metadata.json, rule_engine_config.json
outputs/    data_profile/, figures/, evaluation/, logs/
tests/      pytest suite
```

## 10. Setup and execution

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m src.main      # full pipeline, about 2 minutes (SHAP is the slowest step)
python -m pytest        # test suite
```

The notebooks read the pipeline's artefacts, so run `python -m src.main` first.

## 11. Limitations

- **Small, single-site data.** 180 days from one hospital over one winter–spring period. The findings may not hold for other sites, seasons or years.
- **Low evaluation power.** The ML validation and test windows are 27 days each, so differences between models are dominated by noise.
- **Unexplained dynamics.** The near-zero day-to-day persistence is unusual for hospital occupancy. Its cause is not documented; it is reported as an observed property of this dataset.
- **Thresholds not fully identified.** The data place each threshold only within a 0.19 pp interval. Choosing a threshold is a policy decision, and alert volume is highly sensitive to it.
- **No independent outcomes.** The data records neither outcomes nor actions taken, so neither the rule's effectiveness nor any operational improvement can be demonstrated. All claims are descriptive or about consistency, not causal.
- **Uninformative columns.** `closure_flag` (always 0) and `beds_open` (always 520) carry no historical variation.
- **Waits are context only.** Waiting-time indicators are not used in the rule, because the data provides no basis for waiting-time thresholds.
- **Proposed guidance only.** Recommendations are proposed DSS guidance, not Royal Hope Hospital policy. The system is advisory; escalation decisions remain with site management.
