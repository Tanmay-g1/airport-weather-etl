"""Unit tests for src/quality.py."""

import pandas as pd

from src.quality import (
    check_duplicates,
    check_non_empty,
    check_nulls,
    check_ranges,
    check_row_counts,
    check_schema,
    run_quality_checks,
)


def _valid_df(rows_per_airport: int = 48) -> pd.DataFrame:
    times = pd.date_range("2026-01-01", periods=rows_per_airport, freq="h", tz="UTC")
    return pd.DataFrame(
        {
            "iata_code": ["DEL"] * rows_per_airport,
            "observation_time": times,
            "temperature_c": [22.0] * rows_per_airport,
            "humidity_pct": [55.0] * rows_per_airport,
            "precipitation_mm": [0.0] * rows_per_airport,
            "wind_speed_kmh": [12.0] * rows_per_airport,
            "wind_gust_kmh": [18.0] * rows_per_airport,
            "visibility_m": [8000.0] * rows_per_airport,
            "weather_code": pd.Series([0] * rows_per_airport, dtype="Int64"),
            "is_low_visibility": [False] * rows_per_airport,
            "is_high_wind": [False] * rows_per_airport,
            "is_precipitation": [False] * rows_per_airport,
            "weather_category": ["Clear"] * rows_per_airport,
        }
    )


def test_check_non_empty_pass_and_fail():
    assert check_non_empty(_valid_df(2)).status == "PASS"
    empty_res = check_non_empty(pd.DataFrame())
    assert empty_res.status == "FAIL"
    assert empty_res.is_critical is True


def test_check_schema_pass_and_fail():
    assert check_schema(_valid_df(2)).status == "PASS"
    bad_df = _valid_df(2).drop(columns=["temperature_c"])
    res = check_schema(bad_df)
    assert res.status == "FAIL"
    assert res.is_critical is True


def test_check_nulls_pass_and_warn():
    assert check_nulls(_valid_df(2)).status == "PASS"
    df_with_null = _valid_df(2)
    df_with_null.loc[0, "temperature_c"] = None
    res = check_nulls(df_with_null)
    assert res.status == "WARN"
    assert res.rows_affected == 1


def test_check_ranges_pass_and_warn():
    assert check_ranges(_valid_df(2)).status == "PASS"
    bad_df = _valid_df(2)
    bad_df.loc[0, "temperature_c"] = 85.0
    res = check_ranges(bad_df)
    assert res.status == "WARN"
    assert res.rows_affected == 1


def test_check_duplicates_pass_and_fail():
    assert check_duplicates(_valid_df(2)).status == "PASS"
    dup_df = pd.concat([_valid_df(2), _valid_df(2).iloc[[0]]], ignore_index=True)
    res = check_duplicates(dup_df)
    assert res.status == "FAIL"
    assert res.rows_affected == 1


def test_check_row_counts_pass_and_warn():
    assert check_row_counts(_valid_df(48)).status == "PASS"
    res = check_row_counts(_valid_df(10))
    assert res.status == "WARN"
    assert res.rows_affected == 1


def test_run_quality_checks_all_pass():
    results, has_critical = run_quality_checks(_valid_df(48))
    assert has_critical is False
    assert all(r.status == "PASS" for r in results)
