

CREATE SCHEMA IF NOT EXISTS raw;

DROP TABLE IF EXISTS raw.crop_production CASCADE;

CREATE TABLE raw.crop_production (
    raw_row_id      BIGSERIAL PRIMARY KEY,
    state_name      TEXT,
    district_name   TEXT,
    crop_year       TEXT,
    season          TEXT,
    crop            TEXT,
    area            TEXT,
    production      TEXT,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);