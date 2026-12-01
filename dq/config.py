"""Paths and data sources used by the whole project."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RULES_DIR = ROOT / "rules"
REPORTS_DIR = ROOT / "reports"
TEMPLATES_DIR = ROOT / "templates"
DBT_DIR = ROOT / "dbt"

# One DuckDB file holds every layer: raw (as received), staging and marts (built by dbt).
WAREHOUSE = DATA_DIR / "warehouse.duckdb"

# NYC Taxi & Limousine Commission open data, January 2021 (1.37 million yellow taxi trips).
# Mirror kept by DataTalksClub on GitHub: stable URLs, reachable from CI.
# The SHA-256 checksums make sure the tests always run on exactly the same files.
SOURCES = {
    "yellow_trips": {
        "url": "https://github.com/DataTalksClub/nyc-tlc-data/releases/download/yellow/yellow_tripdata_2021-01.csv.gz",
        "file": "yellow_tripdata_2021-01.csv.gz",
        "sha256": "771df62374dfe818233d27faa5ed405e5f19c5ee0c17b3a6fa150f6fda73e6ca",
    },
    "taxi_zones": {
        "url": "https://github.com/DataTalksClub/nyc-tlc-data/releases/download/misc/taxi_zone_lookup.csv",
        "file": "taxi_zone_lookup.csv",
        "sha256": "598bfdd5170dcd8b9cfb5ec7f8dc283552e1b79cf0bcf3b7a0463fec1bfef115",
    },
}

# The month the extract is supposed to cover (used by the timeliness rules).
PERIOD_START = "2021-01-01"
PERIOD_END = "2021-02-01"
