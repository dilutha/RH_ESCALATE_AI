# RH-ESCALATE AI - Power BI data dictionary

All files are UTF-8 CSV with ISO dates (YYYY-MM-DD). Join keys: `hospital` with `date`, or with
`prediction_date` / `target_date`. `model_name`, `scenario_id` and `escalation_class` are shared
dimension keys across tables.

Files are grouped by component. Rule-engine files are the primary operational outputs. Experimental
ML files carry `component = experimental_ml` and an `operational_status` stating they are not approved
for operational decisions; they document model evaluation and behaviour only.

# Shared operational data

## operational_data.csv

Cleaned daily operational records with derived indicators and the rule-based level (one row per hospital-date).

Rows: 180

| Column | Type | Description |
|---|---|---|
| date | datetime64[us] | Operational reporting date |
| hospital | str | Hospital identifier |
| day_name | str | Day name of `date` |
| month | str | Calendar month (YYYY-MM) |
| day_of_week | int64 | Day of week of `date` (0 = Monday) |
| weekend | int64 | 1 if Saturday/Sunday |
| attendances | int64 | ED attendances |
| ambulance_arrivals | int64 | Ambulance arrivals |
| admissions | int64 | Admissions |
| beds_open | int64 | Beds open |
| beds_occupied | int64 | Beds occupied |
| bed_occupancy_rate | float64 | beds_occupied / beds_open (proportion 0-1) |
| bed_headroom | int64 | beds_open - beds_occupied |
| patients_waiting_over_4h | int64 | Patients waiting over 4 hours |
| patients_waiting_over_12h | int64 | Patients waiting over 12 hours |
| closure_flag | int64 | A&E closure indicator (only 0 observed) |
| escalation_level | int64 | Recorded escalation level (1-3, ordinal) |
| admission_rate | float64 | admissions / attendances |
| ambulance_share | float64 | ambulance_arrivals / attendances |
| wait_12h_share | float64 | patients_waiting_over_12h / patients_waiting_over_4h |
| attendances_7d_mean | float64 | Trailing 7-day mean of attendances (including the current day) |
| occupancy_7d_mean | float64 | Trailing 7-day mean of bed occupancy rate (including the current day) |
| next_day_escalation | Int64 | Recorded escalation level on the following calendar day (blank if unavailable) |
| rule_escalation_level | int64 | Escalation level assigned by the occupancy rule (blank if data quality review) |
| period | str | Chronological partition: train, validation, test or forecast |

# Primary operational DSS - occupancy rule engine

## rule_based_triggers.csv

PRIMARY DSS. Daily occupancy-rule classification: occupancy, rule applied, threshold, advisory, recommendation, data quality and rule explanation.

Rows: 180

| Column | Type | Description |
|---|---|---|
| date | datetime64[us] | Operational reporting date |
| hospital | str | Hospital identifier |
| beds_open | int64 | Beds open |
| beds_occupied | int64 | Beds occupied |
| reported_occupancy_rate | float64 | Occupancy rate as reported in the source (rounded to 3 dp) |
| occupancy_rate | float64 | Occupancy used by the rule: beds_occupied / beds_open, unrounded |
| occupancy_source | object | Which inputs produced occupancy_rate |
| data_quality_status | str | VALID, or the list of missing/invalid critical inputs |
| data_quality_issues | str | Details of errors/warnings found in the inputs (blank if none) |
| patients_waiting_over_4h | int64 | Patients waiting over 4 hours |
| wait_4h_historical_percentile | float64 | Percentile of 4h waits within the historical record (context only) |
| patients_waiting_over_12h | int64 | Patients waiting over 12 hours |
| wait_12h_historical_percentile | float64 | Percentile of 12h waits within the historical record (context only) |
| rule_id | str | Identifier of the rule that fired (R0 = data quality rule) |
| rule_escalation_level | Int64 | Escalation level assigned by the occupancy rule (blank if data quality review) |
| lower_threshold | float64 | Exclusive lower occupancy threshold of the rule that fired |
| upper_threshold | float64 | Inclusive upper occupancy threshold of the rule that fired |
| threshold_applied | str | Readable condition satisfied by the occupancy |
| advisory_status | str | ROUTINE / ELEVATED / HIGH / DATA QUALITY REVIEW |
| recommendation | str | Proposed management recommendation (DSS guidance, not official policy) |
| margin_above_lower_threshold_pp | float64 | Occupancy minus lower threshold, percentage points |
| margin_to_next_threshold_pp | float64 | Upper threshold minus occupancy, percentage points |
| beds_to_level_2 | float64 | Additional occupied beds needed to reach level 2 (0 if already at or above) |
| capacity_cut_beds_to_level_2 | float64 | Beds that would have to close (occupied held constant) to reach level 2 |
| beds_to_level_3 | float64 | Additional occupied beds needed to reach level 3 (0 if already at level 3) |
| capacity_cut_beds_to_level_3 | float64 | Beds that would have to close (occupied held constant) to reach level 3 |
| in_boundary_uncertainty_zone | bool | Occupancy lies in an interval where the historical data do not identify the cut-point |
| rule_explanation | str | Plain-language explanation of the occupancy value and threshold that produced the level |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| recorded_escalation_level | int64 | Escalation level recorded in the source data |
| agrees_with_recorded_level | boolean | Rule level equals recorded level (consistency check, not validation) |

