# Entity-Relationship Diagram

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
