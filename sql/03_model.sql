
CREATE SCHEMA IF NOT EXISTS analytics;

CREATE TABLE IF NOT EXISTS analytics.dim_district (
    district_id     SERIAL PRIMARY KEY,
    state_name      TEXT NOT NULL,
    district_name   TEXT NOT NULL,
    UNIQUE (state_name, district_name)
);

CREATE TABLE IF NOT EXISTS analytics.dim_crop (
    crop_id         SERIAL PRIMARY KEY,
    crop_name       TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS analytics.fact_district_crop_yield (
    district_id             INTEGER NOT NULL REFERENCES analytics.dim_district(district_id),
    crop_year               INTEGER NOT NULL,
    season                  TEXT NOT NULL,
    crop_id                 INTEGER NOT NULL REFERENCES analytics.dim_crop(crop_id),
    area_ha                 NUMERIC(18, 4) NOT NULL CHECK (area_ha > 0),
    production_tonnes       NUMERIC(18, 4) NOT NULL CHECK (production_tonnes >= 0),
    yield_tonnes_per_ha     NUMERIC(18, 6) NOT NULL CHECK (yield_tonnes_per_ha >= 0),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (district_id, crop_year, season, crop_id)
);

-- Populate lookup dimensions idempotently
INSERT INTO analytics.dim_district (state_name, district_name)
SELECT DISTINCT state_name, district_name
FROM clean.crop_production
WHERE is_valid_yield_row = TRUE
ORDER BY state_name, district_name
ON CONFLICT (state_name, district_name) DO NOTHING;

INSERT INTO analytics.dim_crop (crop_name)
SELECT DISTINCT crop
FROM clean.crop_production
WHERE is_valid_yield_row = TRUE
ORDER BY crop
ON CONFLICT (crop_name) DO NOTHING;

INSERT INTO analytics.fact_district_crop_yield (
    district_id,
    crop_year,
    season,
    crop_id,
    area_ha,
    production_tonnes,
    yield_tonnes_per_ha,
    updated_at
)
SELECT
    d.district_id,
    c.crop_year,
    c.season,
    cr.crop_id,
    c.area_ha,
    c.production_tonnes,
    ROUND(c.production_tonnes / c.area_ha, 6) AS yield_tonnes_per_ha,
    NOW()
FROM clean.crop_production c
JOIN analytics.dim_district d
    ON c.state_name = d.state_name
   AND c.district_name = d.district_name
JOIN analytics.dim_crop cr
    ON c.crop = cr.crop_name
WHERE c.is_valid_yield_row = TRUE
ON CONFLICT (district_id, crop_year, season, crop_id)
DO UPDATE SET
    area_ha = EXCLUDED.area_ha,
    production_tonnes = EXCLUDED.production_tonnes,
    yield_tonnes_per_ha = EXCLUDED.yield_tonnes_per_ha,
    updated_at = NOW();