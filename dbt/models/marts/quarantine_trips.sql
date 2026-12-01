-- Rejected trips are kept, with their reason, instead of being silently dropped.
select *
from {{ ref('stg_trips') }}
where rejection_reason is not null
