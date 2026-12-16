import csv
import re
import time
from pathlib import Path

from sqlalchemy import text

from config.database import get_db_connection
from config.logger_config import get_logger
from config.setting import SQL_DIR

logger = get_logger("Ingest")

EXPECTED_RAW_COLUMNS = {
    "state_name",
    "district_name",
    "crop_year",
    "season",
    "crop",
    "area",
    "production",
}

PROGRESS_LOG_INTERVAL = 50_000


def _sanitize_col_name(raw_col: str) -> str:
    """Normalize CSV header names into safe, lowercase PostgreSQL identifiers."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw_col.strip().lower()).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"col_{cleaned}"
    return cleaned


def _extract_and_validate_headers(csv_path: Path) -> list[str]:
    """Read row 0 of the CSV to discover columns and verify required fields exist."""
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        raw_headers = next(reader, None)

    if not raw_headers:
        raise ValueError(f"CSV file '{csv_path}' is empty or missing a header row.")

    columns = [_sanitize_col_name(col) for col in raw_headers]

    if len(columns) != len(set(columns)):
        raise ValueError(f"Duplicate column names detected in CSV header: {columns}")

    missing = set(EXPECTED_RAW_COLUMNS) - set(columns)
    if missing:
        raise ValueError(
            f"CSV schema contract failed. Missing required columns: {sorted(missing)}"
        )

    return columns


def execute_sql_file(sql_filename: str) -> None:
    """Execute a SQL script from the sql/ directory inside an atomic transaction."""
    sql_path = SQL_DIR / sql_filename
    if not sql_path.is_file():
        raise FileNotFoundError(f"SQL script not found at '{sql_path}'")

    sql_script = sql_path.read_text(encoding="utf-8")
    with get_db_connection() as conn:
        conn.execute(text(sql_script))


def load_raw_crop_data(csv_path: Path) -> int:
    """Initialize raw.crop_production from sql/01_ingestion.sql and stream CSV rows unchanged."""
    if not csv_path.is_file():
        raise FileNotFoundError(f"Raw CSV not found at '{csv_path}'")

    start_time = time.perf_counter()
    logger.info("Inspecting CSV schema header from '%s'...", csv_path.name)
    columns = _extract_and_validate_headers(csv_path)

    logger.info("Executing sql/01_ingestion.sql to reset raw.crop_production...")
    execute_sql_file("01_ingestion.sql")

    col_list = ", ".join(f'"{col}"' for col in columns)
    copy_sql = f"COPY raw.crop_production ({col_list}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)"

    logger.info("Streaming records from '%s' into PostgreSQL...", csv_path.name)
    with get_db_connection() as conn:
        raw_conn = conn.connection.driver_connection
        streamed_lines = 0

        with (
            csv_path.open("r", encoding="utf-8") as f,
            raw_conn.cursor() as cur,
            cur.copy(copy_sql) as copy,
        ):
            for line in f:
                copy.write(line)
                streamed_lines += 1
                if (
                    streamed_lines > 1
                    and (streamed_lines - 1) % PROGRESS_LOG_INTERVAL == 0
                ):
                    logger.info(
                        "Streaming progress: %d rows sent to PostgreSQL...",
                        streamed_lines - 1,
                    )

        row_count = int(
            conn.execute(text("SELECT COUNT(*) FROM raw.crop_production;")).scalar_one()
        )

    elapsed = time.perf_counter() - start_time
    logger.info(
        "Raw ingestion complete: %d rows committed to raw.crop_production in %.2fs.",
        row_count,
        elapsed,
    )
    return row_count
