with customer_spend as (
    select
        c.customer_id,
        max(c.name) filter (where c.is_current) as customer_name,
        max(c.email) filter (where c.is_current) as email,
        count(distinct fs.order_id) as orders,
        sum(fs.quantity) as net_units,
        sum(fs.gross_amount_gbp) as gross_spend_gbp,
        sum(fs.discount_amount_gbp) as discount_gbp,
        sum(fs.line_total_gbp) as net_spend_gbp,
        count(distinct fs.customer_key) as scd2_versions_used
    from {{ ref('fact_sales') }} fs
    inner join {{ ref('dim_customer') }} c
        on fs.customer_key = c.customer_key
    where c.customer_key <> -1
    group by c.customer_id
)

select
    cast(row_number() over (order by net_spend_gbp desc, customer_id) as integer) as spend_rank,
    customer_id,
    customer_name,
    email,
    orders,
    net_units,
    gross_spend_gbp,
    discount_gbp,
    net_spend_gbp,
    scd2_versions_used
from customer_spend
order by spend_rank
limit 20
