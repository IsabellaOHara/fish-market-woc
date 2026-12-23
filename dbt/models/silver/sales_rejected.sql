with rejected as (
    select *
    from {{ ref('int_sales_validated') }}
    where len(failed_rule_ids) > 0
)

select
    _bronze_row_hash,
    _source_file,
    cast(
        json_object(
            'Order ID', raw_order_id,
            'Order Date', raw_order_date,
            'Customer Name', raw_customer_name,
            'Email', raw_email,
            'Phone', raw_phone,
            'Delivery Address', raw_delivery_address,
            'Postcode', raw_postcode,
            'Fish', raw_fish,
            'Quantity', raw_quantity,
            'Unit Price', raw_unit_price,
            'Discount', raw_discount,
            'Line Total', raw_line_total,
            'Sales Channel', raw_sales_channel,
            'Store', raw_store,
            'Payment Method', raw_payment_method,
            'Notes', raw_notes
        ) as varchar
    ) as raw_payload,
    failed_rule_ids,
    array_to_string(
        list_transform(
            failed_rule_ids,
            lambda r : case r
                when 'BAD_ORDER_ID' then 'Order ID missing or does not match FM-######'
                when 'BAD_ORDER_DATE' then 'Order Date unparseable or outside 2024-01-01..2025-12-31 (' || coalesce(raw_order_date, 'NULL') || ')'
                when 'UNKNOWN_STORE' then 'Store not found in stores.csv (' || coalesce(raw_store, 'NULL') || ')'
                when 'UNKNOWN_FISH' then 'Fish not found in fish_catalogue.json or aliases (' || coalesce(raw_fish, 'NULL') || ')'
                when 'UNKNOWN_CHANNEL' then 'Sales Channel not mapped (' || coalesce(raw_sales_channel, 'NULL') || ')'
                when 'UNKNOWN_PAYMENT_METHOD' then 'Payment Method not allowed (' || coalesce(raw_payment_method, 'NULL') || ')'
                when 'MISSING_CUSTOMER_NAME' then 'Customer Name missing'
                when 'MALFORMED_EMAIL' then 'Email fails format check (' || coalesce(raw_email, 'NULL') || ')'
                when 'MALFORMED_PHONE' then 'Phone fails 11-digit UK check (' || coalesce(raw_phone, 'NULL') || ')'
                when 'MALFORMED_POSTCODE' then 'Postcode fails UK format check (' || coalesce(raw_postcode, 'NULL') || ')'
                when 'BAD_QUANTITY' then 'Quantity non-integer or zero (' || coalesce(raw_quantity, 'NULL') || ')'
                when 'BAD_UNIT_PRICE' then 'Unit Price invalid or out of bounds (' || coalesce(raw_unit_price, 'NULL') || ')'
                when 'MISSING_PRICE_LIST_MATCH' then 'No matching price_list.json row for fish_id and order_date'
                when 'BAD_DISCOUNT' then 'Discount outside 0..1 (' || coalesce(raw_discount, 'NULL') || ')'
                when 'PRE_OPENING_ORDER' then 'Order Date precedes store opened_on date'
                when 'BAD_EMAIL_HASH' then 'Failed to compute email_sha256'
                else r
            end
        ),
        '; '
    ) as quarantine_reason,
    current_timestamp as _quarantined_at
from rejected
