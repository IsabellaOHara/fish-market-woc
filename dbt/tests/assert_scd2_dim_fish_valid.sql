with base as (
    select * from {{ ref('dim_fish') }} where fish_key <> -1
),
bad_ranges as (
    select 'BAD_RANGE' as issue, fish_id
    from base
    where valid_from is null or (valid_to is not null and valid_to < valid_from)
),
overlapping_ranges as (
    select 'OVERLAP' as issue, a.fish_id
    from base a
    inner join base b
        on a.fish_id = b.fish_id
        and a.fish_key < b.fish_key
        and a.valid_from <= coalesce(b.valid_to, date '9999-12-31')
        and b.valid_from <= coalesce(a.valid_to, date '9999-12-31')
),
current_count as (
    select 'BAD_CURRENT_COUNT' as issue, fish_id
    from base
    group by fish_id
    having count(*) filter (where is_current) <> 1
)
select * from bad_ranges
union all
select * from overlapping_ranges
union all
select * from current_count
