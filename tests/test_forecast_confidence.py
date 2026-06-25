import calendar
from datetime import datetime, timezone

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ai import forecast


def test_forecast_confidence_enforces_minimum_floor():
    rows = [
        ("2026-02-01T10:00:00+00:00", "expense", 120.0, "food"),
    ]
    result = forecast.predict_month_expense(
        rows,
        now=datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc),
    )

    assert result["method"].startswith("ensemble:")
    assert result["confidence"] >= 0.8
    assert result["confidence_raw"] < 0.8
    assert result["confidence_floor_applied"] is True


def test_forecast_confidence_keeps_raw_value_when_already_high():
    rows = []
    for year, month in [(2025, 8), (2025, 9), (2025, 10), (2025, 11), (2025, 12), (2026, 1), (2026, 2)]:
        last_day = calendar.monthrange(year, month)[1]
        for day in range(1, last_day + 1):
            rows.append((f"{year:04d}-{month:02d}-{day:02d}T10:00:00+00:00", "expense", 100.0, "market"))

    result = forecast.predict_month_expense(
        rows,
        now=datetime(2026, 2, 28, 12, 0, tzinfo=timezone.utc),
    )

    assert result["confidence_raw"] >= 0.8
    assert result["confidence"] == result["confidence_raw"]
    assert result["confidence_floor_applied"] is False
