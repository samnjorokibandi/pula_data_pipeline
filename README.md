# Pula Data Pipeline(ETL)

An end-to-end, idempotent ETL and gesspatial analytic pipeline that transforms raw Indian district-level crop production records (1997–2015) and administrative boundary polygons into a validated historical yield series (`tonnes / hectare`) for area-yield index insurance pricing.

## 1. Quickstart Setup and Prerequisites

### Prerequisites
* **Python:** `3.11+` (tested on `3.11.15`)
* **Package Manager:** [`uv`](https://docs.astral.sh/uv/) (recommended) or standard `pip`
* **PostgreDB** 