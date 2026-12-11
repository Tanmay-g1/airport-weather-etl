"""Data quality checks for transformed airport weather data."""

from dataclasses import dataclass
import pandas as pd


REQUIRED_COLUMNS = [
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

NON_NULL_COLUMNS = [
    "iata_code",
    "observation_time",
    "temperature_c",
    "humidity_pct",
    "wind_speed_kmh",
    "visibility_m",
    "weather_code",
]


@dataclass
class QualityCheckResult:
    """Structured result for a single data quality check."""

    check_name: str
    status: str  # "PASS", "WARN", or "FAIL"
    rows_affected: int
    details: str
    is_critical: bool = False


def check_non_empty(df: pd.DataFrame) -> QualityCheckResult:
    """Critical check: ensure DataFrame is not empty."""
    if df.empty:
        return QualityCheckResult(
            check_name="non_empty_check",
            status="FAIL",
            rows_affected=0,
            details="Transformed DataFrame has 0 rows.",
            is_critical=True,
        )
    return QualityCheckResult(
        check_name="non_empty_check",
        status="PASS",
        rows_affected=len(df),
        details=f"DataFrame contains {len(df)} rows.",
        is_critical=True,
    )


def check_schema(df: pd.DataFrame) -> QualityCheckResult:
    """Critical check: verify required columns and key dtypes are present."""
    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return QualityCheckResult(
            check_name="schema_check",
            status="FAIL",
            rows_affected=len(df),
            details=f"Missing required columns: {missing_cols}",
            is_critical=True,
        )

    if not pd.api.types.is_datetime64_any_dtype(df["observation_time"]):
        return QualityCheckResult(
            check_name="schema_check",
            status="FAIL",
            rows_affected=len(df),
            details="Column 'observation_time' is not datetime64.",
            is_critical=True,
        )

    return QualityCheckResult(
        check_name="schema_check",
        status="PASS",
        rows_affected=0,
        details="All required columns and dtypes are valid.",
        is_critical=True,
    )


def check_nulls(df: pd.DataFrame) -> QualityCheckResult:
    """Check for null values in required columns."""
    null_counts = {
        col: int(df[col].isna().sum())
        for col in NON_NULL_COLUMNS
        if col in df.columns and df[col].isna().sum() > 0
    }
    total_nulls = sum(null_counts.values())
    if total_nulls > 0:
        return QualityCheckResult(
            check_name="null_check",
            status="WARN",
            rows_affected=total_nulls,
            details=f"Null values detected: {null_counts}",
        )
    return QualityCheckResult(
        check_name="null_check",
        status="PASS",
        rows_affected=0,
        details="No null values in required columns.",
    )


def check_ranges(df: pd.DataFrame) -> QualityCheckResult:
    """Check physical bounds for temperature, humidity, and wind speed."""
    invalid_temp = df["temperature_c"].notna() & ((df["temperature_c"] < -60) | (df["temperature_c"] > 60))
    invalid_hum = df["humidity_pct"].notna() & ((df["humidity_pct"] < 0) | (df["humidity_pct"] > 100))
    invalid_wind = df["wind_speed_kmh"].notna() & (df["wind_speed_kmh"] < 0)

    out_of_range = invalid_temp | invalid_hum | invalid_wind
    affected = int(out_of_range.sum())
    if affected > 0:
        return QualityCheckResult(
            check_name="range_check",
            status="WARN",
            rows_affected=affected,
            details=(
                f"Out-of-range rows: temp={int(invalid_temp.sum())}, "
                f"humidity={int(invalid_hum.sum())}, wind={int(invalid_wind.sum())}"
            ),
        )
    return QualityCheckResult(
        check_name="range_check",
        status="PASS",
        rows_affected=0,
        details="All temperature, humidity, and wind speed values are within valid bounds.",
    )


def check_duplicates(df: pd.DataFrame) -> QualityCheckResult:
    """Check for duplicate (iata_code, observation_time) keys."""
    dup_count = int(df.duplicated(subset=["iata_code", "observation_time"]).sum())
    if dup_count > 0:
        return QualityCheckResult(
            check_name="duplicate_check",
            status="FAIL",
            rows_affected=dup_count,
            details=f"Found {dup_count} duplicate (iata_code, observation_time) rows.",
        )
    return QualityCheckResult(
        check_name="duplicate_check",
        status="PASS",
        rows_affected=0,
        details="No duplicate (iata_code, observation_time) keys found.",
    )


def check_row_counts(df: pd.DataFrame, expected_per_airport: int = 48, tolerance: int = 8) -> QualityCheckResult:
    """Check that each airport has roughly the expected number of hourly rows."""
    counts = df.groupby("iata_code").size()
    anomalies = {
        iata: int(cnt)
        for iata, cnt in counts.items()
        if abs(cnt - expected_per_airport) > tolerance
    }
    if anomalies:
        return QualityCheckResult(
            check_name="row_count_check",
            status="WARN",
            rows_affected=len(anomalies),
            details=f"Airports outside {expected_per_airport}+/-{tolerance} rows: {anomalies}",
        )
    return QualityCheckResult(
        check_name="row_count_check",
        status="PASS",
        rows_affected=0,
        details=f"All {len(counts)} airports have expected row counts (~{expected_per_airport}).",
    )


def run_quality_checks(df: pd.DataFrame) -> tuple[list[QualityCheckResult], bool]:
    """Run all data quality checks and return (results, has_critical_failure)."""
    non_empty_res = check_non_empty(df)
    if non_empty_res.status == "FAIL":
        return [non_empty_res], True

    schema_res = check_schema(df)
    if schema_res.status == "FAIL":
        return [non_empty_res, schema_res], True

    results = [
        non_empty_res,
        schema_res,
        check_nulls(df),
        check_ranges(df),
        check_duplicates(df),
        check_row_counts(df),
    ]
    has_critical = any(r.is_critical and r.status == "FAIL" for r in results)
    return results, has_critical
