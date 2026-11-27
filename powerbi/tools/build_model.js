#!/usr/bin/env node
/*
 * RH-ESCALATE AI - semantic model generator (TMDL).
 *
 * Writes powerbi/RH_ESCALATE_AI/RH_ESCALATE_AI.SemanticModel from the table specs below.
 * Column lists mirror the verified schemas of data/powerbi/*.csv (see data_dictionary.md).
 * Re-run after changing a spec:  node powerbi/tools/build_model.js
 *
 * The generator only describes how the CSV outputs are imported and labelled. It never
 * recomputes escalation levels or model metrics.
 */
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', 'RH_ESCALATE_AI', 'RH_ESCALATE_AI.SemanticModel');
const DEF = path.join(ROOT, 'definition');
const TAB = '\t';

// Type map: [TMDL dataType, Power Query type]
const T = {
  int: ['int64', 'Int64.Type'],
  dbl: ['double', 'type number'],
  txt: ['string', 'type text'],
  date: ['dateTime', 'type date'],
  bool: ['boolean', 'type logical'],
};

const FMT = {
  pct: '0.0%',
  pct2: '0.00%',
  int: '#,##0',
  dec1: '#,##0.0',
  dec3: '0.000',
  dec4: '0.0000',
  date: 'dd mmm yyyy',
  pp: '0.000" pp"',
};

/* Column spec: [sourceColumn, displayName, type, options]
 * options: h = hidden, f = formatString, s = summarizeBy (default none), sort = sortByColumn display name
 */
