with stores as (
    select
        trim(store_id) as store_id,
        trim(store_name) as store_name,
        trim(area) as area,
        trim(postcode_district) as postcode_district,
        cast(opened_on as date) as opened_on
    from {{ source('bronze', 'stores') }}
    qualify filename = max(filename) over ()
),

numbered as (
    select
        cast(row_number() over (order by store_id) as integer) as store_key,
        store_id,
        store_name,
        area,
        postcode_district,
        opened_on
    from stores
)

select
    -1 as store_key,
    'UNKNOWN' as store_id,
    'Unknown' as store_name,
    'Unknown' as area,
    'Unknown' as postcode_district,
    cast(null as date) as opened_on

union all

select * from numbered
