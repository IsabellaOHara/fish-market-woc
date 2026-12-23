with current_customers as (
    select
        customer_id,
        delivery_address as current_delivery_address,
        postcode as current_postcode
    from {{ ref('dim_customer') }}
    where customer_key <> -1
      and is_current = true
)

select
    fs.order_id,
    d.date as order_date,
    ch.channel,
    c.customer_id,
    c.name as customer_name,
    c.customer_key as scd2_customer_key,
    c.delivery_address as address_at_order,
    c.postcode as postcode_at_order,
    cc.current_delivery_address,
    cc.current_postcode,
    coalesce(
        c.delivery_address is distinct from cc.current_delivery_address
        or c.postcode is distinct from cc.current_postcode,
        false
    ) as address_changed_since_order
from {{ ref('fact_sales') }} fs
inner join {{ ref('dim_date') }} d
    on fs.order_date_key = d.date_key
inner join {{ ref('dim_channel') }} ch
    on fs.channel_key = ch.channel_key
inner join {{ ref('dim_customer') }} c
    on fs.customer_key = c.customer_key
left join current_customers cc
    on c.customer_id = cc.customer_id
order by d.date, fs.order_id, c.customer_id
