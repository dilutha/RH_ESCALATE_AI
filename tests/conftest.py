import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def make_operational(n_days: int = 30, hospital: str = "Test Hospital", start: str = "2024-11-01", seed: int = 0) -> pd.DataFrame:
    """Small synthetic sitrep frame that satisfies the expected schema."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=n_days, freq="D")
    occupied = rng.integers(460, 510, n_days)
    rate = (occupied / 520).round(3)
    level = np.where(rate > 0.951, 3, np.where(rate > 0.92, 2, 1))
    waits_4h = rng.integers(120, 200, n_days)
    return pd.DataFrame({
        "date": dates,
        "hospital": hospital,
        "day_of_week": dates.day_of_week,
        "weekend": (dates.day_of_week >= 5).astype(int),
        "attendances": rng.integers(300, 500, n_days),
        "ambulance_arrivals": rng.integers(90, 160, n_days),
        "admissions": rng.integers(60, 110, n_days),
        "beds_open": 520,
        "beds_occupied": occupied,
        "bed_occupancy_rate": rate,
        "patients_waiting_over_4h": waits_4h,
        "patients_waiting_over_12h": rng.integers(4, 15, n_days),
        "closure_flag": 0,
        "escalation_level": level,
    })


@pytest.fixture
def operational() -> pd.DataFrame:
    return make_operational()
