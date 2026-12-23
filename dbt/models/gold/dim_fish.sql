with catalogue as (
    select
        trim(fish_id) as fish_id,
        trim(name) as name,
        trim(category) as category,
        trim(origin) as origin,
        trim(unit) as unit,
        cast(msc_certified as boolean) as msc_certified
    from {{ source('bronze', 'fish_catalogue') }}
    qualify filename = max(filename) over ()
),

prices as (
    select
        trim(fish_id) as fish_id,
        cast(price_gbp as decimal(10, 2)) as list_price_gbp,
        cast(valid_from as date) as valid_from,
        cast(valid_to as date) as valid_to
    from {{ source('bronze', 'price_list') }}
    qualify filename = max(filename) over ()
),

scd2 as (
    select
        cast(row_number() over (order by c.fish_id, p.valid_from) as integer) as fish_key,
        c.fish_id,
        c.name,
        c.category,
        c.origin,
        c.unit,
        c.msc_certified,
        p.list_price_gbp,
        p.valid_from,
        p.valid_to,
        p.valid_to is null as is_current
    from prices p
    inner join catalogue c
        on p.fish_id = c.fish_id
)

select
    -1 as fish_key,
    'UNKNOWN' as fish_id,
    'Unknown' as name,
    'Unknown' as category,
    'Unknown' as origin,
    'Unknown' as unit,
    cast(null as boolean) as msc_certified,
    cast(null as decimal(10, 2)) as list_price_gbp,
    cast(null as date) as valid_from,
    cast(null as date) as valid_to,
    true as is_current

union all

select * from scd2
