# Gold Star Schema Design

## Fact Tables

### `fact_sales`

**Grain:** One row per order line item—specifically one fish species per order, after removing the 101 exact duplicate rows from `fish_market_sales.csv` (refunds stay in the table and are flagged with `is_refund`).

**Foreign Keys:**
* `order_date_key` (`INT` → `dim_date.date_key`) — calendar date of the order (`YYYYMMDD`)
* `customer_key` (`INT` → `dim_customer.customer_key`) — SCD Type 2 version active on the order date
* `fish_key` (`INT` → `dim_fish.fish_key`) — SCD Type 2 version (list price) active on the order date
* `store_key` (`INT` → `dim_store.store_key`)
* `channel_key` (`INT` → `dim_channel.channel_key`)
* `payment_method_key` (`INT` → `dim_payment_method.payment_method_key`)

**Degenerate Dimensions & Flags:**
* `order_id` (`VARCHAR`) — kept on the fact table for basket-level counts (`COUNT(DISTINCT order_id)`), order lookups, and refund tracing
* `is_refund` (`BOOLEAN`) — `true` when `quantity < 0` (refunds remain in the fact table so net revenue sums accurately)

**Measures:**
* `quantity` (`INT`) — *Additive.* Units sold (negative on refunds).
* `gross_amount_gbp` (`DECIMAL(10,2)`) — *Additive.* `quantity * unit_price_gbp` before discount.
* `discount_amount_gbp` (`DECIMAL(10,2)`) — *Additive.* `gross_amount_gbp * discount_pct` (enables true weighted discount rates via `SUM(discount_amount_gbp) / SUM(gross_amount_gbp)`).
* `line_total_gbp` (`DECIMAL(10,2)`) — *Additive.* Net line value (`gross_amount_gbp - discount_amount_gbp`), recalculated in Silver so the 10x scaling bug cannot carry through.
* `unit_price_gbp` (`DECIMAL(10,2)`) — *Non-additive.* Actual price charged per unit at checkout (retained for auditing against `dim_fish.list_price_gbp`).
* `discount_pct` (`DECIMAL(5,4)`) — *Non-additive.* Discount fraction applied (`0.0000`–`1.0000`, replacing `NULL` and `'10%'`).

> **Note on timestamps:** Some `Order Date` values carry a time component (e.g., `2024-01-01 17:30`), while others are date-only (e.g., `01/01/2024`). Keeping the foreign key at date grain avoids artificial nulls from a time dimension; if time-of-day analysis is needed later for the subset with timestamps, add a nullable `order_time` column or a separate `dim_time`.

---

### `fact_reviews`

**Grain:** One row per submitted customer review.

**Foreign Keys:**
* `posted_date_key` (`INT` → `dim_date.date_key`) — calendar date the review was posted (`YYYYMMDD`)
* `customer_key` (`INT` → `dim_customer.customer_key`) — matched via SHA-256 hash of normalised email against `dim_customer` (falling back to `-1` Unknown if unmatched)
* `fish_key` (`INT` → `dim_fish.fish_key`) — reviewed fish species (falling back to `-1` Unknown if a review is not tied to a single fish)

**Degenerate Dimensions & Flags:**
* `review_id` (`VARCHAR`) — unique review identifier
* `has_photo` (`BOOLEAN`) — whether the review includes an image

**Measures:**
* `rating` (`INT`) — *Non-additive.* Star/numeric score (summarise with `AVG`, not `SUM`).
* `likes` (`INT`) — *Additive.* Helpful/like count on the review.
* `sentiment_score` (`DECIMAL(5,4)`, nullable) — *Non-additive.* Optional ML-derived score (leave nullable until sentiment enrichment runs).

---

## Dimension Tables

All dimensions use a surrogate integer key (`*_key`) and include a sentinel **Unknown** row (`-1`) so fact rows are never dropped by failed lookups during inner joins.

