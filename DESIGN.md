

# Production Architecture & Operations Design (`DESIGN.md`)

**System:** Multi-Country District Crop Yield & Geospatial Enrichment Pipeline  
**Cadence:** Monthly partner drops + ad-hoc historical restatements | **Primary Consumer:** Actuarial & Index Insurance Pricing Team

---

## 1. End-to-End Architecture (AWS)

### i. Logical Data Pipeline Architecture

The application pipeline follows a deterministic Medallion progression with two automated quality circuit breakers before any dataset is exposed to pricing models:

```text
[Partner CSV & GeoJSON]
          |
          v  (1) SHA-256 Deduplication & Schema Contract (Gate 1)
+-------------------+
|    raw      |  Verbatim CSV rows + boundary GeoJSONs
+---------+---------+
          |  (2) Normalize text, regex-cast numerics, retain 0-yield
          v
+-------------------+
|   clean    |  Typed records + is_valid_yield_row flags
+---------+---------+
          |  (3) Upsert Star Schema (ON CONFLICT) & Compute Yield (t/ha)
          v
+-------------------+
| analytics  |  dim_district + dim_crop + fact_district_crop_yield
+---------+---------+
          |  (4) 10 DQ Rules (Gate 2) + EPSG:7755 Polygon Join & Area Check
          +--------------------------+
          v (BLOCK Failure)          v (PASS / WARN)
+-------------------+      +--------------------------+
| Halt & Alert Ops  |      | Stamp Immutable Release  |
| (Prior release    |      | -> GeoParquet + GPKG     |
|  stays live)      |      | -> Pricing Team + Diff   |
+-------------------+      +--------------------------+
 
```


### ii. AWS Hosting, Compute & Storage Topology

```text
+----------------------+     +-----------------------------+     +----------------------------------+
| Ingestion Triggers   |     | Serverless & Container Exec |     | Storage & Warehouse (AWS)        |
|                      |     |                             |     |                                  |
| S3 Partner Drop -----+---->| AWS Lambda (Event Router)   |---->| S3 Raw Landing (Versioned)       |
| (Monthly / Ad-hoc)   |     |  +- Lightweight runs (<15m) |     |  +- s3://pula-raw/{country}/{ym} |
|                      |     |  +- Heavy backfills ----+   |     |                                  |
| RDS DB Correction ---+---->|     (Step Functions)    |   |     | RDS PostgreSQL 16 + PostGIS      |
| (aws_lambda trigger) |     |                         v   |     |  +- raw / clean / analytics      |
|                      |     | Docker on ECS Fargate       |     |  +- GIST spatial boundary joins  |
| EventBridge Cron ----+---->| (Dagster + Python ETL Img)  |     |                                  |
| (Monthly SLA Audit)  |     +--------------+--------------+     | S3 Gold GeoParquet + Redshift    |
+----------------------+                    |                    | Serverless (Pricing BI & SQL)    |
                                            v                    +-----------------+----------------+
                             +-----------------------------+                       |
                             | Observability & Delivery    |                       v
                             | - CloudWatch + SNS/Slack    |     +----------------------------------+
                             | - manifest.json + Changelog |---->| Pricing & Actuarial Consumers    |
                             +-----------------------------+     +----------------------------------+
```

## 2. Event-Driven Compute (AWS Lambda + Step Functions)

- **File-Drop Trigger:** Partner uploads to `s3://pula-crop-raw/{country}/{partner}/{YYYY-MM}/` emit an S3 `ObjectCreated` event that invokes an AWS Lambda ingestion handler immediately.
- **Database-Change Trigger:** Corrections made directly in PostgreSQL (clean or raw tables) emit a lightweight `NOTIFY` / transactional outbox event routed via EventBridge to invoke the Lambda re-transformation and geospatial enrichment workflow.
- **Heavy Batch Guardrail:** Lambda handles lightweight ingestion and single-country runs (under 15 minutes / 10 GB RAM); if a multi-country historical backfill exceeds Lambda limits, Lambda delegates seamlessly to an ECS Fargate container task via AWS Step Functions.

## 3. Storage & Warehouse Layers

- **S3 Raw Landing (`s3://pula-crop-raw/`):** Immutable raw partner CSVs and geoBoundaries GeoJSON files with S3 Versioning and SSE-S3 encryption, transitioning to Glacier Instant Retrieval after 90 days.
- **Operational Spatial Store (RDS PostgreSQL 16 + PostGIS):** Executes raw → clean → analytics SQL transformations and spatial joins (`ST_Within` with GIST indexes on ADM1/ADM2 polygons).
- **Analytical Warehouse & Gold Spatial Store (Amazon Redshift Serverless + S3 Gold GeoParquet):** Approved `analytics.fact_district_crop_yield` snapshots sync to Redshift Serverless (via `COPY` from S3 Gold GeoParquet) so the pricing team runs high-concurrency actuarial queries without contending with operational PostGIS workloads.

## 4. Orchestration & Scheduling Strategy

### Event-Driven Core + Monthly Completeness Sweep

