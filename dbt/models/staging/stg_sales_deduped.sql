with latest_batch as (
    select
        "Order ID" as raw_order_id,
        "Order Date" as raw_order_date,
        "Customer Name" as raw_customer_name,
        "Email" as raw_email,
        "Phone" as raw_phone,
        "Delivery Address" as raw_delivery_address,
        "Postcode" as raw_postcode,
        "Fish" as raw_fish,
        "Quantity" as raw_quantity,
        "Unit Price" as raw_unit_price,
        "Discount" as raw_discount,
        "Line Total" as raw_line_total,
        "Sales Channel" as raw_sales_channel,
        "Store" as raw_store,
        "Payment Method" as raw_payment_method,
        "Notes" as raw_notes,
        regexp_extract(filename, '[^/]+$') as _source_file,
        filename
    from {{ source('bronze', 'fish_market_sales') }}
    qualify filename = max(filename) over ()
),

hashed as (
    select
        * exclude (filename),
        sha256(
            encode(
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
                )
            )
        ) as _bronze_row_hash
    from latest_batch
)

select *
from hashed
qualify row_number() over (partition by _bronze_row_hash order by _source_file) = 1
