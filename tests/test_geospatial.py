from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import geopandas as gpd
from shapely.geometry import box
from sqlalchemy import create_engine, text

from etl.geospatial import (
    _load_adm2_with_states,
    _normalize_geo_name,
    run_geospatial_enrichment,
)


def test_normalize_geo_name() -> None:
    assert (
        _normalize_geo_name("  North & Middle Andaman (UT) ")
        == "north and middle andaman"
    )
    assert _normalize_geo_name("Pashchim   Champaran") == "pashchim champaran"


def test_load_adm2_with_states_and_equal_area_hectares(tmp_path: Path) -> None:
    """Verify spatial state assignment and EPSG:7755 equal-area hectare calculation."""
    state_poly = box(77.0, 21.0, 79.0, 23.0)
    district_poly = box(78.0, 22.0, 78.1, 22.1)

    adm1_file = tmp_path / "adm1.geojson"
    adm2_file = tmp_path / "adm2.geojson"

    gpd.GeoDataFrame(
        {"shapeName": ["Madhya Pradesh"], "geometry": [state_poly]},
        crs="EPSG:4326",
    ).to_file(adm1_file, driver="GeoJSON")

    gpd.GeoDataFrame(
        {
            "shapeID": ["IND-ADM2-001"],
            "shapeName": ["Test District"],
            "geometry": [district_poly],
        },
        crs="EPSG:4326",
    ).to_file(adm2_file, driver="GeoJSON")

    adm2 = _load_adm2_with_states(adm1_file, adm2_file)

    assert len(adm2) == 1
    assert adm2.iloc[0]["adm1_state_raw"] == "Madhya Pradesh"
    area_ha = float(adm2.iloc[0]["polygon_land_area_ha"])
    assert 10_000 < area_ha < 13_000


def test_geospatial_end_to_end_exports_and_unmatched_audit(tmp_path: Path) -> None:
    """Verify matched/unmatched reporting, GeoPackage export, and PNG map without touching live DB."""
    # Set up an isolated in-memory SQLite DB mimicking the analytics star schema
    sqlite_engine = create_engine("sqlite:///:memory:")
    with sqlite_engine.begin() as conn:
        conn.execute(text("ATTACH DATABASE ':memory:' AS analytics;"))
        conn.execute(
            text(
                """
                CREATE TABLE analytics.dim_district (
                    district_id INTEGER PRIMARY KEY,
                    state_name TEXT,
                    district_name TEXT
                );
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE analytics.dim_crop (
                    crop_id INTEGER PRIMARY KEY,
                    crop_name TEXT
                );
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE analytics.fact_district_crop_yield (
                    district_id INTEGER,
                    crop_year INTEGER,
                    season TEXT,
                    crop_id INTEGER,
                    area_ha REAL,
                    production_tonnes REAL,
                    yield_tonnes_per_ha REAL
                );
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO analytics.dim_district VALUES
                    (1, 'Karnataka', 'Belagavi'),
                    (2, 'Telangana', 'Mystery New District');
                """
            )
        )
        conn.execute(text("INSERT INTO analytics.dim_crop VALUES (1, 'Rice');"))
        conn.execute(
            text(
                """
                INSERT INTO analytics.fact_district_crop_yield VALUES
                    (1, 2012, 'Kharif', 1, 5000.0, 15000.0, 3.0),
                    (1, 2013, 'Kharif', 1, 5000.0, 20000.0, 4.0),
                    (2, 2014, 'Kharif', 1, 1000.0, 2500.0, 2.5);
                """
            )
        )

    @contextmanager
    def fake_db_connection():
        with sqlite_engine.begin() as conn:
            yield conn

    adm1_file = tmp_path / "adm1.geojson"
    adm2_file = tmp_path / "adm2.geojson"
    gpd.GeoDataFrame(
        {"shapeName": ["Karnataka"], "geometry": [box(74.0, 15.0, 76.0, 17.0)]},
        crs="EPSG:4326",
    ).to_file(adm1_file, driver="GeoJSON")
    gpd.GeoDataFrame(
        {
            "shapeID": ["KA-01"],
            "shapeName": ["Belagavi"],
            "geometry": [box(74.5, 15.5, 75.0, 16.0)],
        },
        crs="EPSG:4326",
    ).to_file(adm2_file, driver="GeoJSON")

    unmatched_csv = tmp_path / "unmatched_districts.csv"
    gpkg_out = tmp_path / "rice_yield.gpkg"
    png_out = tmp_path / "rice_yield.png"

    with patch("etl.geospatial.get_db_connection", fake_db_connection):
        summary = run_geospatial_enrichment(
            adm1_path=adm1_file,
            adm2_path=adm2_file,
            unmatched_csv_path=unmatched_csv,
            gpkg_path=gpkg_out,
            png_path=png_out,
        )

    assert summary.total_crop_districts == 2
    assert summary.matched_districts == 1
    assert summary.unmatched_districts == 1
    assert summary.match_rate_pct == 50.0
    assert unmatched_csv.is_file()
    assert gpkg_out.is_file()
    assert png_out.is_file()

    exported = gpd.read_file(gpkg_out, layer="district_rice_yield_2010_2014")
    assert exported.crs is not None and exported.crs.to_epsg() == 4326
    assert float(exported.iloc[0]["weighted_avg_rice_yield_t_ha"]) == 3.5
