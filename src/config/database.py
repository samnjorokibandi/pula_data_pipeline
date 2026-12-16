
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from config.logger_config import get_logger
from config.setting import DATABASE_URL

logger = get_logger("Database")

_engine: Engine | None = None


def get_engine(database_url: str = DATABASE_URL) -> Engine:
    """Return a singleton SQLAlchemy Engine configured for PostgreSQL."""
    global _engine
    if _engine is None:
        _engine = create_engine(
            database_url,
            pool_pre_ping=True,
            future=True,
        )
    return _engine


@contextmanager
def get_db_connection(
    database_url: str = DATABASE_URL,
) -> Generator[Connection, None, None]:
    """Yield a transactional PostgreSQL connection that commits or rolls back atomically."""
    engine = get_engine(database_url)
    with engine.begin() as conn:
        yield conn


def verify_connection(database_url: str = DATABASE_URL) -> None:
    """Smoke-test PostgreSQL connectivity before running ETL stages."""
    with get_db_connection(database_url) as conn:
        conn.execute(text("SELECT 1"))
    logger.info("PostgreSQL connection verified.")
