

from dataclasses import dataclass
from pathlib import Path
import re
import time
from typing import Any

import geopandas as gpd
import matplotlib
import pandas as pd
from rapidfuzz import fuzz, process
from sqlalchemy import text

matplotlib.use("Agg")  # Headless backend for deterministic PNG rendering
import matplotlib.pyplot as plt  # noqa: E402

from config.database import get_db_connection  # noqa: E402
from config.logger_config import get_logger  # noqa: E402
from config.setting import OUTPUTS_DIR, RAW_DATA_DIR, REPORTS_DIR  # noqa: E402

logger = get_logger("Geospatial")

INDIA_EQUAL_AREA_CRS = "EPSG:7755"  # WGS 84 / India NSF LCC (meters)
FUZZY_MATCH_THRESHOLD = 86.0

# Known historical Indian state/district renames & administrative equivalents (1997–2015 vs modern ADM2)
STATE_ALIASES: dict[str, str] = {
    "andaman and nicobar islands": "andaman and nicobar",
    "dadra and nagar haveli": "dadra and nagar haveli and daman and diu",
    "daman and diu": "dadra and nagar haveli and daman and diu",
    "jammu and kashmir": "jammu and kashmir",
    "orissa": "odisha",
    "pondicherry": "puducherry",
    "uttaranchal": "uttarakhand",
}

DISTRICT_ALIASES: dict[str, str] = {
    "allahabad": "prayagraj",
    "bangalore": "bengaluru urban",
    "bangalore rural": "bengaluru rural",
    "belgaum": "belagavi",
    "bellary": "ballari",
    "bijapur": "vijayapura",
    "chikmagalur": "chikkamagaluru",
    "cuddapah": "ysr",
    "faizabad": "ayodhya",
    "gulbarga": "kalaburagi",
    "gurgaon": "gurugram",
    "hissar": "hisar",
    "hugli": "hooghly",
    "kochbihar": "cooch behar",
    "kheri": "lakhimpur kheri",
    "mewat": "nuh",
    "mysore": "mysuru",
    "north twenty four parganas": "north 24 parganas",
    "south twenty four parganas": "south 24 parganas",
    "pashchim champaran": "west champaran",
    "purba champaran": "east champaran",
    "pashchim medinipur": "paschim medinipur",
    "purba medinipur": "purba medinipur",
    "rangareddi": "ranga reddy",
    "shimoga": "shivamogga",
    "tumkur": "tumakuru",
    "visakhapatanam": "visakhapatnam",
}


@dataclass(frozen=True)
class GeospatialSummary:
    """Summary metrics produced by the Part C geospatial workflow."""

    total_crop_districts: int
    matched_districts: int
    unmatched_districts: int
    match_rate_pct: float
    implausible_single_crop_districts: int
    multicropping_districts: int
    gpkg_path: Path
    png_path: Path
    unmatched_csv_path: Path


