{#- Generic test: a combination of columns must be unique (same idea as the dbt_utils test,
    written here to avoid an external package). -#}
{% test unique_combination_of_columns(model, columns) %}
select {{ columns | join(', ') }}, count(*) as occurrences
from {{ model }}
group by {{ columns | join(', ') }}
having count(*) > 1
{% endtest %}
