select
    d.iso_year_week,
    d.week_start_date,
    count(distinct fs.order_id) as order_count,
    count(*) as line_count,
    sum(fs.quantity) as net_units,
    sum(fs.gross_amount_gbp) as gross_sales_gbp,
    sum(fs.discount_amount_gbp) as discount_gbp,
    sum(fs.line_total_gbp) as net_sales_gbp,
    count(*) filter (where fs.is_refund) as refund_lines
from {{ ref('fact_sales') }} fs
inner join {{ ref('dim_date') }} d
    on fs.order_date_key = d.date_key
group by d.iso_year_week, d.week_start_date
order by d.week_start_date
