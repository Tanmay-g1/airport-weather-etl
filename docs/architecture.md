# Pipeline Architecture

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
