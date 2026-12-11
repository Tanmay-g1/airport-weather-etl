-- SQL Analytics Layer for Airport Weather ETL
-- Each query is separated by a semicolon and can be executed via:
--   python -m src.pipeline --analytics

-- 1. Rolling 24-hour average wind speed per airport (Window Frame)
SELECT
    iata_code,
    observation_time,
    ROUND(wind_speed_kmh::numeric, 2) AS wind_speed_kmh,
    ROUND(
        AVG(wind_speed_kmh) OVER (
            PARTITION BY iata_code
            ORDER BY observation_time
            ROWS BETWEEN 23 PRECEDING AND CURRENT ROW
        )::numeric,
        2
    ) AS rolling_24h_avg_wind_kmh
FROM fact_weather_hourly
WHERE observation_time <= NOW()
ORDER BY iata_code, observation_time DESC
LIMIT 20;

-- 2. Rank airports by number of bad-weather hours per day (DENSE_RANK)
WITH daily_bad_weather AS (
    SELECT
        iata_code,
        DATE(observation_time AT TIME ZONE 'UTC') AS weather_date,
        COUNT(*) FILTER (
            WHERE is_low_visibility OR is_high_wind OR is_precipitation
        ) AS bad_weather_hours
    FROM fact_weather_hourly
    GROUP BY iata_code, DATE(observation_time AT TIME ZONE 'UTC')
)
SELECT
    weather_date,
    iata_code,
    bad_weather_hours,
    DENSE_RANK() OVER (
        PARTITION BY weather_date
        ORDER BY bad_weather_hours DESC
    ) AS daily_rank
FROM daily_bad_weather
ORDER BY weather_date DESC, daily_rank ASC, iata_code
LIMIT 20;

-- 3. Hour-over-hour temperature change per airport (LAG)
SELECT
    iata_code,
    observation_time,
    ROUND(temperature_c::numeric, 2) AS temperature_c,
    ROUND(
        (temperature_c - LAG(temperature_c) OVER (
            PARTITION BY iata_code
            ORDER BY observation_time
        ))::numeric,
        2
    ) AS temp_change_1h_c
FROM fact_weather_hourly
WHERE observation_time <= NOW()
ORDER BY iata_code, observation_time DESC
LIMIT 20;

-- 4. Running total of precipitation per airport (SUM OVER)
SELECT
    iata_code,
    observation_time,
    ROUND(precipitation_mm::numeric, 2) AS precipitation_mm,
    ROUND(
        SUM(precipitation_mm) OVER (
            PARTITION BY iata_code
            ORDER BY observation_time
        )::numeric,
        2
    ) AS running_total_precip_mm
FROM fact_weather_hourly
WHERE observation_time <= NOW()
ORDER BY iata_code, observation_time DESC
LIMIT 20;

-- 5. Latest observation per airport (ROW_NUMBER with PARTITION BY)
WITH ranked_obs AS (
    SELECT
        iata_code,
        observation_time,
        temperature_c,
        humidity_pct,
        wind_speed_kmh,
        visibility_m,
        weather_code,
        ROW_NUMBER() OVER (
            PARTITION BY iata_code
            ORDER BY observation_time DESC
        ) AS rn
    FROM fact_weather_hourly
    WHERE observation_time <= NOW()
)
SELECT
    iata_code,
    observation_time,
    ROUND(temperature_c::numeric, 1) AS temperature_c,
    ROUND(humidity_pct::numeric, 1) AS humidity_pct,
    ROUND(wind_speed_kmh::numeric, 1) AS wind_speed_kmh,
    ROUND(visibility_m::numeric, 0) AS visibility_m,
    weather_code
FROM ranked_obs
WHERE rn = 1
ORDER BY iata_code;

-- 6. Airports whose average visibility is below the overall average (Subquery)
SELECT
    f.iata_code,
    a.city,
    ROUND(AVG(f.visibility_m)::numeric, 1) AS avg_visibility_m
FROM fact_weather_hourly f
JOIN dim_airport a ON f.iata_code = a.iata_code
GROUP BY f.iata_code, a.city
HAVING AVG(f.visibility_m) < (
    SELECT AVG(visibility_m) FROM fact_weather_hourly
)
ORDER BY avg_visibility_m ASC;

-- 7. Readable operational weather report joining fact + dim_airport + dim_weather_code
SELECT
    a.iata_code,
    a.city,
    a.country,
    f.observation_time,
    ROUND(f.temperature_c::numeric, 1) AS temp_c,
    ROUND(f.wind_speed_kmh::numeric, 1) AS wind_kmh,
    w.description AS weather_description,
    w.category AS weather_category,
    f.is_low_visibility,
    f.is_high_wind
FROM fact_weather_hourly f
JOIN dim_airport a ON f.iata_code = a.iata_code
LEFT JOIN dim_weather_code w ON f.weather_code = w.weather_code
ORDER BY f.observation_time DESC, a.iata_code
LIMIT 20;

-- 8. Pipeline health summary from pipeline_run_log
SELECT
    COUNT(*) AS total_runs,
    COUNT(*) FILTER (WHERE status = 'SUCCESS') AS successful_runs,
    ROUND(
        (COUNT(*) FILTER (WHERE status = 'SUCCESS')::numeric / NULLIF(COUNT(*), 0)) * 100,
        2
    ) AS success_rate_pct,
    ROUND(AVG(rows_loaded)::numeric, 1) AS avg_rows_loaded,
    MAX(finished_at) AS last_finished_at
FROM pipeline_run_log;
