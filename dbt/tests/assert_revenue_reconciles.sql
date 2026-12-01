-- Reconciliation: the daily revenue mart adds up to the clean trips (no trip lost or doubled by the zone join).
with mart as (
    select sum(trips) as trips, sum(revenue) as revenue from {{ ref('daily_revenue_by_borough') }}
),
facts as (
    select count(*) as trips, sum(total_amount) as revenue from {{ ref('fct_trips') }}
)
select * from mart, facts
where mart.trips <> facts.trips or abs(mart.revenue - facts.revenue) > 1
