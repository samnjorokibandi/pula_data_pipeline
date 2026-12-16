import os
import urllib.request
from pathlib import Path

from config.logger_config import get_logger
from config.setting import (
    CROP_CSV_FILENAME,
    GEOBOUNDARIES_URLS,
    KAGGLE_CROP_DATASET,
    RAW_DATA_DIR,
    REQUIRED_RAW_FILES,
)

logger = get_logger("Raw Data Fetch:")


def is_valid_local_file(path: Path) -> bool:
    """Return True if the file exists on disk and is non-empty."""
    return path.is_file() and path.stat().st_size > 0


def _check_local_files(raw_dir: Path) -> tuple[dict[str, Path], list[str]]:
    """Stage 1: Inspect local repository data directory for required raw files."""
    found: dict[str, Path] = {}
    missing: list[str] = []

    for filename in REQUIRED_RAW_FILES:
        candidate = raw_dir / filename
        if is_valid_local_file(candidate):
            found[filename] = candidate
        else:
            missing.append(filename)

    return found, missing


def _download_from_kaggle(dataset_slug: str, dest_dir: Path) -> None:
    """Download and unzip a Kaggle dataset via the official Kaggle API."""
    if not (os.getenv("KAGGLE_USERNAME") and os.getenv("KAGGLE_KEY")):
        kaggle_json = Path.home() / ".kaggle" / "kaggle.json"
        if not kaggle_json.exists():
            raise OSError(
                f"Missing '{CROP_CSV_FILENAME}' in '{dest_dir}', and Kaggle credentials were not found.\n"
                "To resolve on a fresh machine, either:\n"
                f"  1. Download '{CROP_CSV_FILENAME}' from https://www.kaggle.com/datasets/{dataset_slug} "
                f"and place it in '{dest_dir}/', OR\n"
                "  2. Set KAGGLE_USERNAME and KAGGLE_KEY environment variables (or ~/.kaggle/kaggle.json)."
            )

    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    api.authenticate()
    logger.info("Downloading '%s' from Kaggle into '%s'...", dataset_slug, dest_dir)
    api.dataset_download_files(dataset_slug, path=str(dest_dir), unzip=True)


def _fetch_missing_files(missing_files: list[str], raw_dir: Path) -> dict[str, Path]:
    """Stage 2: Fallback retrieval for any files absent from local storage."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    fetched: dict[str, Path] = {}

    if CROP_CSV_FILENAME in missing_files:
        _download_from_kaggle(KAGGLE_CROP_DATASET, raw_dir)
        csv_path = raw_dir / CROP_CSV_FILENAME
        if not is_valid_local_file(csv_path):
            raise FileNotFoundError(
                f"Kaggle download completed, but '{csv_path}' was not found."
            )
        fetched[CROP_CSV_FILENAME] = csv_path

    for filename in missing_files:
        if filename in GEOBOUNDARIES_URLS:
            dest = raw_dir / filename
            url = GEOBOUNDARIES_URLS[filename]
            logger.info("Fetching '%s' from geoBoundaries fallback...", filename)
            urllib.request.urlretrieve(url, dest)
            if not is_valid_local_file(dest):
                raise FileNotFoundError(
                    f"Failed to download valid boundary file to '{dest}'."
                )
            fetched[filename] = dest

    return fetched


def resolve_raw_datasets(raw_dir: Path = RAW_DATA_DIR) -> dict[str, Path]:
    """Ensure all 3 raw files are available: verify local storage first, then fallback."""
    found, missing = _check_local_files(raw_dir)

    if not missing:
        logger.info(
            "All %d raw files verified locally in '%s'. Skipping remote fetch.",
            len(found),
            raw_dir,
        )
        return found

    logger.warning(
        "Missing %d local file(s) (%s); initiating remote fallback...",
        len(missing),
        ", ".join(missing),
    )
    fetched = _fetch_missing_files(missing, raw_dir)
    return {**found, **fetched}
