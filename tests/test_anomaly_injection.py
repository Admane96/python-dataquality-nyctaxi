"""Do the data quality checks really catch defects? (mutation testing applied to data)

A clean sample is taken from the real trips, one known defect is injected into it,
and the matching rule must find exactly the rows that were damaged. A check that never
fails proves nothing: these tests prove that each rule has teeth.
"""

import duckdb
import pandas as pd
import pandera.pandas as pa
import pytest

from dq.config import RULES_DIR, WAREHOUSE
from dq.rules import evaluate, load_rules
from dq.schemas import CLEAN_TRIPS

RAW_RULES = {r.id: r for r in load_rules(RULES_DIR / "raw_trips.yml")}
ROW_LEVEL = ("not_null", "accepted_values", "between", "expression")
SAMPLE_SIZE = 2000

# (defect, rule that must catch it, SQL that injects it into `n` rows, n)
DEFECTS = [
    ("missing vendor", "DQ-C01", "UPDATE raw.yellow_trips SET VendorID = NULL WHERE {rows}", 5),
    ("unknown vendor", "DQ-V01", "UPDATE raw.yellow_trips SET VendorID = 3 WHERE {rows}", 2),
    ("unknown payment type", "DQ-V02", "UPDATE raw.yellow_trips SET payment_type = 7 WHERE {rows}", 2),
    ("9 passengers", "DQ-V05", "UPDATE raw.yellow_trips SET passenger_count = 9 WHERE {rows}", 3),
    ("500-mile trip", "DQ-V06", "UPDATE raw.yellow_trips SET trip_distance = 500 WHERE {rows}", 2),
    ("negative fare", "DQ-V07", "UPDATE raw.yellow_trips SET fare_amount = -fare_amount - 1 WHERE {rows}", 3),
    (
        "drop-off before pick-up",
        "DQ-K01",
        "UPDATE raw.yellow_trips SET tpep_dropoff_datetime = tpep_pickup_datetime - INTERVAL 10 MINUTE WHERE {rows}",
        4,
    ),
    (
        "two-day trip",
        "DQ-K02",
        "UPDATE raw.yellow_trips SET tpep_dropoff_datetime = tpep_pickup_datetime + INTERVAL 2 DAY WHERE {rows}",
        2,
    ),
    ("total $10 too high", "DQ-K03", "UPDATE raw.yellow_trips SET total_amount = total_amount + 10 WHERE {rows}", 2),
    (
        "tip on a cash trip",
        "DQ-K04",
        "UPDATE raw.yellow_trips SET payment_type = 2, tip_amount = 1, total_amount = total_amount - tip_amount + 1 "
        "WHERE {rows}",
        2,
    ),
    (
        "trip from 2019",
        "DQ-T01",
        "UPDATE raw.yellow_trips SET tpep_pickup_datetime = tpep_pickup_datetime - INTERVAL 2 YEAR, "
        "tpep_dropoff_datetime = tpep_dropoff_datetime - INTERVAL 2 YEAR WHERE {rows}",
        2,
    ),
    ("zone that does not exist", "DQ-R01", "UPDATE raw.yellow_trips SET PULocationID = 999 WHERE {rows}", 2),
    ("duplicated trips", "DQ-U01", "INSERT INTO raw.yellow_trips SELECT * FROM raw.yellow_trips WHERE {rows}", 3),
]


@pytest.fixture
def clean_sample():
    """An in-memory copy of 2,000 real trips that break no rule at all."""
    con = duckdb.connect()
    con.execute(f"ATTACH '{WAREHOUSE}' AS warehouse (READ_ONLY)")
    con.execute("CREATE SCHEMA raw")
    every_rule_passes = " AND ".join(
        f"NOT ({rule.violation_condition()})" for rule in RAW_RULES.values() if rule.check in ROW_LEVEL
    )
    con.execute(
        "CREATE TABLE raw.yellow_trips AS SELECT * FROM warehouse.raw.yellow_trips "
        f"WHERE {every_rule_passes} ORDER BY tpep_pickup_datetime, PULocationID LIMIT {SAMPLE_SIZE}"
    )
    con.execute("CREATE TABLE raw.taxi_zones AS SELECT * FROM warehouse.raw.taxi_zones")
    yield con
    con.close()