const tables = [
  {
    name: 'Operational Daily',
    desc: 'PRIMARY operational data. Cleaned daily sitrep records with derived indicators (one row per hospital and reporting date). Source: data/powerbi/operational_data.csv.',
    file: 'operational_data.csv',
    cols: [
      ['date', 'Date', 'date', { f: FMT.date, h: true }],
      ['hospital', 'Hospital', 'txt'],
      ['day_name', 'Day Name', 'txt', { sort: 'Day of Week' }],
      ['month', 'Month', 'txt'],
      ['day_of_week', 'Day of Week', 'int', { h: true }],
      ['weekend', 'Weekend Flag', 'int', { h: true }],
      ['attendances', 'Attendances', 'int', { f: FMT.int, s: 'sum' }],
      ['ambulance_arrivals', 'Ambulance Arrivals', 'int', { f: FMT.int, s: 'sum' }],
      ['admissions', 'Admissions', 'int', { f: FMT.int, s: 'sum' }],
      ['beds_open', 'Beds Open', 'int', { f: FMT.int }],
      ['beds_occupied', 'Beds Occupied', 'int', { f: FMT.int }],
      ['bed_occupancy_rate', 'Bed Occupancy Rate', 'dbl', { f: FMT.pct }],
      ['bed_headroom', 'Bed Headroom', 'int', { f: FMT.int }],
      ['patients_waiting_over_4h', 'Patients Waiting Over 4h', 'int', { f: FMT.int }],
      ['patients_waiting_over_12h', 'Patients Waiting Over 12h', 'int', { f: FMT.int }],
      ['closure_flag', 'A&E Closure Flag', 'int', { h: true }],
      ['escalation_level', 'Recorded Escalation Level', 'int'],
      ['admission_rate', 'Admission Rate', 'dbl', { f: FMT.pct }],
      ['ambulance_share', 'Ambulance Share', 'dbl', { f: FMT.pct }],
      ['wait_12h_share', '12h Share of 4h Waits', 'dbl', { f: FMT.pct }],
      ['attendances_7d_mean', 'Attendances 7-Day Mean', 'dbl', { f: FMT.dec1 }],
      ['occupancy_7d_mean', 'Occupancy 7-Day Mean', 'dbl', { f: FMT.pct }],
      ['next_day_escalation', 'Next-Day Recorded Level', 'int', { h: true }],
      ['rule_escalation_level', 'Rule Escalation Level', 'int'],
      ['period', 'Chronological Period', 'txt', { h: true }],
    ],
  },
  {
    name: 'Rule Triggers',
    desc: 'PRIMARY DSS. Daily occupancy-rule classification produced by src/rule_engine.py: rule fired, threshold, advisory, recommendation, data quality, boundary uncertainty and explanation. Advisory classifications, not validated hospital policy. Source: data/powerbi/rule_based_triggers.csv.',
    file: 'rule_based_triggers.csv',
    cols: [
      ['date', 'Date', 'date', { f: FMT.date, h: true }],
      ['hospital', 'Hospital', 'txt', { h: true }],
      ['beds_open', 'Beds Open', 'int', { f: FMT.int }],
      ['beds_occupied', 'Beds Occupied', 'int', { f: FMT.int }],
      ['reported_occupancy_rate', 'Reported Occupancy Rate', 'dbl', { f: FMT.pct }],
      ['occupancy_rate', 'Occupancy Rate', 'dbl', { f: FMT.pct2 }],
      ['occupancy_source', 'Occupancy Source', 'txt', { h: true }],
      ['data_quality_status', 'Data Quality Status', 'txt'],
      ['data_quality_issues', 'Data Quality Issues', 'txt'],
      ['patients_waiting_over_4h', 'Patients Waiting Over 4h', 'int', { f: FMT.int }],
      ['wait_4h_historical_percentile', '4h Wait Historical Percentile', 'dbl', { f: '0.0' }],
      ['patients_waiting_over_12h', 'Patients Waiting Over 12h', 'int', { f: FMT.int }],
      ['wait_12h_historical_percentile', '12h Wait Historical Percentile', 'dbl', { f: '0.0' }],
      ['rule_id', 'Rule ID', 'txt'],
      ['rule_escalation_level', 'Rule Escalation Level', 'int'],
      ['lower_threshold', 'Lower Threshold (Exclusive)', 'dbl', { f: FMT.pct }],
      ['upper_threshold', 'Upper Threshold (Inclusive)', 'dbl', { f: FMT.pct }],
      ['threshold_applied', 'Threshold Applied', 'txt'],
      ['advisory_status', 'Advisory Status', 'txt'],
      ['recommendation', 'Recommendation', 'txt'],
      ['margin_above_lower_threshold_pp', 'Margin Above Lower Threshold (pp)', 'dbl', { f: FMT.pp }],
      ['margin_to_next_threshold_pp', 'Margin to Next Threshold (pp)', 'dbl', { f: FMT.pp }],
      ['beds_to_level_2', 'Beds to Level 2', 'dbl', { f: FMT.int }],
      ['capacity_cut_beds_to_level_2', 'Capacity Cut Beds to Level 2', 'dbl', { f: FMT.int }],
      ['beds_to_level_3', 'Beds to Level 3', 'dbl', { f: FMT.int }],
      ['capacity_cut_beds_to_level_3', 'Capacity Cut Beds to Level 3', 'dbl', { f: FMT.int }],
      ['in_boundary_uncertainty_zone', 'In Boundary Uncertainty Zone', 'bool'],
      ['rule_explanation', 'Rule Explanation', 'txt'],
      ['component', 'Component', 'txt', { h: true }],
      ['recorded_escalation_level', 'Recorded Escalation Level', 'int'],
      ['agrees_with_recorded_level', 'Agrees With Recorded Level', 'bool'],
    ],
  },
  {
    name: 'Rule Definitions',
    desc: 'PRIMARY DSS. Configured rule definitions R0-R3 with the historical occupancy interval supporting each threshold. Data-derived DSS guidance, not official Royal Hope Hospital policy. Source: data/powerbi/rule_thresholds.csv.',
    file: 'rule_thresholds.csv',
    cols: [
      ['rule_id', 'Rule ID', 'txt'],
      ['escalation_level', 'Escalation Level', 'int'],
      ['advisory_status', 'Advisory Status', 'txt'],
      ['recommendation', 'Recommendation', 'txt'],
      ['lower_threshold_exclusive', 'Lower Threshold (Exclusive)', 'dbl', { f: FMT.pct }],
      ['upper_threshold_inclusive', 'Upper Threshold (Inclusive)', 'dbl', { f: FMT.pct }],
      ['condition', 'Condition', 'txt'],
      ['rule_source', 'Rule Source', 'txt'],
      ['component', 'Component', 'txt', { h: true }],
      ['historical_interval_low', 'Historical Interval Low', 'dbl', { f: FMT.pct2 }],
      ['historical_interval_high', 'Historical Interval High', 'dbl', { f: FMT.pct2 }],
      ['threshold_consistent_with_history', 'Consistent With History', 'txt'],
    ],
  },
  {
    name: 'Rule Scenario Results',
    desc: 'PRIMARY DSS. Hypothetical occupancy / capacity stress tests of the occupancy rule (one row per scenario and day). Not a forecast or causal estimate. Source: data/powerbi/rule_scenario_results.csv.',
    file: 'rule_scenario_results.csv',
    cols: [
      ['scenario_id', 'Scenario ID', 'txt'],
      ['scenario_group', 'Scenario Group', 'txt'],
      ['scenario_name', 'Scenario', 'txt', { sort: 'Scenario Order' }],
      ['occupancy_increase_pp', 'Occupancy Increase (pp)', 'int'],
      ['capacity_reduction_pct', 'Capacity Reduction (%)', 'int'],
      ['date', 'Date', 'date', { f: FMT.date, h: true }],
      ['hospital', 'Hospital', 'txt', { h: true }],
      ['original_beds_occupied', 'Original Beds Occupied', 'int', { f: FMT.int }],
      ['original_beds_open', 'Original Beds Open', 'int', { f: FMT.int }],
      ['original_occupancy', 'Original Occupancy', 'dbl', { f: FMT.pct }],
      ['scenario_beds_occupied', 'Scenario Beds Occupied', 'int', { f: FMT.int }],
      ['scenario_beds_open', 'Scenario Beds Open', 'int', { f: FMT.int }],
      ['scenario_occupancy', 'Scenario Occupancy', 'dbl', { f: FMT.pct }],
      ['capacity_shortfall_beds', 'Capacity Shortfall Beds', 'int', { f: FMT.int, s: 'sum' }],
      ['original_recorded_escalation_level', 'Original Recorded Level', 'int'],
      ['original_rule_escalation_level', 'Original Rule Level', 'int'],
      ['scenario_rule_escalation_level', 'Scenario Rule Level', 'int'],
      ['scenario_rule_id', 'Scenario Rule ID', 'txt'],
      ['scenario_threshold_applied', 'Scenario Threshold Applied', 'txt'],
      ['scenario_advisory_status', 'Scenario Advisory Status', 'txt'],
      ['scenario_recommendation', 'Scenario Recommendation', 'txt'],
      ['scenario_data_quality_status', 'Scenario Data Quality Status', 'txt'],
      ['level_change', 'Level Change', 'int'],
      ['rule_transition', 'Rule Transition', 'txt'],
      ['escalated', 'Escalated vs Original', 'bool'],
      ['scenario_type', 'Scenario Type', 'txt'],
      ['assumptions', 'Assumptions', 'txt'],
      ['component', 'Component', 'txt', { h: true }],
      ['scenario_order', 'Scenario Order', 'int', { h: true, derived: true }],
    ],
    extraM: [
      'ScenarioIds = List.Sort(List.Distinct(Typed[scenario_id])),',
      'WithOrder = Table.AddColumn(Typed, "scenario_order", each List.PositionOf(ScenarioIds, [scenario_id]) + 1, Int64.Type)',
    ],
    resultStep: 'WithOrder',
  },
  {
    name: 'Rule Evaluation',
    desc: 'PRIMARY DSS. Long-format operational evaluation of the rule: level distribution, alert burden, threshold / occupancy / capacity sensitivity, margins and scenario summary. Values are stored in the unit given by Unit (percentages already 0-100). Source: data/powerbi/rule_evaluation_summary.csv.',
    file: 'rule_evaluation_summary.csv',
    cols: [
      ['evaluation_area', 'Evaluation Area', 'txt'],
      ['measure', 'Evaluation Measure', 'txt'],
      ['variant', 'Variant', 'txt', { sort: 'Variant Order' }],
      ['escalation_level', 'Escalation Level', 'int'],
      ['value', 'Value', 'dbl', { f: '#,##0.00' }],
      ['unit', 'Unit', 'txt'],
      ['note', 'Note', 'txt'],
      ['component', 'Component', 'txt', { h: true }],
      ['variant_order', 'Variant Order', 'int', { h: true, derived: true }],
    ],
    extraM: [
      'ScenarioVariants = List.Sort(List.Distinct(Table.SelectRows(Typed, each [evaluation_area] = "scenario_summary")[variant])),',
      'WithOrder = Table.AddColumn(Typed, "variant_order", each',
      TAB + 'let v = [variant] in',
      TAB + 'if v = null then 0',
      TAB + 'else if Text.StartsWith(v, "capacity -") then (try Number.From(Text.BetweenDelimiters(v, "-", " ")) otherwise 0)',
      TAB + 'else if Text.StartsWith(v, "thresholds ") or Text.StartsWith(v, "occupancy ") then (try Number.From(Text.Replace(Text.BetweenDelimiters(v, " ", " "), "+", "")) otherwise 0)',
      TAB + 'else if Text.Length(v) = 7 and Text.Middle(v, 4, 1) = "-" then (try Number.From(Text.Remove(v, "-")) otherwise 0)',
      TAB + 'else List.PositionOf(ScenarioVariants, v) + 1,',
      TAB + 'Int64.Type)',
    ],
    resultStep: 'WithOrder',
  },
  // ---------------- Experimental ML ----------------
  {
    name: 'ML Predictions',
    desc: 'EXPERIMENTAL ML - NOT APPROVED FOR OPERATIONAL DECISIONS. Out-of-sample next-day predictions per candidate model. Prediction Date = day t (inputs), Target Date = day t+1 (forecast). Not related to the operational Date table by design. Source: data/powerbi/predictions.csv.',
    file: 'predictions.csv',
    cols: [
      ['prediction_date', 'Prediction Date (t)', 'date', { f: FMT.date }],
      ['target_date', 'Target Date (t+1)', 'date', { f: FMT.date }],
      ['hospital', 'Hospital', 'txt', { h: true }],
      ['period', 'Period', 'txt'],
      ['model_name', 'Model Name', 'txt', { h: true }],
      ['model_label', 'Model Label', 'txt', { h: true }],
      ['is_selected_model', 'Is Selected Model', 'bool', { h: true }],
      ['model_fit_scope', 'Model Fit Scope', 'txt'],
      ['current_escalation_level', 'Current Recorded Level (t)', 'int'],
      ['actual_class', 'Actual Next-Day Level', 'int'],
      ['predicted_class', 'Predicted Next-Day Level', 'int'],
      ['confidence', 'Confidence', 'dbl', { f: FMT.pct }],
      ['is_correct', 'Is Correct', 'bool'],
      ['component', 'Component', 'txt', { h: true }],
      ['operational_status', 'Operational Status', 'txt', { h: true }],
    ],
  },
  {
    name: 'ML Prediction Probabilities',
    desc: 'EXPERIMENTAL ML - NOT APPROVED FOR OPERATIONAL DECISIONS. Class probabilities per prediction, model and escalation class. Source: data/powerbi/prediction_probabilities.csv.',
    file: 'prediction_probabilities.csv',
    cols: [
      ['prediction_date', 'Prediction Date (t)', 'date', { f: FMT.date }],
      ['target_date', 'Target Date (t+1)', 'date', { f: FMT.date }],
      ['hospital', 'Hospital', 'txt', { h: true }],
      ['period', 'Period', 'txt'],
      ['model_name', 'Model Name', 'txt', { h: true }],
      ['is_selected_model', 'Is Selected Model', 'bool', { h: true }],
      ['escalation_class', 'Escalation Class', 'int'],
      ['probability', 'Probability', 'dbl', { f: FMT.pct }],
      ['component', 'Component', 'txt', { h: true }],
      ['operational_status', 'Operational Status', 'txt', { h: true }],
    ],
  },
  {
    name: 'ML Model Comparison',
    desc: 'EXPERIMENTAL ML - NOT APPROVED FOR OPERATIONAL DECISIONS. Precomputed performance of every candidate model on the chronological validation and test periods. Source: data/powerbi/model_comparison.csv.',
    file: 'model_comparison.csv',
    cols: [
      ['model_name', 'Model Name', 'txt', { h: true }],
      ['dataset', 'Dataset', 'txt', { h: true }],
      ['n_observations', 'Observations', 'int'],
      ['accuracy', 'Accuracy', 'dbl', { f: FMT.dec3 }],
      ['balanced_accuracy', 'Balanced Accuracy', 'dbl', { f: FMT.dec3 }],
      ['precision_macro', 'Macro Precision', 'dbl', { f: FMT.dec3 }],
      ['recall_macro', 'Macro Recall', 'dbl', { f: FMT.dec3 }],
      ['f1_macro', 'Macro-F1', 'dbl', { f: FMT.dec3 }],
      ['f1_weighted', 'Weighted F1', 'dbl', { f: FMT.dec3 }],
      ['ordinal_mae', 'Ordinal MAE', 'dbl', { f: FMT.dec3 }],
      ['high_level_recall', 'Level 3 Recall', 'dbl', { f: FMT.dec3 }],
      ['high_level_precision', 'Level 3 Precision', 'dbl', { f: FMT.dec3 }],
      ['high_level_false_alert_rate', 'Level 3 False Alert Rate', 'dbl', { f: FMT.dec3 }],
      ['model_label', 'Model', 'txt'],
      ['model_type', 'Model Type', 'txt'],
      ['is_selected_model', 'Is Selected Model', 'bool'],
      ['cv_f1_macro_mean', 'CV Macro-F1 Mean', 'dbl', { f: FMT.dec3 }],
      ['cv_f1_macro_std', 'CV Macro-F1 Std', 'dbl', { f: FMT.dec3 }],
      ['hyperparameters', 'Hyperparameters', 'txt'],
      ['component', 'Component', 'txt', { h: true }],
      ['operational_status', 'Operational Status', 'txt', { h: true }],
    ],
  },
  {
    name: 'ML Evaluation Metrics',
    desc: 'EXPERIMENTAL ML - NOT APPROVED FOR OPERATIONAL DECISIONS. Long format: every precomputed metric by model, dataset and (where applicable) escalation class. Source: data/powerbi/evaluation_metrics.csv.',
    file: 'evaluation_metrics.csv',
    cols: [
      ['model_name', 'Model Name', 'txt', { h: true }],
      ['dataset', 'Dataset', 'txt', { h: true }],
      ['escalation_class', 'Escalation Class', 'int'],
      ['metric', 'Metric', 'txt'],
      ['value', 'Value', 'dbl', { f: FMT.dec3 }],
      ['component', 'Component', 'txt', { h: true }],
      ['operational_status', 'Operational Status', 'txt', { h: true }],
    ],
  },
  {
    name: 'ML Confusion Matrix',
    desc: 'EXPERIMENTAL ML - NOT APPROVED FOR OPERATIONAL DECISIONS. Precomputed confusion matrices (actual x predicted next-day level) per model and dataset. Source: data/powerbi/confusion_matrix.csv.',
    file: 'confusion_matrix.csv',
    cols: [
      ['actual_class', 'Actual Level', 'int'],
      ['predicted_class', 'Predicted Level', 'int'],
      ['count', 'Count', 'int', { f: FMT.int, s: 'sum' }],
      ['model_name', 'Model Name', 'txt', { h: true }],
      ['dataset', 'Dataset', 'txt', { h: true }],
      ['model_label', 'Model Label', 'txt', { h: true }],
      ['is_selected_model', 'Is Selected Model', 'bool'],
      ['component', 'Component', 'txt', { h: true }],
      ['operational_status', 'Operational Status', 'txt', { h: true }],
    ],
  },
  {
    name: 'ML Feature Importance',
    desc: 'EXPERIMENTAL ML - NOT APPROVED FOR OPERATIONAL DECISIONS. Global permutation importance of each engineered feature for the selected model. Associational, not causal. Source: data/powerbi/feature_importance.csv.',
    file: 'feature_importance.csv',
    cols: [
      ['feature', 'Feature', 'txt'],
      ['importance', 'Importance', 'dbl', { f: FMT.dec4 }],
      ['importance_std', 'Importance Std', 'dbl', { f: FMT.dec4 }],
      ['method', 'Method', 'txt'],
      ['rank', 'Rank', 'int'],
      ['model_name', 'Model Name', 'txt', { h: true }],
      ['component', 'Component', 'txt', { h: true }],
      ['operational_status', 'Operational Status', 'txt', { h: true }],
    ],
  },
  {
    name: 'ML SHAP Explanations',
    desc: 'EXPERIMENTAL ML - NOT APPROVED FOR OPERATIONAL DECISIONS. SHAP contributions of each feature to the predicted class probability (test period and latest forward forecast). Additive contributions, not probabilities and not causal. Source: data/powerbi/local_explanations.csv.',
    file: 'local_explanations.csv',
    cols: [
      ['prediction_date', 'Prediction Date (t)', 'date', { f: FMT.date }],
      ['target_date', 'Target Date (t+1)', 'date', { f: FMT.date }],
      ['hospital', 'Hospital', 'txt', { h: true }],
      ['explained_class', 'Explained Class', 'int'],
      ['base_value', 'Base Value', 'dbl', { f: FMT.dec3 }],
      ['feature', 'Feature', 'txt'],
      ['feature_value', 'Feature Value', 'dbl', { f: '#,##0.000' }],
      ['shap_value', 'SHAP Value', 'dbl', { f: FMT.dec4 }],
      ['abs_shap_value', 'Absolute SHAP Value', 'dbl', { f: FMT.dec4, h: true, derived: true }],
      ['direction', 'Direction', 'txt'],
      ['abs_rank', 'Absolute Rank', 'int'],
      ['is_top_contributor', 'Is Top Contributor', 'bool'],
      ['model_name', 'Model Name', 'txt', { h: true }],
      ['component', 'Component', 'txt', { h: true }],
      ['operational_status', 'Operational Status', 'txt', { h: true }],
    ],
    // Absolute contribution, used to rank features (Top N) in the SHAP chart.
    extraM: ['WithAbs = Table.AddColumn(Typed, "abs_shap_value", each Number.Abs([shap_value]), type number)'],
    resultStep: 'WithAbs',
  },
  {
    name: 'ML Scenario Summary',
    desc: 'EXPERIMENTAL ML - NOT APPROVED FOR OPERATIONAL DECISIONS. Model sensitivity to hypothetical demand / capacity scenarios (one row per scenario). Not operational evidence. Source: data/powerbi/scenario_summary.csv.',
    file: 'scenario_summary.csv',
    cols: [
      ['scenario_id', 'Scenario ID', 'txt'],
      ['scenario_group', 'Scenario Group', 'txt'],
      ['scenario_name', 'Scenario', 'txt', { sort: 'Scenario Order' }],
      ['demand_increase_pct', 'Demand Increase (%)', 'int'],
      ['bed_reduction_pct', 'Bed Reduction (%)', 'int'],
      ['n_days', 'Days', 'int'],
      ['mean_occupancy', 'Mean Occupancy', 'dbl', { f: FMT.pct }],
      ['mean_displaced_patients', 'Mean Displaced Patients', 'dbl', { f: FMT.dec1 }],
      ['pct_days_rule_level_3', '% Days Rule Level 3', 'dbl', { f: '0.0" %"' }],
      ['mean_prob_level_1', 'Mean P(Level 1)', 'dbl', { f: FMT.pct }],
      ['mean_prob_level_2', 'Mean P(Level 2)', 'dbl', { f: FMT.pct }],
      ['mean_prob_level_3', 'Mean P(Level 3)', 'dbl', { f: FMT.pct }],
      ['mean_delta_prob_level_3', 'Mean Change in P(Level 3)', 'dbl', { f: '+0.0%;-0.0%;0.0%' }],
      ['pct_days_predicted_level_3', '% Days Predicted Level 3', 'dbl', { f: '0.0" %"' }],
      ['pct_days_high_advisory', '% Days HIGH Advisory (model)', 'dbl', { f: '0.0" %"' }],
      ['pct_days_advisory_changed', '% Days Advisory Changed', 'dbl', { f: '0.0" %"' }],
      ['component', 'Component', 'txt', { h: true }],
      ['operational_status', 'Operational Status', 'txt', { h: true }],
      ['scenario_order', 'Scenario Order', 'int', { h: true, derived: true }],
    ],
    extraM: [
      'ScenarioIds = List.Sort(List.Distinct(Typed[scenario_id])),',
      'WithOrder = Table.AddColumn(Typed, "scenario_order", each List.PositionOf(ScenarioIds, [scenario_id]) + 1, Int64.Type)',
    ],
    resultStep: 'WithOrder',
  },
];

