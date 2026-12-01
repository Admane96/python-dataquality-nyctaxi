-- No clean trip may break a business rule: amounts add up, time runs forward, values in range.
select trip_id
from {{ ref('fct_trips') }}
where dropoff_at < pickup_at
   or duration_minutes > 1440
   or fare_amount < 0
   or trip_distance_miles not between 0.01 and 100
   or passenger_count not between 1 and 6
   or abs(total_amount - (fare_amount + extra_amount + mta_tax + tip_amount + tolls_amount
          + improvement_surcharge + congestion_surcharge)) > 0.01
