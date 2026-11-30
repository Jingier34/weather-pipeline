import sqlite3
import sys
from datetime import date, timedelta

import pipeline

TEMP_RANGE_C = (-60.0, 60.0)
FRESHNESS_TOLERANCE_DAYS = 2


def issue(check, city, day, detail):
    return {"check": check, "city": city, "date": day, "detail": detail}


def check_missing_values(conn):
    rows = conn.execute("""
        SELECT city, date FROM daily_weather
        WHERE temp_max_c IS NULL OR temp_min_c IS NULL OR precipitation_mm IS NULL
        ORDER BY city, date
    """).fetchall()
    return [issue("missing_values", city, day, "one or more measurements are missing") for city, day in rows]


def check_temperature_order(conn):
    rows = conn.execute("""
        SELECT city, date, temp_min_c, temp_max_c FROM daily_weather
        WHERE temp_min_c > temp_max_c
        ORDER BY city, date
    """).fetchall()
    return [issue("temperature_order", city, day, f"min {low} C is above max {high} C") for city, day, low, high in rows]


def check_negative_precipitation(conn):
    rows = conn.execute("""
        SELECT city, date, precipitation_mm FROM daily_weather
        WHERE precipitation_mm < 0
        ORDER BY city, date
    """).fetchall()
    return [issue("negative_precipitation", city, day, f"precipitation is {value} mm") for city, day, value in rows]


def check_temperature_range(conn):
    low, high = TEMP_RANGE_C
    rows = conn.execute("""
        SELECT city, date, temp_min_c, temp_max_c FROM daily_weather
        WHERE temp_max_c NOT BETWEEN ? AND ? OR temp_min_c NOT BETWEEN ? AND ?
        ORDER BY city, date
    """, (low, high, low, high)).fetchall()
    return [
        issue("temperature_range", city, day, f"temperatures ({tmin}, {tmax}) C are outside {low} to {high} C")
        for city, day, tmin, tmax in rows
    ]


def check_date_gaps(conn):
    issues = []
    ranges = conn.execute("SELECT city, MIN(date), MAX(date) FROM daily_weather GROUP BY city").fetchall()
    for city, first, last in ranges:
        stored = {row[0] for row in conn.execute("SELECT date FROM daily_weather WHERE city = ?", (city,))}
        day, end = date.fromisoformat(first), date.fromisoformat(last)
        while day <= end:
            if day.isoformat() not in stored:
                issues.append(issue("date_gap", city, day.isoformat(), "no row for this date"))
            day += timedelta(days=1)
    return issues


def check_freshness(conn, today):
    # The newest data should be no older than the archive lag plus a small tolerance
    expected = today - timedelta(days=pipeline.ARCHIVE_LAG_DAYS + FRESHNESS_TOLERANCE_DAYS)
    issues = []
    for city in pipeline.CITIES:
        latest = pipeline.latest_date(conn, city)
        if latest is None:
            issues.append(issue("stale_data", city, None, "no data stored"))
        elif latest < expected:
            issues.append(issue("stale_data", city, latest.isoformat(), f"latest date is {latest}, expected {expected} or later"))
    return issues


CHECKS = [
    ("missing_values", check_missing_values),
    ("temperature_order", check_temperature_order),
    ("negative_precipitation", check_negative_precipitation),
    ("temperature_range", check_temperature_range),
    ("date_gap", check_date_gaps),
]


def run_checks(conn, today=None):
    today = today or date.today()
    issues = []
    for _, check in CHECKS:
        issues.extend(check(conn))
    issues.extend(check_freshness(conn, today))
    return issues


def main():
    if not pipeline.DB_PATH.exists():
        print("No database found. Run pipeline.py first.")
        sys.exit(1)

    conn = sqlite3.connect(pipeline.DB_PATH)
    try:
        issues = run_checks(conn)
    finally:
        conn.close()

    names = [name for name, _ in CHECKS] + ["stale_data"]
    print("Data quality report:")
    for name in names:
        count = sum(1 for item in issues if item["check"] == name)
        print(f"  {'PASS' if count == 0 else 'FAIL'}  {name:<24} {count} issue(s)")

    if issues:
        print("\nFirst issues found:")
        for item in issues[:10]:
            print(f"  [{item['check']}] {item['city']} {item['date']}: {item['detail']}")
        # A non-zero exit code lets schedulers and CI treat failed checks as a failed step
        sys.exit(1)
    print("\nAll checks passed.")


if __name__ == "__main__":
    main()