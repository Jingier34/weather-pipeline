from datetime import date, timedelta

import run_daily

TODAY = date(2026, 12, 2)


def make_fetch(temp_min_c=10.0):
    def fetch(latitude, longitude, start, end):
        days = (end - start).days + 1
        return {
            "time": [(start + timedelta(days=i)).isoformat() for i in range(days)],
            "temperature_2m_max": [20.0] * days,
            "temperature_2m_min": [temp_min_c] * days,
            "precipitation_sum": [0.0] * days,
        }
    return fetch


def test_successful_run_returns_zero(tmp_path):
    assert run_daily.run_daily(tmp_path / "test.db", today=TODAY, fetch=make_fetch()) == 0


def test_pipeline_failure_returns_one(tmp_path):
    def failing_fetch(latitude, longitude, start, end):
        raise RuntimeError("API unavailable")

    assert run_daily.run_daily(tmp_path / "test.db", today=TODAY, fetch=failing_fetch) == 1


def test_quality_failure_returns_one(tmp_path):
    # Minimum temperatures above the maximum should fail the quality checks
    assert run_daily.run_daily(tmp_path / "test.db", today=TODAY, fetch=make_fetch(temp_min_c=30.0)) == 1
