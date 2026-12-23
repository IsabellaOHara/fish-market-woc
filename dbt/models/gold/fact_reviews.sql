select
    r.review_id,
    coalesce(d.date_key, -1) as posted_date_key,
    coalesce(c_pit.customer_key, c_curr.customer_key, -1) as customer_key,
    coalesce(f.fish_key, -1) as fish_key,
    r.rating,
    r.likes,
    r.has_photo,
    cast(null as decimal(5, 4)) as sentiment_score
from {{ ref('reviews') }} r
left join {{ ref('dim_date') }} d
    on r.posted_date = d.date
left join {{ ref('dim_customer') }} c_pit
    on r.customer_ref = c_pit.email_sha256
    and c_pit.customer_key <> -1
    and r.posted_date between c_pit.valid_from and coalesce(c_pit.valid_to, date '9999-12-31')
left join {{ ref('dim_customer') }} c_curr
    on r.customer_ref = c_curr.email_sha256
    and c_curr.customer_key <> -1
    and c_curr.is_current = true
left join {{ ref('dim_fish') }} f
    on r.fish_id = f.fish_id
    and f.fish_key <> -1
    and r.posted_date between f.valid_from and coalesce(f.valid_to, date '9999-12-31')
