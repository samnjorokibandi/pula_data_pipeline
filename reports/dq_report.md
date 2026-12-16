# Automated Data Quality Report — District Crop Yield Pipeline

**Generated:** 2026-12-16 11:04:41 UTC  
**Checks Executed:** 10 | **Clean Pass:** 6 | **Warnings:** 4 | **Blocking Failures:** 0

---

## 1. Executive Summary Matrix

| Check ID | Dimension | Rule Name | Severity | Disposition | Failing Rows | Status |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| `DQ-01` | Completeness | Missing Production Values in Raw Dataset | **WARN** | `EXCLUDE` | 3,730 | FAIL (WARN) |
| `DQ-02` | Completeness | Missing Core Identifier or Area Fields in Raw Dataset | **WARN** | `EXCLUDE` | 0 | PASS |
| `DQ-03` | Uniqueness | Duplicate Natural Keys After Whitespace & Casing Normalization | **WARN** | `FIX` | 0 | PASS |
| `DQ-04` | Uniqueness | Gold Fact Table Composite Primary Key Integrity | **BLOCK** | `EXCLUDE` | 0 | PASS |
| `DQ-05` | Valid Values | Non-Positive Cultivated Area (Area <= 0) | **WARN** | `EXCLUDE` | 0 | PASS |
| `DQ-06` | Valid Values | Negative Production or Negative Yield in Gold Fact Table | **BLOCK** | `EXCLUDE` | 0 | PASS |
| `DQ-07` | Valid Values | Crop Year Outside Expected Historical Window (1997–2015) | **WARN** | `FLAG` | 0 | PASS |
| `DQ-08` | Consistency Between Rows | Extreme Year-over-Year Yield Jump (>10x Prior Year for Same District/Crop/Season) | **WARN** | `FLAG` | 447 | FAIL (WARN) |
| `DQ-09` | Consistency Between Rows | Zero-Production Harvests on Substantial Cultivated Area (>= 100 ha) | **WARN** | `FLAG` | 1,202 | FAIL (WARN) |
| `DQ-10` | Plausibility of Numbers | Biophysically Implausible Cereal/Pulse Yield (> 25 tonnes/ha) | **WARN** | `FLAG` | 453 | FAIL (WARN) |

---

## 2. Detailed Check Diagnostics & Sample Failing Rows

### DQ-01: Missing Production Values in Raw Dataset (Completeness)
* **Rule:** `raw.crop_production.production must not be null or blank`
* **Severity:** `WARN` | **Disposition:** `EXCLUDE` | **Failing Rows:** `3,730`
* **Engineering & Actuarial Rationale:** Null production represents uncollected survey records rather than zero harvest. Imputing zero would falsely simulate crop failures and inflate insurance payouts; therefore rows are retained in `clean` with `is_valid_yield_row = FALSE` and excluded from `analytics`.

| raw_row_id | state_name | district_name | crop_year | season | crop | area | production |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 47 | Andaman and Nicobar Islands | NICOBARS | 2005 | Whole Year  | Arecanut | 795.67 | NULL |
| 52 | Andaman and Nicobar Islands | NICOBARS | 2005 | Whole Year  | Dry chillies | 17.00 | NULL |
| 624 | Andhra Pradesh | ANANTAPUR | 2007 | Kharif      | Moong(Green Gram) | 1000.00 | NULL |
| 631 | Andhra Pradesh | ANANTAPUR | 2007 | Rabi        | Horse-gram | 1000.00 | NULL |
| 699 | Andhra Pradesh | ANANTAPUR | 2009 | Rabi        | Rapeseed &Mustard | 8.00 | NULL |

### DQ-02: Missing Core Identifier or Area Fields in Raw Dataset (Completeness)
* **Rule:** `state_name, district_name, crop_year, season, crop, and area must be non-empty`
* **Severity:** `WARN` | **Disposition:** `EXCLUDE` | **Failing Rows:** `0`
* **Engineering & Actuarial Rationale:** Records lacking spatial/temporal keys or cultivated area cannot produce a valid tonnes/ha denominator and are excluded from the analytical fact table.

