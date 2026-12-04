import sqlite3
from contextlib import closing

import pandas as pd
import streamlit as st

import analysis
import check_quality
import pipeline

st.set_page_config(page_title="Weather Pipeline Dashboard", layout="wide")
st.title("Weather Pipeline Dashboard")

if not pipeline.DB_PATH.exists():
    st.error("No database found. Run pipeline.py first.")
    st.stop()


@st.cache_data(ttl=600)
def load_weather():
    with closing(sqlite3.connect(pipeline.DB_PATH)) as conn:
        return pd.read_sql(
            "SELECT city, date, temp_max_c, temp_min_c, precipitation_mm FROM daily_weather ORDER BY date",
            conn,
            parse_dates=["date"],
        )


@st.cache_data(ttl=600)
def load_runs():
    with closing(sqlite3.connect(pipeline.DB_PATH)) as conn:
        return pd.read_sql(
            "SELECT started_at, finished_at, status, rows_loaded, error FROM pipeline_runs ORDER BY id DESC LIMIT 10",
            conn,
        )


def load_quality_issues():
    with closing(sqlite3.connect(pipeline.DB_PATH)) as conn:
        return check_quality.run_checks(conn)


data = load_weather()

# Sidebar filters
cities = sorted(data["city"].unique())
selected_cities = st.sidebar.multiselect("Cities", cities, default=cities)
first_day, last_day = data["date"].min().date(), data["date"].max().date()
# Default to the range every city has data for, so city totals are comparable
common_start = data.groupby("city")["date"].min().max().date()
date_range = st.sidebar.date_input("Date range", (common_start, last_day), min_value=first_day, max_value=last_day)

if len(date_range) != 2 or not selected_cities:
    st.info("Select at least one city and a start and end date.")
    st.stop()

start, end = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1])
filtered = data[data["city"].isin(selected_cities) & data["date"].between(start, end)]
st.caption(f"Showing {len(filtered)} daily records from {date_range[0]} to {date_range[1]}")

st.subheader("Summary by city")
st.caption(f"Rainy days count days with at least {analysis.RAINY_DAY_THRESHOLD_MM} mm of precipitation.")
st.dataframe(analysis.summarize_by_city(filtered), width="stretch")

left, right = st.columns(2)
with left:
    st.subheader("Daily high temperature (°C)")
    st.line_chart(filtered.pivot(index="date", columns="city", values="temp_max_c"))
with right:
    st.subheader("Weekly precipitation (mm)")
    st.bar_chart(analysis.weekly_precipitation(filtered))

st.subheader("Temperature anomalies")
st.caption(
    "Days whose high temperature is at least 2 standard deviations from the city's average "
    "over the previous 14 days."
)
# Detect on the full history so the baseline is available at the start of the selected range
anomalies = analysis.detect_temperature_anomalies(data)
anomalies = anomalies[anomalies["city"].isin(selected_cities) & anomalies["date"].between(start, end)]
if anomalies.empty:
    st.write("No anomalies in the selected range.")
else:
    st.dataframe(anomalies.assign(date=anomalies["date"].dt.date), width="stretch")

st.subheader("Data quality")
issues = load_quality_issues()
if issues:
    st.error(f"{len(issues)} data quality issue(s) found")
    st.dataframe(pd.DataFrame(issues), width="stretch")
else:
    st.success("All data quality checks passed.")

st.subheader("Recent pipeline runs")
st.dataframe(load_runs(), width="stretch")