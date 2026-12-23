-- Asserts valid date ranges, no overlapping intervals, and exactly 1 current row per customer_id.
with base as (
    select * from {{ ref('dim_customer') }} where customer_key <> -1
),
bad_ranges as (
    select 'BAD_RANGE' as issue, customer_id
    from base
    where valid_from is null or (valid_to is not null and valid_to < valid_from)
),
overlapping_ranges as (
    select 'OVERLAP' as issue, a.customer_id
    from base a
    inner join base b
        on a.customer_id = b.customer_id
        and a.customer_key < b.customer_key
        and a.valid_from <= coalesce(b.valid_to, date '9999-12-31')
        and b.valid_from <= coalesce(a.valid_to, date '9999-12-31')
),
current_count as (
    select 'BAD_CURRENT_COUNT' as issue, customer_id
    from base
    group by customer_id
    having count(*) filter (where is_current) <> 1
)
select * from bad_ranges
union all
select * from overlapping_ranges
union all
select * from current_count
