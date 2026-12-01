"""The source files themselves: right files, right columns (data contract with the provider)."""

import pytest

from dq.config import DATA_DIR, SOURCES
from dq.pipeline import sha256_of

# Columns promised by the TLC data dictionary for yellow taxi trips (2021 layout).
EXPECTED_TRIP_COLUMNS = [
    "VendorID", "tpep_pickup_datetime", "tpep_dropoff_datetime", "passenger_count",
    "trip_distance", "RatecodeID", "store_and_fwd_flag", "PULocationID", "DOLocationID",
    "payment_type", "fare_amount", "extra", "mta_tax", "tip_amount", "tolls_amount",
    "improvement_surcharge", "total_amount", "congestion_surcharge",
]  # fmt: skip


@pytest.mark.parametrize("name", list(SOURCES))
def test_source_file_is_the_expected_one(name):
    """SHA-256 checksum: the file was not corrupted or silently replaced at the source."""
    path = DATA_DIR / SOURCES[name]["file"]
    assert path.exists(), f"{path.name} is missing: run python -m dq.pipeline"
    assert sha256_of(path) == SOURCES[name]["sha256"]


def test_trip_file_has_the_columns_of_the_data_dictionary(warehouse):
    """Schema drift check: a renamed, added or removed column must stop the pipeline."""
    columns = [row[0] for row in warehouse.execute("DESCRIBE raw.yellow_trips").fetchall()]
    assert columns == EXPECTED_TRIP_COLUMNS


def test_trip_columns_have_the_expected_types(warehouse):
    types = dict(warehouse.execute("SELECT column_name, column_type FROM (DESCRIBE raw.yellow_trips)").fetchall())
    assert types["tpep_pickup_datetime"] == "TIMESTAMP"
    assert types["tpep_dropoff_datetime"] == "TIMESTAMP"
    for amount in ("fare_amount", "tip_amount", "total_amount"):
        assert types[amount] == "DOUBLE", amount