// ---------------------------------------------------------------- helpers
const q = (n) => (/^[A-Za-z_][A-Za-z0-9_]*$/.test(n) ? n : `'${n.replace(/'/g, "''")}'`);
const write = (rel, text) => {
  const p = path.join(DEF, rel);
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, text.replace(/\r?\n/g, '\r\n'), 'utf8');
};
const ind = (n, s) => s.split('\n').map((l) => (l.length ? TAB.repeat(n) + l : l)).join('\n');

function columnTmdl(c) {
  const [src, name, type, o = {}] = c;
  const lines = [`column ${q(name)}`, `${TAB}dataType: ${T[type][0]}`];
  if (o.f) lines.push(`${TAB}formatString: ${o.f}`);
  if (o.h) lines.push(`${TAB}isHidden`);
  lines.push(`${TAB}summarizeBy: ${o.s || 'none'}`);
  lines.push(`${TAB}sourceColumn: ${src}`);
  if (o.sort) lines.push(`${TAB}sortByColumn: ${q(o.sort)}`);
  return lines.join('\n');
}

function csvTable(t) {
  const typed = t.cols.filter((c) => !(c[3] && c[3].derived)).map((c) => `{"${c[0]}", ${T[c[2]][1]}}`);
  const m = [
    'let',
    `${TAB}Source = LoadCsv("${t.file}"),`,
    `${TAB}Typed = Table.TransformColumnTypes(Source, {${typed.join(', ')}}, "en-US")${t.extraM ? ',' : ''}`,
    ...(t.extraM || []).map((l) => TAB + l),
    'in',
    `${TAB}${t.resultStep || 'Typed'}`,
  ].join('\n');
  const out = [
    `/// ${t.desc}`,
    `table ${q(t.name)}`,
    '',
    ...t.cols.map((c) => ind(1, columnTmdl(c)) + '\n'),
    ind(1, `partition ${q(t.name)} = m`),
    ind(2, 'mode: import'),
    ind(2, 'source ='),
    ind(4, m),
    '',
  ];
  return out.join('\n');
}

// ---------------------------------------------------------------- shared expressions
const expressions = `/// Repository root of RH-ESCALATE AI (must end with a backslash). Change this once to refresh from another clone.
expression ProjectRoot = "D:\\RH_ESCALATE_AI\\" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]

/// Loads one Python-generated CSV from <ProjectRoot>data\\powerbi\\ as text columns with blanks converted to null. Types are applied per table.
expression LoadCsv =
		(fileName as text) as table =>
		let
			Source = Csv.Document(File.Contents(ProjectRoot & "data\\powerbi\\" & fileName), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
			Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
			Blanks = Table.ReplaceValue(Promoted, "", null, Replacer.ReplaceValue, Table.ColumnNames(Promoted))
		in
			Blanks
`;

// ---------------------------------------------------------------- derived / special tables
const mlModels = `/// EXPERIMENTAL ML. Model dimension derived from the model names present in the ML outputs (model_comparison.csv plus the decision-rule evaluation rows of evaluation_metrics.csv).
table 'ML Models'

	column 'Model Name'
		dataType: string
		isHidden
		isKey
		summarizeBy: none
		sourceColumn: model_name

	column Model
		dataType: string
		summarizeBy: none
		sourceColumn: model_label

	column 'Model Type'
		dataType: string
		summarizeBy: none
		sourceColumn: model_type

	column 'Is Selected Model'
		dataType: boolean
		summarizeBy: none
		sourceColumn: is_selected_model

	partition 'ML Models' = m
		mode: import
		source =
				let
					Comparison = Table.Distinct(Table.SelectColumns(LoadCsv("model_comparison.csv"), {"model_name", "model_label", "model_type", "is_selected_model"})),
					MetricModels = Table.Distinct(Table.SelectColumns(LoadCsv("evaluation_metrics.csv"), {"model_name"})),
					Missing = Table.SelectRows(MetricModels, each not List.Contains(Comparison[model_name], [model_name])),
					MissingLabelled = Table.AddColumn(Table.AddColumn(Table.AddColumn(Missing,
						"model_label", each Text.Proper(Text.Replace([model_name], "_", " ")), type text),
						"model_type", each "decision-rule evaluation", type text),
						"is_selected_model", each "False", type text),
					Combined = Table.Combine({Comparison, MissingLabelled}),
					Typed = Table.TransformColumnTypes(Combined, {{"model_name", type text}, {"model_label", type text}, {"model_type", type text}, {"is_selected_model", type logical}}, "en-US")
				in
					Typed
`;

