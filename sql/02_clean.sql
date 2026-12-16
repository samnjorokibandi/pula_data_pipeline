

CREATE SCHEMA IF NOT EXISTS clean;

CREATE TABLE IF NOT EXISTS clean.crop_production (
    state_name          TEXT NOT NULL,
    district_name       TEXT NOT NULL,
    crop_year           INTEGER NOT NULL,
    season              TEXT NOT NULL,
    crop                TEXT NOT NULL,
    area_ha             NUMERIC(18, 4),
    production_tonnes   NUMERIC(18, 4),
    is_valid_yield_row  BOOLEAN NOT NULL,
    exclusion_reason    TEXT,
    cleaned_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (state_name, district_name, crop_year, season, crop)
);

TRUNCATE TABLE clean.crop_production;

WITH normalized AS (
    SELECT
        -- Normalize whitespace & casing, plus canonicalize '&' vs 'And' in state names
        REPLACE(
            INITCAP(TRIM(REGEXP_REPLACE(state_name, '\s+', ' ', 'g'))),
            ' & ',
            ' And '
        ) AS state_name,
        INITCAP(TRIM(REGEXP_REPLACE(district_name, '\s+', ' ', 'g'))) AS district_name,
        NULLIF(TRIM(crop_year), '')::INTEGER AS crop_year,
        INITCAP(TRIM(REGEXP_REPLACE(season, '\s+', ' ', 'g'))) AS season,
        INITCAP(TRIM(REGEXP_REPLACE(crop, '\s+', ' ', 'g'))) AS crop,
        NULLIF(TRIM(area), '')::NUMERIC(18, 4) AS area_ha,
        NULLIF(TRIM(production), '')::NUMERIC(18, 4) AS production_tonnes
    FROM raw.crop_production
    WHERE TRIM(COALESCE(state_name, '')) <> ''
      AND TRIM(COALESCE(district_name, '')) <> ''
      AND TRIM(COALESCE(crop_year, '')) ~ '^\d{4}$'
      AND TRIM(COALESCE(season, '')) <> ''
      AND TRIM(COALESCE(crop, '')) <> ''
),
deduplicated AS (
    SELECT
        state_name,
        district_name,
        crop_year,
        season,
        crop,
        MAX(area_ha) AS area_ha,
        MAX(production_tonnes) AS production_tonnes
    FROM normalized
    GROUP BY state_name, district_name, crop_year, season, crop
)
INSERT INTO clean.crop_production (
    state_name,
    district_name,
    crop_year,
    season,
    crop,
    area_ha,
    production_tonnes,
    is_valid_yield_row,
    exclusion_reason
)
SELECT
    state_name,
    district_name,
    crop_year,
    season,
    crop,
    area_ha,
    production_tonnes,
    CASE
        WHEN area_ha IS NULL OR area_ha <= 0 THEN FALSE
        WHEN production_tonnes IS NULL OR production_tonnes < 0 THEN FALSE
        ELSE TRUE
    END AS is_valid_yield_row,
    CASE
        WHEN area_ha IS NULL THEN 'MISSING_AREA'
        WHEN area_ha <= 0 THEN 'NON_POSITIVE_AREA'
        WHEN production_tonnes IS NULL THEN 'MISSING_PRODUCTION'
        WHEN production_tonnes < 0 THEN 'NEGATIVE_PRODUCTION'
        ELSE NULL
    END AS exclusion_reason
FROM deduplicated;