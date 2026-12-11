-- Normalized 3NF schema for Airport Weather ETL Pipeline

CREATE TABLE IF NOT EXISTS dim_airport (
    iata_code CHAR(3) PRIMARY KEY,
    name VARCHAR(150) NOT NULL,
    city VARCHAR(100) NOT NULL,
    country VARCHAR(100) NOT NULL,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_weather_code (
    weather_code INTEGER PRIMARY KEY,
    description VARCHAR(120) NOT NULL,
    category VARCHAR(40) NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_weather_hourly (
    iata_code CHAR(3) NOT NULL REFERENCES dim_airport(iata_code),
    observation_time TIMESTAMPTZ NOT NULL,
    temperature_c DOUBLE PRECISION,
    humidity_pct DOUBLE PRECISION,
    precipitation_mm DOUBLE PRECISION,
    wind_speed_kmh DOUBLE PRECISION,
    wind_gust_kmh DOUBLE PRECISION,
    visibility_m DOUBLE PRECISION,
    weather_code INTEGER REFERENCES dim_weather_code(weather_code),
    is_low_visibility BOOLEAN NOT NULL DEFAULT FALSE,
    is_high_wind BOOLEAN NOT NULL DEFAULT FALSE,
    is_precipitation BOOLEAN NOT NULL DEFAULT FALSE,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (iata_code, observation_time)
);

CREATE INDEX IF NOT EXISTS idx_fact_weather_obs_time
    ON fact_weather_hourly (observation_time DESC);

CREATE INDEX IF NOT EXISTS idx_fact_weather_code
    ON fact_weather_hourly (weather_code);

CREATE TABLE IF NOT EXISTS pipeline_run_log (
    run_id VARCHAR(64) PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL,
    rows_extracted INTEGER NOT NULL DEFAULT 0,
    rows_loaded INTEGER NOT NULL DEFAULT 0,
    rows_rejected INTEGER NOT NULL DEFAULT 0,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS dq_issues (
    issue_id SERIAL PRIMARY KEY,
    run_id VARCHAR(64) NOT NULL REFERENCES pipeline_run_log(run_id),
    check_name VARCHAR(100) NOT NULL,
    status VARCHAR(20) NOT NULL,
    rows_affected INTEGER NOT NULL DEFAULT 0,
    details TEXT,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_dq_issues_run_id
    ON dq_issues (run_id);