## rule_thresholds.csv

PRIMARY DSS. Configured rule definitions with the historical occupancy interval supporting each threshold.

Rows: 4

| Column | Type | Description |
|---|---|---|
| rule_id | str | Identifier of the rule that fired (R0 = data quality rule) |
| escalation_level | float64 | Recorded escalation level (1-3, ordinal) |
| advisory_status | str | ROUTINE / ELEVATED / HIGH / DATA QUALITY REVIEW |
| recommendation | str | Proposed management recommendation (DSS guidance, not official policy) |
| lower_threshold_exclusive | float64 | Rule applies when occupancy is strictly above this value |
| upper_threshold_inclusive | float64 | Rule applies when occupancy is at or below this value |
| condition | str | Readable rule condition |
| rule_source | str | Origin and status of the rule |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| historical_interval_low | float64 | Highest occupancy observed at the level below this rule |
| historical_interval_high | float64 | Lowest occupancy observed at this rule's level |
| threshold_consistent_with_history | object | Threshold separates every historical observation correctly |

## rule_scenario_results.csv

PRIMARY DSS. Hypothetical occupancy/capacity stress tests of the rule, one row per scenario x day.

Rows: 1800

| Column | Type | Description |
|---|---|---|
| scenario_id | str | Scenario identifier |
| scenario_group | str | S0 baseline, S1 demand surge, S2 capacity reduction, S3 combined |
| scenario_name | str | Readable scenario name |
| occupancy_increase_pp | int64 | Occupied beds added, in percentage points of the day's original capacity |
| capacity_reduction_pct | int64 | Percentage of beds_open removed (occupied beds held constant) |
| date | datetime64[us] | Operational reporting date |
| hospital | str | Hospital identifier |
| original_beds_occupied | int64 | Historical beds occupied |
| original_beds_open | int64 | Historical beds open |
| original_occupancy | float64 | Historical occupancy (beds_occupied / beds_open) |
| scenario_beds_occupied | int64 | Scenario value of Beds occupied |
| scenario_beds_open | int64 | Scenario value of Beds open |
| scenario_occupancy | float64 | Scenario value of occupancy |
| capacity_shortfall_beds | int64 | Scenario occupied beds exceeding scenario beds open (0 if within capacity) |
| original_recorded_escalation_level | int64 | Escalation level recorded in the source data |
| original_rule_escalation_level | Int64 | Rule level under historical conditions |
| scenario_rule_escalation_level | Int64 | Scenario value of Escalation level assigned by the occupancy rule (blank if data quality review) |
| scenario_rule_id | str | Scenario value of Identifier of the rule that fired (R0 = data quality rule) |
| scenario_threshold_applied | str | Scenario value of Readable condition satisfied by the occupancy |
| scenario_advisory_status | str | Scenario value of ROUTINE / ELEVATED / HIGH / DATA QUALITY REVIEW |
| scenario_recommendation | str | Scenario value of Proposed management recommendation (DSS guidance, not official policy) |
| scenario_data_quality_status | str | Scenario value of VALID, or the list of missing/invalid critical inputs |
| level_change | Int64 | Scenario rule level minus original rule level |
| rule_transition | str | Original -> scenario rule level |
| escalated | boolean | Scenario rule level is higher than the original rule level |
| scenario_type | str | Nature of the scenario (hypothetical stress test / experimental model sensitivity) |
| assumptions | str | Scenario assumptions |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |

