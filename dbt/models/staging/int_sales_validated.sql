with stores_ref as (
    select
        trim(store_id) as store_id,
        trim(store_name) as store_name,
        try_cast(opened_on as date) as opened_on
    from {{ source('bronze', 'stores') }}
    qualify filename = max(filename) over ()
),

fish_ref as (
    select
        trim(fish_id) as fish_id,
        trim(name) as fish_name,
        lower(regexp_replace(trim(name), '\s+', ' ', 'g')) as fish_name_norm
    from {{ source('bronze', 'fish_catalogue') }}
    qualify filename = max(filename) over ()
),

price_ref as (
    select
        trim(fish_id) as fish_id,
        cast(price_gbp as decimal(10, 2)) as list_price_gbp,
        cast(valid_from as date) as valid_from,
        cast(valid_to as date) as valid_to
    from {{ source('bronze', 'price_list') }}
    qualify filename = max(filename) over ()
),

aliases as (
    select
        lower(regexp_replace(trim(raw_fish_norm), '\s+', ' ', 'g')) as raw_fish_norm,
        trim(canonical_name) as canonical_name
    from {{ ref('fish_aliases') }}
),

parsed as (
    select
        s.*,

        nullif(upper(trim(s.raw_order_id)), '') as order_id,

        coalesce(
            try_strptime(trim(s.raw_order_date), '%Y-%m-%d %H:%M'),
            try_strptime(trim(s.raw_order_date), '%Y-%m-%d %H:%M:%S')
        ) as order_ts,

        coalesce(
            cast(try_strptime(trim(s.raw_order_date), '%Y-%m-%d %H:%M') as date),
            cast(try_strptime(trim(s.raw_order_date), '%Y-%m-%d %H:%M:%S') as date),
            cast(try_strptime(trim(s.raw_order_date), '%d/%m/%Y') as date),
            cast(try_strptime(trim(s.raw_order_date), '%d %b %Y') as date),
            cast(try_strptime(trim(s.raw_order_date), '%Y-%m-%d') as date)
        ) as order_date,

        nullif(regexp_replace(trim(s.raw_customer_name), '\s+', ' ', 'g'), '') as customer_name,
        nullif(lower(trim(s.raw_email)), '') as email,

        nullif(regexp_replace(coalesce(s.raw_phone, ''), '[^0-9]', '', 'g'), '') as phone_digits,
        nullif(regexp_replace(trim(s.raw_delivery_address), '\s+', ' ', 'g'), '') as delivery_address,
        upper(nullif(regexp_replace(coalesce(s.raw_postcode, ''), '\s+', '', 'g'), '')) as postcode,

        lower(regexp_replace(trim(coalesce(s.raw_fish, '')), '\s+', ' ', 'g')) as raw_fish_norm,

        case
            when regexp_matches(trim(coalesce(s.raw_quantity, '')), '^-?[0-9]+$')
                then try_cast(trim(s.raw_quantity) as integer)
        end as quantity,

        try_cast(
            replace(replace(trim(s.raw_unit_price), '£', ''), ',', '')
            as decimal(10, 2)
        ) as unit_price_gbp,

        case
            when nullif(trim(s.raw_discount), '') is null
                then cast(0 as decimal(5, 4))
            when contains(trim(s.raw_discount), '%')
                then cast(
                    try_cast(replace(replace(trim(s.raw_discount), '%', ''), ' ', '') as decimal(10, 4)) / 100
                    as decimal(5, 4)
                )
            else try_cast(trim(s.raw_discount) as decimal(5, 4))
        end as discount_pct,

        try_cast(
            replace(replace(trim(s.raw_line_total), '£', ''), ',', '')
            as decimal(10, 2)
        ) as raw_line_total_gbp,

        case lower(regexp_replace(trim(coalesce(s.raw_sales_channel, '')), '\s+', ' ', 'g'))
            when 'walk-in' then 'walk_in'
            when 'walk in' then 'walk_in'
            when 'walk_in' then 'walk_in'
            when 'store' then 'walk_in'
            when 'online' then 'online'
            when 'website' then 'online'
            when 'web' then 'online'
            when 'phone' then 'phone'
            when 'phone order' then 'phone'
            when 'telephone' then 'phone'
            else null
        end as sales_channel,

        case lower(trim(coalesce(s.raw_payment_method, '')))
            when 'card' then 'Card'
            when 'cash' then 'Cash'
            when 'invoice' then 'Invoice'
            else null
        end as payment_method,

        nullif(trim(s.raw_notes), '') as notes
    from {{ ref('stg_sales_deduped') }} s
),

