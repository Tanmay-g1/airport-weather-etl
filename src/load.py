"""Load transformed weather data, dimension seeds, and logs into PostgreSQL."""

from datetime import datetime
import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.quality import QualityCheckResult

logger = logging.getLogger("airport_weather_etl.load")

WMO_WEATHER_CODES = [
    (0, "Clear sky", "Clear"),
    (1, "Mainly clear", "Clear"),
    (2, "Partly cloudy", "Cloudy"),
    (3, "Overcast", "Cloudy"),
    (45, "Fog", "Fog"),
    (48, "Depositing rime fog", "Fog"),
    (51, "Light drizzle", "Drizzle"),
    (53, "Moderate drizzle", "Drizzle"),
    (55, "Dense drizzle", "Drizzle"),
    (56, "Light freezing drizzle", "Freezing Drizzle"),
    (57, "Dense freezing drizzle", "Freezing Drizzle"),
    (61, "Slight rain", "Rain"),
    (63, "Moderate rain", "Rain"),
    (65, "Heavy rain", "Rain"),
    (66, "Light freezing rain", "Freezing Rain"),
    (67, "Heavy freezing rain", "Freezing Rain"),
    (71, "Slight snow fall", "Snow"),
    (73, "Moderate snow fall", "Snow"),
    (75, "Heavy snow fall", "Snow"),
    (77, "Snow grains", "Snow"),
    (80, "Slight rain showers", "Rain Showers"),
    (81, "Moderate rain showers", "Rain Showers"),
    (82, "Violent rain showers", "Rain Showers"),
    (85, "Slight snow showers", "Snow Showers"),
    (86, "Heavy snow showers", "Snow Showers"),
    (95, "Thunderstorm", "Thunderstorm"),
    (96, "Thunderstorm with slight hail", "Thunderstorm"),
    (99, "Thunderstorm with heavy hail", "Thunderstorm"),
]


def init_database(
    engine: Engine,
    schema_path: str = "sql/schema.sql",
    airports_csv: str = "config/airports.csv",
) -> None:
    """Create database tables and seed dimension tables."""
    schema_sql = Path(schema_path).read_text(encoding="utf-8")
    with engine.begin() as conn:
        for statement in schema_sql.split(";"):
            stmt = statement.strip()
            if stmt:
                conn.execute(text(stmt))

        airports_df = pd.read_csv(airports_csv)
        airport_upsert = text(
            """
            INSERT INTO dim_airport (iata_code, name, city, country, latitude, longitude)
            VALUES (:iata_code, :name, :city, :country, :latitude, :longitude)
            ON CONFLICT (iata_code) DO UPDATE SET
                name = EXCLUDED.name,
                city = EXCLUDED.city,
                country = EXCLUDED.country,
                latitude = EXCLUDED.latitude,
                longitude = EXCLUDED.longitude;
            """
        )
        for _, row in airports_df.iterrows():
            conn.execute(
                airport_upsert,
                {
                    "iata_code": str(row["iata_code"]).strip().upper(),
                    "name": str(row["name"]),
                    "city": str(row["city"]),
                    "country": str(row["country"]),
                    "latitude": float(row["latitude"]),
                    "longitude": float(row["longitude"]),
                },
            )

        wmo_upsert = text(
            """
            INSERT INTO dim_weather_code (weather_code, description, category)
            VALUES (:weather_code, :description, :category)
            ON CONFLICT (weather_code) DO UPDATE SET
                description = EXCLUDED.description,
                category = EXCLUDED.category;
            """
        )
        for code, desc, cat in WMO_WEATHER_CODES:
            conn.execute(
                wmo_upsert,
                {"weather_code": code, "description": desc, "category": cat},
            )

    logger.info("Database schema initialized and dimension tables seeded.")