const mlDataset = `/// EXPERIMENTAL ML. Evaluation dataset dimension (chronological validation and test periods) derived from model_comparison.csv.
table 'ML Dataset'

	column Dataset
		dataType: string
		isKey
		summarizeBy: none
		sourceColumn: dataset
		sortByColumn: 'Dataset Order'

	column 'Dataset Order'
		dataType: int64
		isHidden
		summarizeBy: none
		sourceColumn: dataset_order

	partition 'ML Dataset' = m
		mode: import
		source =
				let
					Datasets = Table.Distinct(Table.SelectColumns(LoadCsv("model_comparison.csv"), {"dataset"})),
					WithOrder = Table.AddColumn(Datasets, "dataset_order", each if [dataset] = "validation" then 1 else if [dataset] = "test" then 2 else 3, Int64.Type),
					Typed = Table.TransformColumnTypes(WithOrder, {{"dataset", type text}}, "en-US")
				in
					Typed
`;

const mlGovernance = `/// EXPERIMENTAL ML governance record read from models/model_metadata.json (selected model, permutation test, skill criteria, approval status). Single row.
table 'ML Governance'

	column 'Selected Model'
		dataType: string
		summarizeBy: none
		sourceColumn: selected_model

	column 'Best Candidate by Training CV'
		dataType: string
		summarizeBy: none
		sourceColumn: best_candidate_by_training_cv

	column 'Test Permutation p-value'
		dataType: double
		formatString: 0.000
		summarizeBy: none
		sourceColumn: test_permutation_p_value

	column 'Predictive Skill Demonstrated'
		dataType: boolean
		summarizeBy: none
		sourceColumn: predictive_skill_demonstrated

	column 'Approved for Operational Use'
		dataType: boolean
		summarizeBy: none
		sourceColumn: approved_for_operational_use

	column 'Operational Status'
		dataType: string
		summarizeBy: none
		sourceColumn: operational_status

	column 'Approval Rationale'
		dataType: string
		summarizeBy: none
		sourceColumn: approval_rationale

	column 'Criterion: Test Macro-F1 Permutation p < 0.05'
		dataType: boolean
		summarizeBy: none
		sourceColumn: crit_permutation

	column 'Criterion: Validation Balanced Accuracy Above Best Baseline'
		dataType: boolean
		summarizeBy: none
		sourceColumn: crit_validation_bacc

	column 'Criterion: Test Balanced Accuracy Above Best Baseline'
		dataType: boolean
		summarizeBy: none
		sourceColumn: crit_test_bacc

	column 'Criterion: Selection Consistent Between CV and Validation'
		dataType: boolean
		summarizeBy: none
		sourceColumn: crit_selection_consistent

	column 'Selection Metric'
		dataType: string
		summarizeBy: none
		sourceColumn: selection_metric

	column 'Best Baseline'
		dataType: string
		summarizeBy: none
		sourceColumn: best_baseline

	column 'Training Period'
		dataType: string
		summarizeBy: none
		sourceColumn: training_period

	column 'Validation Period'
		dataType: string
		summarizeBy: none
		sourceColumn: validation_period

	column 'Test Period'
		dataType: string
		summarizeBy: none
		sourceColumn: test_period

	column 'Model Version'
		dataType: string
		summarizeBy: none
		sourceColumn: model_version

	partition 'ML Governance' = m
		mode: import
		source =
				let
					Meta = Json.Document(File.Contents(ProjectRoot & "models\\model_metadata.json")),
					Gov = Record.FieldOrDefault(Meta, "ml_governance", []),
					Crit = Record.FieldOrDefault(Gov, "skill_criteria", []),
					Sel = Record.FieldOrDefault(Meta, "selection", []),
					Range = (r) => let v = Record.FieldOrDefault(Meta, r, null) in if v = null then null else Text.Combine(List.Transform(v, Text.From), " to "),
					Result = #table(
						type table [selected_model = text, best_candidate_by_training_cv = text, test_permutation_p_value = number,
							predictive_skill_demonstrated = logical, approved_for_operational_use = logical, operational_status = text,
							approval_rationale = text, crit_permutation = logical, crit_validation_bacc = logical, crit_test_bacc = logical,
							crit_selection_consistent = logical, selection_metric = text, best_baseline = text, training_period = text,
							validation_period = text, test_period = text, model_version = text],
						{{
							Record.FieldOrDefault(Meta, "selected_model", null),
							Record.FieldOrDefault(Gov, "best_candidate_by_training_cv", null),
							Record.FieldOrDefault(Gov, "test_permutation_p_value", null),
							Record.FieldOrDefault(Gov, "predictive_skill_demonstrated", null),
							Record.FieldOrDefault(Gov, "approved_for_operational_use", null),
							Record.FieldOrDefault(Gov, "operational_status", null),
							Record.FieldOrDefault(Gov, "approval_rationale", null),
							Record.FieldOrDefault(Crit, "test_macro_f1_permutation_p_below_0.05", null),
							Record.FieldOrDefault(Crit, "validation_balanced_accuracy_above_best_baseline", null),
							Record.FieldOrDefault(Crit, "test_balanced_accuracy_above_best_baseline", null),
							Record.FieldOrDefault(Crit, "selection_consistent_between_cv_and_validation", null),
							Record.FieldOrDefault(Sel, "selection_metric", null),
							Record.FieldOrDefault(Sel, "best_baseline", null),
							Range("training_date_range"),
							Range("validation_date_range"),
							Range("test_date_range"),
							Record.FieldOrDefault(Meta, "model_version", null)
						}}
					)
				in
					Result
`;

const dateTable = `/// Calendar dimension covering the operational reporting period (derived from Operational Daily). Filters the operational and rule-engine fact tables only.
table Date
	dataCategory: Time

	column Date
		dataType: dateTime
		isKey
		formatString: dd mmm yyyy
		summarizeBy: none
		sourceColumn: [Date]

	column Year
		dataType: int64
		formatString: 0
		summarizeBy: none
		sourceColumn: [Year]

	column 'Month Number'
		dataType: int64
		isHidden
		formatString: 0
		summarizeBy: none
		sourceColumn: [Month Number]

	column 'Year Month Number'
		dataType: int64
		isHidden
		formatString: 0
		summarizeBy: none
		sourceColumn: [Year Month Number]

	column Month
		dataType: string
		summarizeBy: none
		sourceColumn: [Month]
		sortByColumn: 'Year Month Number'

	/// Monday of the ISO week containing the date.
	column 'Week Start'
		dataType: dateTime
		formatString: dd mmm yyyy
		summarizeBy: none
		sourceColumn: [Week Start]

	column 'Day of Week Number'
		dataType: int64
		isHidden
		formatString: 0
		summarizeBy: none
		sourceColumn: [Day of Week Number]

	column 'Day Name'
		dataType: string
		summarizeBy: none
		sourceColumn: [Day Name]
		sortByColumn: 'Day of Week Number'

	column 'Is Weekend'
		dataType: boolean
		summarizeBy: none
		sourceColumn: [Is Weekend]

	/// Calendar days before the latest operational reporting date (0 = latest available historical record).
	column 'Days Before Latest Record'
		dataType: int64
		formatString: 0
		summarizeBy: none
		sourceColumn: [Days Before Latest Record]

	/// TRUE for the 14 most recent historical reporting dates.
	column 'Is Last 14 Days'
		dataType: boolean
		summarizeBy: none
		sourceColumn: [Is Last 14 Days]

	partition Date = calculated
		mode: import
		source = \`\`\`
				VAR PeriodStart = MIN ( 'Operational Daily'[Date] )
				VAR PeriodEnd = MAX ( 'Operational Daily'[Date] )
				RETURN
				    ADDCOLUMNS (
				        CALENDAR ( PeriodStart, PeriodEnd ),
				        "Year", YEAR ( [Date] ),
				        "Month Number", MONTH ( [Date] ),
				        "Year Month Number", YEAR ( [Date] ) * 100 + MONTH ( [Date] ),
				        "Month", FORMAT ( [Date], "mmm yyyy" ),
				        "Week Start", [Date] - WEEKDAY ( [Date], 2 ) + 1,
				        "Day of Week Number", WEEKDAY ( [Date], 2 ),
				        "Day Name", FORMAT ( [Date], "dddd" ),
				        "Is Weekend", WEEKDAY ( [Date], 2 ) >= 6,
				        "Days Before Latest Record", DATEDIFF ( [Date], PeriodEnd, DAY ),
				        "Is Last 14 Days", DATEDIFF ( [Date], PeriodEnd, DAY ) < 14
				    )
				\`\`\`
`;

// ---------------------------------------------------------------- measures
// [folder, name, format, dax, description]
const RT = "'Rule Triggers'";
const OD = "'Operational Daily'";
const RE = "'Rule Evaluation'";
const RS = "'Rule Scenario Results'";
const MC = "'ML Model Comparison'";
const reScalar = (measure, extra = '') =>
  `CALCULATE ( SUM ( ${RE}[Value] ), ${RE}[Evaluation Measure] = "${measure}"${extra} )`;
