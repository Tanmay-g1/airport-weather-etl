"""Transform raw Open-Meteo JSON payloads into a clean, typed DataFrame."""

from typing import Any

import numpy as np
import pandas as pd

WMO_CATEGORY_MAP: dict[int, str] = {
    0: "Clear",
    1: "Clear",
    2: "Cloudy",
    3: "Cloudy",
    45: "Fog",
    48: "Fog",
    51: "Drizzle",
    53: "Drizzle",
    55: "Drizzle",
    56: "Freezing Drizzle",
    57: "Freezing Drizzle",
    61: "Rain",
    63: "Rain",
    65: "Rain",
    66: "Freezing Rain",
    67: "Freezing Rain",
    71: "Snow",
    73: "Snow",
    75: "Snow",
    77: "Snow",
    80: "Rain Showers",
    81: "Rain Showers",
    82: "Rain Showers",
    85: "Snow Showers",
    86: "Snow Showers",
    95: "Thunderstorm",
    96: "Thunderstorm",
    99: "Thunderstorm",
}


def map_weather_category(code: Any) -> str:
    """Map a WMO weather code to a human-readable category."""
    if pd.isna(code):
        return "Unknown"
    return WMO_CATEGORY_MAP.get(int(code), "Unknown")


def flatten_airport_payload(iata_code: str, payload: dict[str, Any]) -> pd.DataFrame:
    """Flatten one airport's nested Open-Meteo hourly JSON into a DataFrame."""
    hourly = payload.get("hourly", {})
    if not hourly or "time" not in hourly:
        return pd.DataFrame()

    df = pd.DataFrame(hourly)
    df["iata_code"] = iata_code
    return df


def standardize_columns_and_types(df: pd.DataFrame) -> pd.DataFrame:
    """Rename columns to snake_case and enforce expected data types."""
    if df.empty:
        return df

    rename_map = {
        "time": "observation_time",
        "temperature_2m": "temperature_c",
        "relative_humidity_2m": "humidity_pct",
        "precipitation": "precipitation_mm",
        "wind_speed_10m": "wind_speed_kmh",
        "wind_gusts_10m": "wind_gust_kmh",
        "visibility": "visibility_m",
        "weather_code": "weather_code",
    }
    df = df.rename(columns=rename_map)

    df["iata_code"] = df["iata_code"].astype(str).str.strip().str.upper()
    df["observation_time"] = pd.to_datetime(df["observation_time"], utc=True, errors="coerce")

    float_cols = [
        "temperature_c",
        "humidity_pct",
        "precipitation_mm",
        "wind_speed_kmh",
        "wind_gust_kmh",
        "visibility_m",
    ]
    for col in float_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")

    if "weather_code" in df.columns:
        df["weather_code"] = pd.to_numeric(df["weather_code"], errors="coerce").astype("Int64")

    return df


def clean_weather_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Handle missing values, drop duplicates, and clip impossible sensor values.

    Missing value strategy:
    - Drop rows missing primary key fields (iata_code or observation_time).
    - Fill missing precipitation_mm with 0.0 (no recorded precipitation).
    - Keep other numeric sensor readings as NaN so missingness is explicit.
    """
    if df.empty:
        return df

    df = df.dropna(subset=["iata_code", "observation_time"]).copy()
    df = df.drop_duplicates(subset=["iata_code", "observation_time"], keep="last")

    if "precipitation_mm" in df.columns:
        df["precipitation_mm"] = df["precipitation_mm"].fillna(0.0).clip(lower=0.0)

    if "humidity_pct" in df.columns:
        df["humidity_pct"] = df["humidity_pct"].clip(lower=0.0, upper=100.0)

    for non_neg_col in ["wind_speed_kmh", "wind_gust_kmh", "visibility_m"]:
        if non_neg_col in df.columns:
            df[non_neg_col] = df[non_neg_col].clip(lower=0.0)

    return df


def add_derived_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Add operational weather flags and weather_category."""
    if df.empty:
        return df

    df = df.copy()
    df["is_low_visibility"] = np.where(df["visibility_m"].notna() & (df["visibility_m"] < 5000), True, False)
    df["is_high_wind"] = np.where(df["wind_speed_kmh"].notna() & (df["wind_speed_kmh"] > 40), True, False)
    df["is_precipitation"] = np.where(df["precipitation_mm"].notna() & (df["precipitation_mm"] > 0), True, False)
    df["weather_category"] = df["weather_code"].apply(map_weather_category)
    return df


def transform_weather_data(extracted_records: list[dict[str, Any]]) -> pd.DataFrame:
    """Run the full transformation pipeline on extracted airport payloads."""
    frames = [
        flatten_airport_payload(rec["iata_code"], rec["payload"])
        for rec in extracted_records
    ]
    non_empty = [f for f in frames if not f.empty]
    if not non_empty:
        return pd.DataFrame()

    combined = pd.concat(non_empty, ignore_index=True)
    typed = standardize_columns_and_types(combined)
    cleaned = clean_weather_dataframe(typed)
    enriched = add_derived_columns(cleaned)

    ordered_cols = [
        "iata_code",
        "observation_time",
        "temperature_c",
        "humidity_pct",
        "precipitation_mm",
        "wind_speed_kmh",
        "wind_gust_kmh",
        "visibility_m",
        "weather_code",
        "is_low_visibility",
        "is_high_wind",
        "is_precipitation",
        "weather_category",
    ]
    return enriched[ordered_cols].reset_index(drop=True)
