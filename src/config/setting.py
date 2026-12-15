import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
SQL_DIR = PROJECT_ROOT / "sql"
REPORTS_DIR = PROJECT_ROOT / "reports"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

CROP_CSV_FILENAME = "crop_production.csv"
ADM1_GEOJSON_FILENAME = "geoBoundaries-IND-ADM1.geojson"
ADM2_GEOJSON_FILENAME = "geoBoundaries-IND-ADM2.geojson"

REQUIRED_RAW_FILES: tuple[str, ...] = (
    CROP_CSV_FILENAME,
    ADM1_GEOJSON_FILENAME,
    ADM2_GEOJSON_FILENAME,
)

KAGGLE_CROP_DATASET = "abhinand05/crop-production-in-india"
GEOBOUNDARIES_URLS: dict[str, str] = {
    ADM1_GEOJSON_FILENAME: (
        "https://github.com/wmgeolab/geoBoundaries/raw/main/releaseData/gbOpen/IND/ADM1/"
        "geoBoundaries-IND-ADM1_simplified.geojson"
    ),
    ADM2_GEOJSON_FILENAME: (
        "https://github.com/wmgeolab/geoBoundaries/raw/main/releaseData/gbOpen/IND/ADM2/"
        "geoBoundaries-IND-ADM2_simplified.geojson"
    ),
}

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/pula_etl",
)


# logger constants
LOGS_DIR = PROJECT_ROOT / "logs"
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()


# Geospatial Constants
SOURCE_CRS = "EPSG:4326"
INDIA_EQUAL_AREA_CRS = "EPSG:7755"  # WGS 84 / India NSF LCC (meters)
SQ_METERS_PER_HECTARE = 10_000.0
