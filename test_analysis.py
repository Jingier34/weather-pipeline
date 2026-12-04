import pandas as pd

import analysis


def sample_data():
    # Three days in the same week for two cities
    dates = pd.to_datetime(["2026-11-02", "2026-11-03", "2026-11-04"] * 2)
    return pd.DataFrame({
        "city": ["A"] * 3 + ["B"] * 3,
        "date": dates,
        "temp_max_c": [10.0, 12.0, 14.0, 20.0, 22.0, 24.0],
        "temp_min_c": [5.0, 6.0, 7.0, 15.0, 15.0, 15.0],
        "precipitation_mm": [0.0, 0.5, 1.0, 2.0, 0.0, 3.0],
    })


def test_rainy_days_use_one_mm_threshold():
    summary = analysis.summarize_by_city(sample_data())
    # 0.5 mm does not count as a rainy day, 1.0 mm does
    assert summary.loc["A", "rainy_days"] == 1
    assert summary.loc["B", "rainy_days"] == 2


def test_rainy_day_threshold_is_configurable():
    summary = analysis.summarize_by_city(sample_data(), threshold=0.5)
    assert summary.loc["A", "rainy_days"] == 2


def test_summary_statistics():
    summary = analysis.summarize_by_city(sample_data())
    assert summary.loc["A", "days"] == 3
    assert summary.loc["A", "avg_high_c"] == 12.0
    assert summary.loc["A", "total_precip_mm"] == 1.5
    # Daily ranges for A are 5, 6, and 7 degrees
    assert summary.loc["A", "avg_daily_range_c"] == 6.0


def test_weekly_precipitation_totals():
    weekly = analysis.weekly_precipitation(sample_data())
    # All three days fall in the week ending Sunday, November 8
    week = pd.Timestamp("2026-11-08")
    assert weekly.loc[week, "A"] == 1.5
    assert weekly.loc[week, "B"] == 5.0

def daily_series(highs, city="A", start="2026-10-01"):
    return pd.DataFrame({
        "city": city,
        "date": pd.date_range(start, periods=len(highs)),
        "temp_max_c": highs,
        "temp_min_c": [h - 10 for h in highs],
        "precipitation_mm": 0.0,
    })


def test_flags_a_sudden_warm_day():
    # Two weeks alternating between 19 and 21 degrees, then a 30-degree day
    highs = [19.0, 21.0] * 7 + [30.0]
    anomalies = analysis.detect_temperature_anomalies(daily_series(highs))
    assert len(anomalies) == 1
    assert anomalies.loc[0, "temp_max_c"] == 30.0
    assert anomalies.loc[0, "direction"] == "warm"


def test_normal_variation_is_not_flagged():
    highs = [19.0, 21.0] * 7 + [21.0]
    assert analysis.detect_temperature_anomalies(daily_series(highs)).empty


def test_days_without_enough_history_are_not_flagged():
    # Only three earlier days, fewer than the seven required for a baseline
    highs = [19.0, 21.0, 19.0, 35.0]
    assert analysis.detect_temperature_anomalies(daily_series(highs)).empty


def test_flat_baseline_does_not_produce_infinite_scores():
    highs = [20.0] * 14 + [25.0]
    assert analysis.detect_temperature_anomalies(daily_series(highs)).empty