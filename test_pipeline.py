import sqlite3
from contextlib import closing
from datetime import date, timedelta

import pytest

import pipeline

TODAY = date(2026, 11, 29)
NUM_CITIES = len(pipeline.CITIES)


def fake_fetch(latitude, longitude, start, end):
    """Stand-in for the API: returns one row per day in the requested range."""
    days = (end - start).days + 1
    return {
        "time": [(start + timedelta(days=i)).isoformat() for i in range(days)],
        "temperature_2m_max": [20.0] * days,
        "temperature_2m_min": [10.0] * days,
        "precipitation_sum": [0.0] * days,
    }


def query_one(db_path, sql):
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(sql).fetchone()


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.db"


def test_to_rows_maps_fields():
    daily = {
        "time": ["2026-11-01"],
        "temperature_2m_max": [15.2],
        "temperature_2m_min": [8.1],
        "precipitation_sum": [None],
    }
    assert pipeline.to_rows("Seattle", daily, "ts") == [("Seattle", "2026-11-01", 15.2, 8.1, None, "ts")]


def test_to_rows_rejects_mismatched_lengths():
    daily = {
        "time": ["2026-11-01"],
        "temperature_2m_max": [15.2, 16.0],
        "temperature_2m_min": [8.1],
        "precipitation_sum": [0.0],
    }
    with pytest.raises(ValueError):
        pipeline.to_rows("Seattle", daily, "ts")


def test_first_run_backfills_history(db_path):
    loaded = pipeline.run(db_path, today=TODAY, fetch=fake_fetch)
    assert loaded == NUM_CITIES * pipeline.BACKFILL_DAYS
    assert query_one(db_path, "SELECT COUNT(*) FROM daily_weather")[0] == NUM_CITIES * pipeline.BACKFILL_DAYS


def test_rerun_creates_no_duplicates(db_path):
    pipeline.run(db_path, today=TODAY, fetch=fake_fetch)
    pipeline.run(db_path, today=TODAY, fetch=fake_fetch)
    assert query_one(db_path, "SELECT COUNT(*) FROM daily_weather")[0] == NUM_CITIES * pipeline.BACKFILL_DAYS


def test_rerun_only_refetches_lookback_window(db_path):
    pipeline.run(db_path, today=TODAY, fetch=fake_fetch)
    loaded = pipeline.run(db_path, today=TODAY, fetch=fake_fetch)
    assert loaded == NUM_CITIES * (pipeline.LOOKBACK_DAYS + 1)


def test_later_run_adds_new_days(db_path):
    pipeline.run(db_path, today=TODAY, fetch=fake_fetch)
    pipeline.run(db_path, today=TODAY + timedelta(days=2), fetch=fake_fetch)
    assert query_one(db_path, "SELECT COUNT(*) FROM daily_weather")[0] == NUM_CITIES * (pipeline.BACKFILL_DAYS + 2)


def test_upsert_overwrites_existing_values(db_path):
    with closing(sqlite3.connect(db_path)) as conn:
        pipeline.init_db(conn)
        pipeline.load_rows(conn, [("Seattle", "2026-11-01", None, None, None, "first")])
        pipeline.load_rows(conn, [("Seattle", "2026-11-01", 12.0, 5.0, 1.2, "second")])
        row = conn.execute("SELECT temp_max_c, fetched_at FROM daily_weather").fetchone()
    assert row == (12.0, "second")


def test_successful_run_is_logged(db_path):
    pipeline.run(db_path, today=TODAY, fetch=fake_fetch)
    status, rows_loaded = query_one(db_path, "SELECT status, rows_loaded FROM pipeline_runs")
    assert status == "success"
    assert rows_loaded == NUM_CITIES * pipeline.BACKFILL_DAYS


def test_failed_run_is_logged_and_rolled_back(db_path):
    calls = {"count": 0}

    def flaky_fetch(latitude, longitude, start, end):
        # Succeed for the first two cities, then fail
        calls["count"] += 1
        if calls["count"] > 2:
            raise RuntimeError("API unavailable")
        return fake_fetch(latitude, longitude, start, end)

    with pytest.raises(RuntimeError):
        pipeline.run(db_path, today=TODAY, fetch=flaky_fetch)

    assert query_one(db_path, "SELECT status, error FROM pipeline_runs") == ("failed", "API unavailable")
    # The two cities loaded before the failure were rolled back
    assert query_one(db_path, "SELECT COUNT(*) FROM daily_weather")[0] == 0