-- Business view: trips and revenue per day and pick-up borough.
select
    cast(t.pickup_at as date) as trip_date,
    z.borough as pickup_borough,
    count(*) as trips,
    round(sum(t.total_amount), 2) as revenue,
    round(avg(t.fare_amount), 2) as average_fare,
    round(avg(t.trip_distance_miles), 2) as average_distance_miles
from {{ ref('fct_trips') }} as t
join {{ ref('dim_zones') }} as z on z.zone_id = t.pickup_zone_id
group by 1, 2
