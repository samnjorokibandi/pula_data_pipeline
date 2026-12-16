import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text

from config.database import get_db_connection
from config.logger_config import get_logger
from config.setting import REPORTS_DIR

logger = get_logger("Quality")


@dataclass(frozen=True)
class QualityCheckSpec:
    """Declarative specification for a single automated data quality rule."""

    check_id: str
    dimension: str
    name: str
    rule_description: str
    severity: str  # "BLOCK" or "WARN"
    disposition: str  # "FIX", "FLAG", or "EXCLUDE"
    rationale: str
    count_sql: str
    sample_sql: str


@dataclass
class QualityCheckResult:
    """Execution outcome of a single data quality check."""

    spec: QualityCheckSpec
    failing_count: int
    sample_rows: list[dict[str, Any]]

    @property
    def passed(self) -> bool:
        return self.failing_count == 0


DQ_CHECKS: tuple[QualityCheckSpec, ...] = (
    # -------------------------------------------------------------------------
    # 1. COMPLETENESS
    # -------------------------------------------------------------------------
    QualityCheckSpec(
        check_id="DQ-01",
        dimension="Completeness",
        name="Missing Production Values in Raw Dataset",
        rule_description="raw.crop_production.production must not be null or blank",
        severity="WARN",
        disposition="EXCLUDE",
        rationale=(
            "Null production represents uncollected survey records rather than zero harvest. "
            "Imputing zero would falsely simulate crop failures and inflate insurance payouts; "
            "therefore rows are retained in `clean` with `is_valid_yield_row = FALSE` and excluded from `analytics`."
        ),
        count_sql="""
            SELECT COUNT(*)
            FROM raw.crop_production
            WHERE TRIM(COALESCE(production, '')) = '';
        """,
        sample_sql="""
            SELECT raw_row_id, state_name, district_name, crop_year, season, crop, area, production
            FROM raw.crop_production
            WHERE TRIM(COALESCE(production, '')) = ''
            LIMIT 5;
        """,
    ),
    QualityCheckSpec(
        check_id="DQ-02",
        dimension="Completeness",
        name="Missing Core Identifier or Area Fields in Raw Dataset",
        rule_description="state_name, district_name, crop_year, season, crop, and area must be non-empty",
        severity="WARN",
        disposition="EXCLUDE",
        rationale=(
            "Records lacking spatial/temporal keys or cultivated area cannot produce a valid "
            "tonnes/ha denominator and are excluded from the analytical fact table."
        ),
        count_sql="""
            SELECT COUNT(*)
            FROM raw.crop_production
            WHERE TRIM(COALESCE(state_name, '')) = ''
               OR TRIM(COALESCE(district_name, '')) = ''
               OR TRIM(COALESCE(crop_year, '')) = ''
               OR TRIM(COALESCE(season, '')) = ''
               OR TRIM(COALESCE(crop, '')) = ''
               OR TRIM(COALESCE(area, '')) = '';
        """,
        sample_sql="""
            SELECT raw_row_id, state_name, district_name, crop_year, season, crop, area, production
            FROM raw.crop_production
            WHERE TRIM(COALESCE(state_name, '')) = ''
               OR TRIM(COALESCE(district_name, '')) = ''
               OR TRIM(COALESCE(crop_year, '')) = ''
               OR TRIM(COALESCE(season, '')) = ''
               OR TRIM(COALESCE(crop, '')) = ''
               OR TRIM(COALESCE(area, '')) = ''
            LIMIT 5;
        """,
    ),
    # -------------------------------------------------------------------------
    # 2. UNIQUENESS
    # -------------------------------------------------------------------------
    QualityCheckSpec(
        check_id="DQ-03",
        dimension="Uniqueness",
        name="Duplicate Natural Keys After Whitespace & Casing Normalization",
        rule_description="Normalized (state_name, district_name, crop_year, season, crop) must be unique in raw data",
        severity="WARN",
        disposition="FIX",
        rationale=(
            "Trailing spaces and mixed casing in raw text create apparent key collisions. "
            "`02_clean.sql` normalizes strings and deterministically collapses duplicates via GROUP BY."
        ),
        count_sql="""
            WITH norm AS (
                SELECT
                    REPLACE(INITCAP(TRIM(REGEXP_REPLACE(state_name, '\\s+', ' ', 'g'))), ' & ', ' And ') AS s,
                    INITCAP(TRIM(REGEXP_REPLACE(district_name, '\\s+', ' ', 'g'))) AS d,
                    TRIM(crop_year) AS y,
                    INITCAP(TRIM(REGEXP_REPLACE(season, '\\s+', ' ', 'g'))) AS se,
                    INITCAP(TRIM(REGEXP_REPLACE(crop, '\\s+', ' ', 'g'))) AS c
                FROM raw.crop_production
            )
            SELECT COALESCE(SUM(cnt - 1), 0)
            FROM (
                SELECT s, d, y, se, c, COUNT(*) AS cnt
                FROM norm
                GROUP BY s, d, y, se, c
                HAVING COUNT(*) > 1
            ) dups;
        """,
        sample_sql="""
            WITH norm AS (
                SELECT
                    REPLACE(INITCAP(TRIM(REGEXP_REPLACE(state_name, '\\s+', ' ', 'g'))), ' & ', ' And ') AS state_name,
                    INITCAP(TRIM(REGEXP_REPLACE(district_name, '\\s+', ' ', 'g'))) AS district_name,
                    TRIM(crop_year) AS crop_year,
                    INITCAP(TRIM(REGEXP_REPLACE(season, '\\s+', ' ', 'g'))) AS season,
                    INITCAP(TRIM(REGEXP_REPLACE(crop, '\\s+', ' ', 'g'))) AS crop,
                    COUNT(*) AS duplicate_rows
                FROM raw.crop_production
                GROUP BY 1, 2, 3, 4, 5
                HAVING COUNT(*) > 1
            )
            SELECT * FROM norm ORDER BY duplicate_rows DESC LIMIT 5;
        """,
    ),
    QualityCheckSpec(
        check_id="DQ-04",
        dimension="Uniqueness",
        name="Gold Fact Table Composite Primary Key Integrity",
        rule_description="analytics.fact_district_crop_yield must have zero duplicate (district_id, crop_year, season, crop_id) keys",
        severity="BLOCK",
        disposition="EXCLUDE",
        rationale=(
            "Duplicate fact grain rows would corrupt historical average and variance calculations "
            "used by pricing actuaries; any breach immediately blocks pipeline completion."
        ),
        count_sql="""
            SELECT COALESCE(SUM(cnt - 1), 0)
            FROM (
                SELECT district_id, crop_year, season, crop_id, COUNT(*) AS cnt
                FROM analytics.fact_district_crop_yield
                GROUP BY district_id, crop_year, season, crop_id
                HAVING COUNT(*) > 1
            ) dups;
        """,
        sample_sql="""
            SELECT district_id, crop_year, season, crop_id, COUNT(*) AS cnt
            FROM analytics.fact_district_crop_yield
            GROUP BY district_id, crop_year, season, crop_id
            HAVING COUNT(*) > 1
            LIMIT 5;
        """,
    ),
    # -------------------------------------------------------------------------
    # 3. VALID VALUES
    # -------------------------------------------------------------------------
    QualityCheckSpec(
        check_id="DQ-05",
        dimension="Valid Values",
        name="Non-Positive Cultivated Area (Area <= 0)",
        rule_description="clean.crop_production.area_ha must be strictly greater than 0 for yield derivation",
        severity="WARN",
        disposition="EXCLUDE",
        rationale=(
            "Division by zero or negative area is mathematically undefined and physically impossible. "
            "Flagged as NON_POSITIVE_AREA in `clean` and excluded from `analytics`."
        ),
        count_sql="""
            SELECT COUNT(*)
            FROM clean.crop_production
            WHERE area_ha IS NOT NULL AND area_ha <= 0;
        """,
        sample_sql="""
            SELECT state_name, district_name, crop_year, season, crop, area_ha, production_tonnes
            FROM clean.crop_production
            WHERE area_ha IS NOT NULL AND area_ha <= 0
            LIMIT 5;
        """,
    ),
    QualityCheckSpec(
        check_id="DQ-06",
        dimension="Valid Values",
        name="Negative Production or Negative Yield in Gold Fact Table",
        rule_description="analytics.fact_district_crop_yield must contain zero negative area, production, or yield rows",
        severity="BLOCK",
        disposition="EXCLUDE",
        rationale=(
            "Negative crop production or yield is physically impossible and indicates a transformation "
            "constraint failure; blocks downstream consumption."
        ),
        count_sql="""
            SELECT COUNT(*)
            FROM analytics.fact_district_crop_yield
            WHERE area_ha <= 0 OR production_tonnes < 0 OR yield_tonnes_per_ha < 0;
        """,
        sample_sql="""
            SELECT district_id, crop_year, season, crop_id, area_ha, production_tonnes, yield_tonnes_per_ha
            FROM analytics.fact_district_crop_yield
            WHERE area_ha <= 0 OR production_tonnes < 0 OR yield_tonnes_per_ha < 0
            LIMIT 5;
        """,
    ),
    QualityCheckSpec(
        check_id="DQ-07",
        dimension="Valid Values",
        name="Crop Year Outside Expected Historical Window (1997–2015)",
        rule_description="crop_year in clean.crop_production must fall between 1997 and 2015 inclusive",
        severity="WARN",
        disposition="FLAG",
        rationale=(
            "Years outside 1997–2015 indicate potential multi-decade series shift or typos in partner extracts."
        ),
        count_sql="""
            SELECT COUNT(*)
            FROM clean.crop_production
            WHERE crop_year < 1997 OR crop_year > 2015;
        """,
        sample_sql="""
            SELECT state_name, district_name, crop_year, season, crop, area_ha, production_tonnes
            FROM clean.crop_production
            WHERE crop_year < 1997 OR crop_year > 2015
            LIMIT 5;
        """,
    ),
    # -------------------------------------------------------------------------
    # 4. CONSISTENCY BETWEEN ROWS
    # -------------------------------------------------------------------------
    QualityCheckSpec(
        check_id="DQ-08",
        dimension="Consistency Between Rows",
        name="Extreme Year-over-Year Yield Jump (>10x Prior Year for Same District/Crop/Season)",
        rule_description="Consecutive-year yield ratio for identical (district_id, season, crop_id) should not exceed 10x",
        severity="WARN",
        disposition="FLAG",
        rationale=(
            "Sudden >10x single-year jumps on the same crop/district usually signal decimal-place entry errors "
            "(e.g., kg entered instead of tonnes, or ha vs acres) rather than genuine agronomic gains."
        ),
        count_sql="""
            WITH lagged AS (
                SELECT
                    district_id,
                    crop_year,
                    season,
                    crop_id,
                    yield_tonnes_per_ha,
                    LAG(yield_tonnes_per_ha) OVER (
                        PARTITION BY district_id, season, crop_id
                        ORDER BY crop_year
                    ) AS prev_yield,
                    LAG(crop_year) OVER (
                        PARTITION BY district_id, season, crop_id
                        ORDER BY crop_year
                    ) AS prev_year
                FROM analytics.fact_district_crop_yield
            )
            SELECT COUNT(*)
            FROM lagged
            WHERE prev_yield > 0.05
              AND crop_year - prev_year = 1
              AND (yield_tonnes_per_ha / prev_yield) > 10.0;
        """,
        sample_sql="""
            WITH lagged AS (
                SELECT
                    d.state_name,
                    d.district_name,
                    c.crop_name,
                    f.season,
                    f.crop_year,
                    ROUND(LAG(f.yield_tonnes_per_ha) OVER (
                        PARTITION BY f.district_id, f.season, f.crop_id ORDER BY f.crop_year
                    ), 3) AS prev_yield_t_ha,
                    ROUND(f.yield_tonnes_per_ha, 3) AS curr_yield_t_ha,
                    LAG(f.crop_year) OVER (
                        PARTITION BY f.district_id, f.season, f.crop_id ORDER BY f.crop_year
                    ) AS prev_year
                FROM analytics.fact_district_crop_yield f
                JOIN analytics.dim_district d ON f.district_id = d.district_id
                JOIN analytics.dim_crop c ON f.crop_id = c.crop_id
            )
            SELECT state_name, district_name, crop_name, season, prev_year, crop_year, prev_yield_t_ha, curr_yield_t_ha
            FROM lagged
            WHERE prev_yield_t_ha > 0.05
              AND crop_year - prev_year = 1
              AND (curr_yield_t_ha / prev_yield_t_ha) > 10.0
            ORDER BY (curr_yield_t_ha / prev_yield_t_ha) DESC
            LIMIT 5;
        """,
    ),
    QualityCheckSpec(
        check_id="DQ-09",
        dimension="Consistency Between Rows",
        name="Zero-Production Harvests on Substantial Cultivated Area (>= 100 ha)",
        rule_description="Flag rows where area_ha >= 100 but production_tonnes = 0 for actuarial verification",
        severity="WARN",
        disposition="FLAG",
        rationale=(
            "While zero yield is valid for total crop loss, complete zero output across >= 100 ha "
            "can also represent unrecorded harvest placeholders ('0' used instead of NULL) and warrants actuarial review."
        ),
        count_sql="""
            SELECT COUNT(*)
            FROM analytics.fact_district_crop_yield
            WHERE area_ha >= 100 AND production_tonnes = 0;
        """,
        sample_sql="""
            SELECT d.state_name, d.district_name, f.crop_year, f.season, c.crop_name, f.area_ha, f.production_tonnes
            FROM analytics.fact_district_crop_yield f
            JOIN analytics.dim_district d ON f.district_id = d.district_id
            JOIN analytics.dim_crop c ON f.crop_id = c.crop_id
            WHERE f.area_ha >= 100 AND f.production_tonnes = 0
            ORDER BY f.area_ha DESC
            LIMIT 5;
        """,
    ),
    # -------------------------------------------------------------------------
    # 5. PLAUSIBILITY OF NUMBERS
    # -------------------------------------------------------------------------
    QualityCheckSpec(
        check_id="DQ-10",
        dimension="Plausibility of Numbers",
        name="Biophysically Implausible Cereal/Pulse Yield (> 25 tonnes/ha)",
        rule_description="Non-sugarcane/non-coconut field crops should not exceed 25 tonnes/ha",
        severity="WARN",
        disposition="FLAG",
        rationale=(
            "Excluding high-biomass crops (Sugarcane, Banana, Tapioca) and Coconut (often reported in nuts), "
            "yields > 25 t/ha exceed biological maxima and indicate unit mix-ups (e.g., quintals/kg reported as tonnes)."
        ),
        count_sql="""
            SELECT COUNT(*)
            FROM analytics.fact_district_crop_yield f
            JOIN analytics.dim_crop c ON f.crop_id = c.crop_id
            WHERE f.yield_tonnes_per_ha > 25.0
              AND c.crop_name NOT IN ('Coconut', 'Sugarcane', 'Banana', 'Tapioca', 'Potato', 'Onion');
        """,
        sample_sql="""
            SELECT d.state_name, d.district_name, f.crop_year, f.season, c.crop_name,
                   f.area_ha, f.production_tonnes, f.yield_tonnes_per_ha
            FROM analytics.fact_district_crop_yield f
            JOIN analytics.dim_district d ON f.district_id = d.district_id
            JOIN analytics.dim_crop c ON f.crop_id = c.crop_id
            WHERE f.yield_tonnes_per_ha > 25.0
              AND c.crop_name NOT IN ('Coconut', 'Sugarcane', 'Banana', 'Tapioca', 'Potato', 'Onion')
            ORDER BY f.yield_tonnes_per_ha DESC
            LIMIT 5;
        """,
    ),
)


