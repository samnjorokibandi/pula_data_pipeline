# Pula Data Pipeline (ETL)

An end-to-end, idempotent ETL and geospatial analytics pipeline that transforms raw Indian district-level crop production records (1997–2015) and administrative boundary polygons into a validated historical yield series (`tonnes / hectare`) for area-yield index insurance pricing.


## Architecture Overview

```text
+-----------------------+      +-----------------------+      +-----------------------+      +-----------------------+      +-----------------------+
|          RAW          |      |       CLEANING        |      |    TRANSFORMATION     |      |         LOAD          |      |        RESULTS        |
+-----------------------+      +-----------------------+      +-----------------------+      +-----------------------+      +-----------------------+
| - crop_production.csv | ---> | - clean.crop_         | ---> | - analytics.dim_      | ---> | - 10 Automated DQ     | ---> | - dq_report.md        |
| - geoBoundaries       |      |   production          |      |   district & dim_crop |      |   Gates (BLOCK/WARN)  |      | - unmatched_          |
|   ADM1 & ADM2 GeoJSON |      | - Type casting &      |      | - fact_district_crop_ |      | - State-bounded ADM2  |      |   districts.csv       |
| - raw.crop_production |      |   regex guards        |      |   yield (yield t/ha)  |      |   polygon join        |      | - india_district_rice |
| - SHA-256 audit log   |      | - Retain 0-yield rows |      | - PK upsert           |      | - EPSG:7755 area      |      |   _yield_2010_2014    |
|                       |      | - Quarantine flags    |      |   enforcement         |      |   plausibility check  |      |   (.gpkg & .png)      |
+-----------------------+      +-----------------------+      +-----------------------+      +-----------------------+      +-----------------------+

```

---

## 1. Quickstart Setup & Prerequisites

