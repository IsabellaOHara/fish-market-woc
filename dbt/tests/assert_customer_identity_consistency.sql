-- Asserts CC_04 (email <-> hash), CC_05 (customer_id <-> tier), and CC_08 (no phone->multi email).
with row_checks as (
    select 'CC_04' as check_id, order_id as detail
    from {{ ref('sales') }}
    where (email is null) <> (email_sha256 is null)
       or (email is not null and email_sha256 <> sha256(encode(email)))
    union all
    select 'CC_05' as check_id, order_id as detail
    from {{ ref('sales') }}
    where (customer_id is null) <> (customer_match_tier = '5_unresolved')
),
bridge_collisions as (
    select 'CC_08_phone' as check_id, phone as detail
    from {{ ref('sales') }}
    where phone is not null and email is not null
    group by phone
    having count(distinct email) > 1
    union all
    select 'CC_08_email' as check_id, email as detail
    from {{ ref('sales') }}
    where phone is not null and email is not null
    group by email
    having count(distinct phone) > 1
)
select * from row_checks
union all
select * from bridge_collisions
