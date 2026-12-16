import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from config.database import get_db_connection, verify_connection


def test_verify_connection_succeeds() -> None:
    """Confirm PostgreSQL database is reachable and responds to SELECT 1."""
    verify_connection()


def test_db_transaction_rolls_back_on_error() -> None:
    """Ensure get_db_connection rolls back uncommitted changes if an exception occurs."""
    with pytest.raises(RuntimeError), get_db_connection() as conn:
        conn.execute(text("CREATE TEMP TABLE tmp_rollback_check (id INT);"))
        raise RuntimeError("Simulated pipeline failure")

    with get_db_connection() as conn:
        exists = conn.execute(
            text("SELECT to_regclass('pg_temp.tmp_rollback_check');")
        ).scalar_one()
    assert exists is None


def test_invalid_database_url_raises_operational_error() -> None:
    """Confirm bad connection credentials fail loudly rather than silently."""
    bad_url = (
        "postgresql+psycopg://invalid_user:wrong_pass@localhost:5432/nonexistent_db"
    )
    with pytest.raises(OperationalError):
        verify_connection(database_url=bad_url)
