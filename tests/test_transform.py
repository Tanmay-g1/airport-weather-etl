"""Unit tests for src/transform.py."""

import pandas as pd

from src.transform import (
    add_derived_columns,
    clean_weather_dataframe,
    flatten_airport_payload,
    map_weather_category,
    standardize_columns_and_types,
    transform_weather_data,
)


def _sample_payload():
    return {
        "hourly": {
            "time": ["2026-01-01T00:00", "2026-01-01T01:00"],
            "temperature_2m": [20.5, 21.0],
            "relative_humidity_2m": [60, 65],
            "precipitation": [0.0, 1.2],
            "wind_speed_10m": [15.0, 45.0],
            "wind_gusts_10m": [22.0, 60.0],
            "visibility": [10000.0, 3000.0],
            "weather_code": [0, 61],
        }
    }


def test_flatten_airport_payload():
    df = flatten_airport_payload("DEL", _sample_payload())
    assert len(df) == 2
    assert "iata_code" in df.columns
    assert df["iata_code"].iloc[0] == "DEL"


def test_flatten_empty_payload():
    df = flatten_airport_payload("DEL", {})
    assert df.empty


def test_standardize_columns_and_types():
    raw_df = flatten_airport_payload("del", _sample_payload())
    typed_df = standardize_columns_and_types(raw_df)
    assert "observation_time" in typed_df.columns
    assert "temperature_c" in typed_df.columns
    assert typed_df["iata_code"].iloc[0] == "DEL"
    assert pd.api.types.is_datetime64_any_dtype(typed_df["observation_time"])
    assert typed_df["observation_time"].dt.tz is not None


def test_clean_weather_dataframe_dedup_and_clip():
    df = pd.DataFrame(
        {
            "iata_code": ["DEL", "DEL", "BOM"],
            "observation_time": pd.to_datetime(
                ["2026-01-01T00:00Z", "2026-01-01T00:00Z", "2026-01-01T00:00Z"]
            ),
            "humidity_pct": [120.0, 105.0, -5.0],
            "precipitation_mm": [None, -1.0, 2.5],
            "wind_speed_kmh": [-10.0, 12.0, 20.0],
            "wind_gust_kmh": [15.0, 18.0, 25.0],
            "visibility_m": [5000.0, 6000.0, -100.0],
        }
    )
    cleaned = clean_weather_dataframe(df)
    assert len(cleaned) == 2
    assert cleaned["humidity_pct"].max() <= 100.0
    assert cleaned["humidity_pct"].min() >= 0.0
    assert cleaned["precipitation_mm"].min() >= 0.0
    assert cleaned["visibility_m"].min() >= 0.0


def test_add_derived_columns():
    df = pd.DataFrame(
        {
            "visibility_m": [10000.0, 3000.0],
            "wind_speed_kmh": [15.0, 45.0],
            "precipitation_mm": [0.0, 1.2],
            "weather_code": pd.Series([0, 95], dtype="Int64"),
        }
    )
    enriched = add_derived_columns(df)
    assert list(enriched["is_low_visibility"]) == [False, True]
    assert list(enriched["is_high_wind"]) == [False, True]
    assert list(enriched["is_precipitation"]) == [False, True]
    assert list(enriched["weather_category"]) == ["Clear", "Thunderstorm"]


def test_map_weather_category_unknown_and_na():
    assert map_weather_category(999) == "Unknown"
    assert map_weather_category(pd.NA) == "Unknown"


def test_transform_weather_data_end_to_end():
    records = [{"iata_code": "SIN", "payload": _sample_payload()}]
    df = transform_weather_data(records)
    assert len(df) == 2
    assert "weather_category" in df.columns
    assert df["is_high_wind"].iloc[1] == True  # noqa: E712
