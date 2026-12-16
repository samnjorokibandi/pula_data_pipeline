
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from config.logger_config import get_logger
from config.setting import DATABASE_URL

logger = get_logger("Database")

_engines: dict[str, Engine] = {}


def get_engine(database_url: str = DATABASE_URL) -> Engine:
    """Return a cached SQLAlchemy Engine per distinct database_url."""
    if database_url not in _engines:
        _engines[database_url] = create_engine(
            database_url,
            pool_pre_ping=True,
            future=True,
        )
    return _engines[database_url]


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
