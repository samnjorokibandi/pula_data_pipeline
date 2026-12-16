# Part A: Data Ingestion, Cleaning & Star Schema Modeling

This document details the architectural and modeling decisions behind Stage 1 (`fetch.py` -> `ingest.py` -> `transform.py`).

---

## 1. Medallion Schema Architecture (PostgreSQL)

Rather than mutating raw partner files in place or coercing types blindly during CSV import, the pipeline separates concerns across three PostgreSQL schemas:

| Schema | Table(s) | Purpose | Mutability |
| :--- | :--- | :--- | :--- |
| **`raw`** | `raw.crop_production`<br>`raw.ingestion_log` | Verbatim CSV landing table (`TEXT` columns) + SHA-256 ingestion audit log. | Replaced only when source file SHA-256 changes. |
| **`clean`** | `clean.crop_production` | Typed, whitespace-trimmed, standardized, and deduplicated records with validity flags (`is_valid_yield_row`). | Truncated & rebuilt deterministically from `raw`. |
| **`analytics`** | `analytics.dim_district`<br>`analytics.dim_crop`<br>`analytics.fact_district_crop_yield` | Star schema serving validated historical yield series (`tonnes / ha`) for insurance pricing. | Upserted idempotently via `ON CONFLICT`. |

---

## 2. Star Schema & Primary Key Enforcement

```text
+--------------------------+       +----------------------------------------+       +-----------------------+
|  analytics.dim_district  |       |  analytics.fact_district_crop_yield    |       |  analytics.dim_crop   |
+--------------------------+       +----------------------------------------+       +-----------------------+
| PK district_id (SERIAL)  |<------| PK, FK district_id (INT)               |   +-->| PK crop_id (SERIAL)   |
|    state_name (TEXT)     |       | PK     crop_year (INT)                 |   |   |    crop_name (TEXT)   |
|    district_name (TEXT)  |       | PK     season (TEXT)                   |   |   +-----------------------+
| UNIQUE(state, district)  |       | PK, FK crop_id (INT)                   |---+
+--------------------------+       |        area_ha (NUMERIC(18,4))         |
                                   |        production_tonnes (NUMERIC)     |
                                   |        yield_tonnes_per_ha (NUMERIC)   |
                                   |        updated_at (TIMESTAMPTZ)        |
                                   +----------------------------------------+