| Dimension | SCD Type | Surrogate Key | Natural / Business Key | Attributes | Source |
|---|---|---|---|---|---|
| **`dim_date`** | Static (Type 0) | `date_key` (`YYYYMMDD` int) | `date` | `date` (`DATE`), `day_of_week` (`INT`, 1–7), `day_name` (`VARCHAR`), `is_weekend` (`BOOLEAN`), `iso_week` (`INT`), `month` (`INT`), `month_name` (`VARCHAR`), `quarter` (`INT`), `year` (`INT`) | Generated calendar spine spanning min–max dates across sales & reviews |
| **`dim_customer`** | **Type 2** (tracks address & postcode changes) | `customer_key` | `customer_id` *(derived in Silver from normalised `email`, falling back to `phone`)* | `customer_id`, `name`, `email`, `email_sha256` *(for joining `fact_reviews.customer_ref`)*, `phone`, `delivery_address`, `postcode`, `valid_from`, `valid_to`, `is_current` | `fish_market_sales.csv` |
| **`dim_fish`** | **Type 2** (tracks `list_price_gbp` history) | `fish_key` | `fish_id` (`F01`–`F10`) | `fish_id`, `name`, `category`, `origin`, `unit`, `msc_certified`, `list_price_gbp`, `valid_from`, `valid_to`, `is_current` | `fish_catalogue.json` + `price_list.json` (19 historical price rows) |
| **`dim_store`** | Type 1 | `store_key` | `store_id` (`S01`–`S03`) | `store_id`, `store_name`, `area`, `postcode_district`, `opened_on` | `stores.csv` |
| **`dim_channel`** | Type 1 | `channel_key` | `channel` (`Walk-in`, `Online`, `Phone`) | `channel` | Conformed `Sales Channel` in `fish_market_sales.csv` |
| **`dim_payment_method`** | Type 1 | `payment_method_key` | `payment_method` | `payment_method` (3 canonical values, 0 nulls) | `Payment Method` in `fish_market_sales.csv` |

### Edge-Case Modelling Notes
* **`Notes` column (82.42% null, 6 distinct values):** Excluded from Gold unless reporting on delivery instructions is required. If needed, model as a small flag or junk dimension rather than free text on `fact_sales`.
* **Walk-in `NULL` addresses:** Walk-in and Store orders always have `NULL` delivery addresses and postcodes. Ignore `NULL` values during SCD Type 2 change detection in `dim_customer` so switching between Walk-in and Online does not create spurious history rows.

---

## Star Schema Diagram

```mermaid
erDiagram
    fact_sales }o--|| dim_date : "order_date_key"
    fact_sales }o--|| dim_customer : "customer_key"
    fact_sales }o--|| dim_fish : "fish_key"
    fact_sales }o--|| dim_store : "store_key"
    fact_sales }o--|| dim_channel : "channel_key"
    fact_sales }o--|| dim_payment_method : "payment_method_key"
    fact_reviews }o--|| dim_date : "posted_date_key"
    fact_reviews }o--|| dim_customer : "customer_key"
    fact_reviews }o--|| dim_fish : "fish_key"

    fact_sales {
        varchar order_id
        int order_date_key FK
        int customer_key FK
        int fish_key FK
        int store_key FK
        int channel_key FK
        int payment_method_key FK
        int quantity
        decimal gross_amount_gbp
        decimal discount_amount_gbp
        decimal line_total_gbp
        decimal unit_price_gbp
        decimal discount_pct
        boolean is_refund
    }
    fact_reviews {
        varchar review_id
        int posted_date_key FK
        int customer_key FK
        int fish_key FK
        int rating
        int likes
        boolean has_photo
        decimal sentiment_score
    }
    dim_customer {
        int customer_key PK
        varchar customer_id
        varchar name
        varchar email
        varchar email_sha256
        varchar phone
        varchar delivery_address
        varchar postcode
        date valid_from
        date valid_to
        boolean is_current
    }
    dim_fish {
        int fish_key PK
        varchar fish_id
        varchar name
        varchar category
        varchar origin
        varchar unit
        boolean msc_certified
        decimal list_price_gbp
        date valid_from
        date valid_to
        boolean is_current
    }
    dim_date {
        int date_key PK
        date date
        int day_of_week
        varchar day_name
        boolean is_weekend
        int iso_week
        int month
        varchar month_name
        int quarter
        int year
    }
    dim_store {
        int store_key PK
        varchar store_id
        varchar store_name
        varchar area
        varchar postcode_district
        date opened_on
    }
    dim_channel {
        int channel_key PK
        varchar channel
    }
    dim_payment_method {
        int payment_method_key PK
        varchar payment_method
    }
```

---

## Comparison with `docs/target_model.md`