conformed as (
    select
        p.* exclude (phone_digits, raw_fish_norm),

        case
            when p.phone_digits is null then null
            when p.phone_digits like '0044%' and length(p.phone_digits) = 14
                then '0' || substring(p.phone_digits, 5)
            when p.phone_digits like '44%' and length(p.phone_digits) = 12
                then '0' || substring(p.phone_digits, 3)
            else p.phone_digits
        end as phone,

        case when p.email is not null then sha256(encode(p.email)) end as email_sha256,

        st.store_id,
        st.opened_on as store_opened_on,
        fr.fish_id,
        fr.fish_name,
        pr.list_price_gbp,

        case when p.quantity is not null then p.quantity < 0 else null end as is_refund,

        cast(round(p.quantity * p.unit_price_gbp, 2) as decimal(10, 2)) as gross_amount_gbp,
        cast(round(round(p.quantity * p.unit_price_gbp, 2) * p.discount_pct, 2) as decimal(10, 2)) as discount_amount_gbp,
        cast(
            round(
                round(p.quantity * p.unit_price_gbp, 2)
                - round(round(p.quantity * p.unit_price_gbp, 2) * p.discount_pct, 2),
                2
            ) as decimal(10, 2)
        ) as line_total_gbp
    from parsed p
    left join stores_ref st
        on lower(trim(p.raw_store)) = lower(st.store_name)
    left join aliases al
        on p.raw_fish_norm = al.raw_fish_norm
    left join fish_ref fr
        on lower(coalesce(al.canonical_name, p.raw_fish_norm)) = fr.fish_name_norm
    left join price_ref pr
        on fr.fish_id = pr.fish_id
        and p.order_date between pr.valid_from and coalesce(pr.valid_to, date '9999-12-31')
)

select
    *,
    coalesce(unit_price_gbp = list_price_gbp, false) as price_matches_list,
    coalesce(
        raw_line_total_gbp is not null and abs(raw_line_total_gbp - line_total_gbp) <= 0.01,
        false
    ) as raw_line_total_matches,
    list_filter([
        case when order_id is null or not regexp_matches(order_id, '^FM-[0-9]{6}$') then 'BAD_ORDER_ID' end,
        case when order_date is null or order_date < date '2024-01-01' or order_date > date '2025-12-31' then 'BAD_ORDER_DATE' end,
        case when store_id is null then 'UNKNOWN_STORE' end,
        case when fish_id is null then 'UNKNOWN_FISH' end,
        case when sales_channel is null then 'UNKNOWN_CHANNEL' end,
        case when payment_method is null then 'UNKNOWN_PAYMENT_METHOD' end,
        case when customer_name is null then 'MISSING_CUSTOMER_NAME' end,
        case when email is not null and not regexp_matches(email, '^[^@\s]+@[^@\s]+\.[^@\s]+$') then 'MALFORMED_EMAIL' end,
        case when phone is not null and not regexp_matches(phone, '^0[0-9]{10}$') then 'MALFORMED_PHONE' end,
        case when postcode is not null and not regexp_matches(postcode, '^[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2}$') then 'MALFORMED_POSTCODE' end,
        case when quantity is null or quantity = 0 then 'BAD_QUANTITY' end,
        case when unit_price_gbp is null or unit_price_gbp <= 0 or unit_price_gbp > 500 then 'BAD_UNIT_PRICE' end,
        case when order_date is not null and fish_id is not null and list_price_gbp is null then 'MISSING_PRICE_LIST_MATCH' end,
        case when discount_pct is null or discount_pct < 0 or discount_pct > 1 then 'BAD_DISCOUNT' end,
        case when order_date is not null and store_opened_on is not null and order_date < store_opened_on then 'PRE_OPENING_ORDER' end,
        case when email is not null and email_sha256 is null then 'BAD_EMAIL_HASH' end
    ], lambda x : x is not null) as failed_rule_ids
from conformed