## rule_evaluation_summary.csv

PRIMARY DSS. Long-format operational evaluation: level distribution, alert burden, threshold/occupancy/capacity sensitivity, scenario summary.

Rows: 175

| Column | Type | Description |
|---|---|---|
| evaluation_area | str | Evaluation question addressed |
| measure | str | Measure name |
| variant | str | Variant (rule, threshold shift, scenario, month...) |
| escalation_level | Int64 | Recorded escalation level (1-3, ordinal) |
| value | float64 | Metric value |
| unit | str | Unit of value |
| note | str | Interpretation caveat |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |

# Experimental ML forecasting component (not approved for operational decisions)

## predictions.csv

EXPERIMENTAL ML. Out-of-sample next-day predictions for every candidate model (validation, test) plus the latest forward forecast.

Rows: 275

| Column | Type | Description |
|---|---|---|
| prediction_date | datetime64[us] | Date whose end-of-day data is used to make the forecast (day t) |
| target_date | datetime64[us] | Date being forecast (day t+1) |
| hospital | str | Hospital identifier |
| period | str | Chronological partition: train, validation, test or forecast |
| model_name | str | Model identifier |
| model_label | str | Readable model name |
| is_selected_model | bool | True for the model selected for deployment |
| model_fit_scope | str | Data the model was fitted on when producing the prediction |
| current_escalation_level | int64 | Recorded escalation level on the prediction date |
| actual_class | Int64 | Actual next-day escalation level (blank for forward forecasts) |
| predicted_class | int64 | Predicted next-day escalation level |
| confidence | float64 | Maximum class probability |
| is_correct | boolean | predicted_class == actual_class |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## prediction_probabilities.csv

EXPERIMENTAL ML. Long format: one row per prediction x model x escalation class with the class probability.

Rows: 825

| Column | Type | Description |
|---|---|---|
| prediction_date | datetime64[us] | Date whose end-of-day data is used to make the forecast (day t) |
| target_date | datetime64[us] | Date being forecast (day t+1) |
| hospital | str | Hospital identifier |
| period | str | Chronological partition: train, validation, test or forecast |
| model_name | str | Model identifier |
| is_selected_model | bool | True for the model selected for deployment |
| escalation_class | int64 | Escalation level the row refers to |
| probability | float64 | Predicted probability of escalation_class |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## decisions.csv

EXPERIMENTAL ML. Decision-engine output for the selected model: advisory status, recommended action, oversight flags and explanation.

Rows: 55

| Column | Type | Description |
|---|---|---|
| prediction_date | datetime64[us] | Date whose end-of-day data is used to make the forecast (day t) |
| target_date | datetime64[us] | Date being forecast (day t+1) |
| hospital | str | Hospital identifier |
| period | str | Chronological partition: train, validation, test or forecast |
| model_name | str | Model identifier |
| current_escalation_level | int64 | Recorded escalation level on the prediction date |
| actual_class | Int64 | Actual next-day escalation level (blank for forward forecasts) |
| predicted_class | int64 | Predicted next-day escalation level |
| prob_level_1 | float64 | Predicted probability of level 1 |
| prob_level_2 | float64 | Predicted probability of level 2 |
| prob_level_3 | float64 | Predicted probability of level 3 |
| prob_level_2_or_above | float64 | Predicted probability of level 2 or 3 |
| confidence | float64 | Maximum class probability |
| advisory_status | str | ROUTINE / ELEVATED / HIGH / DATA QUALITY REVIEW |
| advisory_rank | int64 | Numeric order of advisory_status (0 = data quality review, 3 = high) |
| recommended_action | str | Proposed DSS guidance (not official hospital policy) |
| data_quality_status | str | VALID, or the list of missing/invalid critical inputs |
| low_confidence_flag | bool | True when confidence is below the low-confidence threshold |
| human_review_note | str | Human-oversight message accompanying the advisory |
| decision_basis | str | Rule used for the advisory: probability thresholds or predicted-class fallback |
| high_threshold | object | Validation-tuned threshold on P(level 3) for a HIGH advisory (blank = predicted-class fallback) |
| elevated_threshold | object | Validation-tuned threshold on P(level >= 2) for an ELEVATED advisory (blank = predicted-class fallback) |
| explanation_summary | str | Top SHAP contributors for and against the predicted class (test period only) |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## model_comparison.csv

