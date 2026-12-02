# Weather Pipeline

![Tests](https://github.com/Jingier34/weather-pipeline/actions/workflows/tests.yml/badge.svg)

A data pipeline that collects daily weather data for five U.S. cities from the Open-Meteo historical weather API, stores it in SQLite, validates it with automated data quality checks, and presents it in an interactive Streamlit dashboard.

## How It Works

1. **Ingestion** (`pipeline.py`): fetches daily maximum and minimum temperature and precipitation for each city. The first run backfills 90 days; later runs load only new days.
2. **Quality checks** (`check_quality.py`): validates the stored data and exits with an error code if any check fails.
3. **Daily run** (`run_daily.py`): runs ingestion followed by the quality checks, and reports failure if either step fails.
4. **Dashboard** (`dashboard.py`): interactive charts and summaries, plus quality check results and pipeline run history.

## Data Model

`daily_weather` holds one row per city per day, keyed on `(city, date)`.

| Column | Type | Description |
|---|---|---|
| `city` | text | City name |
| `date` | text | ISO date (YYYY-MM-DD) |
| `temp_max_c` | real | Daily maximum temperature, °C |
| `temp_min_c` | real | Daily minimum temperature, °C |
| `precipitation_mm` | real | Daily precipitation, mm |
| `fetched_at` | text | UTC timestamp of when the row was last fetched |

`pipeline_runs` records every run with its start and end time, status, row count, and error message if it failed.

## Design Decisions

- **Idempotent loads.** Rows are upserted on `(city, date)`, so rerunning the pipeline never creates duplicates.
- **Incremental loading with a lookback.** Each run starts from the latest stored date and re-fetches the previous three days, picking up values the archive filled in or revised after they were first loaded.
- **Archive lag.** The archive API publishes data several days late, so the pipeline requests data up to seven days before the current date.
- **All-or-nothing runs.** All cities are committed in a single transaction, so a failed run leaves no partial data. The run log is committed separately, so failures are still recorded.
- **Units in column names**, since the API response does not carry units with each value.
- **Rainy days use a 1 mm threshold**, a common meteorological definition, so trace amounts are not counted.
- **Testable by design.** The API client is passed into the pipeline as a parameter, so tests use a fake client with no network access. Dashboard calculations live in a separate module so they can be unit tested apart from the Streamlit page.

## Data Quality Checks

| Check | Flags |
|---|---|
| `missing_values` | Any measurement that is null |
| `temperature_order` | A minimum temperature above the maximum |
| `negative_precipitation` | Precipitation below zero |
| `temperature_range` | Temperatures outside -60 °C to 60 °C |
| `date_gap` | A missing date within a city's date range |
| `stale_data` | A city whose newest data is older than the archive lag plus two days, or a city with no data |

## Example Findings (August 25 to November 22, 2026)

- Daily highs fell steadily through the fall in every city except Miami, which stayed between roughly 25 and 30 °C.
- Miami recorded at least 1 mm of precipitation on 72 of 90 days, with 750 mm in total, several times more than any other city.
- Denver had the largest average gap between daily high and low temperatures (14.1 °C), consistent with its high altitude and dry air.

## Setup

```bash
git clone https://github.com/Jingier34/weather-pipeline.git
cd weather-pipeline
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
python run_daily.py              # load new data and run quality checks
streamlit run dashboard.py       # open the dashboard at http://localhost:8501
```

To run the pipeline every morning at 9:00 with cron, add this line using `crontab -e`, adjusting the path:

```
0 9 * * * cd /path/to/weather-pipeline && venv/bin/python run_daily.py >> data/run_daily.log 2>&1
```

## Project Structure

| File | Purpose |
|---|---|
| `explore_api.py` | Initial exploration of the API response |
| `pipeline.py` | Ingestion, schema, and run logging |
| `check_quality.py` | Data quality checks |
| `run_daily.py` | Runs ingestion and quality checks together |
| `analysis.py` | Summary calculations used by the dashboard |
| `dashboard.py` | Streamlit dashboard |
| `test_*.py` | Tests for each module |

## Running Tests

```bash
pytest -v
```

Tests use temporary databases and a fake API client, and run automatically on every push via GitHub Actions.