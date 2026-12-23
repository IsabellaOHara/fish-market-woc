with valid_rows as (
    select *
    from {{ ref('int_sales_validated') }}
    where len(failed_rule_ids) = 0
),

phone_email_bridge as (
    select
        phone,
        min(email) as bridged_email
    from valid_rows
    where phone is not null
      and email is not null
    group by phone
    having count(distinct email) = 1
),

name_pc_email_bridge as (
    select
        lower(customer_name) as customer_name_norm,
        postcode,
        min(email) as bridged_email
    from valid_rows
    where customer_name is not null
      and postcode is not null
      and email is not null
    group by lower(customer_name), postcode
    having count(distinct email) = 1
),

resolved as (
    select
        v.*,
        case
            when v.email is not null then '1_email'
            when pb.bridged_email is not null then '2_phone_bridged_to_email'
            when v.phone is not null then '3_phone_only'
            when v.customer_name is not null and v.postcode is not null then '4_name_postcode'
            else '5_unresolved'
        end as customer_match_tier,
        case
            when v.email is not null then v.email
            when pb.bridged_email is not null then pb.bridged_email
            when v.phone is not null then 'phone:' || v.phone
            when npb.bridged_email is not null then npb.bridged_email
            when v.customer_name is not null and v.postcode is not null
                then 'name_pc:' || lower(v.customer_name) || '|' || v.postcode
            else null
        end as _identity_key
    from valid_rows v
    left join phone_email_bridge pb
        on v.phone = pb.phone
    left join name_pc_email_bridge npb
        on lower(v.customer_name) = npb.customer_name_norm
        and v.postcode = npb.postcode
)

select
    order_id,
    order_date,
    order_ts,
    store_id,
    fish_id,
    fish_name,
    sales_channel,
    payment_method,
    case
        when _identity_key is not null then 'C-' || left(sha256(encode(_identity_key)), 12)
        else null
    end as customer_id,
    customer_match_tier,
    customer_name,
    email,
    email_sha256,
    phone,
    delivery_address,
    postcode,
    quantity,
    is_refund,
    unit_price_gbp,
    list_price_gbp,
    price_matches_list,
    discount_pct,
    gross_amount_gbp,
    discount_amount_gbp,
    line_total_gbp,
    raw_line_total_gbp,
    raw_line_total_matches,
    notes,
    _source_file,
    _bronze_row_hash,
    current_timestamp as _silver_loaded_at
from resolved