EXPERIMENTAL ML. Overall performance of every candidate model on validation and test periods.

Rows: 10

| Column | Type | Description |
|---|---|---|
| model_name | str | Model identifier |
| dataset | str | validation or test |
| n_observations | int64 | Number of observations evaluated |
| accuracy | float64 | Accuracy |
| balanced_accuracy | float64 | Mean per-class recall |
| precision_macro | float64 | Unweighted mean of per-class precision |
| recall_macro | float64 | Unweighted mean of per-class recall |
| f1_macro | float64 | Unweighted mean of per-class F1 |
| f1_weighted | float64 | Support-weighted mean of per-class F1 |
| ordinal_mae | float64 | Mean absolute difference between actual and predicted level |
| high_level_recall | float64 | Share of actual level-3 days predicted as level 3 |
| high_level_precision | float64 | Share of level-3 predictions that were correct |
| high_level_false_alert_rate | float64 | Share of non-level-3 days predicted as level 3 |
| model_label | str | Readable model name |
| model_type | str | machine learning or baseline |
| is_selected_model | bool | True for the model selected for deployment |
| cv_f1_macro_mean | float64 | Mean macro-F1 across expanding-window CV folds in the training period |
| cv_f1_macro_std | float64 | Std of macro-F1 across CV folds |
| hyperparameters | str | Selected hyper-parameters |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## evaluation_metrics.csv

EXPERIMENTAL ML. Long format: every metric by model, dataset and (where applicable) escalation class.

Rows: 258

| Column | Type | Description |
|---|---|---|
| model_name | str | Model identifier |
| dataset | str | validation or test |
| escalation_class | object | Escalation level the row refers to |
| metric | str | Metric name |
| value | float64 | Metric value |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## confusion_matrix.csv

EXPERIMENTAL ML. Long format confusion matrices: actual class x predicted class counts per model and dataset.

Rows: 90

| Column | Type | Description |
|---|---|---|
| actual_class | int64 | Actual next-day escalation level (blank for forward forecasts) |
| predicted_class | int64 | Predicted next-day escalation level |
| count | int64 | Number of observations |
| model_name | str | Model identifier |
| dataset | str | validation or test |
| model_label | str | Readable model name |
| is_selected_model | bool | True for the model selected for deployment |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## feature_importance.csv

EXPERIMENTAL ML. Global importance of each feature for the selected model, by method.

Rows: 46

| Column | Type | Description |
|---|---|---|
| feature | str | Engineered feature name |
| importance | float64 | Mean decrease in score when the feature is permuted |
| importance_std | float64 | Std of importance across permutation repeats |
| method | str | Importance method |
| rank | int64 | Rank within method (1 = most important) |
| model_name | str | Model identifier |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## local_explanations.csv

EXPERIMENTAL ML. SHAP contributions of every feature to the predicted class probability for each test-period prediction and the latest forward forecast.

Rows: 644

| Column | Type | Description |
|---|---|---|
| prediction_date | datetime64[us] | Date whose end-of-day data is used to make the forecast (day t) |
| target_date | datetime64[us] | Date being forecast (day t+1) |
| hospital | str | Hospital identifier |
| explained_class | int64 | Class whose probability is explained (the predicted class) |
| base_value | float64 | Expected probability of explained_class over the background data |
| feature | str | Engineered feature name |
| feature_value | float64 | Feature value for this prediction |
| shap_value | float64 | Additive contribution to the explained class probability (not a probability, not causal) |
| direction | str | Whether the feature raises or lowers the explained class probability |
| abs_rank | int64 | Rank by absolute contribution within the prediction |
| is_top_contributor | bool | True for the five largest absolute contributors |
| model_name | str | Model identifier |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## scenario_results.csv

EXPERIMENTAL ML. Scenario stress tests: inputs, baseline vs scenario probabilities, predictions and advisories per day.

Rows: 1800

