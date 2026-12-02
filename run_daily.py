import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime

import check_quality
import pipeline


def run_daily(db_path=pipeline.DB_PATH, today=None, fetch=pipeline.fetch_daily):
    """Load new data, then check its quality. Returns 0 on success and 1 on any failure."""
    today = today or date.today()
    print(f"=== Daily run at {datetime.now().isoformat(timespec='seconds')} ===")

    try:
        loaded = pipeline.run(db_path, today=today, fetch=fetch)
    except Exception as exc:
        print(f"Pipeline failed: {exc}")
        return 1
    print(f"Pipeline loaded {loaded} rows")

    with closing(sqlite3.connect(db_path)) as conn:
        issues = check_quality.run_checks(conn, today)
    if issues:
        print(f"Data quality: {len(issues)} issue(s) found")
        for item in issues[:10]:
            print(f"  [{item['check']}] {item['city']} {item['date']}: {item['detail']}")
        return 1

    print("Data quality: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(run_daily())