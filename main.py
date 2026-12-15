
import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


from config.logger_config import get_logger, setup_logging  
from config.setting import OUTPUTS_DIR, REPORTS_DIR  
from etl.fetch import resolve_raw_datasets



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
    for name, path in raw_files.items():
        size_mb = path.stat().st_size / (1024 * 1024)
        logger.info("Dataset ready: %-32s (%.2f MB)", name, size_mb)


    logger.info("Pipeline stage execution complete.")

if __name__ == "__main__":
    main()
