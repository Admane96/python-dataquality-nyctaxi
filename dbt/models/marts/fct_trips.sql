-- Clean trips: only the rows that pass every rejection rule.
select * exclude (rejection_reason)
from {{ ref('stg_trips') }}
where rejection_reason is null
