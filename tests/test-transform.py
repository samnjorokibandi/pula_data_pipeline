

from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from config.database import get_db_connection
from config.setting import CROP_CSV_FILENAME, RAW_DATA_DIR
from etl.ingest import load_raw_crop_data
from etl.transform import run_transformations


@pytest.fixture
def messy_crop_csv(tmp_path: Path) -> Path:
    """Create a realistic sample CSV covering whitespace, duplicates, 0-yield, and nulls."""
    csv_file = tmp_path / "messy_crop.csv"
    csv_file.write_text(
        "State_Name,District_Name,Crop_Year,Season,Crop,Area,Production\n"
        "  andhra   pradesh , ANANTAPUR ,2010, Kharif   , Rice ,1000.0,2500.0\n"
        "Andhra Pradesh,Anantapur,2010,Kharif,Rice,1000.0,2500.0\n"  # Exact duplicate after trim
        "Andaman & Nicobar Islands,Nicobars,2011,Whole Year,Coconut,500.0,0.0\n"  # Valid 0-yield
        "Bihar,Patna,2012,Rabi,Wheat,0.0,150.0\n"                    # Non-positive area (excluded)
        "Bihar,Patna,2012,Kharif,Maize,300.0,\n",                    # Null production (excluded)
        encoding="utf-8",
    )
    return csv_file


def test_clean_and_model_idempotency(messy_crop_csv: Path) -> None:
    """Verify two consecutive runs produce identical counts, normalized names, and exact yield."""
    load_raw_crop_data(messy_crop_csv, force_reload=True)

    first_summary = run_transformations()
    second_summary = run_transformations()

    assert first_summary == second_summary
    assert first_summary["clean_rows"] == 4
    assert first_summary["valid_clean_rows"] == 2
    assert first_summary["fact_rows"] == 2
    assert first_summary["districts"] == 2
    assert first_summary["crops"] == 2

    with get_db_connection() as conn:
        rows = conn.execute(
            text(
                """
                SELECT d.state_name, d.district_name, c.crop_name, f.yield_tonnes_per_ha
                FROM analytics.fact_district_crop_yield f
                JOIN analytics.dim_district d ON f.district_id = d.district_id
                JOIN analytics.dim_crop c ON f.crop_id = c.crop_id
                ORDER BY d.state_name
                """
            )
        ).fetchall()

    assert rows[0] == ("Andaman And Nicobar Islands", "Nicobars", "Coconut", 0.0)
    assert rows[1] == ("Andhra Pradesh", "Anantapur", "Rice", 2.5)


def test_fact_table_enforces_composite_primary_key(messy_crop_csv: Path) -> None:
    """Confirm PostgreSQL rejects duplicate (district_id, crop_year, season, crop_id) rows."""
    load_raw_crop_data(messy_crop_csv, force_reload=True)
    run_transformations()

    with pytest.raises(IntegrityError), get_db_connection() as conn:
        conn.execute(
            text(
                """
                INSERT INTO analytics.fact_district_crop_yield
                (district_id, crop_year, season, crop_id, area_ha, production_tonnes, yield_tonnes_per_ha)
                SELECT district_id, crop_year, season, crop_id, area_ha, production_tonnes, yield_tonnes_per_ha
                FROM analytics.fact_district_crop_yield
                LIMIT 1
                """
            )
        )


@pytest.fixture(scope="module", autouse=True)
def restore_full_dataset_after_tests() -> None:
    """Reload the full 246k dataset once tests in this module finish."""
    yield
    full_csv = RAW_DATA_DIR / CROP_CSV_FILENAME
    if full_csv.is_file():
        load_raw_crop_data(full_csv, force_reload=True)
        run_transformations()
