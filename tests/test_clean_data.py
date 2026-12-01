"""The clean layer built by dbt: data contract, quarantine and reconciliation with the source."""

import pandera.pandas as pa
import pytest

from dq.schemas import CLEAN_TRIPS

REJECTION_RULES = {
    # reason: SQL condition a quarantined trip with this reason must really meet
    "incomplete_record": "vendor_id IS NULL",
    "outside_period": "pickup_at < TIMESTAMP '2021-01-01' OR pickup_at >= TIMESTAMP '2021-02-01'",
    "dropoff_before_pickup": "dropoff_at < pickup_at",
    "duration_over_24h": "duration_minutes > 1440",
    "negative_amount": "fare_amount < 0 OR total_amount < 0",
    "invalid_distance": "trip_distance_miles NOT BETWEEN 0.01 AND 100",
    "invalid_passenger_count": "passenger_count NOT BETWEEN 1 AND 6",
    "unknown_rate_code": "rate_code_id NOT BETWEEN 1 AND 6",
    "total_mismatch": (
        "abs(total_amount - (fare_amount + extra_amount + mta_tax + tip_amount + tolls_amount"
        " + improvement_surcharge + congestion_surcharge)) > 0.01"
    ),
}


# ---------------------------------------------------------------- data contract (Pandera)
def test_clean_trips_respect_the_data_contract(warehouse):
    """All 1.2 million clean trips are validated against the Pandera schema, with zero tolerance."""
    trips = warehouse.execute("SELECT * FROM marts.fct_trips").df()
    try:
        CLEAN_TRIPS.validate(trips, lazy=True)
    except pa.errors.SchemaErrors as errors:
        summary = errors.failure_cases.groupby(["column", "check"]).size().to_string()
        pytest.fail(f"Clean trips break the data contract:\n{summary}")


def test_clean_trips_are_not_empty(scalar):
    assert scalar("SELECT COUNT(*) FROM marts.fct_trips") > 1_000_000


# ---------------------------------------------------------------- reconciliation source -> target
def test_no_trip_is_lost_or_duplicated(scalar):
    """Every raw trip is either clean or quarantined, exactly once."""
    raw = scalar("SELECT COUNT(*) FROM raw.yellow_trips")
    clean = scalar("SELECT COUNT(*) FROM marts.fct_trips")
    rejected = scalar("SELECT COUNT(*) FROM marts.quarantine_trips")
    assert clean + rejected == raw, f"raw {raw:,} != clean {clean:,} + quarantine {rejected:,}"


def test_clean_and_quarantined_trips_do_not_overlap(scalar):
    overlap = scalar("SELECT COUNT(*) FROM marts.fct_trips f JOIN marts.quarantine_trips q USING (trip_id)")
    assert overlap == 0


def test_revenue_mart_reconciles_with_clean_trips(warehouse):
    """The business report must add up to the trips it is built from (no row lost in the zone join)."""
    mart_trips, mart_revenue = warehouse.execute(
        "SELECT SUM(trips), SUM(revenue) FROM marts.daily_revenue_by_borough"
    ).fetchone()
    fact_trips, fact_revenue = warehouse.execute("SELECT COUNT(*), SUM(total_amount) FROM marts.fct_trips").fetchone()
    assert mart_trips == fact_trips
    assert mart_revenue == pytest.approx(fact_revenue, abs=1.0)


def test_revenue_mart_covers_every_day_of_the_month(scalar):
    days = scalar("SELECT COUNT(DISTINCT trip_date) FROM marts.daily_revenue_by_borough")
    assert days == 31


def test_clean_revenue_is_lower_than_raw_by_the_rejected_amount(scalar):
    """Raw revenue = clean revenue + quarantined revenue: money is never created or lost."""
    raw = scalar("SELECT SUM(total_amount) FROM raw.yellow_trips")
    clean = scalar("SELECT SUM(total_amount) FROM marts.fct_trips")
    rejected = scalar("SELECT SUM(total_amount) FROM marts.quarantine_trips")
    assert clean + rejected == pytest.approx(raw, abs=1.0)


def test_vendor_surcharge_is_harmonised(scalar):
    """After cleaning, vendor 1 no longer counts the congestion surcharge twice (finding DQ-K06)."""
    double_counted = scalar(
        "SELECT COUNT(*) FROM marts.fct_trips WHERE vendor_id = 1 AND congestion_surcharge > 0 "
        "AND abs(total_amount - (fare_amount + extra_amount + mta_tax + tip_amount + tolls_amount "
        "+ improvement_surcharge + congestion_surcharge)) > 0.01"
    )
    assert double_counted == 0


# ---------------------------------------------------------------- quarantine
@pytest.mark.parametrize("reason", list(REJECTION_RULES))
def test_quarantined_trips_really_break_their_rule(warehouse, reason):
    """Each quarantined trip must meet the condition of its rejection reason (no false rejection)."""
    condition = REJECTION_RULES[reason]
    total, matching = warehouse.execute(
        f"SELECT COUNT(*), COUNT(*) FILTER (WHERE {condition}) FROM marts.quarantine_trips WHERE rejection_reason = ?",
        [reason],
    ).fetchone()
    assert total > 0, f"No trip quarantined for {reason}: is the rule still useful?"
    assert matching == total, f"{total - matching} trips quarantined for {reason} do not break it"


def test_every_quarantine_reason_is_known(warehouse):
    reasons = {
        row[0] for row in warehouse.execute("SELECT DISTINCT rejection_reason FROM marts.quarantine_trips").fetchall()
    }
    assert reasons <= set(REJECTION_RULES), reasons - set(REJECTION_RULES)


def test_quarantine_rate_stays_below_15_percent(scalar):
    """Alert threshold: if much more data is rejected than usual, the source has a new problem."""
    rate = scalar("SELECT (SELECT COUNT(*) FROM marts.quarantine_trips)::DOUBLE / COUNT(*) FROM raw.yellow_trips")
    assert rate < 0.15, f"{rate:.1%} of the trips are quarantined"