_No failing sample rows._

### DQ-03: Duplicate Natural Keys After Whitespace & Casing Normalization (Uniqueness)
* **Rule:** `Normalized (state_name, district_name, crop_year, season, crop) must be unique in raw data`
* **Severity:** `WARN` | **Disposition:** `FIX` | **Failing Rows:** `0`
* **Engineering & Actuarial Rationale:** Trailing spaces and mixed casing in raw text create apparent key collisions. `02_clean.sql` normalizes strings and deterministically collapses duplicates via GROUP BY.

_No failing sample rows._

### DQ-04: Gold Fact Table Composite Primary Key Integrity (Uniqueness)
* **Rule:** `analytics.fact_district_crop_yield must have zero duplicate (district_id, crop_year, season, crop_id) keys`
* **Severity:** `BLOCK` | **Disposition:** `EXCLUDE` | **Failing Rows:** `0`
* **Engineering & Actuarial Rationale:** Duplicate fact grain rows would corrupt historical average and variance calculations used by pricing actuaries; any breach immediately blocks pipeline completion.

_No failing sample rows._

### DQ-05: Non-Positive Cultivated Area (Area <= 0) (Valid Values)
* **Rule:** `clean.crop_production.area_ha must be strictly greater than 0 for yield derivation`
* **Severity:** `WARN` | **Disposition:** `EXCLUDE` | **Failing Rows:** `0`
* **Engineering & Actuarial Rationale:** Division by zero or negative area is mathematically undefined and physically impossible. Flagged as NON_POSITIVE_AREA in `clean` and excluded from `analytics`.

_No failing sample rows._

### DQ-06: Negative Production or Negative Yield in Gold Fact Table (Valid Values)
* **Rule:** `analytics.fact_district_crop_yield must contain zero negative area, production, or yield rows`
* **Severity:** `BLOCK` | **Disposition:** `EXCLUDE` | **Failing Rows:** `0`
* **Engineering & Actuarial Rationale:** Negative crop production or yield is physically impossible and indicates a transformation constraint failure; blocks downstream consumption.

_No failing sample rows._

### DQ-07: Crop Year Outside Expected Historical Window (1997–2015) (Valid Values)
* **Rule:** `crop_year in clean.crop_production must fall between 1997 and 2015 inclusive`
* **Severity:** `WARN` | **Disposition:** `FLAG` | **Failing Rows:** `0`
* **Engineering & Actuarial Rationale:** Years outside 1997–2015 indicate potential multi-decade series shift or typos in partner extracts.

_No failing sample rows._

### DQ-08: Extreme Year-over-Year Yield Jump (>10x Prior Year for Same District/Crop/Season) (Consistency Between Rows)
* **Rule:** `Consecutive-year yield ratio for identical (district_id, season, crop_id) should not exceed 10x`
* **Severity:** `WARN` | **Disposition:** `FLAG` | **Failing Rows:** `447`
* **Engineering & Actuarial Rationale:** Sudden >10x single-year jumps on the same crop/district usually signal decimal-place entry errors (e.g., kg entered instead of tonnes, or ha vs acres) rather than genuine agronomic gains.

| state_name | district_name | crop_name | season | prev_year | crop_year | prev_yield_t_ha | curr_yield_t_ha |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Tamil Nadu | Perambalur | Cashewnut | Whole Year | 2007 | 2008 | 0.275 | 9801.000 |
| West Bengal | Birbhum | Coconut | Whole Year | 2005 | 2006 | 5.000 | 38800.000 |
| Assam | Hailakandi | Coconut | Whole Year | 1997 | 1998 | 0.774 | 5847.619 |
| Assam | Dhubri | Coconut | Whole Year | 1997 | 1998 | 1.963 | 6478.198 |
| Assam | Tinsukia | Coconut | Whole Year | 1997 | 1998 | 1.580 | 5062.500 |

