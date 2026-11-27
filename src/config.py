"""Central configuration for the RH-ESCALATE AI pipeline."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
POWERBI_DIR = PROJECT_ROOT / "data" / "powerbi"
MODELS_DIR = PROJECT_ROOT / "models"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"
PROFILE_DIR = OUTPUTS_DIR / "data_profile"
FIGURES_DIR = OUTPUTS_DIR / "figures"
EVALUATION_DIR = OUTPUTS_DIR / "evaluation"
LOGS_DIR = OUTPUTS_DIR / "logs"

RANDOM_SEED = 42
MODEL_VERSION = "1.0.0"

DATE_FORMAT = "%d/%m/%Y"

EXPECTED_COLUMNS = [
    "date",
    "hospital",
    "day_of_week",
    "weekend",
    "attendances",
    "ambulance_arrivals",
    "admissions",
    "beds_open",
    "beds_occupied",
    "bed_occupancy_rate",
    "patients_waiting_over_4h",
    "patients_waiting_over_12h",
    "closure_flag",
    "escalation_level",
]

COUNT_COLUMNS = [
    "attendances",
    "ambulance_arrivals",
    "admissions",
    "beds_open",
    "beds_occupied",
    "patients_waiting_over_4h",
    "patients_waiting_over_12h",
]

# Inputs without which a forecast must not be issued as a routine/low-risk decision.
CRITICAL_INPUTS = [
    "attendances",
    "ambulance_arrivals",
    "admissions",
    "beds_open",
    "beds_occupied",
    "patients_waiting_over_4h",
    "patients_waiting_over_12h",
    "escalation_level",
]

TARGET_COLUMN = "next_day_escalation"

# Escalation levels verified as ordinal: each higher level corresponds to a strictly
# higher, non-overlapping band of same-day bed occupancy (see data profile).
ESCALATION_CLASSES = [1, 2, 3]
HIGH_ESCALATION_CLASS = 3

SPLIT_FRACTIONS = {"train": 0.70, "validation": 0.15, "test": 0.15}
CV_SPLITS = 4

# Relative cost assumption used for threshold selection: a missed escalation is treated
# as more harmful than a false alert, so thresholds maximise F-beta with beta = 2.
THRESHOLD_BETA = 2.0
LOW_CONFIDENCE_THRESHOLD = 0.50

SCENARIOS = {
    "S0": {"name": "Baseline", "demand_increase": 0.0, "bed_reduction": 0.0},
    "S1_10": {"name": "Demand surge +10%", "demand_increase": 0.10, "bed_reduction": 0.0},
    "S1_20": {"name": "Demand surge +20%", "demand_increase": 0.20, "bed_reduction": 0.0},
    "S1_30": {"name": "Demand surge +30%", "demand_increase": 0.30, "bed_reduction": 0.0},
    "S2_05": {"name": "Capacity reduction -5% beds", "demand_increase": 0.0, "bed_reduction": 0.05},
    "S2_10": {"name": "Capacity reduction -10% beds", "demand_increase": 0.0, "bed_reduction": 0.10},
    "S2_15": {"name": "Capacity reduction -15% beds", "demand_increase": 0.0, "bed_reduction": 0.15},
    "S3_10_05": {"name": "Combined stress +10% demand / -5% beds", "demand_increase": 0.10, "bed_reduction": 0.05},
    "S3_20_10": {"name": "Combined stress +20% demand / -10% beds", "demand_increase": 0.20, "bed_reduction": 0.10},
    "S3_30_15": {"name": "Combined stress +30% demand / -15% beds", "demand_increase": 0.30, "bed_reduction": 0.15},
}

# --- Primary DSS: occupancy-based escalation rule -------------------------------------------
# Thresholds are the simplest round values consistent with every historical observation.
# At 520 beds the data place the 1->2 cut-point in (478/520, 479/520] = (0.91923, 0.92115] and the
# 2->3 cut-point in [494/520, 495/520) = [0.95000, 0.95192); 494/520 = 0.95000 exactly was recorded
# as level 2, so the level-2 upper bound is inclusive. These intervals are reported as
# boundary-uncertainty zones rather than treated as identified.
ESCALATION_RULES = [
    {"rule_id": "R1_ROUTINE", "escalation_level": 1, "lower_exclusive": None, "upper_inclusive": 0.92,
     "advisory_status": "ROUTINE",
     "recommendation": "Continue routine operational monitoring of bed occupancy and ED flow."},
    {"rule_id": "R2_ELEVATED", "escalation_level": 2, "lower_exclusive": 0.92, "upper_inclusive": 0.95,
     "advisory_status": "ELEVATED",
     "recommendation": "Review operational demand and available bed capacity; prioritise discharges and patient flow actions."},
    {"rule_id": "R3_HIGH", "escalation_level": 3, "lower_exclusive": 0.95, "upper_inclusive": None,
     "advisory_status": "HIGH",
     "recommendation": "Request a management escalation review; confirm escalation readiness and capacity plans."},
]
DATA_QUALITY_RULE_ID = "R0_DATA_QUALITY"
OCCUPANCY_RATE_TOLERANCE = 0.001  # reported rate is rounded to 3 dp

RULE_SCENARIOS = {
    "S0": {"name": "Historical baseline", "occupancy_increase_pp": 0, "capacity_reduction_pct": 0},
    "S1_02": {"name": "Occupancy +2 pp", "occupancy_increase_pp": 2, "capacity_reduction_pct": 0},
    "S1_05": {"name": "Occupancy +5 pp", "occupancy_increase_pp": 5, "capacity_reduction_pct": 0},
    "S1_10": {"name": "Occupancy +10 pp", "occupancy_increase_pp": 10, "capacity_reduction_pct": 0},
    "S2_02": {"name": "Capacity -2% beds", "occupancy_increase_pp": 0, "capacity_reduction_pct": 2},
    "S2_05": {"name": "Capacity -5% beds", "occupancy_increase_pp": 0, "capacity_reduction_pct": 5},
    "S2_10": {"name": "Capacity -10% beds", "occupancy_increase_pp": 0, "capacity_reduction_pct": 10},
    "S3_02_02": {"name": "Combined +2 pp / -2% beds", "occupancy_increase_pp": 2, "capacity_reduction_pct": 2},
    "S3_05_05": {"name": "Combined +5 pp / -5% beds", "occupancy_increase_pp": 5, "capacity_reduction_pct": 5},
    "S3_10_10": {"name": "Combined +10 pp / -10% beds", "occupancy_increase_pp": 10, "capacity_reduction_pct": 10},
}
THRESHOLD_SHIFTS_PP = [-2, -1, 0, 1, 2]

# --- Experimental ML governance -------------------------------------------------------------
# Predictive skill requires a significant test-period result AND beating both baselines on balanced
# accuracy in validation and test. Operational approval additionally requires skill; it is never
# granted automatically on metrics alone in this coursework stage.
SKILL_P_VALUE = 0.05
ML_COMPONENT = "experimental_ml"
RULE_COMPONENT = "operational_rule_engine"
ML_STATUS_LABEL = "EXPERIMENTAL - NOT APPROVED FOR OPERATIONAL DECISIONS"
