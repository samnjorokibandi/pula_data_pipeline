from pathlib import Path

import pytest
from sqlalchemy import text

from config.database import get_db_connection
from config.setting import CROP_CSV_FILENAME, RAW_DATA_DIR
from etl.ingest import (
    _extract_and_validate_headers,
    _sanitize_col_name,
    load_raw_crop_data,
)


def test_sanitize_col_name() -> None:
    assert _sanitize_col_name("State_Name") == "state_name"
    assert _sanitize_col_name("  Crop Year (2010) ") == "crop_year_2010"
    assert _sanitize_col_name("2010_Yield") == "col_2010_yield"


def test_extract_headers_rejects_missing_required_columns(tmp_path: Path) -> None:
    bad_csv = tmp_path / "missing_cols.csv"
    bad_csv.write_text("State_Name,District_Name,Crop\nBihar,Patna,Rice\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Missing required columns"):
        _extract_and_validate_headers(bad_csv)


def test_extract_headers_rejects_duplicate_columns(tmp_path: Path) -> None:
    dup_csv = tmp_path / "dup_cols.csv"
    dup_csv.write_text(
        "State_Name,state_name,District_Name,Crop_Year,Season,Crop,Area,Production\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Duplicate column names"):
        _extract_and_validate_headers(dup_csv)


def test_load_raw_crop_data_idempotency(tmp_path: Path) -> None:
    """Verify running raw ingestion twice produces exact same row count with no duplicates."""
    sample_csv = tmp_path / "sample_crop.csv"
    sample_csv.write_text(
        "State_Name,District_Name,Crop_Year,Season,Crop,Area,Production\n"
        "Karnataka,Belgaum,2010,Kharif,Rice,1200.5,3100.0\n"
        "Bihar,Patna,2011,Rabi,Wheat,850.0,\n",
        encoding="utf-8",
    )

    first_count = load_raw_crop_data(sample_csv)
    second_count = load_raw_crop_data(sample_csv)

    assert first_count == 2
    assert second_count == 2

    with get_db_connection() as conn:
        rows = conn.execute(
            text("SELECT state_name, production FROM raw.crop_production ORDER BY raw_row_id;")
        ).fetchall()
    assert rows == [("Karnataka", "3100.0"), ("Bihar", None)]

    # Restore full raw dataset if present locally so downstream stages have all 246k rows
    full_csv = RAW_DATA_DIR / CROP_CSV_FILENAME
    if full_csv.is_file():
        load_raw_crop_data(full_csv)