| Column | Type | Description |
|---|---|---|
| prediction_date | datetime64[us] | Date whose end-of-day data is used to make the forecast (day t) |
| hospital | str | Hospital identifier |
| scenario_id | str | Scenario identifier |
| scenario_group | str | S0 baseline, S1 demand surge, S2 capacity reduction, S3 combined |
| scenario_name | str | Readable scenario name |
| demand_increase_pct | float64 | Percentage increase applied to attendances, ambulance arrivals and admissions |
| bed_reduction_pct | float64 | Percentage reduction applied to beds_open |
| target_date | datetime64[us] | Date being forecast (day t+1) |
| attendances | int64 | ED attendances |
| ambulance_arrivals | int64 | Ambulance arrivals |
| admissions | int64 | Admissions |
| beds_open | int64 | Beds open |
| beds_occupied | int64 | Beds occupied |
| displaced_patients | int64 | Occupied beds exceeding the reduced capacity (scenario only) |
| bed_occupancy_rate | float64 | beds_occupied / beds_open (proportion 0-1) |
| bed_headroom | int64 | beds_open - beds_occupied |
| scenario_rule_escalation_level | int64 | Scenario value of Escalation level assigned by the occupancy rule (blank if data quality review) |
| scenario_prob_level_1 | float64 | Scenario value of Predicted probability of level 1 |
| scenario_prob_level_2 | float64 | Scenario value of Predicted probability of level 2 |
| scenario_prob_level_3 | float64 | Scenario value of Predicted probability of level 3 |
| scenario_predicted_class | int64 | Scenario value of Predicted next-day escalation level |
| scenario_confidence | float64 | Scenario value of Maximum class probability |
| scenario_advisory_status | str | Scenario value of ROUTINE / ELEVATED / HIGH / DATA QUALITY REVIEW |
| scenario_recommended_action | str | Scenario value of Proposed DSS guidance (not official hospital policy) |
| baseline_prob_level_1 | float64 | Baseline (S0) value of Predicted probability of level 1 |
| delta_prob_level_1 | float64 | Scenario minus baseline: Predicted probability of level 1 |
| baseline_prob_level_2 | float64 | Baseline (S0) value of Predicted probability of level 2 |
| delta_prob_level_2 | float64 | Scenario minus baseline: Predicted probability of level 2 |
| baseline_prob_level_3 | float64 | Baseline (S0) value of Predicted probability of level 3 |
| delta_prob_level_3 | float64 | Scenario minus baseline: Predicted probability of level 3 |
| baseline_predicted_class | int64 | Baseline (S0) value of Predicted next-day escalation level |
| baseline_advisory_status | str | Baseline (S0) value of ROUTINE / ELEVATED / HIGH / DATA QUALITY REVIEW |
| baseline_rule_escalation_level | int64 | Baseline (S0) value of Escalation level assigned by the occupancy rule (blank if data quality review) |
| predicted_class_change | int64 | Scenario predicted level minus baseline predicted level |
| advisory_changed | bool | Scenario advisory differs from baseline advisory |
| assumptions | str | Scenario assumptions |
| scenario_type | str | Nature of the scenario (hypothetical stress test / experimental model sensitivity) |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| period | str | Chronological partition: train, validation, test or forecast |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |

## scenario_summary.csv

EXPERIMENTAL ML. One row per scenario summarising average probabilities, alert rates and occupancy bands.

Rows: 10

| Column | Type | Description |
|---|---|---|
| scenario_id | str | Scenario identifier |
| scenario_group | str | S0 baseline, S1 demand surge, S2 capacity reduction, S3 combined |
| scenario_name | str | Readable scenario name |
| demand_increase_pct | float64 | Percentage increase applied to attendances, ambulance arrivals and admissions |
| bed_reduction_pct | float64 | Percentage reduction applied to beds_open |
| n_days | int64 | Number of prediction days |
| mean_occupancy | float64 | Mean scenario occupancy rate |
| mean_displaced_patients | float64 | Mean displaced patients per day |
| pct_days_rule_level_3 | float64 | % of days at rule level 3 under the scenario |
| mean_prob_level_1 | float64 | Mean of Predicted probability of level 1 |
| mean_prob_level_2 | float64 | Mean of Predicted probability of level 2 |
| mean_prob_level_3 | float64 | Mean of Predicted probability of level 3 |
| mean_delta_prob_level_3 | float64 | Mean change in P(level 3) versus baseline |
| pct_days_predicted_level_3 | float64 | % of days the model predicts next-day level 3 |
| pct_days_high_advisory | float64 | % of days with a HIGH advisory |
| pct_days_advisory_changed | float64 | % of days whose advisory differs from baseline |
| component | str | operational_rule_engine (primary DSS) or experimental_ml |
| operational_status | str | Governance status of the output; experimental ML outputs are not approved for operational decisions |
