import pandas as pd

from src.config import EXPECTED_COLUMNS
from src.data_loader import discover_dataset, load_dataset, normalise_columns, parse_dates
from src.data_validation import check_required_columns, date_gaps, find_duplicate_hospital_dates, validate_dataset


def test_real_dataset_loads_with_all_expected_columns():
    df, mapping, path = load_dataset()
    assert path == discover_dataset()
    assert len(df) > 0
    assert check_required_columns(df) == ([], [])
    assert pd.api.types.is_datetime64_any_dtype(df["date"])
    assert df["date"].notna().all()


def test_column_normalisation_handles_spaces_and_case():
    raw = pd.DataFrame(columns=[" Date ", "Hospital", "Beds Occupied", "Bed-Occupancy Rate"])
    df, mapping = normalise_columns(raw)
    assert list(df.columns) == ["date", "hospital", "beds_occupied", "bed_occupancy_rate"]
    assert mapping["Beds Occupied"] == "beds_occupied"


def test_missing_required_column_is_an_error(operational):
    report = validate_dataset(operational.drop(columns="admissions"))
    assert report.has_errors
    missing, _ = check_required_columns(operational.drop(columns="admissions"))
    assert missing == ["admissions"]


def test_uk_dates_parsed_day_first_and_bad_dates_flagged():
    df = parse_dates(pd.DataFrame({"date": ["01/11/2024", "13/11/2024", "not a date"]}))
    assert df["date"].iloc[1] == pd.Timestamp("2024-11-13")
    assert df["date"].isna().sum() == 1


def test_duplicate_hospital_dates_detected(operational):
    dup = pd.concat([operational, operational.iloc[[3]]], ignore_index=True)
    assert len(find_duplicate_hospital_dates(dup)) == 2
    assert validate_dataset(dup).has_errors


def test_date_gap_detected(operational):
    gapped = operational.drop(index=10)
    gaps = date_gaps(gapped)
    assert len(gaps) == 1 and gaps["gap_days"].iloc[0] == 2


def test_clean_synthetic_data_passes_core_checks(operational):
    report = validate_dataset(operational)
    assert not report.has_errors
    assert report.facts["occupancy_scale"] == "proportion"
    assert set(EXPECTED_COLUMNS) <= set(operational.columns)