def log_pipeline_run(
    engine: Engine,
    run_id: str,
    started_at: datetime,
    finished_at: datetime | None,
    status: str,
    rows_extracted: int = 0,
    rows_loaded: int = 0,
    rows_rejected: int = 0,
    error_message: str | None = None,
) -> None:
    """Insert or update a pipeline run record in pipeline_run_log."""
    sql = text(
        """
        INSERT INTO pipeline_run_log (
            run_id, started_at, finished_at, status,
            rows_extracted, rows_loaded, rows_rejected, error_message
        )
        VALUES (
            :run_id, :started_at, :finished_at, :status,
            :rows_extracted, :rows_loaded, :rows_rejected, :error_message
        )
        ON CONFLICT (run_id) DO UPDATE SET
            finished_at = EXCLUDED.finished_at,
            status = EXCLUDED.status,
            rows_extracted = EXCLUDED.rows_extracted,
            rows_loaded = EXCLUDED.rows_loaded,
            rows_rejected = EXCLUDED.rows_rejected,
            error_message = EXCLUDED.error_message;
        """
    )
    with engine.begin() as conn:
        conn.execute(
            sql,
            {
                "run_id": run_id,
                "started_at": started_at,
                "finished_at": finished_at,
                "status": status,
                "rows_extracted": rows_extracted,
                "rows_loaded": rows_loaded,
                "rows_rejected": rows_rejected,
                "error_message": error_message,
            },
        )


def record_dq_issues(engine: Engine, run_id: str, results: list[QualityCheckResult]) -> None:
    """Persist non-passing data quality check results into dq_issues."""
    issues = [r for r in results if r.status != "PASS"]
    if not issues:
        return

    sql = text(
        """
        INSERT INTO dq_issues (run_id, check_name, status, rows_affected, details)
        VALUES (:run_id, :check_name, :status, :rows_affected, :details);
        """
    )
    with engine.begin() as conn:
        for issue in issues:
            conn.execute(
                sql,
                {
                    "run_id": run_id,
                    "check_name": issue.check_name,
                    "status": issue.status,
                    "rows_affected": issue.rows_affected,
                    "details": issue.details,
                },
            )


def load_weather_facts(engine: Engine, df: pd.DataFrame) -> int:
    """Idempotently upsert hourly weather observations into fact_weather_hourly."""
    if df.empty:
        return 0

    upsert_sql = text(
        """
        INSERT INTO fact_weather_hourly (
            iata_code, observation_time, temperature_c, humidity_pct,
            precipitation_mm, wind_speed_kmh, wind_gust_kmh, visibility_m,
            weather_code, is_low_visibility, is_high_wind, is_precipitation, loaded_at
        )
        VALUES (
            :iata_code, :observation_time, :temperature_c, :humidity_pct,
            :precipitation_mm, :wind_speed_kmh, :wind_gust_kmh, :visibility_m,
            :weather_code, :is_low_visibility, :is_high_wind, :is_precipitation, NOW()
        )
        ON CONFLICT (iata_code, observation_time) DO UPDATE SET
            temperature_c = EXCLUDED.temperature_c,
            humidity_pct = EXCLUDED.humidity_pct,
            precipitation_mm = EXCLUDED.precipitation_mm,
            wind_speed_kmh = EXCLUDED.wind_speed_kmh,
            wind_gust_kmh = EXCLUDED.wind_gust_kmh,
            visibility_m = EXCLUDED.visibility_m,
            weather_code = EXCLUDED.weather_code,
            is_low_visibility = EXCLUDED.is_low_visibility,
            is_high_wind = EXCLUDED.is_high_wind,
            is_precipitation = EXCLUDED.is_precipitation,
            loaded_at = NOW();
        """
    )

    records = []
    for _, row in df.iterrows():
        records.append(
            {
                "iata_code": row["iata_code"],
                "observation_time": row["observation_time"].to_pydatetime(),
                "temperature_c": None if pd.isna(row["temperature_c"]) else float(row["temperature_c"]),
                "humidity_pct": None if pd.isna(row["humidity_pct"]) else float(row["humidity_pct"]),
                "precipitation_mm": None if pd.isna(row["precipitation_mm"]) else float(row["precipitation_mm"]),
                "wind_speed_kmh": None if pd.isna(row["wind_speed_kmh"]) else float(row["wind_speed_kmh"]),
                "wind_gust_kmh": None if pd.isna(row["wind_gust_kmh"]) else float(row["wind_gust_kmh"]),
                "visibility_m": None if pd.isna(row["visibility_m"]) else float(row["visibility_m"]),
                "weather_code": None if pd.isna(row["weather_code"]) else int(row["weather_code"]),
                "is_low_visibility": bool(row["is_low_visibility"]),
                "is_high_wind": bool(row["is_high_wind"]),
                "is_precipitation": bool(row["is_precipitation"]),
            }
        )

    with engine.begin() as conn:
        conn.execute(upsert_sql, records)

    logger.info("Upserted %d rows into fact_weather_hourly.", len(records))
    return len(records)
