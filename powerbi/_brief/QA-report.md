# RH-ESCALATE AI – Power BI final QA and publication-readiness report

Date: 27 Nov 2026 · Scope: refinement of the existing six-page PBIP report (no redesign) ·
Status: **not published**. No Power BI Service upload, no embed code, no tenant settings touched.

Project location: `D:\RH_ESCALATE_AI\powerbi\RH_ESCALATE_AI\RH_ESCALATE_AI.pbip`
(report `RH_ESCALATE_AI.Report`, semantic model `RH_ESCALATE_AI.SemanticModel`).
Both are generated from `powerbi/tools/build_model.js` and `powerbi/tools/build_report.js`; edit those and
re-run them rather than hand-editing the JSON/TMDL.

Backup taken before changes: `D:\RH_ESCALATE_AI_backups\powerbi-before-QA-20261127-2220.tgz`.
The Python pipeline, raw data and `data/powerbi/*.csv` exports were not modified.

---

## 1. Summary of changes

* Kept the six pages, page order, navy/white theme, traffic-light colours and page navigator.
* Fixed the blank header rectangle: it was the reporting-period card, whose built-in white tile hid white text.
  It now reads **"Historical reporting period: 01 Nov 2024 – 29 Apr 2025"** (from the data, not hard-coded).
* Added a footer on every page: *"Historical operational data | 01 Nov 2024 – 29 Apr 2025 | Advisory system – not
  official hospital policy"*. Page height 720 → 744 px to make room.
* Card visuals: turned off the theme's inner tile/outline, switched off the theme's individual 14–16 px padding
  (it clipped values), enabled label/value wrapping, and sized long-text cards for their content.
* Tables: removed totals rows; fixed column widths so no table scrolls horizontally.
* Charts: suppressed Power BI's auto-generated field-name subtitles; importance charts limited to the top 5.
* Model culture set to en-GB (day-first dates in slicers). Power Query keeps explicit en-US parsing, so loading is unchanged.

## 2. Corrections by page

| Page | Corrections |
|---|---|
| Overview | KPI renamed **"Average bed occupancy"** (it is the mean of the daily occupancy rate, shown as %); other KPI labels: "High escalation days (RED)", "Elevated or high escalation days", "Average A&E attendances per day". Threshold lines labelled "Elevated boundary (92%)" / "High boundary (95%)". Latest record shown as "Latest available historical record: 29 Apr 2025 (historical data – not live hospital status)". Recent-14-days table: no totals row, fixed widths. |
| Patients & Beds | Waits chart titled "Patients waiting over 4 and over 12 hours" with note "Over-12-hour waits are a subset of over-4-hour waits" (verified on all 180 days: 12 h ≤ 4 h every day). Weekday chart notes weekend days. Clearer KPI labels ("Unoccupied beds per day", "Waiting over 4 hours per day"). |
| Alerts & Actions | KPI renamed **"Records flagged by data-quality validation"**. Rule table: fixed widths, word-wrap, most-severe-first, all four rules visible, action column labelled "guidance, not official policy". Added the threshold note (92%/95% derived from history; direction at 92% is a documented assumption; policy not independently validated) and a boundary-uncertainty-zone definition with the live count of days in a zone (0). Daily log fixed to one row per day (previously cross-joined to 9,360 rows). Status panel shows "Why:" and "Proposed action (guidance – not official hospital policy):". |
| AI Forecast (Trial) | Banner "EXPERIMENTAL – NOT APPROVED FOR OPERATIONAL DECISIONS" kept. KPIs show the unchanged results: accuracy 0.481, balanced accuracy 0.400, macro-F1 0.327, permutation p 0.234, and "Reliable predictive skill demonstrated? No". New note: 27 test days (03 Apr – 29 Apr 2025), majority-class reference 0.407 (40.7%), p = 0.234. Wording replaced with the requested permutation-test sentence; "one in three" comparison replaced by the majority-class reference; states that the small test does not prove absence of signal. Model table status: "Best evaluated candidate – not operationally approved" / "Simple reference for comparison" / "Evaluated candidate". Permutation importance restored next to SHAP; both labelled as model behaviour, not causality. |
| What-if Scenarios | Scenario slicer is now **single-select and defaults to "Historical baseline"**; a label states which scenario the cards describe ("Showing: Historical baseline (180 historical days)", or an explicit "all scenarios combined – 1,800 scenario-day records, not real hospital days" if ever cleared). The comparison chart, capacity chart and table ignore the slicer and always show all ten scenarios. KPI renamed "Days occupied beds exceed available beds" (scenario beds occupied > beds open; per scenario out of 180 days). Banner: hypothetical stress tests, not predictions. |
| Reliability & Limits | KPI labels per brief. Denominators shown: "45 RED days ÷ 25.7 weeks (180 classified days ÷ 7)"; episode = run of consecutive RED days; day-to-day change = share of the 179 consecutive day pairs with a different level. Sensitivity chart labelled "sensitivity assumptions, not approved or optimised thresholds". Limitations list covers all seven required points, including no intervention/outcome data. |

## 3. DAX measures

**Modified:** `Latest Record Label` (dd mmm yyyy, "not live hospital status"), `Boundary Uncertainty Summary`
(concise text), `Experimental Model Accuracy` / `Experimental Model Balanced Accuracy` (3-decimal format).
Earlier in the session: `Date` table, `Latest Advisory Headline`, `Data Period Label` (reserved DAX variable names
FirstDate/LastDate/Status renamed – this was the cause of the original empty charts).

