
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from config.database import verify_connection
from config.logger_config import get_logger, setup_logging  
from config.setting import OUTPUTS_DIR, REPORTS_DIR, CROP_CSV_FILENAME
from etl.fetch import resolve_raw_datasets
from etl.ingest import load_raw_crop_data
from etl.transform import run_transformations
from etl.quality import run_data_quality_checks


def ensure_directories() -> None:
    """Ensure output and report directories exist before pipeline stages write artifacts."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    """Root entrypoint orchestrating the Pula district crop yield ETL pipeline."""
    setup_logging()
    logger = get_logger("pula_pipeline")

    logger.info("Starting Pula District Crop Yield ETL Pipeline...")
    ensure_directories()

    raw_files = resolve_raw_datasets()
    verify_connection()
    raw_row_count = load_raw_crop_data(raw_files[CROP_CSV_FILENAME])
    logger.info("Raw ingestion complete: %d rows loaded.", raw_row_count)

    model_summary = run_transformations()
    logger.info(
        "Modeling complete: %d clean rows -> %d valid fact rows (%d districts, %d crops).",
        model_summary["clean_rows"],
        model_summary["fact_rows"],
        model_summary["districts"],
        model_summary["crops"],
    )

    dq_results = run_data_quality_checks()
    failed_warnings = sum(1 for r in dq_results if not r.passed)
    logger.info(
        "Data quality validation complete: %d checks run (%d warnings logged).",
        len(dq_results),
        failed_warnings,
    )
    
    logger.info("Pipeline stage execution complete.")

if __name__ == "__main__":
    main()
