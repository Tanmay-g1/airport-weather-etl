"""Database connection helper using SQLAlchemy and environment variables."""

import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine


def get_database_url() -> str:
    """Build the PostgreSQL connection URL from environment variables."""
    load_dotenv()
    user = os.getenv("DB_USER", "postgres")
    password = os.getenv("DB_PASSWORD", "tanmay123")
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5433")
    db_name = os.getenv("DB_NAME", "weather_etl")
    return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db_name}"


def get_engine() -> Engine:
    """Create and return a SQLAlchemy Engine."""
    return create_engine(get_database_url(), pool_pre_ping=True)
