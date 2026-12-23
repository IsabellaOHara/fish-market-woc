-- SCD Type 2 on delivery_address + postcode (ignoring NULL walk-in addresses).
-- Each customer's first version starts on their first_order_date so earlier
-- walk-in orders still resolve to a valid customer_key without NULL flicker.
with customer_profile as (
    select
        customer_id,
        min(order_date) as first_order_date,
        arg_max(customer_name, struct_pack(d := order_date, t := coalesce(order_ts, cast(order_date as timestamp)), o := order_id)) as name,
        arg_max(email, order_date) filter (where email is not null) as email,
        arg_max(email_sha256, order_date) filter (where email_sha256 is not null) as email_sha256,
        arg_max(phone, order_date) filter (where phone is not null) as phone
    from {{ ref('sales') }}
    where customer_id is not null
    group by customer_id
),

-- One address observation per customer per calendar day (prevents inverted valid_to ranges).
daily_addresses as (
    select
        customer_id,
        order_date,
        delivery_address,
        postcode
    from {{ ref('sales') }}
    where customer_id is not null
      and delivery_address is not null
      and postcode is not null
    qualify row_number() over (
        partition by customer_id, order_date
        order by coalesce(order_ts, cast(order_date as timestamp)) desc, order_id desc
    ) = 1
),

with_prev as (
    select
        *,
        lag(delivery_address || '|' || postcode) over (
            partition by customer_id order by order_date
        ) as prev_addr_key
    from daily_addresses
),

-- Keep only the first address and genuine address changes (preserves A -> B -> A moves).
address_changes as (
    select
        customer_id,
        order_date,
        delivery_address,
        postcode,
        row_number() over (partition by customer_id order by order_date) as change_seq
    from with_prev
    where prev_addr_key is null
       or (delivery_address || '|' || postcode) <> prev_addr_key
),

address_scd2 as (
    select
        ac.customer_id,
        ac.delivery_address,
        ac.postcode,
        case
            when ac.change_seq = 1 then cp.first_order_date
            else ac.order_date
        end as valid_from,
        cast(
            lead(ac.order_date) over (partition by ac.customer_id order by ac.change_seq) - interval 1 day
            as date
        ) as valid_to,
        ac.change_seq
    from address_changes ac
    inner join customer_profile cp
        on ac.customer_id = cp.customer_id
),

-- Walk-in-only customers (never provided a delivery address) keep a single current row.
walk_in_only as (
    select
        cp.customer_id,
        cast(null as varchar) as delivery_address,
        cast(null as varchar) as postcode,
        cp.first_order_date as valid_from,
        cast(null as date) as valid_to,
        1 as change_seq
    from customer_profile cp
    where not exists (
        select 1 from address_changes ac where ac.customer_id = cp.customer_id
    )
),

combined as (
    select * from address_scd2
    union all
    select * from walk_in_only
),

numbered as (
    select
        cast(row_number() over (order by c.customer_id, c.valid_from, c.change_seq) as integer) as customer_key,
        c.customer_id,
        cp.name,
        cp.email,
        cp.email_sha256,
        cp.phone,
        c.delivery_address,
        c.postcode,
        c.valid_from,
        c.valid_to,
        c.valid_to is null as is_current
    from combined c
    inner join customer_profile cp
        on c.customer_id = cp.customer_id
)

select
    -1 as customer_key,
    'UNKNOWN' as customer_id,
    'Unknown' as name,
    cast(null as varchar) as email,
    cast(null as varchar) as email_sha256,
    cast(null as varchar) as phone,
    cast(null as varchar) as delivery_address,
    cast(null as varchar) as postcode,
    cast(null as date) as valid_from,
    cast(null as date) as valid_to,
    true as is_current

union all

select * from numbered
