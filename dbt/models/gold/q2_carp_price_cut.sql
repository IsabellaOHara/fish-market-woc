with carp_periods as (
    select
        case
            when d.date < date '2024-07-06' then 'before_cut (2024-01-01 to 2024-07-05)'
            else 'after_cut (2024-07-06 to 2025-12-31)'
        end as period,
        min(d.date) as period_start,
        max(d.date) as period_end,
        datediff('day', min(d.date), max(d.date)) + 1 as calendar_days,
        avg(f.list_price_gbp) as avg_list_price_gbp,
        avg(fs.unit_price_gbp) as avg_checkout_price_gbp,
        count(distinct fs.order_id) as orders,
        sum(fs.quantity) as net_units,
        sum(fs.line_total_gbp) as net_revenue_gbp
    from {{ ref('fact_sales') }} fs
    inner join {{ ref('dim_fish') }} f
        on fs.fish_key = f.fish_key
    inner join {{ ref('dim_date') }} d
        on fs.order_date_key = d.date_key
    where f.fish_id = 'F05'
    group by 1
)

select
    period,
    period_start,
    period_end,
    calendar_days,
    cast(round(avg_list_price_gbp, 2) as decimal(10, 2)) as avg_list_price_gbp,
    cast(round(avg_checkout_price_gbp, 2) as decimal(10, 2)) as avg_checkout_price_gbp,
    orders,
    net_units,
    net_revenue_gbp,
    cast(round(net_units * 1.0 / calendar_days, 2) as decimal(10, 2)) as avg_units_per_day,
    cast(round(net_revenue_gbp / calendar_days, 2) as decimal(10, 2)) as avg_revenue_per_day
from carp_periods
order by period_start
