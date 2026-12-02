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