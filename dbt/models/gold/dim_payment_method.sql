with methods as (
    select distinct payment_method
    from {{ ref('sales') }}
),

numbered as (
    select
        cast(row_number() over (order by payment_method) as integer) as payment_method_key,
        payment_method
    from methods
)

select
    -1 as payment_method_key,
    'Unknown' as payment_method

union all

select * from numbered
