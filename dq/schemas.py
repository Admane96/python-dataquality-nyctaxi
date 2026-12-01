"""Pandera schema: the data contract of the clean trips table (marts.fct_trips).

Where the YAML rules measure the RAW data and tolerate known defects, this contract tolerates
none: every clean trip must respect every check, or the pipeline is considered broken.
"""

import pandera.pandas as pa

AMOUNT_TOLERANCE = 0.01


def _amounts_add_up(df):
    components = (
        df["fare_amount"]
        + df["extra_amount"]
        + df["mta_tax"]
        + df["tip_amount"]
        + df["tolls_amount"]
        + df["improvement_surcharge"]
        + df["congestion_surcharge"]
    )
    return (df["total_amount"] - components).abs() <= AMOUNT_TOLERANCE


CLEAN_TRIPS = pa.DataFrameSchema(
    name="Clean yellow taxi trips (marts.fct_trips)",
    columns={
        "trip_id": pa.Column(str, unique=True, checks=pa.Check.str_length(32, 32)),
        "vendor_id": pa.Column("int32", pa.Check.isin([1, 2])),
        "pickup_at": pa.Column(
            "datetime64[us]",
            pa.Check.in_range("2021-01-01", "2021-02-01", include_max=False),
        ),
        "dropoff_at": pa.Column("datetime64[us]"),
        "duration_minutes": pa.Column(float, pa.Check.in_range(0, 1440)),
        "passenger_count": pa.Column("int32", pa.Check.in_range(1, 6)),
        "trip_distance_miles": pa.Column(float, pa.Check.in_range(0.01, 100)),
        "rate_code_id": pa.Column("int32", pa.Check.isin([1, 2, 3, 4, 5, 6])),
        "store_and_fwd_flag": pa.Column(str, pa.Check.isin(["Y", "N"])),
        "pickup_zone_id": pa.Column("int32", pa.Check.in_range(1, 265)),
        "dropoff_zone_id": pa.Column("int32", pa.Check.in_range(1, 265)),
        "payment_type_id": pa.Column("int32", pa.Check.isin([1, 2, 3, 4, 5, 6])),
        "fare_amount": pa.Column(float, pa.Check.ge(0)),
        "extra_amount": pa.Column(float),
        "mta_tax": pa.Column(float),
        "tip_amount": pa.Column(float, pa.Check.ge(0)),
        "tolls_amount": pa.Column(float, pa.Check.ge(0)),
        "improvement_surcharge": pa.Column(float),
        "congestion_surcharge": pa.Column(float, pa.Check.isin([0.0, 2.5])),
        "total_amount": pa.Column(float, pa.Check.ge(0)),
    },
    checks=[
        pa.Check(lambda df: df["dropoff_at"] >= df["pickup_at"], name="dropoff_not_before_pickup"),
        pa.Check(_amounts_add_up, name="total_equals_sum_of_components"),
    ],
    strict=True,  # an unexpected column is a contract change and must be reviewed
    ordered=True,
)
