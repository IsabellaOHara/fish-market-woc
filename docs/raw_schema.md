```mermaid
erDiagram
    STORE {
        varchar store_id PK
        varchar store_name UK
        varchar area
        varchar postcode_district
        date opened_on
    }

    CUSTOMER {
        int customer_id PK
        varchar customer_name
        varchar email
        varchar phone
        varchar delivery_address
        varchar postcode
    }

    ORDERS {
        varchar order_id PK
        int customer_id FK
        varchar store_id FK
        timestamp order_date
        varchar sales_channel
        varchar payment_method
        varchar notes
    }

    ORDER_LINE {
        int order_line_id PK
        varchar order_id FK
        varchar fish_id FK
        int quantity
        decimal unit_price
        decimal discount_pct
    }

    FISH {
        varchar fish_id PK
        varchar name UK
        varchar category
        varchar origin
        varchar unit
        boolean msc_certified
    }

    FISH_PRICE {
        varchar fish_id PK,FK
        date valid_from PK
        date valid_to
        decimal price_gbp
    }

    STORE ||--o{ ORDERS : "processes"
    CUSTOMER ||--o{ ORDERS : "places"
    ORDERS ||--|{ ORDER_LINE : "contains"
    FISH ||--o{ ORDER_LINE : "sold in"
    FISH ||--|{ FISH_PRICE : "has price history"
```