select
    s.order_id,
    coalesce(d.date_key, -1) as order_date_key,
    coalesce(c.customer_key, -1) as customer_key,
    coalesce(f.fish_key, -1) as fish_key,
    coalesce(st.store_key, -1) as store_key,
    coalesce(ch.channel_key, -1) as channel_key,
    coalesce(pm.payment_method_key, -1) as payment_method_key,
    s.quantity,
    s.unit_price_gbp,
    s.discount_pct,
    s.gross_amount_gbp,
    s.discount_amount_gbp,
    s.line_total_gbp,
    s.is_refund,
    s.price_matches_list,
    s.raw_line_total_matches
from {{ ref('sales') }} s
left join {{ ref('dim_date') }} d
    on s.order_date = d.date
left join {{ ref('dim_customer') }} c
    on s.customer_id = c.customer_id
    and c.customer_key <> -1
    and s.order_date between c.valid_from and coalesce(c.valid_to, date '9999-12-31')
left join {{ ref('dim_fish') }} f
    on s.fish_id = f.fish_id
    and f.fish_key <> -1
    and s.order_date between f.valid_from and coalesce(f.valid_to, date '9999-12-31')
left join {{ ref('dim_store') }} st
    on s.store_id = st.store_id
    and st.store_key <> -1
left join {{ ref('dim_channel') }} ch
    on s.sales_channel = ch.channel
    and ch.channel_key <> -1
left join {{ ref('dim_payment_method') }} pm
    on s.payment_method = pm.payment_method
    and pm.payment_method_key <> -1