**Added:** `Reporting Period Label`, `Footer Label`, `High Alerts Per Week Basis`, `Scenario Calendar Days`,
`Scenario Records`, `Selected Scenario Label`, `Majority Class Reference Accuracy`, `ML Test Observations`,
`ML Evaluation Note`, `Model Status Label`, `Latest Why Text`, `Latest Action Text`.
**Model column added:** hidden `ML SHAP Explanations[Absolute SHAP Value]` (Power Query `Number.Abs`) used only to
rank the SHAP chart's top 5.

All escalation levels, thresholds, scenario results and ML metrics are read from the pipeline outputs; nothing is
recomputed or hard-coded.

## 4. Data validation (CSV vs Power BI engine)

Values were computed independently from `data/powerbi/*.csv` with Python and compared with the measures evaluated
on the Power BI engine.

| Check | CSV | Power BI |
|---|---|---|
| Reporting days | 180 (01 Nov 2024 – 29 Apr 2025) | 180 |
| Level 1 / 2 / 3 days | 86 / 49 / 45 | 86 / 49 / 45 |
| Elevated or high days | 94 | 94 |
| Average bed occupancy | 0.92562 | 92.6% |
| Average A&E attendances | 407.04 | 407.0 |
| Data-quality flagged records | 0 | 0 |
| RED alerts per week | 45 ÷ (180/7) = 1.75 | 1.75 |
| RED episodes / longest / mean | 36 / 3 / 1.25 | 36 / 3 days / 1.25 |
| Day-to-day level changes | 113 of 179 pairs = 63.13% | 63.1 % |
| RED share by month | 20.0, 16.1, 22.6, 14.3, 38.7, 37.9 % | same |
| Scenario RED share (S0, S1 +2/+5/+10, S2 −2/−5/−10, S3 combined) | 25.0, 41.7, 73.9, 100, 41.7, 72.8, 100, 61.7, 100, 100 % | same |
| Days occupied > available beds per scenario | 0, 0, 45, 133, 0, 45, 133, 23, 133, 180 | same |
| All scenarios combined (old default) | 71.7% / 692 scenario-day records | now labelled as an aggregate, not shown by default |
| ML test accuracy / balanced / macro-F1 | 0.481 / 0.400 / 0.327 | same |
| Permutation p / test days / majority reference | 0.234 / 27 / 0.407 | same |

No differences found. No source data was changed.

## 5. Visual validation

The Power BI preview bridge could not attach to Desktop, so pages were inspected by capturing the Power BI Desktop
window after each reload (screen captures at 100% of the 65% canvas zoom).

* Pass 1 found: blank header tile, clipped card values (theme padding), truncated labels, auto-generated subtitles,
  horizontal/vertical scrollbars, wrapped table headers. All fixed.
* Pass 2 and 3 confirmed: header period text and footer render; KPI labels wrap; white tiles gone; scenario page
  defaults to the baseline (25.0%, +0.0 pp, 0 days); model table without horizontal scroll; Reliability page clean.
* **Pass 4 (status-panel sizing, rule-table height, top-5 importance charts, two shortened KPI labels, en-GB dates)
  is generated and validated but has not yet been seen in Desktop** – the Desktop window open at the time had been
  started before the change. Re-open the PBIP and refresh to confirm.

Automated checks on the final files: `powerbi-report-author validate` – 0 errors, 0 warnings; all 133 field
references resolve to model objects; no visual overlaps or extends past the 1280 × 744 page.

Not inspected: tooltips and cross-highlighting were not exercised interactively. Navigation tabs work in Reading view
and the service; in Desktop editing view use Ctrl+click.

## 6. Publication-readiness assessment (Publish to web)

| Check | Finding |
|---|---|
| Personal / restricted data | No patient-level data. All tables are daily hospital-level aggregates (counts, occupancy) or model outputs. Hospital name "Royal Hope Hospital" appears. |
| Unused columns | 143 of 244 model columns are not used by any visual or measure (many hidden). Publish to web exposes the whole model, hidden columns included. Recommended before publishing: remove columns not needed (e.g. hyperparameters, data-quality issue text, ML scenario summary, per-row probabilities) or accept that they become public. |
| Supported visuals | Core visuals only (card, bar/column/line, 100% stacked, table, matrix, slicer, page navigator, shape, text box). No custom visuals. |
| R / Python visuals | None. |
| DirectQuery / live connection | None – all 18 tables are Import mode. |
| Confidential content | Model metadata includes a local file path (`D:\RH_ESCALATE_AI\`) in the `ProjectRoot` parameter; not shown on pages. Scheduled refresh in the service would need a gateway or a cloud data location. |
| Suitability for anonymous public access | Technically suitable, **but data clearance is not established.** The dataset is coursework material; the module leader / dataset owner must approve public release before any Publish to web embed code is created. |

**Recommendation:** until written approval exists, share through authenticated options (Power BI workspace with
named access, or the PDF/PBIX handed in for assessment). Do not create a public embed code.

## 7. Unresolved / for the user

1. Pass-4 visuals were not confirmed in Desktop (the user chose to skip the final check on 27 Nov 2026); re-open the PBIP, refresh and review before submission or publication (see §5).
2. Data cache: Desktop has not written a `.pbi/cache.abf`, so the report opens without data until **Refresh** is
   clicked. After refreshing, save; if the cache still does not appear, data is re-loaded on each open (harmless,
   about a few seconds).
3. PBIX export: not produced – it requires *File → Save as → .pbix* inside Power BI Desktop. Suggested name
   `RH_ESCALATE_AI_final.pbix` (note `*.pbix` is git-ignored).
4. Publication approval and optional removal of unused columns (§6).
5. Nothing is committed to git yet (`powerbi/` untracked, `.gitignore` modified).
