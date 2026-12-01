-- Reconciliation: every raw trip ends up either in fct_trips or in quarantine_trips, exactly once.
with counts as (
    select
        (select count(*) from {{ source('raw', 'yellow_trips') }}) as raw_trips,
        (select count(*) from {{ ref('fct_trips') }}) as clean_trips,
        (select count(*) from {{ ref('quarantine_trips') }}) as rejected_trips
)
select * from counts where raw_trips <> clean_trips + rejected_trips
