

# Part B: Automated Data Quality Engine & Actuarial Impact

This document outlines the architecture, rule design, severity gates and insurance pricing implications of Stage 3 (`src/etl/quality.py` -> `reports/dq_report.md`).

---

## 1. Design & Execution Model

Data quality validation executes automatically inside `main.py` immediately after `run_transformations()` populates `clean.crop_production` and `analytics.fact_district_crop_yield`.

* **Declarative Rule Registry (`QualityCheckSpec`):** Every rule encapsulates its `check_id`, quality dimension, human-readable description, enforcement severity (`BLOCK` vs. `WARN`), data disposition (`FIX`, `FLAG`, or `EXCLUDE`), actuarial rationale, and parameterized SQL (`count_sql` + `sample_sql`) in a single frozen dataclass.
* **Deterministic & Idempotent Reporting:** Each pipeline run queries the current PostgreSQL state and atomically overwrites `reports/dq_report.md` with up-to-date counts and up to 5 concrete failing sample rows per rule.

---

## 2. Coverage Across All Five Data Quality Dimensions

| Check ID | Dimension | Rule Summary | Severity | Disposition |
| :--- | :--- | :--- | :---: | :---: |
| **`DQ-01`** | Completeness | Missing/blank `production` in `raw.crop_production` | `WARN` | `EXCLUDE` |
| **`DQ-02`** | Completeness | Missing core keys (`state`, `district`, `year`, `season`, `crop`) or `area` | `WARN` | `EXCLUDE` |
| **`DQ-03`** | Uniqueness | Duplicate `(state, district, year, season, crop)` after string normalization | `WARN` | `FIX` |
| **`DQ-04`** | Uniqueness | Duplicate composite primary keys in `analytics.fact_district_crop_yield` | `BLOCK` | `EXCLUDE` |
| **`DQ-05`** | Valid Values | Non-positive cultivated area (`area_ha <= 0`) | `WARN` | `EXCLUDE` |
| **`DQ-06`** | Valid Values | Negative area, production, or yield leaking into Gold fact table | `BLOCK` | `EXCLUDE` |
| **`DQ-07`** | Valid Values | `crop_year` outside expected 1997–2015 historical window | `WARN` | `FLAG` |
| **`DQ-08`** | Consistency | Consecutive-year yield jump `> 10x` for identical `(district, season, crop)` | `WARN` | `FLAG` |
| **`DQ-09`** | Consistency | Zero production (`0 t`) across substantial cultivated area (`>= 100 ha`) | `WARN` | `FLAG` |
| **`DQ-10`** | Plausibility | Field/cereal crop yield exceeding biophysical threshold (`> 25 t/ha`) | `WARN` | `FLAG` |

---

## 3. Severity Gates & Disposition Policy

* **`BLOCK` vs. `WARN` Gates:**
  * `BLOCK` rules (`DQ-04`, `DQ-06`) guard structural invariants of the Gold star schema (primary key uniqueness and non-negative physical quantities). If any `BLOCK` rule returns `> 0` failing rows, `dq_report.md` is written for immediate triage and `run_data_quality_checks()` raises a `RuntimeError` to halt downstream geospatial exports.
  * `WARN` rules capture expected real-world survey imperfections (missing production surveys, trailing spaces, extreme outlier yields), logging structured warnings and sample records without breaking automated batch runs.
* **`FIX` vs. `FLAG` vs. `EXCLUDE`:**
  * **`FIX` (`DQ-03`):** Whitespace and casing collisions are deterministically normalized and deduplicated in `sql/02_clean.sql`.
  * **`EXCLUDE` (`DQ-01`, `DQ-02`, `DQ-05`):** Rows lacking a valid positive denominator (`area_ha > 0`) or numeric `production_tonnes` are retained in `clean.crop_production` (`is_valid_yield_row = FALSE`) for audit traceability and excluded from `analytics.fact_district_crop_yield`.
  * **`FLAG` (`DQ-07`–`DQ-10`):** Plausibility and year-over-year anomalies are surfaced with concrete sample rows in `reports/dq_report.md` so actuaries can apply crop-specific winsorization or unit conversions during pricing calibration rather than silently deleting valid bumper harvests.

---

## 4. Top Three Distortions to Area-Yield Index Insurance Pricing

1. **Unit Heterogeneity & Order-of-Magnitude Spikes (`DQ-08` & `DQ-10`):** Crops such as Coconut (historically reported in individual nuts rather than metric tonnes) or isolated decimal/unit entry errors (`kg` or `quintals` entered as `tonnes`) produce yields exceeding `1,000 t/ha`. Left unflagged, a single order-of-magnitude outlier inflates both the historical mean yield and standard deviation, overpricing actuarially fair premiums and skewing trigger thresholds.
2. **Conflating Missing Production (`NULL`) with Zero Harvest (`Production = 0`) (`DQ-01` & `DQ-09`):** In area-yield index insurance, `0 t/ha` represents total crop loss and triggers maximum indemnity payout. Imputing `NULL` survey records (`3,730+` rows) as `0`—or failing to audit `0`-production entries on large areas (`>= 100 ha`)—would artificially inflate historical loss frequency and make policies unaffordable.
3. **Duplicate District-Crop-Season-Year Keys (`DQ-03` & `DQ-04`):** Trailing whitespace and casing differences in raw partner extracts create duplicate records for the same district and season. Without canonicalization and composite primary key enforcement, duplicated district-years receive double weight in regional loss-cost aggregations.