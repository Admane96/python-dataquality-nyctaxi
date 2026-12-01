"""Extract and load: download the source files, check their integrity, load them as raw tables.

Run:  python -m dq.pipeline
The transformation (staging, clean trips, quarantine, marts) is done afterwards by dbt.
"""

import hashlib
import urllib.request
from pathlib import Path

import duckdb

from dq.config import DATA_DIR, SOURCES, WAREHOUSE


class ChecksumError(Exception):
    """The downloaded file is not the expected one (corrupted or changed at the source)."""


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def extract(name: str) -> Path:
    """Download a source file once, then always verify its checksum."""
    source = SOURCES[name]
    target = DATA_DIR / source["file"]
    DATA_DIR.mkdir(exist_ok=True)
    if not target.exists():
        print(f"Downloading {source['url']}")
        urllib.request.urlretrieve(source["url"], target)
    actual = sha256_of(target)
    if actual != source["sha256"]:
        raise ChecksumError(f"{target.name}: expected sha256 {source['sha256']}, got {actual}")
    return target


def load(con: duckdb.DuckDBPyConnection, trips_file: Path, zones_file: Path) -> None:
    """Load the files as they are (raw layer): no cleaning here, so the tests see the real data."""
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    con.execute(
        "CREATE OR REPLACE TABLE raw.yellow_trips AS SELECT * FROM read_csv(?, header = true)",
        [str(trips_file)],
    )
    con.execute(
        "CREATE OR REPLACE TABLE raw.taxi_zones AS SELECT * FROM read_csv(?, header = true)",
        [str(zones_file)],
    )


def main() -> None:
    trips = extract("yellow_trips")
    zones = extract("taxi_zones")
    with duckdb.connect(str(WAREHOUSE)) as con:
        load(con, trips, zones)
        for table in ("raw.yellow_trips", "raw.taxi_zones"):
            count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"{table}: {count:,} rows")


if __name__ == "__main__":
    main()
