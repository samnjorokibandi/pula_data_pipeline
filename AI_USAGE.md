
# AI Usage & Engineering Transparency Log (`AI_USAGE.md`)

**Author:** Samuel Njoroge Kibandi  
**Project:** Pula District Crop Yield & Geospatial Enrichment Pipeline (`pula-data-pipeline`)

---

## 1. Philosophy & Human-in-the-Loop Governance

AI assistants were used as **engineering accelerators** for scaffolding, SQL/test boilerplate, and technical documentation—never as autonomous decision-makers. Every architectural boundary, actuarial assumption, SQL constraint and generated test was reviewed, executed locally against PostgreSQL(also via postgreDB neon ) and `geoBoundaries` datasests, and verified through `pytest`, `ruff`, and `mypy` before committing.

---

## 2. AI Tooling Matrix & Division of Work

| AI Tool | Primary Role in This Assessment | Specific Tasks Assisted |
| :--- | :--- | :--- |
| **Claude Code** | Repository-aware coding, TDD loops & refactoring | • Scaffolding modular ETL modules (`ingest.py`, `transform.py`, `quality.py`, `geospatial.py`) and aligning imports/configs across `src/` and `tests/`.<br>• Iterating on `pytest` fixtures and debugging test isolation issues (`sqlite:///:memory:` mocking for geospatial tests and engine caching per `database_url`).<br>• Drafting concise Git commit messages and Pull Request descriptions per feature branch. |
| **Gemini** | System design, actuarial reasoning & structured documentation | • Designing the three-tier Medallion schema (`raw` -> `clean` -> `analytics`), composite primary key enforcement and SHA-256 ingestion idempotency logic.<br>• Formulating the 10 data quality checks across all 5 dimensions (`Completeness`, `Uniqueness`, `Valid Values`, `Consistency`, `Plausibility`) and calibrating actuarial rationale for zero-production vs. null-production handling.<br>• Structuring stage-by-stage technical docs (`docs/01_data_modeling.md` through `03_geospatial_analysis.md`) and `DESIGN.md`. |
| **ChatGPT** | Business problem deeper understanding, Rapid syntax checks, regex validation & alternative trade-off sanity checks | • Double-checking PostgreSQL regex guards (`^-?\d+(\.\d+)?$`) for safe numeric casting and `INITCAP` / whitespace normalization edge cases.<br>• Sanity-checking `rapidfuzz` token-sort scoring thresholds (`85.0`) and `EPSG:7755` (India NSF LCC) equal-area projection parameters for hectare conversion. |

---

## 3. Concrete Examples of AI Output Corrected or Refined Manually

1. **Eliminating Hardcoded District Aliases in Geospatial Matching (`src/etl/geospatial.py`):**
   * *Initial AI suggestion:* Included a static dictionary of manual Indian district rename overrides (`DISTRICT_ALIASES`).
   * *Manual engineering decision:* Removed hardcoded overrides in favor of a purely data-driven, zero-hardcoding pipeline (spatial `ADM2`-within-`ADM1` parent state assignment + algorithmic string normalization + state-bounded `rapidfuzz` matching) so unmatched districts surface transparently in `reports/unmatched_districts.csv` with root-cause classifications.
2. **Database Engine Singleton Bug Caught During Testing (`src/config/database.py`):**
   * *Issue discovered:* Initial `get_engine()` cached a single global SQLAlchemy engine, causing `test_invalid_database_url_raises_operational_error` to reuse a healthy connection instead of failing on bad credentials.
   * *Fix applied:* Refactored engine caching to a URL-keyed dictionary (`_engines: dict[str, Engine]`) so distinct connection strings remain strictly isolated.
3. **Test Isolation & Real-World Unit Conversion (`tests/test_geospatial.py`):**
   * *Issue discovered:* Early geospatial test fixtures mutated the live 246,091-row PostgreSQL database (slowing `pytest` to ~150s) and miscalculated `0.1° x 0.1°` area in hectares (`100,000` ha instead of `~11,400` ha).
   * *Fix applied:* Replaced live DB writes in unit tests with an in-memory SQLite fixture via `unittest.mock.patch` and corrected the metric area assertion to `10,000 < area_ha < 13,000`, cutting geospatial test execution to under 1 second.
4. **Actuarial Zero-Yield Retention (`sql/02_clean.sql` & `sql/03_model.sql`):**
   * *Engineering judgment:* Explicitly preserved rows where `area_ha > 0` and `production_tonnes = 0` (`yield_tonnes_per_ha = 0`) because total crop failure events directly trigger area-yield index insurance payouts, while quarantining `production IS NULL` and `area <= 0` rows (`is_valid_yield_row = FALSE`).

---

## 4. Verification & Reproducibility Safeguards

* **No Unverified Code Committed:** Every SQL script and Python module was executed against the full 246,091-row `crop_production.csv` dataset and `geoBoundaries` ADM1/ADM2 GeoJSON layers.
* **Automated Quality Gates:** All code passes `uv run ruff check src tests`, `uv run mypy src`, and `uv run pytest -v`, and running `uv run python main.py` twice confirms strict end-to-end idempotency across database tables and file exports.