const reArea = (area, measure, extra = '') =>
  `CALCULATE ( SUM ( ${RE}[Value] ), ${RE}[Evaluation Area] = "${area}", ${RE}[Evaluation Measure] = "${measure}"${extra} )`;
const latest = (col) => `
VAR LatestDate = MAX ( ${RT}[Date] )
RETURN
    CALCULATE ( SELECTEDVALUE ( ${RT}[${col}] ), ${RT}[Date] = LatestDate )`;
const selTest = (col) => `
CALCULATE (
    MAX ( ${MC}[${col}] ),
    REMOVEFILTERS ( 'ML Models' ),
    REMOVEFILTERS ( 'ML Dataset' ),
    REMOVEFILTERS ( ${MC} ),
    ${MC}[Is Selected Model] = TRUE (),
    ${MC}[Dataset] = "test"
)`;
const SCN_COLS = `${RS}[Scenario ID], ${RS}[Scenario], ${RS}[Scenario Group], ${RS}[Scenario Order], ${RS}[Occupancy Increase (pp)], ${RS}[Capacity Reduction (%)]`;

const F1 = '1 Operational';
const F2 = '2 Escalation Rule Engine';
const F3 = '3 Rule Evaluation';
const F4 = '4 Rule Scenarios';
const F5 = '5 Experimental ML';
const F6 = '6 Labels and Colours';