def _rows(n: int) -> str:
    return f"rowid IN (SELECT rowid FROM raw.yellow_trips ORDER BY rowid LIMIT {n})"


def test_sample_starts_clean(clean_sample):
    """Before any injection, no rule finds anything: every detection below is caused by the defect."""
    assert clean_sample.execute("SELECT COUNT(*) FROM raw.yellow_trips").fetchone()[0] == SAMPLE_SIZE
    for rule in RAW_RULES.values():
        if rule.check == "row_count_between":
            continue  # volume rule: a 2,000-row sample is small on purpose
        result = evaluate(clean_sample, rule, with_sample=False)
        assert result.failures == 0, result.message()


@pytest.mark.parametrize(("defect", "rule_id", "injection", "damaged_rows"), DEFECTS, ids=[d[0] for d in DEFECTS])
def test_injected_defect_is_detected(clean_sample, defect, rule_id, injection, damaged_rows):
    clean_sample.execute(injection.format(rows=_rows(damaged_rows)))
    result = evaluate(clean_sample, RAW_RULES[rule_id], with_sample=False)
    assert result.failures == damaged_rows, (
        f"{defect}: {rule_id} found {result.failures} rows, {damaged_rows} were damaged"
    )


def test_every_critical_row_rule_is_covered_by_an_injection():
    """Guard: a new critical rule must come with its own injection test."""
    covered = {rule_id for _, rule_id, _, _ in DEFECTS}
    critical = {
        r.id
        for r in RAW_RULES.values()
        if r.severity == "critical"
        and r.check in ROW_LEVEL + ("unique", "relationship")
        and r.id not in {"DQ-C03", "DQ-C04", "DQ-C05", "DQ-R02"}  # same check as a covered rule
    }
    assert critical <= covered, f"Critical rules without injection test: {sorted(critical - covered)}"


# ---------------------------------------------------------------- the Pandera contract has teeth too
@pytest.fixture
def clean_trips(warehouse):
    return warehouse.execute("SELECT * FROM marts.fct_trips ORDER BY pickup_at, trip_id LIMIT 500").df()


@pytest.mark.parametrize(
    ("defect", "damage", "expected_check"),
    [
        ("negative fare", lambda df: df.assign(fare_amount=-df["fare_amount"]), "greater_than_or_equal_to"),
        (
            "8 passengers",
            lambda df: df.assign(passenger_count=df["passenger_count"].where(df.index > 0, 8)),
            "in_range",
        ),
        (
            "total off by $5",
            lambda df: df.assign(total_amount=df["total_amount"] + 5),
            "total_equals_sum_of_components",
        ),
        (
            "drop-off before pick-up",
            lambda df: df.assign(dropoff_at=df["pickup_at"] - pd.Timedelta(minutes=5)),
            "dropoff_not_before_pickup",
        ),
        ("duplicated trip id", lambda df: df.assign(trip_id=df["trip_id"].iloc[0]), "field_uniqueness"),
        ("unexpected column", lambda df: df.assign(driver_name="unknown"), "column_in_schema"),
    ],
    ids=[
        "negative fare",
        "8 passengers",
        "total off by $5",
        "drop-off before pick-up",
        "duplicated trip id",
        "unexpected column",
    ],
)
def test_data_contract_rejects_damaged_trips(clean_trips, defect, damage, expected_check):
    CLEAN_TRIPS.validate(clean_trips)  # the untouched sample is valid
    with pytest.raises(pa.errors.SchemaErrors) as errors:
        CLEAN_TRIPS.validate(damage(clean_trips), lazy=True)
    checks = set(errors.value.failure_cases["check"].astype(str))
    assert any(expected_check in check for check in checks), f"{defect}: checks failed were {checks}"
