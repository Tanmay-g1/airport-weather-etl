"""Extract hourly weather data from the Open-Meteo API."""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import time
from typing import Any

import pandas as pd
import requests

logger = logging.getLogger("airport_weather_etl.extract")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARIABLES = [
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "wind_speed_10m",
    "wind_gusts_10m",
    "visibility",
    "weather_code",
]


def load_airports(csv_path: str = "config/airports.csv") -> pd.DataFrame:
    """Load airport metadata from CSV."""
    return pd.read_csv(csv_path)


def fetch_airport_weather(
    latitude: float,
    longitude: float,
    timeout: int = 15,
    max_retries: int = 3,
    backoff_base: float = 1.0,
) -> dict[str, Any]:
    """Fetch hourly weather data for one coordinate with exponential backoff."""
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": ",".join(HOURLY_VARIABLES),
        "past_days": 1,
        "forecast_days": 1,
        "timezone": "UTC",
    }

    last_error: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            response = requests.get(OPEN_METEO_URL, params=params, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            last_error = exc
            if attempt < max_retries:
                sleep_seconds = backoff_base * (2 ** (attempt - 1))
                logger.warning(
                    "Request failed (attempt %d/%d): %s. Retrying in %.1fs...",
                    attempt,
                    max_retries,
                    exc,
                    sleep_seconds,
                )
                time.sleep(sleep_seconds)
            else:
                logger.error("Request failed after %d attempts: %s", max_retries, exc)

    raise RuntimeError(f"Failed to fetch weather data: {last_error}")


def save_raw_json(iata_code: str, payload: dict[str, Any], raw_dir: str = "data/raw") -> Path:
    """Save raw API JSON response to data/raw/<iata>_<timestamp>.json."""
    output_dir = Path(raw_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    file_path = output_dir / f"{iata_code}_{timestamp}.json"
    with file_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return file_path


def extract_all_airports(
    airports_csv: str = "config/airports.csv",
    raw_dir: str = "data/raw",
) -> list[dict[str, Any]]:
    """Extract weather data for all airports, skipping any that fail."""
    airports_df = load_airports(airports_csv)
    extracted_records: list[dict[str, Any]] = []

    for _, row in airports_df.iterrows():
        iata = str(row["iata_code"]).strip().upper()
        lat = float(row["latitude"])
        lon = float(row["longitude"])
        try:
            logger.info("Extracting weather data for %s (%.4f, %.4f)", iata, lat, lon)
            payload = fetch_airport_weather(lat, lon)
            saved_path = save_raw_json(iata, payload, raw_dir=raw_dir)
            logger.debug("Saved raw JSON for %s to %s", iata, saved_path)
            extracted_records.append({"iata_code": iata, "payload": payload})
        except Exception as exc:
            logger.error("Skipping airport %s due to extraction error: %s", iata, exc)

    logger.info(
        "Extraction complete: %d/%d airports succeeded.",
        len(extracted_records),
        len(airports_df),
    )
    return extracted_records
