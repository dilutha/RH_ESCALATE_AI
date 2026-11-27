import numpy as np
import pytest

from src.config import ESCALATION_CLASSES
from src.decision_engine import PROBA_COLUMNS
from src.feature_engineering import build_features
from src.model_training import PersistenceBaseline, refit
from src.preprocessing import derive_occupancy_bands
from src.scenario_simulator import apply_scenario, run_scenarios, summarise_scenarios
from tests.conftest import make_operational

FALLBACK = {"high": {"threshold": None}, "elevated": {"threshold": None}}


@pytest.fixture
def setup():
    operational = make_operational(40)
    cuts = derive_occupancy_bands(operational)
    feats = build_features(operational)
    model = refit(PersistenceBaseline(), feats[feats["next_day_escalation"].notna()])
    return operational, cuts, model


def test_baseline_scenario_leaves_inputs_unchanged(setup):
    operational, cuts, _ = setup
    s0 = apply_scenario(operational, 0.0, 0.0)
    for col in ["attendances", "beds_open", "beds_occupied", "bed_occupancy_rate", "escalation_level"]:
        assert (s0[col] == operational[col]).all()
    assert (s0["displaced_patients"] == 0).all()


def test_demand_surge_scales_demand_only(setup):
    operational, cuts, _ = setup
    s1 = apply_scenario(operational, 0.2, 0.0)
    assert np.allclose(s1["attendances"], np.round(operational["attendances"] * 1.2))
    assert np.allclose(s1["admissions"], np.round(operational["admissions"] * 1.2))
    assert (s1["beds_occupied"] == operational["beds_occupied"]).all()


def test_capacity_reduction_recomputes_occupancy_consistently(setup):
    operational, cuts, _ = setup
    s2 = apply_scenario(operational, 0.0, 0.10)
    assert (s2["beds_open"] == 468).all()
    assert (s2["beds_occupied"] <= s2["beds_open"]).all()
    assert np.allclose(s2["bed_occupancy_rate"], (s2["beds_occupied"] / s2["beds_open"]).round(3))
    assert (s2["displaced_patients"] == operational["beds_occupied"] - s2["beds_occupied"]).all()
    assert (s2["bed_occupancy_rate"] >= operational["bed_occupancy_rate"]).all()
    assert (s2["escalation_level"] >= operational["escalation_level"]).all()
    # Original data must be untouched.
    assert (operational["beds_open"] == 520).all()


def test_rebuilt_features_reflect_scenario(setup):
    operational, cuts, _ = setup
    feats = build_features(apply_scenario(operational, 0.0, 0.10))
    assert np.allclose(feats["bed_headroom"], feats["beds_open"] - feats["beds_occupied"])


def test_invalid_parameters_rejected(setup):
    operational, cuts, _ = setup
    with pytest.raises(ValueError):
        apply_scenario(operational, 0.1, 1.0)


def test_run_scenarios_outputs(setup):
    operational, cuts, model = setup
    scenarios = {
        "S0": {"name": "Baseline", "demand_increase": 0.0, "bed_reduction": 0.0},
        "S2_10": {"name": "Capacity", "demand_increase": 0.0, "bed_reduction": 0.10},
    }
    results = run_scenarios(model, operational, FALLBACK, scenarios=scenarios)
    assert len(results) == 2 * len(operational)
    s0 = results[results["scenario_id"] == "S0"]
    assert np.allclose(s0[[f"delta_{c}" for c in PROBA_COLUMNS]], 0)
    assert not s0["advisory_changed"].any()
    proba = results[[f"scenario_{c}" for c in PROBA_COLUMNS]].to_numpy()
    assert np.allclose(proba.sum(axis=1), 1)
    assert set(results["scenario_predicted_class"]) <= set(ESCALATION_CLASSES)
    summary = summarise_scenarios(results)
    assert list(summary["scenario_id"]) == ["S0", "S2_10"]
    assert summary.loc[1, "pct_days_rule_level_3"] >= summary.loc[0, "pct_days_rule_level_3"]


# --- Rule-based scenarios -------------------------------------------------------------------

from src.config import ESCALATION_RULES, RULE_COMPONENT  # noqa: E402
from src.scenario_simulator import apply_rule_scenario, run_rule_scenarios  # noqa: E402


def test_rule_scenario_occupancy_recalculation():
    operational = make_operational(10)
    s = apply_rule_scenario(operational, occupancy_increase_pp=5, capacity_reduction_pct=10)
    assert (s["beds_occupied"] == operational["beds_occupied"] + 26).all()  # 5% of 520 beds
    assert (s["beds_open"] == 468).all()
    assert np.allclose(s["bed_occupancy_rate"], s["beds_occupied"] / s["beds_open"])
    assert (operational["beds_open"] == 520).all()


def test_capacity_reduction_holds_occupied_constant():
    operational = make_operational(10)
    s = apply_rule_scenario(operational, 0, 5)
    assert (s["beds_occupied"] == operational["beds_occupied"]).all()
    assert (s["beds_open"] == 494).all()


def test_rule_scenario_parameters_validated():
    with pytest.raises(ValueError):
        apply_rule_scenario(make_operational(5), -1, 0)
    with pytest.raises(ValueError):
        apply_rule_scenario(make_operational(5), 0, 100)


def test_rule_scenario_transitions():
    operational = make_operational(4)
    operational["beds_occupied"] = [470, 478, 490, 500]  # levels 1, 1, 2, 3
    operational["escalation_level"] = [1, 1, 2, 3]
    scenarios = {
        "S0": {"name": "Baseline", "occupancy_increase_pp": 0, "capacity_reduction_pct": 0},
        "S2_01": {"name": "Cut 1%", "occupancy_increase_pp": 0, "capacity_reduction_pct": 1},
    }
    out = run_rule_scenarios(operational, ESCALATION_RULES, scenarios=scenarios)
    s0 = out[out["scenario_id"] == "S0"]
    assert (s0["level_change"] == 0).all()
    assert s0["rule_transition"].tolist() == ["1->1", "1->1", "2->2", "3->3"]
    s2 = out[out["scenario_id"] == "S2_01"]  # 515 beds open
    # 478/515 = 0.9282 -> level 2; 490/515 = 0.9515 -> level 3
    assert s2["rule_transition"].tolist() == ["1->1", "1->2", "2->3", "3->3"]
    assert s2["escalated"].tolist() == [False, True, True, False]
    assert (out["component"] == RULE_COMPONENT).all()
    assert (out["scenario_type"] == "hypothetical rule stress test").all()


def test_rule_scenario_over_capacity_reported():
    operational = make_operational(3)
    operational["beds_occupied"] = [500, 505, 509]
    operational["escalation_level"] = 3
    out = run_rule_scenarios(operational, ESCALATION_RULES, scenarios={
        "S2_05": {"name": "Cut 5%", "occupancy_increase_pp": 0, "capacity_reduction_pct": 5}})
    assert (out["scenario_beds_open"] == 494).all()
    assert out["capacity_shortfall_beds"].tolist() == [6, 11, 15]
    assert (out["scenario_occupancy"] > 1).all()
    assert (out["scenario_rule_escalation_level"] == 3).all()
