with channels as (
    select distinct sales_channel as channel
    from {{ ref('sales') }}
),

numbered as (
    select
        cast(row_number() over (order by channel) as integer) as channel_key,
        channel
    from channels
)

select
    -1 as channel_key,
    'Unknown' as channel

union all

select * from numbered
