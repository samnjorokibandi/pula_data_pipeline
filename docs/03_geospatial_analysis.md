

# Part C: Geospatial Enrichment, Land Area Plausibility & Spatial Exports

This document details the spatial joining, administrative name matching, equal-area land plausibility verification and 2010–2014 rice yield mapping implemented in Stage 4 (`src/etl/geospatial.py`).

---

## 1. Two-Stage Spatial & Algorithmic District Matching

`geoBoundaries-IND-ADM2.geojson` supplies district polygons (`shapeName`) without an embedded state column, whereas `geoBoundaries-IND-ADM1.geojson` supplies state/union-territory polygons. Matching district names globally across India causes false positives because identical district names exist in multiple states (for example, *Aurangabad* in Bihar vs. Maharashtra, or *Bilaspur* in Chhattisgarh vs. Himachal Pradesh).

To resolve this without hardcoding brittle manual lookup tables, `geospatial.py` runs a deterministic, data-driven pipeline:

1. **Spatial Parent-State Assignment (`ADM2` -> `ADM1`):**
   * Reprojects both layers to `EPSG:4326`, computes each `ADM2` polygon's interior `representative_point()`, and executes `gpd.sjoin(..., predicate="within")` against `ADM1` so every district polygon inherits its parent state boundary.
2. **Algorithmic Canonicalization (`_normalize_geo_name`):**
   * Lowercases strings, strips parenthetical notes (`(...)`), converts `&` to `and`, removes non-alphanumeric punctuation, and collapses repeated whitespace on both `analytics.dim_district` and `ADM2`.
3. **State-Bounded Two-Tier Matching (`rapidfuzz`):**
   * **Tier 1 (Exact Match):** Matches canonical district names within the matched parent state (`score = 100.0`).
   * **Tier 2 (Fuzzy Token-Sort Match):** Applies `rapidfuzz.fuzz.token_sort_ratio` (threshold `>= 85.0`) within the candidate state pool to resolve transliteration variants (such as `Ahmadabad` vs. `Ahmedabad` or `Hugli` vs. `Hooghly`).
   * **Tier 3 (Unmatched Diagnostics):** Any district failing both tiers is exported to `reports/unmatched_districts.csv` with its closest `ADM2` candidate, fuzzy score, diagnosed root cause, and remediation path.

---

## 2. Unmatched District Failure Modes & Resolution Strategies

Every unmatched record in `reports/unmatched_districts.csv` falls into one of three systematic administrative causes:

| Failure Category | Why It Occurs in 1997–2015 vs. Modern `ADM2` | Production Resolution Strategy |
| :--- | :--- | :--- |
| **1. State Bifurcation & UT Mergers** | Telangana separated from Andhra Pradesh in June 2014, and Dadra & Nagar Haveli merged with Daman & Diu in 2020; historical crop rows retain pre-reorganization state labels. | Maintain a temporal state-district crosswalk keyed by Indian Census (2001/2011) or Local Government Directory (LGD) codes. |
| **2. Sub-District Splits & Directional Qualifiers** | Districts split into directional or urban/rural units over time (e.g., *North / South*, *Urban / Rural* subdivisions) appear at different aggregation levels between survey records and modern `ADM2`. | Dissolve split `ADM2` polygons into their parent historical district boundary when aggregating multi-decade series. |
| **3. Official Renames & Post-2015 District Carving** | Post-2015 district creations and official city/district renames (e.g., *Allahabad* -> *Prayagraj*, *Gurgaon* -> *Gurugram*) fall below token similarity thresholds. | Join on canonical LGD district codes rather than free-text names in upstream ingestion. |

---

## 3. Equal-Area Land Plausibility Check (`EPSG:7755`)

Geographic coordinates (`EPSG:4326`, degrees) distort surface area across latitudes and cannot be used directly for planar area calculations.

* **Projection Choice:** All `ADM2` polygons are reprojected to **`EPSG:7755` (`WGS 84 / India NSF LCC`)**, an ISRO National Spatial Framework Lambert Conformal Conic projection in **meters** covering onshore/offshore India. Polygon areas are converted via $\text{hectares} = \text{area}_{\text{m}^2} / 10{,}000$.
* **Two-Level Plausibility Audit:**
  1. **Single-Crop Seasonal Area vs. District Land Area (`single_crop_land_ratio`):** Compares peak single-crop seasonal area (`MAX(area_ha)`) against total district geographical area (`polygon_land_area_ha`). Any district where a single crop in one season exceeds `100%` of total district land area (`IMPLAUSIBLE_SINGLE_CROP_EXCEEDS_LAND`) indicates unit confusion (e.g., acres or hectares shifted by a factor of 10) or boundary mismatch.
  2. **Annual Gross Cropped Area vs. District Land Area (`annual_cropped_land_ratio`):** Sums cultivated area across all seasons (`Kharif` + `Rabi` + `Zaid` + `Whole Year`) within a calendar year. Ratios between `1.0` and `2.0` (`PLAUSIBLE_MULTICROPPING`) reflect **legitimate Indian multi-cropping**—where the same agricultural parcel is harvested two or three times per year—rather than data corruption.

---

## 4. Spatial Deliverables (2010–2014 Average Rice Yield)

* **Curated Spatial Layer (`outputs/india_district_rice_yield_2010_2014.gpkg`):**
  * GeoPackage (`EPSG:4326`, layer `district_rice_yield_2010_2014`) holding all `ADM2` district polygons enriched with `polygon_land_area_ha`, `area_plausibility_flag`, `years_observed`, `weighted_avg_rice_yield_t_ha` ($\sum \text{production} / \sum \text{area}$), `simple_avg_rice_yield_t_ha`, and `total_rice_area_ha_2010_2014`.
  * Area-weighted mean yield is prioritized over simple mean yield for insurance pricing so low-acreage outlier seasons do not skew district baseline risk.
* **Static Choropleth Map (`reports/india_rice_yield_2010_2014.png`):**
  * High-DPI (`220 DPI`) national choropleth highlighting high-productivity irrigated rice belts (Punjab, Haryana, coastal Andhra Pradesh, Tamil Nadu, West Bengal) and cross-hatching unmatched or non-rice districts clearly.