### Prerequisites
- **Python:** `3.11+` (tested on `3.11.15`)
- **Package Manager:** [`uv`](https://docs.astral.sh/uv/)
- **Database:** PostgreSQL `18+` running locally (with PostGIS optional for local runs; `geopandas` handles planar projections natively), alternative Postgre neon DB

### Local Setup
1. **Clone the repository:**
    ```bash
      git clone https://github.com/samnjorokibandi/pula_data_pipeline
    ```
    navigate to the directory
    ```
      cd pula_data_pipeline
    ```
1. **Create a local PostgreSQL database:**
   ```bash
   createdb pula_etl
   ```
2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Or create a `.env` file in the project root with your connection string:
   ```
   DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/pula_etl
   ```
   other environment variables are
   ```
       KAGGLE_USERNAME=
       KAGGLE_KEY=
   ```
4. **Install dependencies:**
   ```bash
   make setup
   # Equivalent: uv sync
   ```

## 2. Run in One Command

Execute the full pipeline end-to-end (raw ingestion -> SQL clean & star schema modeling -> 10 data quality checks -> EPSG:7755 geospatial matching & exports):

```bash
make run
# Equivalent: uv run python main.py
```

(Recommended For pipeline to run)
To run linting (ruff), static type checking (mypy), full unit/integration tests (pytest) and the pipeline together:

```bash
make all
```

## For Comprehensive documentation visit doc/

## 3. Project Structure

```text
pula-data-pipeline/
├── main.py                              # Root pipeline orchestrator (Stages 0–4)
├── Makefile                             # Single-command setup, lint, test and run targets
├── pyproject.toml                       # Project dependencies & Ruff/Pytest config
├── .env.example                         # Environment variable template
├── DESIGN.md                            # Part D: Two-page AWS production & orchestration design
├── AI_USAGE.md                          # Transparency log of AI tool usage & human review
├── docs/
│   ├── 01_data_modeling.md              # Part A: Medallion architecture & star schema design
│   ├── 02_data_quality.md               # Part B: 10 DQ rules, severity gates & actuarial impact
│   └── 03_geospatial_analysis.md        # Part C: ADM2 polygon matching & EPSG:7755 area audit
├── sql/
│   ├── 01_raw.sql                       # Raw schema & SHA-256 ingestion idempotency log
│   ├── 02_clean.sql                     # Typed clean layer, regex casting & yield validation flags
│   └── 03_model.sql                     # Gold star schema (dim_district, dim_crop, fact table)
├── src/
│   ├── config/
│   │   ├── database.py                  # URL-keyed SQLAlchemy engine cache & atomic transactions
│   │   ├── logger_config.py             # Structured console & rotating file logging
│   │   └── setting.py                   # Centralized paths, filenames & environment loading
│   └── etl/
│       ├── fetch.py                     # Raw dataset resolver (local check + automated fallback)
│       ├── ingest.py                    # Verbatim CSV loader with SHA-256 deduplication
│       ├── transform.py                 # SQL stage executor (raw -> clean -> analytics)
│       ├── quality.py                   # 10-rule automated DQ engine & dq_report.md writer
│       └── geospatial.py                # State-bounded ADM2 matching, EPSG:7755 area & map export
├── tests/
│   ├── test_database.py                 # Connectivity, rollback & URL isolation tests
│   ├── test_ingest.py                   # Header contract & SHA-256 idempotency tests
│   ├── test_quality.py                  # DQ report generation & BLOCK failure halt tests
│   └── test_geospatial.py               # Normalization, EPSG:7755 area & GeoPackage/PNG tests
├── reports/
│   ├── dq_report.md                     # Generated Part B data quality audit report
│   ├── unmatched_districts.csv          # Generated Part C unmatched districts & resolution guide
│   └── india_rice_yield_2010_2014.png   # Generated Part C static choropleth map
└── outputs/
    └── india_district_rice_yield_2010_2014.gpkg  # Generated Part C GeoPackage spatial layer
```

## 4. Pipeline Stages & Generated Deliverables

- **Part A — Ingestion & Star Schema Modeling (Complete):** Loads `crop_production.csv` verbatim into `raw.crop_production` with SHA-256 file tracking, cleans and types fields in `clean.crop_production`, and builds `analytics.dim_district`, `analytics.dim_crop`, and `analytics.fact_district_crop_yield`. See [`docs/01_data_modeling.md`](docs/01_data_modeling.md).
- **Part B — Automated Data Quality (Complete):** Runs 10 declarative checks across Completeness, Uniqueness, Valid Values, Row Consistency, and Plausibility (`src/etl/quality.py`), enforcing BLOCK/WARN gates and generating `reports/dq_report.md`. See [`docs/02_data_quality.md`](docs/02_data_quality.md).
- **Part C — Geospatial Enrichment (Complete):** Spatially assigns ADM2 polygons to ADM1 states, performs zero-hardcoding canonical + state-bounded fuzzy matching (`rapidfuzz`), verifies land area plausibility in EPSG:7755, logs `reports/unmatched_districts.csv`, and exports 2010–2014 average rice yield to `outputs/india_district_rice_yield_2010_2014.gpkg` and `reports/india_rice_yield_2010_2014.png`. See [`docs/03_geospatial_analysis.md`](docs/03_geospatial_analysis.md).
- **Part D — Production Architecture (Complete):** Two-page AWS event-driven architecture (Lambda, Step Functions, Docker on ECS Fargate, RDS PostGIS, Redshift Serverless) documented in [`DESIGN.md`](DESIGN.md) alongside a production `Dockerfile`.

## 5. Time Spent

| Stage | Target Budget | Actual Time | Deliverables |
|---|---|---|---|
| Setup & Tooling | — | 40 min | `uv`, PostgreSQL setup, Makefile, logging, DB config & tests |
| Part A: Ingestion & Modeling | 100 min |  ~110 min | raw/clean/analytics SQL layers, SHA-256 idempotency, `01_data_modeling.md` |
| Part B: Data Quality | 60 min | ~60 min | 10 DQ rules, BLOCK/WARN gates, `dq_report.md`, `02_data_quality.md` |
| Part C: Geospatial | 60 min | ~55 min | State-bounded ADM2 matcher, EPSG:7755 area check, `.gpkg` + `.png`, `03_geospatial_analysis.md` |
| Part D: Production Design & Docs | 45 min | ~40 min | `DESIGN.md` (<= 2 pages), `Dockerfile`, `AI_USAGE.md`, `README.md` |
| **Total** | **~5.08 hrs** | **~5 hrs 05 min** | Full reproducible repo + passing pytest & ruff suite |

## 6. Key Assumptions & Actuarial Trade-Offs

- **Zero Production (0 t) vs. Missing Production (NULL):** Rows with `area_ha > 0` and `production_tonnes = 0` are retained as `yield_tonnes_per_ha = 0` because total crop failure events directly drive area-yield index insurance payouts. Rows with `production IS NULL` or `area_ha <= 0` are quarantined (`is_valid_yield_row = FALSE`) rather than imputed as zero.
- **Area-Weighted vs. Simple Mean Yield:** Both `weighted_avg_rice_yield_t_ha` ($\sum \text{production} / \sum \text{area}$) and `simple_avg_rice_yield_t_ha` are exported in the GeoPackage; area-weighted yield is mapped as the primary actuarial metric so tiny-acreage seasonal anomalies do not distort district baseline risk.
- **Multi-Cropping vs. Single-Crop Area Plausibility:** In EPSG:7755 (WGS 84 / India NSF LCC), annual summed crop area exceeding 100% of district geographical area (1.0–2.0x) is classified as plausible multi-cropping (Kharif + Rabi + Zaid harvests on the same parcel), whereas a single seasonal crop exceeding 100% of district land area is flagged as a unit/reporting anomaly.
- **Zero-Hardcoding District Matching:** Rather than embedding manual district rename dictionaries, matching relies on spatial ADM2-within-ADM1 parent state assignment, algorithmic text normalization, and state-bounded `rapidfuzz` matching so boundary changes (e.g., Telangana bifurcation and post-2015 district splits) surface transparently in `reports/unmatched_districts.csv`.

## 7. What I Would Do Next

1. **Automate CI/CD Quality Gates with GitHub Actions:** Configure a `.github/workflows/ci.yml` pipeline to run `ruff` linting, `mypy` static type checks, `pytest` unit/integration tests against an ephemeral PostgreSQL + PostGIS service container, and SQL contract checks on every Pull Request before merging to `main`.
2. **Expose an HTTP API Endpoint for Live Dashboard Visualizations:** Build a lightweight FastAPI service (`GET /api/v1/districts/yield`, `GET /api/v1/releases/latest`, and GeoJSON tile endpoints) backed by `analytics.fact_district_crop_yield` and PostGIS so actuarial and pricing dashboards update automatically on every new release without manual file downloads.
3. **Integrate Official Indian LGD / Census District Crosswalks:** Join historical 1997–2015 district records against India's Local Government Directory (LGD) and Census 2001/2011 district code crosswalks to resolve post-2014 state bifurcations (Telangana/Andhra Pradesh) and official city renames (`Allahabad` -> `Prayagraj`, `Gurgaon` -> `Gurugram`) toward a ~99%+ polygon match rate.
4. **Crop-Specific Unit Standardization & Outlier Winsorization:** Separate crops reported in non-tonne units (notably Coconut in individual nuts) and apply crop-season interquartile/Z-score caps before actuarial loss-cost modeling.
5. **Push Spatial Joins & Incremental Partition Upserts into PostGIS:** Move `ADM2`-within-`ADM1` spatial assignment (`ST_Within` + `GIST` indexes) and `(country_code, vintage_month)` partition upserts directly into PostgreSQL/PostGIS with automated release diffing (`manifest.json`) as outlined in [`DESIGN.md`](DESIGN.md).


## For Comprehensive Documentation, Visit `docs/`

* [**Part A — Data Modeling & Star Schema (`docs/01_data_modeling.md`)**](docs/01_data_modeling.md): Medallion layer architecture (`raw` -> `clean` -> `analytics`), primary key constraints, and SHA-256 idempotency.
* [**Part B — Data Quality & Validation Gates (`docs/02_data_quality.md`)**](docs/02_data_quality.md): Automated 10-check validation suite across 5 dimensions, `BLOCK`/`WARN` failure rules, and actuarial rationale.
* [**Part C — Geospatial Enrichment & Area Checks (`docs/03_geospatial_analysis.md`)**](docs/03_geospatial_analysis.md): State-bounded ADM2 polygon matching, `EPSG:7755` equal-area plausibility audit, and 2010–2014 rice yield exports.
* [**Part D — Production Architecture (`DESIGN.md`)**](DESIGN.md) & [**AI Transparency Log (`AI_USAGE.md`)**](AI_USAGE.md): AWS event-driven cloud topology, backfills, cost drivers and AI workflow governance.

