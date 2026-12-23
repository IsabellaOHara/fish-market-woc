-- Fails if any fact_sales row disagrees with Quantity * Unit Price * (1 - Discount)
-- or if gross_amount_gbp - discount_amount_gbp != line_total_gbp.
select
    order_id,
    fish_key,
    quantity,
    unit_price_gbp,
    discount_pct,
    gross_amount_gbp,
    discount_amount_gbp,
    line_total_gbp
from {{ ref('fact_sales') }}
where abs(
        line_total_gbp - cast(
            round(
                round(quantity * unit_price_gbp, 2)
                - round(round(quantity * unit_price_gbp, 2) * discount_pct, 2),
                2
            ) as decimal(10, 2)
        )
    ) > 0.01
   or (gross_amount_gbp - discount_amount_gbp) <> line_total_gbp
