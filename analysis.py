import pandas as pd

# A day counts as rainy only with at least 1 mm, a common meteorological threshold
RAINY_DAY_THRESHOLD_MM = 1.0


def summarize_by_city(data, threshold=RAINY_DAY_THRESHOLD_MM):
    """Per-city summary statistics for the given daily weather rows."""
    summary = data.groupby("city").agg(
        days=("date", "count"),
        avg_high_c=("temp_max_c", "mean"),
        avg_low_c=("temp_min_c", "mean"),
        total_precip_mm=("precipitation_mm", "sum"),
        rainy_days=("precipitation_mm", lambda s: int((s >= threshold).sum())),
    )
    daily_range = (data["temp_max_c"] - data["temp_min_c"]).groupby(data["city"]).mean()
    summary["avg_daily_range_c"] = daily_range
    return summary.round(1)


def weekly_precipitation(data):
    """Total precipitation per week, with one column per city."""
    return (
        data.set_index("date")
        .groupby("city")["precipitation_mm"]
        .resample("W")
        .sum()
        .unstack(level="city")
        .fillna(0)
    )


def detect_temperature_anomalies(data, window=14, threshold=2.0, min_periods=7):
    """Days whose high temperature deviates sharply from the city's recent baseline.

    The baseline is the mean and standard deviation of the previous `window` days,
    excluding the day itself, so an extreme day does not dilute its own anomaly score.
    """
    data = data.sort_values(["city", "date"]).copy()
    previous_days = data.groupby("city")["temp_max_c"].shift(1)
    rolling = previous_days.groupby(data["city"]).rolling(window, min_periods=min_periods)
    baseline_mean = rolling.mean().reset_index(level=0, drop=True)
    baseline_std = rolling.std().reset_index(level=0, drop=True)
    # A perfectly flat baseline has no spread, so a z-score is undefined rather than infinite
    baseline_std = baseline_std.where(baseline_std > 0)

    data["baseline_c"] = baseline_mean
    data["z_score"] = (data["temp_max_c"] - baseline_mean) / baseline_std
    anomalies = data[data["z_score"].abs() >= threshold].copy()
    anomalies["direction"] = anomalies["z_score"].map(lambda z: "warm" if z > 0 else "cold")
    columns = ["city", "date", "temp_max_c", "baseline_c", "z_score", "direction"]
    return anomalies[columns].round({"temp_max_c": 2, "baseline_c": 2, "z_score": 2}).reset_index(drop=True)