The overall architecture aligns closely with `docs/target_model.md`: the same two fact tables (`fact_sales`, `fact_reviews`), the same core dimensions, the same grains, and SCD Type 2 on both `dim_customer` and `dim_fish`. Below is every deliberate difference and the rationale behind it.

| Area | `docs/target_model.md` | This Design | Why It Differs |
|---|---|---|---|
| **Payment method** | Omitted | Added `dim_payment_method` + `payment_method_key` on `fact_sales` | `Payment Method` is 100% populated (0 nulls, 3 distinct values including `Card`) in `fish_market_sales.csv`. Dropping it loses payment-method breakdowns in BI. |
| **Additive monetary measures** | `unit_price_gbp`, `discount_pct`, `line_total_gbp` only | Added `gross_amount_gbp` and `discount_amount_gbp` | `unit_price_gbp` and `discount_pct` are non-additive. Adding `gross_amount_gbp` and `discount_amount_gbp` lets BI sum discounts directly and compute accurate weighted average discount percentages. |
| **`dim_fish` attributes** | `fish_id`, `name`, `category`, `list_price_gbp` | Added `origin`, `unit`, `msc_certified` | All three already exist in `fish_catalogue.json` and enable key business slicing (MSC-certified revenue share, origin breakdown, whole-fish vs. fillet-pack demand). |
| **`dim_store` attributes** | `store_id`, `store_name`, `area` | Added `postcode_district`, `opened_on` | Both exist in `stores.csv`. `postcode_district` enables geographic grouping; `opened_on` enables store-age and like-for-like year-over-year comparisons (e.g., Riverside Shop opened `2023-03-01` vs. Archway Shop opened `2019-05-01`). |
| **`dim_customer` attributes** | `name`, `email`, `postcode`, `delivery_address` | Added `phone` and `email_sha256` *(restrict PII access in BI views as needed)* | `phone` is 97.98% populated (343 nulls / 2.02%) and acts as the fallback identity key when `email` is null (507 nulls / 2.98%). Storing `email_sha256` documents and simplifies the join to `fact_reviews.customer_ref` without hashing at query time. |
| **`dim_date` attributes** | `date`, `day_name`, `week`, `month`, `quarter`, `year` | Added `day_of_week`, `is_weekend`, `month_name` (and named `iso_week` explicitly) | `day_of_week` (1–7) and `month_name` prevent alphabetical sorting bugs in BI charts; `is_weekend` supports weekend vs. weekday demand analysis; `iso_week` removes ambiguity between ISO and US week numbering. |
| **Unknown/sentinel rows (`-1`)** | Not specified | Explicit `-1` row in every dimension | Prevents `fact_sales` and `fact_reviews` from silently dropping rows on unmatched `customer_ref` hashes or missing dimension attributes. |
| **Walk-in null address rule on `dim_customer`** | Not specified | Ignore `NULL` delivery addresses during SCD Type 2 comparison | Walk-in and Store orders always have `NULL` delivery addresses; ignoring `NULL` prevents false address-change history rows when an online customer makes an in-store purchase. |

> **Open item:** `fact_reviews` is currently based on `docs/target_model.md` alone—profile the raw reviews source before locking down its final columns, null handling, and join rates.
### `fact_reviews` Decisions (Closed After Profiling)
* **Columns & types confirmed:** `review_id`, `posted_date_key`, `customer_key`, `fish_key`, `rating`, `likes`, `has_photo` (derived as `photo IS NOT NULL` — 570 `true` / 1,230 `false`), and nullable `sentiment_score` (kept for later enrichment from `text` in Silver).
* **Unmatched & null keys:** Map the **146** reviews with `fish IS NULL` to `dim_fish.fish_key = -1` and the **2** unmatched `customer_ref` hashes (out of 1,800; **99.89%** match rate) to `dim_customer.customer_key = -1`. Never join reviews on `customer_name` (619 distinct names vs. 674 distinct hashes).
* **Deduplication:** Source has 1,800 unique `review_id`s and 0 exact duplicate rows; retain a uniqueness check on `review_id` in Silver (routing any future duplicates to quarantine).
* **`dim_date` bounds confirmed:** `2024-01-01` to `2025-12-31` (731 days) covers both `fish_market_sales.csv` and `customer_reviews.jsonl`.