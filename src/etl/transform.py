import time

from sqlalchemy import text

from config.database import get_db_connection
from config.logger_config import get_logger
from etl.ingest import execute_sql_file

logger = get_logger("Transform")


def run_transformations() -> dict[str, int]:
    """Build clean layer and analytical star schema from raw.crop_production."""
    start_time = time.perf_counter()

    logger.info("Building clean layer via sql/02_clean.sql...")
    execute_sql_file("02_clean.sql")

    logger.info("Building dimension and fact tables via sql/03_model.sql...")
    execute_sql_file("03_model.sql")

    with get_db_connection() as conn:
        clean_rows = int(
            conn.execute(
                text("SELECT COUNT(*) FROM clean.crop_production;")
            ).scalar_one()
        )
        valid_clean_rows = int(
            conn.execute(
                text(
                    "SELECT COUNT(*) FROM clean.crop_production WHERE is_valid_yield_row = TRUE;"
                )
            ).scalar_one()
        )
        fact_rows = int(
            conn.execute(
                text("SELECT COUNT(*) FROM analytics.fact_district_crop_yield;")
            ).scalar_one()
        )
        district_count = int(
            conn.execute(
                text("SELECT COUNT(*) FROM analytics.dim_district;")
            ).scalar_one()
        )
        crop_count = int(
            conn.execute(text("SELECT COUNT(*) FROM analytics.dim_crop;")).scalar_one()
        )

    elapsed = time.perf_counter() - start_time
    summary = {
        "clean_rows": clean_rows,
        "valid_clean_rows": valid_clean_rows,
        "fact_rows": fact_rows,
        "districts": district_count,
        "crops": crop_count,
    }
    logger.info("Transformations complete in %.2fs: %s", elapsed, summary)
    return summary
