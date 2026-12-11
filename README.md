# Airport Weather ETL Pipeline

An automated, idempotent ETL pipeline that extracts hourly weather observations for 10 major international airports from the free [Open-Meteo API](https://open-meteo.com/), cleans and enriches the data with Pandas and NumPy, runs automated data quality checks, loads it into a normalized PostgreSQL 16 schema, and exposes a SQL analytics layer.

## Why Weather Matters for Airline Operations

Weather is one of the leading causes of flight delays, diversions, and ground-stop events. Tracking hourly conditions at major hubs—such as low visibility (`< 5000 m`), high winds (`> 40 km/h`), and precipitation—enables operations teams to anticipate runway capacity reductions, de-icing requirements, and turnaround delays.

## Architecture

```mermaid
flowchart LR
    A[config/airports.csv] --> B[Extract: Open-Meteo API]
    B -->|Retry + Backoff| C[(data/raw/*.json)]
    B --> D[Transform: Pandas & NumPy]
    D -->|Type Cast, Clean, Derive Flags| E[Data Quality Checks]
    E -->|Critical Failure| F[Abort & Log to dq_issues]
    E -->|Pass / Warn| G[Load: PostgreSQL 16]
    G -->|Idempotent Upsert| H[(fact_weather_hourly)]
    G --> I[(pipeline_run_log & dq_issues)]
    H --> J[SQL Analytics Layer]
```

## Entity-Relationship Diagram (3NF)

```mermaid
erDiagram
    dim_airport ||--o{ fact_weather_hourly : "has observations"
    dim_weather_code ||--o{ fact_weather_hourly : "classifies"
    pipeline_run_log ||--o{ dq_issues : "records"

    dim_airport {
        char(3) iata_code PK
        varchar(150) name
        varchar(100) city
        varchar(100) country
        double latitude
        double longitude
    }

    dim_weather_code {
        int weather_code PK
        varchar(120) description
        varchar(40) category
    }

    fact_weather_hourly {
        char(3) iata_code PK,FK
        timestamptz observation_time PK
        double temperature_c
        double humidity_pct
        double precipitation_mm
        double wind_speed_kmh
        double wind_gust_kmh
        double visibility_m
        int weather_code FK
        boolean is_low_visibility
        boolean is_high_wind
        boolean is_precipitation
        timestamptz loaded_at
    }

    pipeline_run_log {
        varchar(64) run_id PK
        timestamptz started_at
        timestamptz finished_at
        varchar(20) status
        int rows_extracted
        int rows_loaded
        int rows_rejected
        text error_message
    }

    dq_issues {
        serial issue_id PK
        varchar(64) run_id FK
        varchar(100) check_name
        varchar(20) status
        int rows_affected
        text details
        timestamptz detected_at
    }
```

## Tech Stack

- **Language & Data:** Python 3.12, Pandas, NumPy, Requests
- **Database & ORM:** PostgreSQL 16 (Docker Compose), SQLAlchemy, psycopg2-binary
- **Testing:** pytest
- **Automation & CI/CD:** GitHub Actions (`ci.yml` on push/PR, `scheduled_run.yml` every 6 hours)

## Setup and Run Instructions

1. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```

2. **Start PostgreSQL 16 (mapped to host port `5433`):**
   ```bash
   docker compose up -d
   ```

3. **Install Python dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Initialize database schema and seed dimension tables:**
   ```bash
   python -m src.pipeline --init-db
   ```

5. **Run the ETL pipeline:**
   ```bash
   python -m src.pipeline
   ```

6. **Run SQL analytics queries:**
   ```bash
   python -m src.pipeline --analytics
   ```

7. **Run unit tests:**
   ```bash
   pytest -v
   ```

## Data Quality Checks

Every pipeline run executes structured data quality checks before loading:
- **Non-empty check (Critical):** Aborts if 0 rows are produced.
- **Schema check (Critical):** Verifies all required columns and `observation_time` datetime dtype.
- **Null check:** Flags missing values in required measurement columns.
- **Range check:** Validates temperature (`-60` to `60 °C`), humidity (`0` to `100 %`), and wind speed (`>= 0 km/h`).
- **Duplicate check:** Ensures uniqueness on `(iata_code, observation_time)`.
- **Row-count check:** Verifies each airport has ~48 hourly rows (`past_days=1` + `forecast_days=1`).

Non-passing checks are persisted to `dq_issues`, and critical failures abort the run with a non-zero exit code.

## Design Decisions

- **Idempotent Upserts:** `fact_weather_hourly` uses `INSERT ... ON CONFLICT (iata_code, observation_time) DO UPDATE` so re-running the pipeline updates existing forecasts without creating duplicates.
- **Normalized 3NF Schema:** Separates static airport metadata (`dim_airport`) and WMO weather code lookups (`dim_weather_code`) from hourly observations (`fact_weather_hourly`).
- **Retry with Exponential Backoff:** `src/extract.py` retries transient HTTP/network errors up to 3 times and skips individual failing airports instead of crashing the entire run.
- **Raw Data Retention:** Raw JSON responses are saved to `data/raw/<iata>_<timestamp>.json` (gitignored) for auditability and replayability.
- **Port Mapping:** Docker Compose maps host port `5433` to container port `5432` to avoid conflicts with any local PostgreSQL instance on `5432`.

## Sample Output (Real Run)

```text
2026-12-11 22:08:58 | INFO     | airport_weather_etl.extract | Extraction complete: 10/10 airports succeeded.
2026-12-11 22:08:58 | INFO     | airport_weather_etl | Transformed 480 hourly weather rows.
2026-12-11 22:08:58 | INFO     | airport_weather_etl | DQ Check [non_empty_check] -> PASS (rows_affected=480): DataFrame contains 480 rows.
2026-12-11 22:08:58 | INFO     | airport_weather_etl | DQ Check [schema_check] -> PASS (rows_affected=0): All required columns and dtypes are valid.
2026-12-11 22:08:58 | INFO     | airport_weather_etl | DQ Check [null_check] -> PASS (rows_affected=0): No null values in required columns.
2026-12-11 22:08:58 | INFO     | airport_weather_etl | DQ Check [range_check] -> PASS (rows_affected=0): All temperature, humidity, and wind speed values are within valid bounds.
2026-12-11 22:08:58 | INFO     | airport_weather_etl | DQ Check [duplicate_check] -> PASS (rows_affected=0): No duplicate (iata_code, observation_time) keys found.
2026-12-11 22:08:58 | INFO     | airport_weather_etl | DQ Check [row_count_check] -> PASS (rows_affected=0): All 10 airports have expected row counts (~48).
2026-12-11 22:08:59 | INFO     | airport_weather_etl.load | Upserted 480 rows into fact_weather_hourly.
```

Sample Analytics Output (Query 1 — Rolling 24h Avg Wind Speed, & Query 8 — Pipeline Health Summary):
```text
iata_code          observation_time  wind_speed_kmh  rolling_24h_avg_wind_kmh
      BLR 2026-12-11 17:00:00+00:00             9.0                     10.70
      BLR 2026-12-11 16:00:00+00:00             9.0                     10.64
      BLR 2026-12-11 15:00:00+00:00            10.3                     10.60
```
```text
 total_runs  successful_runs  success_rate_pct  avg_rows_loaded                 last_finished_at
          2                2             100.0            480.0 2026-12-11 16:38:59.058872+00:00
```

## Future Improvements

- Orchestrate the pipeline with **Apache Airflow** or **Prefect** for DAG-level retries and alerting.
- Scale historical backfills using **PySpark** and **Parquet** partitioned by date/airport.
- Load into a cloud data warehouse (**BigQuery** or **Snowflake**) with **dbt** for downstream modeling.
- Enrich weather observations with live flight delay/status data from the **OpenSky Network API**.