def _format_markdown_table(rows: list[dict[str, Any]]) -> str:
    """Render a list of row dicts as a clean Markdown table."""
    if not rows:
        return "_No failing sample rows._"

    headers = list(rows[0].keys())
    header_line = "| " + " | ".join(headers) + " |"
    separator_line = "| " + " | ".join("---" for _ in headers) + " |"
    body_lines = [
        "| "
        + " | ".join(str(row[h]) if row[h] is not None else "NULL" for h in headers)
        + " |"
        for row in rows
    ]
    return "\n".join([header_line, separator_line, *body_lines])


def _render_dq_report(results: list[QualityCheckResult], output_path: Path) -> None:
    """Write structured data quality report and top 3 insurance pricing risks to dq_report.md."""
    timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    total_checks = len(results)
    passed_checks = sum(1 for r in results if r.passed)
    warn_failures = sum(
        1 for r in results if not r.passed and r.spec.severity == "WARN"
    )
    block_failures = sum(
        1 for r in results if not r.passed and r.spec.severity == "BLOCK"
    )

    lines: list[str] = [
        "# Automated Data Quality Report — District Crop Yield Pipeline",
        "",
        f"**Generated:** {timestamp}  ",
        f"**Checks Executed:** {total_checks} | **Clean Pass:** {passed_checks} | "
        f"**Warnings:** {warn_failures} | **Blocking Failures:** {block_failures}",
        "",
        "---",
        "",
        "## 1. Executive Summary Matrix",
        "",
        "| Check ID | Dimension | Rule Name | Severity | Disposition | Failing Rows | Status |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: |",
    ]

    for res in results:
        status_label = "PASS" if res.passed else f"FAIL ({res.spec.severity})"
        lines.append(
            f"| `{res.spec.check_id}` | {res.spec.dimension} | {res.spec.name} | "
            f"**{res.spec.severity}** | `{res.spec.disposition}` | {res.failing_count:,} | {status_label} |"
        )

    lines.extend(
        ["", "---", "", "## 2. Detailed Check Diagnostics & Sample Failing Rows", ""]
    )

    for res in results:
        lines.extend(
            [
                f"### {res.spec.check_id}: {res.spec.name} ({res.spec.dimension})",
                f"* **Rule:** `{res.spec.rule_description}`",
                f"* **Severity:** `{res.spec.severity}` | **Disposition:** `{res.spec.disposition}` | **Failing Rows:** `{res.failing_count:,}`",
                f"* **Engineering & Actuarial Rationale:** {res.spec.rationale}",
                "",
                _format_markdown_table(res.sample_rows),
                "",
            ]
        )

    lines.extend(
        [
            "---",
            "",
            "## 3. Top Three Data Quality Issues That Would Most Distort Area-Yield Index Insurance Pricing",
            "",
            "1. **Unit Heterogeneity & Order-of-Magnitude Spikes (`DQ-08` & `DQ-10` — Coconut in Nuts vs. Tonnes, or kg/Quintals Entered as Tonnes):**  ",
            "   Area-yield index insurance prices premiums and triggers payouts based on historical mean yield and year-to-year volatility (standard deviation). If a single district-year records production in kilograms or individual nuts instead of metric tonnes (producing yields of `1,000+ t/ha`), historical mean yield and variance skyrocket—artificially inflating actuarially fair premium rates and distorting payout attachment points.",
            "",
            "2. **Conflating Missing Production (`NULL`) with Zero Harvest (`Production = 0`) (`DQ-01` & `DQ-09`):**  ",
            "   In index insurance pricing, a `0 t/ha` yield represents a catastrophic 100% loss event that triggers maximum indemnity payout. If missing survey rows (`Production IS NULL`, 3,730+ records in raw data) were imputed as `0`, or if surveyors entered `0` as a placeholder for uncollected forms on large areas, historical loss frequency would be severely overestimated—making insurance premiums unaffordable for smallholder farmers.",
            "",
            "3. **Duplicate District-Crop-Season-Year Records (`DQ-03` & `DQ-04`):**  ",
            "   Unresolved string variants (e.g., `'Kharif '` vs `'Kharif'`) create duplicate entries for the same district-season-year. Without deterministic deduplication and composite primary key enforcement, certain districts receive double weight in regional loss-cost models, biasing spatial risk pooling and reinsurance treaty pricing.",
            "",
        ]
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")


def run_data_quality_checks(
    checks: tuple[QualityCheckSpec, ...] = DQ_CHECKS,
    report_path: Path = REPORTS_DIR / "dq_report.md",
) -> list[QualityCheckResult]:
    """Execute all automated data quality rules, write dq_report.md, and halt on BLOCK failures."""
    start_time = time.perf_counter()
    logger.info("Running %d automated data quality checks...", len(checks))

    results: list[QualityCheckResult] = []
    blocking_errors: list[str] = []

    with get_db_connection() as conn:
        for spec in checks:
            failing_count = int(conn.execute(text(spec.count_sql)).scalar_one())
            sample_rows: list[dict[str, Any]] = []
            if failing_count > 0:
                mappings = conn.execute(text(spec.sample_sql)).mappings().all()
                sample_rows = [dict(row) for row in mappings]

            result = QualityCheckResult(
                spec=spec,
                failing_count=failing_count,
                sample_rows=sample_rows,
            )
            results.append(result)

            if result.passed:
                logger.info("[%s] PASS — %s", spec.check_id, spec.name)
            elif spec.severity == "BLOCK":
                logger.error(
                    "[%s] BLOCK FAILURE (%d rows) — %s",
                    spec.check_id,
                    failing_count,
                    spec.name,
                )
                blocking_errors.append(
                    f"{spec.check_id}: {spec.name} ({failing_count} rows)"
                )
            else:
                logger.warning(
                    "[%s] WARN (%d rows, disposition=%s) — %s",
                    spec.check_id,
                    failing_count,
                    spec.disposition,
                    spec.name,
                )

    _render_dq_report(results, report_path)
    elapsed = time.perf_counter() - start_time
    logger.info("Data quality report written to '%s' in %.2fs.", report_path, elapsed)

    if blocking_errors:
        raise RuntimeError(
            "Pipeline halted due to blocking data quality failures:\n  - "
            + "\n  - ".join(blocking_errors)
        )

    return results