### DQ-09: Zero-Production Harvests on Substantial Cultivated Area (>= 100 ha) (Consistency Between Rows)
* **Rule:** `Flag rows where area_ha >= 100 but production_tonnes = 0 for actuarial verification`
* **Severity:** `WARN` | **Disposition:** `FLAG` | **Failing Rows:** `1,202`
* **Engineering & Actuarial Rationale:** While zero yield is valid for total crop loss, complete zero output across >= 100 ha can also represent unrecorded harvest placeholders ('0' used instead of NULL) and warrants actuarial review.

| state_name | district_name | crop_year | season | crop_name | area_ha | production_tonnes |
| --- | --- | --- | --- | --- | --- | --- |
| Rajasthan | Bikaner | 1999 | Kharif | Bajra | 131853.0000 | 0.0000 |
| Telangana | Adilabad | 2002 | Kharif | Soyabean | 38558.0000 | 0.0000 |
| Jammu And Kashmir | Baramulla | 2003 | Whole Year | Other Fresh Fruits | 20570.0000 | 0.0000 |
| Jammu And Kashmir | Baramulla | 2002 | Whole Year | Other Fresh Fruits | 19205.0000 | 0.0000 |
| Jammu And Kashmir | Pulwama | 2003 | Whole Year | Other Fresh Fruits | 16513.0000 | 0.0000 |

### DQ-10: Biophysically Implausible Cereal/Pulse Yield (> 25 tonnes/ha) (Plausibility of Numbers)
* **Rule:** `Non-sugarcane/non-coconut field crops should not exceed 25 tonnes/ha`
* **Severity:** `WARN` | **Disposition:** `FLAG` | **Failing Rows:** `453`
* **Engineering & Actuarial Rationale:** Excluding high-biomass crops (Sugarcane, Banana, Tapioca) and Coconut (often reported in nuts), yields > 25 t/ha exceed biological maxima and indicate unit mix-ups (e.g., quintals/kg reported as tonnes).

| state_name | district_name | crop_year | season | crop_name | area_ha | production_tonnes | yield_tonnes_per_ha |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Tamil Nadu | Perambalur | 2008 | Whole Year | Cashewnut | 1.0000 | 9801.0000 | 9801.000000 |
| Maharashtra | Nashik | 1997 | Autumn | Maize | 1.0000 | 1494.0000 | 1494.000000 |
| Maharashtra | Jalgaon | 1997 | Autumn | Maize | 3.0000 | 3980.0000 | 1326.666667 |
| Maharashtra | Pune | 1997 | Autumn | Maize | 4.0000 | 4570.0000 | 1142.500000 |
| Maharashtra | Osmanabad | 1997 | Autumn | Maize | 5.0000 | 5635.0000 | 1127.000000 |

---

## 3. Top Three Data Quality Issues That Would Most Distort Area-Yield Index Insurance Pricing

1. **Unit Heterogeneity & Order-of-Magnitude Spikes (`DQ-08` & `DQ-10` — Coconut in Nuts vs. Tonnes, or kg/Quintals Entered as Tonnes):**  
   Area-yield index insurance prices premiums and triggers payouts based on historical mean yield and year-to-year volatility (standard deviation). If a single district-year records production in kilograms or individual nuts instead of metric tonnes (producing yields of `1,000+ t/ha`), historical mean yield and variance skyrocket—artificially inflating actuarially fair premium rates and distorting payout attachment points.

2. **Conflating Missing Production (`NULL`) with Zero Harvest (`Production = 0`) (`DQ-01` & `DQ-09`):**  
   In index insurance pricing, a `0 t/ha` yield represents a catastrophic 100% loss event that triggers maximum indemnity payout. If missing survey rows (`Production IS NULL`, 3,730+ records in raw data) were imputed as `0`, or if surveyors entered `0` as a placeholder for uncollected forms on large areas, historical loss frequency would be severely overestimated—making insurance premiums unaffordable for smallholder farmers.

3. **Duplicate District-Crop-Season-Year Records (`DQ-03` & `DQ-04`):**  
   Unresolved string variants (e.g., `'Kharif '` vs `'Kharif'`) create duplicate entries for the same district-season-year. Without deterministic deduplication and composite primary key enforcement, certain districts receive double weight in regional loss-cost models, biasing spatial risk pooling and reinsurance treaty pricing.
