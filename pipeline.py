import json
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY_FIELDS = ["temperature_2m_max", "temperature_2m_min", "precipitation_sum"]

CITIES_PATH = Path(__file__).parent / "cities.json"
DB_PATH = Path("data/weather.db")
BACKFILL_DAYS = 90       # How much history to load for a city the first time it is seen
ARCHIVE_LAG_DAYS = 7     # The archive API publishes data a few days late
LOOKBACK_DAYS = 3        # Re-fetch recent days in case they were missing or revised

MAX_RETRIES = 3
BACKOFF_SECONDS = 1.0
# Server-side or rate-limit errors that may succeed on a later attempt
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def load_cities(path=CITIES_PATH):
    with open(path) as f:
        config = json.load(f)
    return {name: (coords["latitude"], coords["longitude"]) for name, coords in config.items()}


CITIES = load_cities()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS daily_weather (
            city TEXT NOT NULL,
            date TEXT NOT NULL,          -- ISO format (YYYY-MM-DD), which sorts chronologically
            temp_max_c REAL,
            temp_min_c REAL,
            precipitation_mm REAL,
            fetched_at TEXT NOT NULL,
            PRIMARY KEY (city, date)
        );
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL,
            rows_loaded INTEGER DEFAULT 0,
            error TEXT
        );
    """)


def get_with_retries(url, params, retries=MAX_RETRIES, backoff=BACKOFF_SECONDS, get=requests.get, sleep=time.sleep):
    """GET a URL, retrying transient failures with exponential backoff (1s, 2s, 4s, ...)."""
    for attempt in range(retries + 1):
        is_last_attempt = attempt == retries
        try:
            response = get(url, params=params, timeout=30)
        except (requests.ConnectionError, requests.Timeout):
            if is_last_attempt:
                raise
        else:
            if response.status_code not in RETRYABLE_STATUS_CODES or is_last_attempt:
                # Success, a non-retryable error such as 404, or out of retries
                response.raise_for_status()
                return response
        sleep(backoff * 2 ** attempt)


def fetch_daily(latitude, longitude, start, end):
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "daily": ",".join(DAILY_FIELDS),
        "timezone": "auto",
    }
    return get_with_retries(ARCHIVE_URL, params).json()["daily"]


def to_rows(city, daily, fetched_at):
    dates = daily["time"]
    for field in DAILY_FIELDS:
        if len(daily[field]) != len(dates):
            raise ValueError(f"{field} has {len(daily[field])} values for {len(dates)} dates")
    return [
        (
            city,
            dates[i],
            daily["temperature_2m_max"][i],
            daily["temperature_2m_min"][i],
            daily["precipitation_sum"][i],
            fetched_at,
        )
        for i in range(len(dates))
    ]


def load_rows(conn, rows):
    # Upsert: insert new days, overwrite days that already exist, so reruns never create duplicates
    conn.executemany(
        """
        INSERT INTO daily_weather (city, date, temp_max_c, temp_min_c, precipitation_mm, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (city, date) DO UPDATE SET
            temp_max_c = excluded.temp_max_c,
            temp_min_c = excluded.temp_min_c,
            precipitation_mm = excluded.precipitation_mm,
            fetched_at = excluded.fetched_at
        """,
        rows,
    )
    return len(rows)


def latest_date(conn, city):
    value = conn.execute("SELECT MAX(date) FROM daily_weather WHERE city = ?", (city,)).fetchone()[0]
    return date.fromisoformat(value) if value else None


def compute_window(latest, today):
    end = today - timedelta(days=ARCHIVE_LAG_DAYS)
    if latest is None:
        start = end - timedelta(days=BACKFILL_DAYS - 1)
    else:
        start = latest - timedelta(days=LOOKBACK_DAYS)
    if start > end:
        return None
    return start, end


def run(db_path=DB_PATH, today=None, fetch=fetch_daily):
    today = today or date.today()
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        init_db(conn)
        run_id = conn.execute(
            "INSERT INTO pipeline_runs (started_at, status) VALUES (?, 'running')", (now_iso(),)
        ).lastrowid
        conn.commit()

        total = 0
        try:
            for city, (latitude, longitude) in CITIES.items():
                window = compute_window(latest_date(conn, city), today)
                if window is None:
                    continue
                start, end = window
                rows = to_rows(city, fetch(latitude, longitude, start, end), now_iso())
                total += load_rows(conn, rows)
                print(f"{city}: loaded {len(rows)} rows ({start} to {end})")
            # Commit all cities together, so a failed run leaves no partial data behind
            conn.execute(
                "UPDATE pipeline_runs SET finished_at = ?, status = 'success', rows_loaded = ? WHERE id = ?",
                (now_iso(), total, run_id),
            )
            conn.commit()
        except Exception as exc:
            conn.rollback()
            conn.execute(
                "UPDATE pipeline_runs SET finished_at = ?, status = 'failed', error = ? WHERE id = ?",
                (now_iso(), str(exc), run_id),
            )
            conn.commit()
            raise
        return total
    finally:
        conn.close()


def main():
    total = run()
    print(f"\nRun complete: {total} rows loaded")
    conn = sqlite3.connect(DB_PATH)
    try:
        print("\nRows stored per city:")
        query = "SELECT city, COUNT(*), MIN(date), MAX(date) FROM daily_weather GROUP BY city ORDER BY city"
        for city, count, first, last in conn.execute(query):
            print(f"  {city:<9} {count} days ({first} to {last})")
    finally:
        conn.close()


if __name__ == "__main__":
    main()