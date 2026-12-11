"""CLI entry point and orchestrator for the Airport Weather ETL pipeline."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
import uuid

import pandas as pd
from sqlalchemy import text

from src.db import get_engine
from src.extract import extract_all_airports
from src.load import init_database, load_weather_facts, log_pipeline_run, record_dq_issues
from src.logger_config import setup_logging
from src.quality import run_quality_checks
from src.transform import transform_weather_data


def run_analytics(analytics_path: str = "sql/analytics.sql") -> None:
    """Execute all SQL queries in sql/analytics.sql and print formatted results."""
    engine = get_engine()
    sql_text = Path(analytics_path).read_text(encoding="utf-8")
    queries = [q.strip() for q in sql_text.split(";") if q.strip()]

    with engine.connect() as conn:
        for idx, query in enumerate(queries, start=1):
            print(f"\n{'=' * 70}")
            print(f"ANALYTICS QUERY {idx}")
            print("=" * 70)
            df = pd.read_sql_query(text(query), conn)
            if df.empty:
                print("(0 rows)")
            else:
                print(df.to_string(index=False))


def run_etl() -> int:
    """Run the full Extract -> Transform -> Quality -> Load pipeline."""
    logger = setup_logging()
    engine = get_engine()
    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc)

    logger.info("Starting pipeline run_id=%s", run_id)
    log_pipeline_run(
        engine=engine,
        run_id=run_id,
        started_at=started_at,
        finished_at=None,
        status="RUNNING",
    )

    rows_extracted = 0
    rows_loaded = 0
    rows_rejected = 0

    try:
        extracted = extract_all_airports()
        df = transform_weather_data(extracted)
        rows_extracted = len(df)
        logger.info("Transformed %d hourly weather rows.", rows_extracted)

        dq_results, has_critical = run_quality_checks(df)
        for res in dq_results:
            logger.info(
                "DQ Check [%s] -> %s (rows_affected=%d): %s",
                res.check_name,
                res.status,
                res.rows_affected,
                res.details,
            )

        record_dq_issues(engine, run_id, dq_results)

        if has_critical:
            error_msg = "Critical data quality check failed. Aborting load."
            logger.error(error_msg)
            log_pipeline_run(
                engine=engine,
                run_id=run_id,
                started_at=started_at,
                finished_at=datetime.now(timezone.utc),
                status="FAILED",
                rows_extracted=rows_extracted,
                rows_loaded=0,
                rows_rejected=rows_extracted,
                error_message=error_msg,
            )
            return 1

        rows_loaded = load_weather_facts(engine, df)
        log_pipeline_run(
            engine=engine,
            run_id=run_id,
            started_at=started_at,
            finished_at=datetime.now(timezone.utc),
            status="SUCCESS",
            rows_extracted=rows_extracted,
            rows_loaded=rows_loaded,
            rows_rejected=rows_rejected,
        )
        logger.info("Pipeline run_id=%s completed successfully.", run_id)
        return 0

    except Exception as exc:
        logger.exception("Pipeline run_id=%s failed with error: %s", run_id, exc)
        log_pipeline_run(
            engine=engine,
            run_id=run_id,
            started_at=started_at,
            finished_at=datetime.now(timezone.utc),
            status="FAILED",
            rows_extracted=rows_extracted,
            rows_loaded=rows_loaded,
            rows_rejected=rows_rejected,
            error_message=str(exc),
        )
        return 1


def main() -> None:
    """Parse CLI arguments and dispatch requested actions."""
    parser = argparse.ArgumentParser(description="Airport Weather ETL Pipeline")
    parser.add_argument(
        "--init-db",
        action="store_true",
        help="Initialize database schema and seed dimension tables.",
    )
    parser.add_argument(
        "--analytics",
        action="store_true",
        help="Run SQL analytics queries and print results.",
    )
    args = parser.parse_args()

    setup_logging()

    if args.init_db:
        init_database(get_engine())
        if not args.analytics:
            sys.exit(0)

    if args.analytics:
        run_analytics()
        sys.exit(0)

    exit_code = run_etl()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