def _normalize_geo_name(name: str) -> str:
    """Canonicalize administrative names for deterministic string matching."""
    cleaned = name.lower().strip()
    cleaned = re.sub(r"\([^)]*\)", "", cleaned)  # Strip parenthetical suffixes
    cleaned = cleaned.replace("&", " and ")
    cleaned = re.sub(r"[^a-z0-9\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _canonical_state(state_name: str) -> str:
    norm = _normalize_geo_name(state_name)
    return STATE_ALIASES.get(norm, norm)


def _canonical_district(district_name: str) -> str:
    norm = _normalize_geo_name(district_name)
    return DISTRICT_ALIASES.get(norm, norm)


def _load_adm2_with_states(adm1_path: Path, adm2_path: Path) -> gpd.GeoDataFrame:
    """Load ADM2 district polygons and spatially attach parent ADM1 state names."""
    if not adm1_path.is_file() or not adm2_path.is_file():
        raise FileNotFoundError(
            f"Boundary files missing. Expected '{adm1_path}' and '{adm2_path}'."
        )

    adm1 = gpd.read_file(adm1_path)[["shapeName", "geometry"]].rename(
        columns={"shapeName": "adm1_state_raw"}
    )
    adm2 = gpd.read_file(adm2_path)[["shapeID", "shapeName", "geometry"]].rename(
        columns={"shapeID": "adm2_shape_id", "shapeName": "adm2_district_raw"}
    )

    adm1 = adm1.to_crs("EPSG:4326")
    adm2 = adm2.to_crs("EPSG:4326")

    # Use representative points inside each district polygon to assign parent state cleanly
    adm2_points = adm2.copy()
    adm2_points["geometry"] = adm2_points.geometry.representative_point()

    joined = gpd.sjoin(adm2_points, adm1, how="left", predicate="within")
    joined = joined.drop_duplicates(subset=["adm2_shape_id"])

    adm2 = adm2.merge(
        joined[["adm2_shape_id", "adm1_state_raw"]],
        on="adm2_shape_id",
        how="left",
    )
    adm2["adm1_state_raw"] = adm2["adm1_state_raw"].fillna("Unknown")
    adm2["state_canon"] = adm2["adm1_state_raw"].map(_canonical_state)
    adm2["district_canon"] = adm2["adm2_district_raw"].map(_canonical_district)

    # Compute exact district land area in hectares using India equal-area projection (EPSG:7755)
    adm2_equal_area = adm2.to_crs(INDIA_EQUAL_AREA_CRS)
    adm2["polygon_land_area_ha"] = (adm2_equal_area.geometry.area / 10_000.0).round(2)

    return adm2


def _classify_unmatched_reason(
    state_name: str,
    district_name: str,
    state_exists_in_adm1: bool,
) -> tuple[str, str]:
    """Classify why a district failed polygon matching and provide an actionable resolution."""
    dist_lower = district_name.lower()
    if "telangana" in state_name.lower() or "andhra pradesh" in state_name.lower():
        return (
            "State bifurcation / district reorganization (Telangana split in 2014)",
            "Apply a temporal district crosswalk mapping 1997–2013 Andhra Pradesh districts to post-2014 Telangana/AP ADM2 boundaries.",
        )
    if any(token in dist_lower for token in ("urban", "rural", "north", "south", "east", "west", "suburban")):
        return (
            "Administrative split or directional sub-division mismatch against ADM2 boundaries",
            "Dissolve split sub-district polygons into the parent historical district polygon or map via Census 2001/2011 district codes.",
        )
    if not state_exists_in_adm1:
        return (
            "State/UT boundary naming or merger mismatch in ADM1 layer",
            "Add explicit state/UT crosswalk entry (e.g., merged Union Territories) before spatial filtering.",
        )
    return (
        "Historical district rename, post-2015 carving, or spelling divergence beyond fuzzy threshold",
        "Cross-reference Indian LGD (Local Government Directory) / Census 2011 district codes and add verified alias mapping.",
    )


def run_geospatial_enrichment(
    adm1_path: Path = RAW_DATA_DIR / "geoBoundaries-IND-ADM1.geojson",
    adm2_path: Path = RAW_DATA_DIR / "geoBoundaries-IND-ADM2.geojson",
    unmatched_csv_path: Path = REPORTS_DIR / "unmatched_districts.csv",
    gpkg_path: Path = OUTPUTS_DIR / "india_district_rice_yield_2010_2014.gpkg",
    png_path: Path = REPORTS_DIR / "india_rice_yield_2010_2014.png",
) -> GeospatialSummary:
    """Match crop districts to ADM2 polygons, check area plausibility, and export 2010–2014 rice yield."""
    start_time = time.perf_counter()
    logger.info("Loading ADM1 & ADM2 boundary GeoJSON files and computing EPSG:7755 land areas...")
    adm2 = _load_adm2_with_states(adm1_path, adm2_path)

    with get_db_connection() as conn:
        dim_districts = pd.read_sql(
            text("SELECT district_id, state_name, district_name FROM analytics.dim_district ORDER BY state_name, district_name;"),
            conn,
        )
        area_stats = pd.read_sql(
            text(
                """
                WITH annual_district_area AS (
                    SELECT
                        district_id,
                        crop_year,
                        MAX(area_ha) AS max_single_crop_area_ha,
                        SUM(area_ha) AS total_annual_cropped_area_ha
                    FROM analytics.fact_district_crop_yield
                    GROUP BY district_id, crop_year
                )
                SELECT
                    district_id,
                    MAX(max_single_crop_area_ha) AS peak_single_crop_area_ha,
                    MAX(total_annual_cropped_area_ha) AS peak_annual_cropped_area_ha
                FROM annual_district_area
                GROUP BY district_id;
                """
            ),
            conn,
        )
        rice_yield_df = pd.read_sql(
            text(
                """
                SELECT
                    f.district_id,
                    COUNT(DISTINCT f.crop_year) AS years_observed,
                    ROUND(SUM(f.production_tonnes) / NULLIF(SUM(f.area_ha), 0), 4) AS weighted_avg_rice_yield_t_ha,
                    ROUND(AVG(f.yield_tonnes_per_ha), 4) AS simple_avg_rice_yield_t_ha,
                    ROUND(SUM(f.area_ha), 2) AS total_rice_area_ha_2010_2014
                FROM analytics.fact_district_crop_yield f
                JOIN analytics.dim_crop c ON f.crop_id = c.crop_id
                WHERE LOWER(c.crop_name) = 'rice'
                  AND f.crop_year BETWEEN 2010 AND 2014
                GROUP BY f.district_id;
                """
            ),
            conn,
        )

    matched_records: list[dict[str, Any]] = []
    unmatched_records: list[dict[str, Any]] = []
    adm1_known_states = set(adm2["state_canon"].unique())

    for row in dim_districts.itertuples(index=False):
        state_canon = _canonical_state(str(row.state_name))
        dist_canon = _canonical_district(str(row.district_name))

        state_candidates = adm2[adm2["state_canon"] == state_canon]
        if state_candidates.empty:
            # Fallback to global ADM2 search if state boundary shifted (e.g., Telangana/AP)
            search_pool = adm2
        else:
            search_pool = state_candidates

        # Tier 1: Exact canonical match
        exact = search_pool[search_pool["district_canon"] == dist_canon]
        if not exact.empty:
            best = exact.iloc[0]
            matched_records.append(
                {
                    "district_id": row.district_id,
                    "state_name": row.state_name,
                    "district_name": row.district_name,
                    "adm2_shape_id": best["adm2_shape_id"],
                    "adm2_district_raw": best["adm2_district_raw"],
                    "match_method": "EXACT",
                    "match_score": 100.0,
                }
            )
            continue

        # Tier 2: Fuzzy token-sort match within candidate pool
        choices = search_pool["district_canon"].tolist()
        fuzzy_hit = process.extractOne(dist_canon, choices, scorer=fuzz.token_sort_ratio)
        if fuzzy_hit is not None and fuzzy_hit[1] >= FUZZY_MATCH_THRESHOLD:
            matched_canon, score, _ = fuzzy_hit
            best = search_pool[search_pool["district_canon"] == matched_canon].iloc[0]
            matched_records.append(
                {
                    "district_id": row.district_id,
                    "state_name": row.state_name,
                    "district_name": row.district_name,
                    "adm2_shape_id": best["adm2_shape_id"],
                    "adm2_district_raw": best["adm2_district_raw"],
                    "match_method": "FUZZY",
                    "match_score": round(float(score), 1),
                }
            )
            continue

        # Tier 3: Unmatched district audit entry
        best_guess = fuzzy_hit[0] if fuzzy_hit else ""
        best_score = round(float(fuzzy_hit[1]), 1) if fuzzy_hit else 0.0
        reason, resolution = _classify_unmatched_reason(
            str(row.state_name),
            str(row.district_name),
            state_canon in adm1_known_states,
        )
        unmatched_records.append(
            {
                "district_id": row.district_id,
                "state_name": row.state_name,
                "district_name": row.district_name,
                "closest_adm2_candidate": best_guess,
                "best_fuzzy_score": best_score,
                "failure_reason": reason,
                "resolution_strategy": resolution,
            }
        )

    matched_df = pd.DataFrame(matched_records)
    unmatched_df = pd.DataFrame(unmatched_records)

    unmatched_csv_path.parent.mkdir(parents=True, exist_ok=True)
    unmatched_df.to_csv(unmatched_csv_path, index=False)

    total_districts = len(dim_districts)
    matched_count = len(matched_df)
    unmatched_count = len(unmatched_df)
    match_rate_pct = round((matched_count / total_districts) * 100.0, 2) if total_districts else 0.0

    logger.info(
        "District polygon matching complete: %d / %d matched (%.2f%%). Unmatched written to '%s'.",
        matched_count,
        total_districts,
        match_rate_pct,
        unmatched_csv_path,
    )

    # Merge matched districts with ADM2 polygons, land areas, crop area stats, and 2010–2014 rice yield
    enriched = matched_df.merge(
        adm2[["adm2_shape_id", "polygon_land_area_ha", "geometry"]],
        on="adm2_shape_id",
        how="left",
    )
    enriched = enriched.merge(area_stats, on="district_id", how="left")
    enriched = enriched.merge(rice_yield_df, on="district_id", how="left")

    enriched["single_crop_land_ratio"] = (
        enriched["peak_single_crop_area_ha"] / enriched["polygon_land_area_ha"]
    ).round(3)
    enriched["annual_cropped_land_ratio"] = (
        enriched["peak_annual_cropped_area_ha"] / enriched["polygon_land_area_ha"]
    ).round(3)
    enriched["area_plausibility_flag"] = enriched.apply(
        lambda r: (
            "IMPLAUSIBLE_SINGLE_CROP_EXCEEDS_LAND"
            if pd.notna(r["single_crop_land_ratio"]) and r["single_crop_land_ratio"] > 1.0
            else (
                "PLAUSIBLE_MULTICROPPING"
                if pd.notna(r["annual_cropped_land_ratio"]) and r["annual_cropped_land_ratio"] > 1.0
                else "PLAUSIBLE_WITHIN_LAND_AREA"
            )
        ),
        axis=1,
    )

    implausible_single = int(
        (enriched["area_plausibility_flag"] == "IMPLAUSIBLE_SINGLE_CROP_EXCEEDS_LAND").sum()
    )
    multicropping_count = int(
        (enriched["area_plausibility_flag"] == "PLAUSIBLE_MULTICROPPING").sum()
    )

    export_gdf = adm2[["adm2_shape_id", "adm1_state_raw", "adm2_district_raw", "polygon_land_area_ha", "geometry"]].merge(
        enriched[
            [
                "adm2_shape_id",
                "state_name",
                "district_name",
                "match_method",
                "peak_single_crop_area_ha",
                "peak_annual_cropped_area_ha",
                "area_plausibility_flag",
                "years_observed",
                "weighted_avg_rice_yield_t_ha",
                "simple_avg_rice_yield_t_ha",
                "total_rice_area_ha_2010_2014",
            ]
        ].drop_duplicates(subset=["adm2_shape_id"]),
        on="adm2_shape_id",
        how="left",
    )
    export_gdf = gpd.GeoDataFrame(export_gdf, geometry="geometry", crs="EPSG:4326")

    gpkg_path.parent.mkdir(parents=True, exist_ok=True)
    export_gdf.to_file(gpkg_path, layer="district_rice_yield_2010_2014", driver="GPKG")

    # Render static choropleth PNG map
    _render_rice_yield_map(export_gdf, png_path, match_rate_pct)

    elapsed = time.perf_counter() - start_time
    logger.info(
        "Geospatial enrichment complete in %.2fs -> GeoPackage: '%s', Map: '%s'.",
        elapsed,
        gpkg_path,
        png_path,
    )

    return GeospatialSummary(
        total_crop_districts=total_districts,
        matched_districts=matched_count,
        unmatched_districts=unmatched_count,
        match_rate_pct=match_rate_pct,
        implausible_single_crop_districts=implausible_single,
        multicropping_districts=multicropping_count,
        gpkg_path=gpkg_path,
        png_path=png_path,
        unmatched_csv_path=unmatched_csv_path,
    )


def _render_rice_yield_map(
    gdf: gpd.GeoDataFrame,
    png_path: Path,
    match_rate_pct: float,
) -> None:
    """Render a clean static PNG choropleth of 2010–2014 district average rice yield (tonnes/ha)."""
    png_path.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(1, 1, figsize=(11, 12), dpi=220)
    gdf.plot(
        column="weighted_avg_rice_yield_t_ha",
        cmap="YlGn",
        linewidth=0.2,
        edgecolor="#555555",
        legend=True,
        legend_kwds={
            "label": "Area-Weighted Average Rice Yield (tonnes / ha, 2010–2014)",
            "orientation": "horizontal",
            "shrink": 0.65,
            "pad": 0.03,
        },
        missing_kwds={
            "color": "#EAEAEA",
            "edgecolor": "#AAAAAA",
            "hatch": "///",
            "label": "No Rice Data / Unmatched District",
        },
        ax=ax,
    )

    ax.set_title(
        "India District-Level Average Rice Yield (2010–2014)\n"
        f"Source: Ministry of Agriculture & geoBoundaries ADM2 | District Match Rate: {match_rate_pct:.1f}%",
        fontsize=13,
        fontweight="bold",
        pad=14,
    )
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(png_path, bbox_inches="tight")
    plt.close(fig)