Rather than polling on a rigid cron schedule, S3 Event Notifications → AWS Lambda processes partner files within seconds of arrival.

A monthly EventBridge Scheduler rule (`0 6 5 * * UTC` on the 5th of each month) triggers a Completeness Audit Lambda that checks `raw.ingestion_log` against an expected country-partner SLA table and alerts data ops if any country missed its monthly drop.

### Why This Hybrid Model

Partner ministries drop data unpredictably across time zones. Event-driven Lambda eliminates idle compute cost between drops while guaranteeing near-real-time availability once files land.

## 5. Reruns, Backfills, and Late or Corrected Data

Agricultural ministries routinely restate prior harvests months after initial release. The pipeline handles reruns and corrections without corrupting historical pricing baselines:

- **Content-Addressed Idempotency (SHA-256):** Every incoming CSV is hashed in `raw.ingestion_log`. Duplicate S3 events or identical file re-uploads exit cleanly in milliseconds; modified files trigger `ON CONFLICT (country_code, district_id, crop_year, season, crop_id) DO UPDATE` upserts in PostgreSQL, ensuring zero duplicate rows.
- **Partitioned Backfills:** Onboarded countries or multi-year restatements run via a Step Functions map state parameterized by `(country_code, year_start, year_end)`, reprocessing isolated country partitions in parallel.
- **Versioned Release Snapshots (`release_id`):** Actuaries require stable historical baselines during active pricing cycles. Each successful run stamps an immutable `release_id` (e.g., `IND-2026-12-v2`) in Redshift and S3 Gold (`s3://pula-crop-gold/{country}/{release_id}/`), updating a `latest_approved` view only after quality gates pass.

## 6. Data Quality Gates & Failure Handling

Quality checks execute at two automated circuit breakers inside the Lambda / Step Functions workflow:

- **Gate 1 — Pre-Clean Schema Contract:** Validates headers, non-empty payloads, and valid EPSG:4326 boundary geometries before writing to `clean`.
- **Gate 2 — Actuarial & Spatial DQ Suite (`src/etl/quality.py`):** Evaluates Completeness, Uniqueness, Valid Values, Row Consistency (>10x YoY yield spikes), Plausibility (>25 t/ha), and Polygon Match Rate (>= 90%).

### Failure Behavior

- **BLOCK Failures** (duplicate composite primary keys, negative area/yield, or polygon match rate drop > 5% vs. prior release): Aborts promotion to Redshift and `latest_approved`, leaving the prior approved release untouched for the pricing team, and sends a high-priority SNS / PagerDuty alert with the failing `check_id` and sample rows.
- **WARN Failures** (missing production survey rows, multi-cropping ratios 1.0–2.0, or unit outliers): Flags affected records (`is_valid_yield_row = FALSE`), writes diagnostics to `dq_report.md`, and publishes with a warning badge.

## 7. Rough AWS Cost Drivers (10–15 Countries, Monthly Cadence)

| AWS Service | Sizing / Usage Profile | Est. Monthly Cost | Primary Cost Driver |
|---|---|---|---|
| RDS PostgreSQL + PostGIS | db.t4g.medium (2 vCPU, 4 GB RAM, 100 GB GP3) | ~$55 – $70 | Always-on instance uptime & GP3 storage |
| Redshift Serverless | 8 RPUs base capacity (scales to 0 when idle) | ~$35 – $60 | Active RPU-hours queried by pricing team |
| AWS Lambda + Step Functions | ~500 invocations/mo, 2 GB RAM, ~45s avg runtime | ~$1 – $3 | Negligible (within/near AWS Free Tier) |
| Amazon S3 + EventBridge | < 100 GB Raw/Gold GeoParquet + Glacier lifecycle | ~$3 – $5 | Storage volume & S3 event notifications |
| CloudWatch Logs & SNS | Structured JSON logs (30-day retention) + alerts | ~$5 – $10 | Log ingestion volume during DQ audits |
| **Total Estimated Run Rate** | | **~$99 – $148 / mo** | RDS uptime + Redshift query hours (~85%) |

## 8. Monitoring, Alerting & Consumer Change Notification

### Operational Monitoring

Lambda emits custom CloudWatch Metrics (`RowsIngested`, `PolygonMatchRatePct`, `DQWarningCount`, `ReleaseDurationSec`) with CloudWatch Alarms wired to SNS → Slack (`#data-pipelines`) and PagerDuty for BLOCK failures.

### How the Pricing Team Learns Something Changed

- **Automated Release Changelog (Slack + Email via SNS):** Upon Gate 2 pass, a post-publish Lambda diffs the new `release_id` against the previous release—listing newly added crop-years, newly matched districts, and any district whose 5-year mean yield shifted by > 5%—and posts the summary directly to `#actuarial-pricing`.
- **Machine-Readable `manifest.json` & Warehouse Audit Table:** Every S3 Gold partition includes a `manifest.json` (`release_id`, `country`, `sha256`, `row_count`, `dq_warnings`, `changed_districts`) mirrored in `analytics.release_history` inside Redshift so actuarial pricing scripts verify data freshness programmatically before running simulations.