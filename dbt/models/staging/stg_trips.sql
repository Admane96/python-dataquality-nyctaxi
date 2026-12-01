-- Typed, renamed and harmonised trips, each with the reason why it is rejected (or null if valid).
with renamed as (
    select
        md5(concat_ws('|', VendorID, tpep_pickup_datetime, tpep_dropoff_datetime,
                      PULocationID, DOLocationID, fare_amount, total_amount)) as trip_id,
        VendorID::integer as vendor_id,
        tpep_pickup_datetime as pickup_at,
        tpep_dropoff_datetime as dropoff_at,
        date_diff('second', tpep_pickup_datetime, tpep_dropoff_datetime) / 60.0 as duration_minutes,
        passenger_count::integer as passenger_count,
        trip_distance as trip_distance_miles,
        RatecodeID::integer as rate_code_id,
        store_and_fwd_flag,
        PULocationID::integer as pickup_zone_id,
        DOLocationID::integer as dropoff_zone_id,
        payment_type::integer as payment_type_id,
        fare_amount,
        -- Vendor 1 already includes the congestion surcharge in "extra": take it out once,
        -- so that both vendors follow the same rule (see data quality rule DQ-K06).
        case
            when VendorID = 1 and congestion_surcharge > 0 then extra - congestion_surcharge
            else extra
        end as extra_amount,
        mta_tax,
        tip_amount,
        tolls_amount,
        improvement_surcharge,
        coalesce(congestion_surcharge, 0) as congestion_surcharge,
        total_amount
    from {{ source('raw', 'yellow_trips') }}
)

select
    *,
    -- First broken rule wins: one reason per rejected trip.
    case
        when vendor_id is null then 'incomplete_record'
        when pickup_at < timestamp '{{ var("period_start") }}'
          or pickup_at >= timestamp '{{ var("period_end") }}' then 'outside_period'
        when dropoff_at < pickup_at then 'dropoff_before_pickup'
        when duration_minutes > 1440 then 'duration_over_24h'
        when fare_amount < 0 or total_amount < 0 then 'negative_amount'
        when trip_distance_miles not between 0.01 and 100 then 'invalid_distance'
        when passenger_count not between 1 and 6 then 'invalid_passenger_count'
        when rate_code_id not between 1 and 6 then 'unknown_rate_code'
        when abs(total_amount - (fare_amount + extra_amount + mta_tax + tip_amount + tolls_amount
                 + improvement_surcharge + congestion_surcharge)) > 0.01 then 'total_mismatch'
    end as rejection_reason
from renamed