const measures = [
  // ---- Operational
  [F1, 'Total Reporting Days', FMT.int, `COUNTROWS ( ${OD} )`, 'Number of hospital-day records (one row per hospital and reporting date, so no double counting).'],
  [F1, 'Average Bed Occupancy', FMT.pct, `AVERAGE ( ${OD}[Bed Occupancy Rate] )`, 'Mean of the daily bed occupancy rate (stored as a 0-1 proportion).'],
  [F1, 'Maximum Bed Occupancy', FMT.pct, `MAX ( ${OD}[Bed Occupancy Rate] )`, 'Highest daily bed occupancy rate in context.'],
  [F1, 'Minimum Bed Occupancy', FMT.pct, `MIN ( ${OD}[Bed Occupancy Rate] )`, 'Lowest daily bed occupancy rate in context.'],
  [F1, 'Average 7-Day Occupancy', FMT.pct, `AVERAGE ( ${OD}[Occupancy 7-Day Mean] )`, 'Mean of the trailing 7-day occupancy indicator calculated by the Python pipeline.'],
  [F1, 'Total Attendances', FMT.int, `SUM ( ${OD}[Attendances] )`, 'Total ED attendances.'],
  [F1, 'Average Daily Attendances', FMT.dec1, `DIVIDE ( [Total Attendances], [Total Reporting Days] )`, 'Mean ED attendances per reporting day.'],
  [F1, 'Average Ambulance Arrivals', FMT.dec1, `DIVIDE ( SUM ( ${OD}[Ambulance Arrivals] ), [Total Reporting Days] )`, 'Mean ambulance arrivals per reporting day.'],
  [F1, 'Average Admissions', FMT.dec1, `DIVIDE ( SUM ( ${OD}[Admissions] ), [Total Reporting Days] )`, 'Mean admissions per reporting day.'],
  [F1, 'Average Beds Open', FMT.dec1, `AVERAGE ( ${OD}[Beds Open] )`, 'Mean beds open per reporting day.'],
  [F1, 'Average Beds Occupied', FMT.dec1, `AVERAGE ( ${OD}[Beds Occupied] )`, 'Mean beds occupied per reporting day.'],
  [F1, 'Average Bed Headroom', FMT.dec1, `AVERAGE ( ${OD}[Bed Headroom] )`, 'Mean free beds (beds open minus beds occupied).'],
  [F1, 'Average Waiting Over 4 Hours', FMT.dec1, `AVERAGE ( ${OD}[Patients Waiting Over 4h] )`, 'Mean daily count of patients waiting over 4 hours.'],
  [F1, 'Average Waiting Over 12 Hours', FMT.dec1, `AVERAGE ( ${OD}[Patients Waiting Over 12h] )`, 'Mean daily count of patients waiting over 12 hours.'],
  [F1, 'Average Admission Rate', FMT.pct, `DIVIDE ( SUM ( ${OD}[Admissions] ), [Total Attendances] )`, 'Admissions divided by attendances.'],
  [F1, 'Latest Reporting Date', FMT.date, `MAX ( ${OD}[Date] )`, 'Most recent historical reporting date in the current filter context.'],

  // ---- Escalation rule engine (values read from rule_based_triggers.csv)
  [F2, 'Rule Classified Days', FMT.int, `COUNTROWS ( ${RT} )`, 'Days classified by the occupancy rule engine (including any data quality review days).'],
  [F2, 'Routine Escalation Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RT} ), ${RT}[Rule Escalation Level] = 1 ) + 0`, 'Days the rule engine assigned Level 1 (ROUTINE).'],
  [F2, 'Elevated Escalation Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RT} ), ${RT}[Rule Escalation Level] = 2 ) + 0`, 'Days the rule engine assigned Level 2 (ELEVATED).'],
  [F2, 'High Escalation Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RT} ), ${RT}[Rule Escalation Level] = 3 ) + 0`, 'Days the rule engine assigned Level 3 (HIGH).'],
  [F2, 'Elevated or High Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RT} ), ${RT}[Rule Escalation Level] >= 2 ) + 0`, 'Days at rule Level 2 or Level 3.'],
  [F2, 'Data Quality Review Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RT} ), ${RT}[Advisory Status] = "DATA QUALITY REVIEW" ) + 0`, 'Days where rule R0 fired because critical inputs were missing or invalid.'],
  [F2, 'Boundary Uncertainty Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RT} ), ${RT}[In Boundary Uncertainty Zone] = TRUE () ) + 0`, 'Days whose occupancy fell inside an interval where the historical data do not identify the cut-point.'],
  [F2, '% Routine Days', FMT.pct, `DIVIDE ( [Routine Escalation Days], [Rule Classified Days] )`, 'Share of classified days at Level 1.'],
  [F2, '% Elevated Days', FMT.pct, `DIVIDE ( [Elevated Escalation Days], [Rule Classified Days] )`, 'Share of classified days at Level 2.'],
  [F2, '% High Escalation Days', FMT.pct, `DIVIDE ( [High Escalation Days], [Rule Classified Days] )`, 'Share of classified days at Level 3.'],
  [F2, '% Elevated or High Days', FMT.pct, `DIVIDE ( [Elevated or High Days], [Rule Classified Days] )`, 'Share of classified days at Level 2 or 3.'],
  [F2, 'High Alerts Per Week', '0.00', `DIVIDE ( [High Escalation Days], DIVIDE ( [Rule Classified Days], 7 ) )`, 'Level 3 days per 7 classified days (alert burden).'],
  [F2, 'Elevated or High Alerts Per Week', '0.00', `DIVIDE ( [Elevated or High Days], DIVIDE ( [Rule Classified Days], 7 ) )`, 'Level 2 or 3 days per 7 classified days.'],
  [F2, 'Rule Agreement With Recorded Level', FMT.pct, `DIVIDE ( CALCULATE ( COUNTROWS ( ${RT} ), ${RT}[Agrees With Recorded Level] = TRUE () ), [Rule Classified Days] )`, 'Consistency check only: recorded levels were themselves set from same-day occupancy, so agreement is circular and is not validation.'],
  [F2, 'Average Rule Occupancy', FMT.pct, `AVERAGE ( ${RT}[Occupancy Rate] )`, 'Mean unrounded occupancy used by the rule (beds occupied / beds open).'],
  [F2, 'Average Rule Level', '0.00', `AVERAGE ( ${RT}[Rule Escalation Level] )`, 'Mean rule escalation level in context (1-3).'],
  [F2, 'Level 2 Threshold', FMT.pct, `CALCULATE ( MIN ( 'Rule Definitions'[Lower Threshold (Exclusive)] ), 'Rule Definitions'[Rule ID] = "R2_ELEVATED" )`, 'Configured exclusive lower occupancy threshold of R2 (read from rule_thresholds.csv).'],
  [F2, 'Level 3 Threshold', FMT.pct, `CALCULATE ( MIN ( 'Rule Definitions'[Lower Threshold (Exclusive)] ), 'Rule Definitions'[Rule ID] = "R3_HIGH" )`, 'Configured exclusive lower occupancy threshold of R3 (read from rule_thresholds.csv).'],
  [F2, 'Latest Rule Date', FMT.date, `MAX ( ${RT}[Date] )`, 'Latest historical date classified by the rule engine in context.'],
  [F2, 'Latest Advisory Status', '', latest('Advisory Status'), 'Advisory status on the latest historical record in context (rule engine output).'],
  [F2, 'Latest Rule ID', '', latest('Rule ID'), 'Rule fired on the latest historical record in context.'],
  [F2, 'Latest Threshold Applied', '', latest('Threshold Applied'), 'Threshold condition satisfied on the latest historical record.'],
  [F2, 'Latest Recommendation', '', latest('Recommendation'), 'Proposed management recommendation on the latest historical record (DSS guidance, not official policy).'],
  [F2, 'Latest Rule Explanation', '', latest('Rule Explanation'), 'Plain-language explanation produced by the rule engine for the latest historical record.'],
  [F2, 'Latest Data Quality Status', '', latest('Data Quality Status'), 'Data quality status of the latest historical record.'],
  [F2, 'Latest Occupancy', FMT.pct2, `
VAR LatestDate = MAX ( ${RT}[Date] )
RETURN
    CALCULATE ( AVERAGE ( ${RT}[Occupancy Rate] ), ${RT}[Date] = LatestDate )`, 'Occupancy used by the rule on the latest historical record.'],
  [F2, 'Latest Rule Level', '0', `
VAR LatestDate = MAX ( ${RT}[Date] )
RETURN
    CALCULATE ( MAX ( ${RT}[Rule Escalation Level] ), ${RT}[Date] = LatestDate )`, 'Rule escalation level on the latest historical record.'],
  [F2, 'Latest Advisory Headline', '', `
VAR Lvl = [Latest Rule Level]
VAR AdvisoryText = [Latest Advisory Status]
RETURN
    IF ( ISBLANK ( Lvl ), AdvisoryText, "Level " & Lvl & " · " & AdvisoryText )`, 'Headline combining the rule level and advisory status of the latest historical record.'],
  [F2, 'Latest Boundary Status', '', `
VAR LatestDate = MAX ( ${RT}[Date] )
VAR InZone = CALCULATE ( COUNTROWS ( ${RT} ), ${RT}[Date] = LatestDate, ${RT}[In Boundary Uncertainty Zone] = TRUE () )
RETURN
    IF ( InZone > 0,"Inside a boundary uncertainty zone - confirm manually", "Outside boundary uncertainty zones" )`, 'Boundary uncertainty flag of the latest historical record.'],
  [F2, 'Latest Record Label', '', `"Latest available historical record: " & FORMAT ( [Latest Rule Date], "dd mmm yyyy" ) & " (historical data – not live hospital status)"`, 'Label clarifying that the advisory refers to the latest historical record.'],
  [F2, 'Boundary Interval 1-2 Width', FMT.pp, reArea('boundary_uncertainty', 'unidentified_interval_width_pp', `, ${RE}[Variant] = "1_to_2"`), 'Width of the occupancy interval between Level 1 and Level 2 observations in which the true cut-point is not identified by the data.'],
  [F2, 'Boundary Interval 2-3 Width', FMT.pp, reArea('boundary_uncertainty', 'unidentified_interval_width_pp', `, ${RE}[Variant] = "2_to_3"`), 'Width of the unidentified occupancy interval between Level 2 and Level 3 observations.'],
  [F2, 'Boundary Uncertainty Summary', '', `
VAR Days = [Boundary Uncertainty Days]
RETURN
    IF (
        Days > 0,
        Days & " day(s) fell inside a boundary uncertainty zone – classify with caution.",
        "0 days fell inside a boundary uncertainty zone in this period."
    )`, 'Narrative of boundary uncertainty from rule-engine outputs.'],
  [F2, 'Data Quality Summary', '', `
VAR Days = [Data Quality Review Days]
RETURN
    IF ( Days > 0, Days & " day(s) routed to DATA QUALITY REVIEW (R0) - verify sitrep inputs.", "All classified days passed the R0 data quality checks (0 DATA QUALITY REVIEW days)." )`, 'Narrative of the R0 data quality safeguard.'],

  // ---- Rule evaluation (precomputed by src/rule_evaluation.py)
  [F3, 'High Alert Episodes', FMT.int, reScalar('high_alert_episodes'), 'Runs of consecutive HIGH days; each onset would prompt a new management review.'],
  [F3, 'Mean High Episode Length', '0.00" days"', reScalar('mean_high_episode_length'), 'Mean length of HIGH episodes (days).'],
  [F3, 'Longest High Episode', '0" days"', reScalar('longest_high_episode'), 'Longest run of consecutive HIGH days.'],
  [F3, '% Days Level Changed', '0.0" %"', reScalar('pct_days_level_changed_from_previous_day'), 'Share of days whose rule level differs from the previous day (volatility).'],
  [F3, 'Recorded Agreement % (Evaluation)', '0.0" %"', reScalar('pct_agreement_with_recorded_level', `, ISBLANK ( ${RE}[Variant] )`), 'Agreement with recorded levels reported by the rule evaluation (circular consistency check).'],
  [F3, 'High Alert % by Month', '0.0" %"', reArea('alert_burden', 'pct_days_high_alert_by_month'), 'Share of days at Level 3 by month (use with Variant on the axis).'],
  [F3, 'Threshold Shift Level 1 %', '0.0" %"', reArea('threshold_sensitivity', 'pct_days_at_level', `, ${RE}[Escalation Level] = 1`), 'Share of days at Level 1 when both thresholds are shifted (Variant).'],
  [F3, 'Threshold Shift Level 2 %', '0.0" %"', reArea('threshold_sensitivity', 'pct_days_at_level', `, ${RE}[Escalation Level] = 2`), 'Share of days at Level 2 when both thresholds are shifted (Variant).'],
  [F3, 'Threshold Shift Level 3 %', '0.0" %"', reArea('threshold_sensitivity', 'pct_days_at_level', `, ${RE}[Escalation Level] = 3`), 'Share of days at Level 3 when both thresholds are shifted (Variant).'],
  [F3, 'Threshold Shift High Alerts Per Week', '0.00', reArea('threshold_sensitivity', 'high_alerts_per_week'), 'HIGH alerts per week under each threshold shift.'],
  [F3, 'Threshold Shift Agreement %', '0.0" %"', reArea('threshold_sensitivity', 'pct_agreement_with_recorded_level'), 'Agreement with recorded levels under each threshold shift.'],
  [F3, 'Occupancy Increase Level 3 %', '0.0" %"', reArea('occupancy_increase_sensitivity', 'pct_days_at_level', `, ${RE}[Escalation Level] = 3`), 'Share of days at Level 3 when occupancy is raised by Variant percentage points.'],
  [F3, 'Capacity Reduction Level 3 %', '0.0" %"', reArea('capacity_reduction_sensitivity', 'pct_days_at_level', `, ${RE}[Escalation Level] = 3`), 'Share of days at Level 3 when beds open are reduced by Variant percent.'],
  [F3, 'Median Beds to Next Level', '0.0" beds"', reArea('margin_to_next_level', 'median_beds_to_next_level'), 'Median additional occupied beds needed to reach the next level (by current level).'],
  [F3, '% Days Within 5 Beds of Next Level', '0.0" %"', reArea('margin_to_next_level', 'pct_days_within_5_beds_of_next_level'), 'Share of days within 5 occupied beds of the next level (by current level).'],
  [F3, 'Median Margin to Next Threshold', '0.000" pp"', reArea('margin_to_next_level', 'median_margin_to_next_threshold_pp'), 'Median occupancy margin to the next threshold in percentage points (by current level).'],
  [F3, 'Median Beds Closed to Reach Level', '0.0" beds"', `
SWITCH (
    SELECTEDVALUE ( ${RE}[Escalation Level] ),
    2, ${reArea('capacity_reduction_to_transition', 'median_beds_closed_to_reach_level_2')},
    3, ${reArea('capacity_reduction_to_transition', 'median_beds_closed_to_reach_level_3')}
)`, 'Median beds that would have to close (occupied held constant) to reach the target level.'],
  [F3, 'Min Beds Closed to Reach Level', '0" beds"', `
SWITCH (
    SELECTEDVALUE ( ${RE}[Escalation Level] ),
    2, ${reArea('capacity_reduction_to_transition', 'min_beds_closed_to_reach_level_2')},
    3, ${reArea('capacity_reduction_to_transition', 'min_beds_closed_to_reach_level_3')}
)`, 'Minimum beds that would have to close to reach the target level.'],

  // ---- Rule scenarios
  [F4, 'Scenario Days', FMT.int, `COUNTROWS ( ${RS} )`, 'Scenario-days evaluated.'],
  [F4, 'Scenario Level 1 Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RS} ), ${RS}[Scenario Rule Level] = 1 ) + 0`, 'Scenario-days classified Level 1 by the rule engine.'],
  [F4, 'Scenario Level 2 Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RS} ), ${RS}[Scenario Rule Level] = 2 ) + 0`, 'Scenario-days classified Level 2 by the rule engine.'],
  [F4, 'Scenario Level 3 Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RS} ), ${RS}[Scenario Rule Level] = 3 ) + 0`, 'Scenario-days classified Level 3 by the rule engine.'],
  [F4, 'Scenario % High Days', FMT.pct, `DIVIDE ( [Scenario Level 3 Days], [Scenario Days] )`, 'Share of scenario-days at Level 3.'],
  [F4, 'Scenario % Elevated or High Days', FMT.pct, `DIVIDE ( [Scenario Level 2 Days] + [Scenario Level 3 Days], [Scenario Days] )`, 'Share of scenario-days at Level 2 or 3.'],
  [F4, 'Scenario Days Exceeding Capacity', FMT.int, `CALCULATE ( COUNTROWS ( ${RS} ), ${RS}[Capacity Shortfall Beds] > 0 ) + 0`, 'Scenario-days where occupied beds exceed beds open.'],
  [F4, 'Average Capacity Shortfall Beds', FMT.dec1, `AVERAGE ( ${RS}[Capacity Shortfall Beds] )`, 'Mean occupied beds above capacity per scenario-day.'],
  [F4, 'Scenario Escalated Days', FMT.int, `CALCULATE ( COUNTROWS ( ${RS} ), ${RS}[Escalated vs Original] = TRUE () ) + 0`, 'Scenario-days whose rule level is higher than under historical conditions.'],
  [F4, 'Scenario % Escalated vs Baseline', FMT.pct, `DIVIDE ( [Scenario Escalated Days], [Scenario Days] )`, 'Share of scenario-days escalated relative to the historical rule level.'],
  [F4, 'Average Scenario Occupancy', FMT.pct, `AVERAGE ( ${RS}[Scenario Occupancy] )`, 'Mean scenario occupancy (can exceed 100% when occupied beds exceed reduced capacity).'],
  [F4, 'Scenario Assumptions', '', `
VAR TypeText = SELECTEDVALUE ( ${RS}[Scenario Type] )
VAR Assumption = SELECTEDVALUE ( ${RS}[Assumptions] )
RETURN
    IF ( NOT ISBLANK ( TypeText ), UPPER ( TypeText ) & ". " ) & Assumption`, 'Scenario type and assumptions exported with the rule stress tests.'],
  [F4, 'Baseline High Days', FMT.int, `CALCULATE ( [Scenario Level 3 Days], REMOVEFILTERS ( ${SCN_COLS} ), ${RS}[Scenario ID] = "S0" )`, 'Level 3 days under the S0 baseline scenario.'],
  [F4, 'Change in High Days vs Baseline', '+#,##0;-#,##0;0', `[Scenario Level 3 Days] - [Baseline High Days]`, 'Additional Level 3 days compared with the S0 baseline.'],
  [F4, 'Change in % High Days vs Baseline', '+0.0" pp";-0.0" pp";0.0" pp"', `
VAR BaselinePct = CALCULATE ( [Scenario % High Days], REMOVEFILTERS ( ${SCN_COLS} ), ${RS}[Scenario ID] = "S0" )
RETURN
    ( [Scenario % High Days] - BaselinePct ) * 100`, 'Change in the share of Level 3 days versus S0, in percentage points.'],

  // ---- Experimental ML (precomputed evaluation tables only)
  [F5, 'Experimental Model Accuracy', FMT.dec3, selTest('Accuracy'), 'EXPERIMENTAL. Test-period accuracy of the selected model (from model_comparison.csv).'],
  [F5, 'Experimental Model Balanced Accuracy', FMT.dec3, selTest('Balanced Accuracy'), 'EXPERIMENTAL. Test-period balanced accuracy of the selected model.'],
  [F5, 'Experimental Model Macro-F1', FMT.dec3, selTest('Macro-F1'), 'EXPERIMENTAL. Test-period macro-F1 of the selected model.'],
  [F5, 'Permutation Test p-value', FMT.dec3, `MAX ( 'ML Governance'[Test Permutation p-value] )`, 'EXPERIMENTAL. Test macro-F1 permutation-test p-value from models/model_metadata.json; values >= 0.05 mean skill is not distinguishable from chance.'],
  [F5, 'Selected Model Name', '', `
CALCULATE (
    SELECTEDVALUE ( 'ML Models'[Model] ),
    REMOVEFILTERS ( 'ML Models' ),
    'ML Models'[Is Selected Model] = TRUE ()
)`, 'Readable name of the model selected on validation macro-F1.'],
  [F5, 'Predictive Skill Demonstrated', '', `IF ( SELECTEDVALUE ( 'ML Governance'[Predictive Skill Demonstrated] ), "Yes", "No" )`, 'Whether all ML skill criteria were met (from model_metadata.json).'],
  [F5, 'Approved for Operational Use', '', `IF ( SELECTEDVALUE ( 'ML Governance'[Approved for Operational Use] ), "Yes", "No - experimental only" )`, 'Governance approval status of the ML component.'],
  [F5, 'ML Operational Status', '', `SELECTEDVALUE ( 'ML Governance'[Operational Status] )`, 'Governance status string exported by the pipeline.'],
  [F5, 'ML Skill Assessment', '', `
VAR P = [Permutation Test p-value]
RETURN
    "Predictive skill demonstrated: " & [Predictive Skill Demonstrated]
        & ". Test macro-F1 permutation p-value = " & FORMAT ( P, "0.000" )
        & IF ( P >= 0.05, " (not significant at 0.05). ", " (below 0.05). " )
        & SELECTEDVALUE ( 'ML Governance'[Approval Rationale] )
        & " Selected on " & SELECTEDVALUE ( 'ML Governance'[Selection Metric] )
        & "; best candidate by training CV was " & SELECTEDVALUE ( 'ML Governance'[Best Candidate by Training CV] ) & "."`, 'Narrative skill assessment built from model_metadata.json.'],
  [F5, 'Confusion Count', FMT.int, `SUM ( 'ML Confusion Matrix'[Count] )`, 'Number of predictions in each actual x predicted cell.'],
  [F5, 'Metric Value', FMT.dec3, `SUM ( 'ML Evaluation Metrics'[Value] )`, 'Precomputed metric value (use with Metric / Escalation Class).'],
  [F5, 'Mean Permutation Importance', FMT.dec4, `AVERAGE ( 'ML Feature Importance'[Importance] )`, 'Mean decrease in score when the feature is permuted (associational, not causal).'],
  [F5, 'Mean Absolute SHAP', FMT.dec4, `AVERAGEX ( 'ML SHAP Explanations', ABS ( 'ML SHAP Explanations'[SHAP Value] ) )`, 'Mean absolute SHAP contribution to the explained class probability.'],
  [F5, 'Total SHAP Contribution', FMT.dec4, `SUM ( 'ML SHAP Explanations'[SHAP Value] )`, 'Signed SHAP contribution (positive raises, negative lowers the explained class probability).'],
  [F5, 'Average Class Probability', FMT.pct, `AVERAGE ( 'ML Prediction Probabilities'[Probability] )`, 'Mean predicted probability (experimental).'],
  [F5, 'ML Prediction Accuracy (rows)', FMT.pct, `DIVIDE ( CALCULATE ( COUNTROWS ( 'ML Predictions' ), 'ML Predictions'[Is Correct] = TRUE () ), CALCULATE ( COUNTROWS ( 'ML Predictions' ), NOT ISBLANK ( 'ML Predictions'[Is Correct] ) ) )`, 'Row-level share of correct predictions for exploration only; official metrics come from ML Model Comparison.'],

  // ---- Labels and colours
  [F6, 'Data Period Label', '', `
VAR PeriodStart = CALCULATE ( MIN ( ${OD}[Date] ), REMOVEFILTERS () )
VAR PeriodEnd = CALCULATE ( MAX ( ${OD}[Date] ), REMOVEFILTERS () )
RETURN
    "Historical sitrep record " & FORMAT ( PeriodStart, "d mmm yyyy" ) & " - " & FORMAT ( PeriodEnd, "d mmm yyyy" )
        & "  |  Latest historical reporting date: " & FORMAT ( PeriodEnd, "d mmm yyyy" )`, 'Header label for the historical data period.'],
  [F6, 'Advisory Colour', '', `
SWITCH (
    SELECTEDVALUE ( ${RT}[Advisory Status] ),
    "ROUTINE", "#2E7D32",
    "ELEVATED", "#B07D00",
    "HIGH", "#C62828",
    "DATA QUALITY REVIEW", "#5C6B7A",
    "#1F3A5F"
)`, 'Colour for the rule engine advisory status in context (maps the exported status text; does not recompute levels).'],
  [F6, 'Latest Advisory Colour', '', `
SWITCH (
    [Latest Advisory Status],
    "ROUTINE", "#2E7D32",
    "ELEVATED", "#B07D00",
    "HIGH", "#C62828",
    "DATA QUALITY REVIEW", "#5C6B7A",
    "#1F3A5F"
)`, 'Colour for the latest historical advisory status.'],
  [F6, 'Daily Advisory Status', '', `SELECTEDVALUE ( ${RT}[Advisory Status] )`, 'Advisory status of the date in context (rule engine output).'],
  [F6, 'Daily Rule ID', '', `SELECTEDVALUE ( ${RT}[Rule ID] )`, 'Rule fired on the date in context.'],
  [F6, 'Daily Attendances', FMT.int, `SUM ( ${OD}[Attendances] )`, 'Attendances on the date in context.'],
  [F6, 'Daily Admissions', FMT.int, `SUM ( ${OD}[Admissions] )`, 'Admissions on the date in context.'],
  [F6, 'Daily Occupancy', FMT.pct, `AVERAGE ( ${OD}[Bed Occupancy Rate] )`, 'Bed occupancy on the date in context.'],
  [F6, 'Daily Waiting Over 4h', FMT.int, `SUM ( ${OD}[Patients Waiting Over 4h] )`, 'Patients waiting over 4 hours on the date in context.'],  // ---- QA refinement (Nov 2026): labels, reference values and explicit denominators
  [F2, 'Latest Why Text', '', `"Why: " & [Latest Rule Explanation]`, 'Status panel text: why the latest historical record received its alert level.'],
  [F2, 'Latest Action Text', '', `"Proposed action (guidance – not official hospital policy): " & [Latest Recommendation]`, 'Status panel text: proposed action for the latest historical record.'],
  [F6, 'Reporting Period Label', '', `
VAR PeriodStart = CALCULATE ( MIN ( ${OD}[Date] ), REMOVEFILTERS () )
VAR PeriodEnd = CALCULATE ( MAX ( ${OD}[Date] ), REMOVEFILTERS () )
RETURN
    "Historical reporting period: " & FORMAT ( PeriodStart, "dd mmm yyyy" ) & " – " & FORMAT ( PeriodEnd, "dd mmm yyyy" )`, 'Header label: the fixed historical period covered by the data (not live data).'],
  [F6, 'Footer Label', '', `
VAR PeriodStart = CALCULATE ( MIN ( ${OD}[Date] ), REMOVEFILTERS () )
VAR PeriodEnd = CALCULATE ( MAX ( ${OD}[Date] ), REMOVEFILTERS () )
RETURN
    "Historical operational data  |  " & FORMAT ( PeriodStart, "dd mmm yyyy" ) & " – " & FORMAT ( PeriodEnd, "dd mmm yyyy" )
        & "  |  Advisory system – not official hospital policy"`, 'Page footer shown on every page.'],
  [F3, 'High Alerts Per Week Basis', '', `
VAR HighDays = [High Escalation Days]
VAR Days = [Rule Classified Days]
RETURN
    FORMAT ( HighDays, "0" ) & " RED days ÷ " & FORMAT ( DIVIDE ( Days, 7 ), "0.0" ) & " weeks (" & FORMAT ( Days, "0" ) & " classified days ÷ 7)"`, 'Explains the denominator of RED alert days per week.'],
  [F4, 'Scenario Calendar Days', FMT.int, `DISTINCTCOUNT ( ${RS}[Date] )`, 'Unique historical calendar days in the current scenario filter (180 per scenario).'],
  [F4, 'Scenario Records', FMT.int, `COUNTROWS ( ${RS} )`, 'Scenario-day records in the current filter (180 per scenario; 1,800 across all ten scenarios).'],
  [F4, 'Selected Scenario Label', '', `
IF (
    HASONEVALUE ( ${RS}[Scenario] ),
    "Showing: " & VALUES ( ${RS}[Scenario] ) & "  (" & FORMAT ( [Scenario Calendar Days], "0" ) & " historical days)",
    "Showing: all scenarios combined – " & FORMAT ( [Scenario Records], "#,##0" ) & " scenario-day records, not real hospital days"
)`, 'States which scenario the KPI cards describe and the unit counted.'],
  [F5, 'Majority Class Reference Accuracy', FMT.dec3, `
CALCULATE (
    MAX ( ${MC}[Accuracy] ),
    REMOVEFILTERS ( 'ML Models' ),
    REMOVEFILTERS ( 'ML Dataset' ),
    REMOVEFILTERS ( ${MC} ),
    ${MC}[Model Name] = "majority_class_reference",
    ${MC}[Dataset] = "test"
)`, 'EXPERIMENTAL. Test accuracy of always predicting the most common class (from model_comparison.csv).'],
  [F5, 'ML Test Observations', FMT.int, `
CALCULATE (
    MAX ( ${MC}[Observations] ),
    REMOVEFILTERS ( 'ML Models' ),
    REMOVEFILTERS ( 'ML Dataset' ),
    REMOVEFILTERS ( ${MC} ),
    ${MC}[Is Selected Model] = TRUE (),
    ${MC}[Dataset] = "test"
)`, 'EXPERIMENTAL. Number of test-period observations used to evaluate the selected model.'],
  [F5, 'ML Evaluation Note', '', `
VAR TestStart = CALCULATE ( MIN ( 'ML Predictions'[Target Date (t+1)] ), REMOVEFILTERS (), 'ML Predictions'[Period] = "test" )
VAR TestEnd = CALCULATE ( MAX ( 'ML Predictions'[Target Date (t+1)] ), REMOVEFILTERS (), 'ML Predictions'[Period] = "test" )
RETURN
    "Evaluated on only " & FORMAT ( [ML Test Observations], "0" ) & " test days (" & FORMAT ( TestStart, "dd mmm yyyy" ) & " – " & FORMAT ( TestEnd, "dd mmm yyyy" ) & ").  "
        & "Accuracy " & FORMAT ( [Experimental Model Accuracy], "0.000" ) & " vs " & FORMAT ( [Majority Class Reference Accuracy], "0.000" )
        & " for always predicting the most common level (" & FORMAT ( [Majority Class Reference Accuracy], "0.0%" ) & ").  "
        & "Permutation test p = " & FORMAT ( [Permutation Test p-value], "0.000" ) & "."`, 'EXPERIMENTAL. Plain-language evaluation context: test size, majority-class reference and permutation p-value.'],
  [F5, 'Model Status Label', '', `
VAR M = SELECTEDVALUE ( ${MC}[Model Name] )
RETURN
    SWITCH (
        TRUE (),
        ISBLANK ( M ), BLANK (),
        SELECTEDVALUE ( ${MC}[Is Selected Model] ) = TRUE (), "Best evaluated candidate – not operationally approved",
        M IN { "majority_class_reference", "persistence_baseline" }, "Simple reference for comparison",
        "Evaluated candidate"
    )`, 'EXPERIMENTAL. Row label for the model comparison table; "best evaluated candidate" never means approved for use.'],
];

function measureTmdl([folder, name, fmt, dax, desc]) {
  const body = dax.trim();
  const lines = [`/// ${desc}`];
  if (body.includes('\n')) {
    lines.push(`measure ${q(name)} = \`\`\``);
    body.split('\n').forEach((l) => lines.push(TAB + TAB + l));
    lines.push(TAB + TAB + '```');
  } else {
    lines.push(`measure ${q(name)} = ${body}`);
  }
  if (fmt) lines.push(`${TAB}formatString: ${fmt}`);
  lines.push(`${TAB}displayFolder: ${folder}`);
  return lines.join('\n');
}

const measuresTable = [
  '/// All report measures, grouped by component in display folders. Rule-engine measures read rule outputs; ML measures read precomputed evaluation tables.',
  'table _Measures',
  '',
  ...measures.map((m) => ind(1, measureTmdl(m)) + '\n'),
  ind(1, 'column Dummy'),
  ind(2, 'dataType: string'),
  ind(2, 'isHidden'),
  ind(2, 'summarizeBy: none'),
  ind(2, 'sourceColumn: [Dummy]'),
  '',
  ind(1, 'partition _Measures = calculated'),
  ind(2, 'mode: import'),
  ind(2, 'source = ROW ( "Dummy", "" )'),
  '',
].join('\n');

// ---------------------------------------------------------------- relationships
const rel = (name, from, to) => `relationship ${q(name)}\n${TAB}fromColumn: ${from}\n${TAB}toColumn: ${to}\n`;
const relationships = [
  rel('Operational Daily to Date', `'Operational Daily'.Date`, 'Date.Date'),
  rel('Rule Triggers to Date', `'Rule Triggers'.Date`, 'Date.Date'),
  rel('Rule Scenario Results to Date', `'Rule Scenario Results'.Date`, 'Date.Date'),
  rel('Rule Triggers to Rule Definitions', `'Rule Triggers'.'Rule ID'`, `'Rule Definitions'.'Rule ID'`),
  rel('ML Predictions to ML Models', `'ML Predictions'.'Model Name'`, `'ML Models'.'Model Name'`),
  rel('ML Prediction Probabilities to ML Models', `'ML Prediction Probabilities'.'Model Name'`, `'ML Models'.'Model Name'`),
  rel('ML Model Comparison to ML Models', `'ML Model Comparison'.'Model Name'`, `'ML Models'.'Model Name'`),
  rel('ML Evaluation Metrics to ML Models', `'ML Evaluation Metrics'.'Model Name'`, `'ML Models'.'Model Name'`),
  rel('ML Confusion Matrix to ML Models', `'ML Confusion Matrix'.'Model Name'`, `'ML Models'.'Model Name'`),
  rel('ML Feature Importance to ML Models', `'ML Feature Importance'.'Model Name'`, `'ML Models'.'Model Name'`),
  rel('ML SHAP Explanations to ML Models', `'ML SHAP Explanations'.'Model Name'`, `'ML Models'.'Model Name'`),
  rel('ML Model Comparison to ML Dataset', `'ML Model Comparison'.Dataset`, `'ML Dataset'.Dataset`),
  rel('ML Evaluation Metrics to ML Dataset', `'ML Evaluation Metrics'.Dataset`, `'ML Dataset'.Dataset`),
  rel('ML Confusion Matrix to ML Dataset', `'ML Confusion Matrix'.Dataset`, `'ML Dataset'.Dataset`),
].join('\n');

// ---------------------------------------------------------------- write everything
fs.rmSync(DEF, { recursive: true, force: true });
const allTables = ['Date', ...tables.map((t) => t.name), 'ML Models', 'ML Dataset', 'ML Governance', '_Measures'];

write('database.tmdl', `database RH_ESCALATE_AI\n${TAB}compatibilityLevel: 1567\n`);
write('model.tmdl', [
  'model Model',
  `${TAB}culture: en-GB`, // day-first dates in slicers and default formats
  `${TAB}defaultPowerBIDataSourceVersion: powerBI_V3`,
  `${TAB}sourceQueryCulture: en-US`,
  `${TAB}dataAccessOptions`,
  `${TAB}${TAB}legacyRedirects`,
  `${TAB}${TAB}returnErrorValuesAsNull`,
  '',
  `${TAB}annotation __PBI_TimeIntelligenceEnabled = 0`,
  '',
  ...allTables.map((n) => `ref table ${q(n)}`),
  '',
].join('\n'));
write('expressions.tmdl', expressions);
write('relationships.tmdl', relationships);
write('tables/Date.tmdl', dateTable);
tables.forEach((t) => write(`tables/${t.name}.tmdl`, csvTable(t)));
write('tables/ML Models.tmdl', mlModels);
write('tables/ML Dataset.tmdl', mlDataset);
write('tables/ML Governance.tmdl', mlGovernance);
write('tables/_Measures.tmdl', measuresTable);

fs.writeFileSync(path.join(ROOT, 'definition.pbism'), JSON.stringify({
  $schema: 'https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json',
  version: '4.2',
  settings: { qnaEnabled: false },
}, null, 2) + '\n');
fs.writeFileSync(path.join(ROOT, '.platform'), JSON.stringify({
  $schema: 'https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json',
  metadata: { type: 'SemanticModel', displayName: 'RH_ESCALATE_AI' },
  config: { version: '2.0', logicalId: 'c1a7e0d2-5b8f-4c39-9a61-3f2e8d4b7a10' },
}, null, 2) + '\n');

console.log(`Semantic model written: ${allTables.length} tables, ${measures.length} measures -> ${ROOT}`);
