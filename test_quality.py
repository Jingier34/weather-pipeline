import sqlite3
from datetime import date, timedelta

import pytest

import check_quality
import pipeline

TODAY = date(2026, 11, 30)
LATEST = TODAY - timedelta(days=pipeline.ARCHIVE_LAG_DAYS)
DAYS = 10


@pytest.fixture
def conn(tmp_path):
    """A database with 10 days of clean data for every city, ending at the expected latest date."""
    connection = sqlite3.connect(tmp_path / "test.db")
    pipeline.init_db(connection)
    rows = [
        (city, (LATEST - timedelta(days=i)).isoformat(), 20.0, 10.0, 0.0, "ts")
        for city in pipeline.CITIES
        for i in range(DAYS)
    ]
    pipeline.load_rows(connection, rows)
    yield connection
    connection.close()


def checks_found(conn, today=TODAY):
    return {item["check"] for item in check_quality.run_checks(conn, today)}


def test_clean_data_passes(conn):
    assert check_quality.run_checks(conn, TODAY) == []


def test_detects_missing_values(conn):
    conn.execute("UPDATE daily_weather SET temp_max_c = NULL WHERE city = 'Seattle' AND date = ?", (LATEST.isoformat(),))
    assert checks_found(conn) == {"missing_values"}


def test_detects_min_above_max(conn):
    conn.execute("UPDATE daily_weather SET temp_min_c = 25.0 WHERE city = 'Miami' AND date = ?", (LATEST.isoformat(),))
    assert checks_found(conn) == {"temperature_order"}


def test_detects_negative_precipitation(conn):
    conn.execute("UPDATE daily_weather SET precipitation_mm = -1.0 WHERE city = 'Denver' AND date = ?", (LATEST.isoformat(),))
    assert checks_found(conn) == {"negative_precipitation"}


def test_detects_out_of_range_temperature(conn):
    conn.execute("UPDATE daily_weather SET temp_max_c = 75.0 WHERE city = 'Chicago' AND date = ?", (LATEST.isoformat(),))
    assert checks_found(conn) == {"temperature_range"}


def test_detects_date_gap(conn):
    gap_day = (LATEST - timedelta(days=5)).isoformat()
    conn.execute("DELETE FROM daily_weather WHERE city = 'New York' AND date = ?", (gap_day,))
    issues = check_quality.run_checks(conn, TODAY)
    assert [(item["check"], item["city"], item["date"]) for item in issues] == [("date_gap", "New York", gap_day)]


def test_detects_stale_data(conn):
    # Ten days later with no new loads, every city is out of date
    issues = check_quality.run_checks(conn, TODAY + timedelta(days=10))
    assert {item["check"] for item in issues} == {"stale_data"}
    assert len(issues) == len(pipeline.CITIES)


def test_detects_city_with_no_data(conn):
    conn.execute("DELETE FROM daily_weather WHERE city = 'Denver'")
    issues = check_quality.run_checks(conn, TODAY)
    assert [(item["check"], item["city"], item["detail"]) for item in issues] == [("stale_data", "Denver", "no data stored")]