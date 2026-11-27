# RH-ESCALATE AI - Data Profile

- Source file: `Royal_Hope_Hospital_Daily_Sitrep.csv` (read-only; never modified)
- Dimensions: 180 rows x 14 columns
- Date range: 2024-11-01 to 2025-04-29
- Hospitals: ['Royal Hope Hospital']
- Escalation level counts: {1: 86, 2: 49, 3: 45}
- Closure flag counts: {0: 180}
- Occupancy rate scale: proportion (max recomputation error 0.00046)

## Column mapping (original -> normalised)

| Original | Normalised |
|---|---|
| date | date |
| hospital | hospital |
| day_of_week | day_of_week |
| weekend | weekend |
| attendances | attendances |
| ambulance_arrivals | ambulance_arrivals |
| admissions | admissions |
| beds_open | beds_open |
| beds_occupied | beds_occupied |
| bed_occupancy_rate | bed_occupancy_rate |
| patients_waiting_over_4h | patients_waiting_over_4h |
| patients_waiting_over_12h | patients_waiting_over_12h |
| closure_flag | closure_flag |
| escalation_level | escalation_level |

## Validation checks

| Check | Passed | Severity | Detail |
|---|---|---|---|
| required_columns | True | error | missing=[], unexpected=[] |
| missing_values | True | warning | 0 missing cells |
| date_parsing | True | error | 0 unparseable dates |
| duplicate_records | True | warning | 0 fully duplicated rows |
| duplicate_hospital_date | True | error | 0 rows share a hospital+date key |
| date_continuity | True | warning | 0 non-consecutive gaps: [] |
| hospital_identifiers | True | warning | 1 hospital(s): ['Royal Hope Hospital'] |
| numeric_types | True | error | all operational columns numeric |
| closure_flag_variation | False | warning | closure_flag values {0: 180}; constant column carries no information |
| beds_open_variation | False | warning | beds_open unique values [520] |
| non_negative_counts | True | error | negative counts: {'attendances': 0, 'ambulance_arrivals': 0, 'admissions': 0, 'beds_open': 0, 'beds_occupied': 0, 'patients_waiting_over_4h': 0, 'patients_waiting_over_12h': 0} |
| occupied_not_above_open | True | warning | 0 rows with beds_occupied > beds_open |
| occupancy_consistency | True | warning | max |occupied/open - rate| = 0.00046 |
| waits_nested | True | warning | 0 rows with 12h waits > 4h waits |
| admissions_le_attendances | True | warning | 0 rows with admissions > attendances |
| ambulance_arrivals_le_attendances | True | warning | 0 rows with ambulance_arrivals > attendances |
| day_of_week_consistency | True | warning | 0 mismatches (0 = Monday) |
| weekend_consistency | True | warning | 0 mismatches |
| escalation_ordinal_evidence | True | info | occupancy bands per escalation level are strictly increasing and non-overlapping |

## Escalation level vs same-day bed occupancy

| Level | Min occupancy | Max occupancy |
|---|---|---|
| 1 | 0.881 | 0.919 |
| 2 | 0.921 | 0.950 |
| 3 | 0.952 | 0.979 |

The recorded escalation level is fully separated by same-day bed occupancy. This supports treating
levels as ordinal (1 < 2 < 3), and shows that the recorded level behaves like an occupancy-banded
trigger. It is a data-derived observation, not a documented Royal Hope Hospital policy.

## Day-to-day persistence (feasibility of next-day prediction)

Escalation transitions, today (rows) -> tomorrow (columns):

```
tomorrow  1.0  2.0  3.0
today                  
1          42   18   25
2          24   15   10
3          20   16    9
```

Lag-1 autocorrelation: {'day_of_week': 0.248, 'weekend': 0.295, 'attendances': -0.003, 'ambulance_arrivals': 0.091, 'admissions': -0.007, 'beds_occupied': -0.001, 'bed_occupancy_rate': -0.002, 'patients_waiting_over_4h': -0.019, 'patients_waiting_over_12h': -0.057, 'escalation_level': -0.028}

Lag-1 autocorrelations are close to zero for every operational variable, including occupancy and
the escalation level itself. Next-day escalation is therefore expected to be very hard to predict
from end-of-day information; model results must be interpreted against baselines.

## Warnings

- [warning] closure_flag_variation: closure_flag values {0: 180}; constant column carries no information
- [warning] beds_open_variation: beds_open unique values [520]

## Handling decisions

- No rows removed or values altered: no missing values, duplicates or impossible values were found.
- `closure_flag` is constant (0) and `beds_open` is constant (520): both are kept in the operational
  export but excluded as model inputs because they carry no variation. `beds_open` is still used to
  derive occupancy and headroom, and is varied in capacity scenarios.
- The 12h wait count never exceeds the 4h count, consistent with 12h waits being a subset of 4h waits.
  This is not documented in the source and is treated as an assumption.