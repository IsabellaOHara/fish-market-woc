# Data Profiling: `fish_market_sales.csv`

## Dataset Overview
* **Source:** `data/raw/fish_market_sales.csv`
* **Total Rows:** 17,005
* **Total Columns:** 16
* **Profiling Tool:** DuckDB (`all_varchar = true`)

---

## Column Summary

Exact distinct and null counts across all 17,005 rows:

| Column Name | Row Count | Exact Distinct | Exact Nulls | Null % |
|---|---:|---:|---:|---:|
| `Order ID` | 17,005 | 9,631 | 0 | 0.00% |
| `Order Date` | 17,005 | 9,182 | 0 | 0.00% |
| `Customer Name` | 17,005 | 1,103 | 0 | 0.00% |
| `Email` | 17,005 | 899 | 507 | 2.98% |
| `Phone` | 17,005 | 1,350 | 343 | 2.02% |
| `Delivery Address` | 17,005 | 772 | 9,358 | 55.03% |
| `Postcode` | 17,005 | 1,446 | 9,358 | 55.03% |
| `Fish` | 17,005 | 47 | 0 | 0.00% |
| `Quantity` | 17,005 | 28 | 0 | 0.00% |
| `Unit Price` | 17,005 | 36 | 0 | 0.00% |
| `Discount` | 17,005 | 1 | 15,892 | 93.45% |
| `Line Total` | 17,005 | 292 | 0 | 0.00% |
| `Sales Channel` | 17,005 | 11 | 0 | 0.00% |
| `Store` | 17,005 | 3 | 0 | 0.00% |
| `Payment Method` | 17,005 | 3 | 0 | 0.00% |
| `Notes` | 17,005 | 6 | 14,016 | 82.42% |

---

## Data Quality Issues

### 1. Inconsistent `Fish` Names, Casing, and Typos
There are **47 distinct values** for what appears to be 10 fish species. Issues include mixed casing, misspellings, singular/plural mismatches, and spacing:
* **Casing:** `Mackerel` / `MACKEREL`, `Cod` / `cod`, `Tuna` / `TUNA`, `Salmon` / `salmon` / `SALMON`
* **Typos:** `Makerel` (32), `Samon` (45), `Hadock` (19)
* **Spacing / Pluralisation:** `Sea Bass` vs `Seabass` (32); `Sardines` vs `Sardine` (20)

### 2. Inconsistent `Sales Channel` Categories
There are **11 distinct values** representing 3 logical channels:
* **Walk-in:** `Walk-in` (8,636), `walk in` (247), `Store` (241), `WALK-IN` (234)
* **Online:** `Online` (5,385), `online` (180), `Website` (145), `web` (142)
* **Phone:** `Phone` (1,645), `phone order` (81), `Telephone` (69)

### 3. Leading Whitespace in Text Columns
Multiple text fields contain leading spaces that break grouping and joins:
* `Customer Name` (e.g., `'  Adam Hughes'`)
* `Fish` (e.g., `' Mackerel'` (52), `' Cod'` (44), `' Salmon'` (39), `' Carp'` (14))

### 4. Inconsistent `Order Date` Formats
`Order Date` mixes multiple date/timestamp formats in the same column (e.g., `'2024-01-01 17:30'` and `'01/01/2024'` and `'20 Dec 2024'`), preventing direct date casting.

### 5. Currency Symbols in `Unit Price`
`Unit Price` mixes plain numeric strings (e.g., `'10.00'`) with currency-prefixed strings (e.g., `'£8.00'`, `'£12.00'`, `'£18.00'`), causing `TRY_CAST(... AS DOUBLE)` to fail.

### 6. `Line Total` Calculation Errors (10x Scaling Bug)
For multiple rows with no discount (`Discount IS NULL`), `Line Total` does not equal `Quantity × Unit Price`—it is off by an exact factor of 10:
* `FM-000100`: `5 × 8.00` recorded as `400.00` (expected `40.00`)
* `FM-000373`: `1 × 4.50` recorded as `45.00` (expected `4.50`)
* `FM-001057`: `3 × 14.00` recorded as `420.00` (expected `42.00`)

### 7. Negative `Quantity` and `Line Total` Values
`Quantity` contains negative values (min `-1`) and `Line Total` contains negative values (min `-10.00`). Needs verification on whether these represent refunds/returns or data entry errors.

### 8. `Discount` Stored as Percentage Strings with High Null Rate
`Discount` only has 1 non-null value (`'10%'`) and 15,892 nulls (93.45%). Should be standardized to a numeric rate (e.g., `0.10` and `0.00`).

### 9. Missing Customer Contact Information
* `Email`: 507 nulls (2.98%)
* `Phone`: 343 nulls (2.02%)

### 10. Exact Duplicate Rows (101 Rows)
While repeated `Order ID`s are largely legitimate multi-item orders (9,631 distinct orders across 17,005 rows), the dataset contains 101 exact duplicate rows (`17,005` total rows vs. `16,904` distinct rows).
* Example (`FM-001703`): Contains 4 distinct fish items (Salmon, Haddock, Trout, Cod), but the Haddock line (`1 × 9.50 = 9.50`) is duplicated identically.
* Note: Even within this single order, `Order Date` mixes formats (`2024-05-25 11:31` vs. `25/05/2024`), reinforcing Issue #4.

---

## Verified / Expected Patterns
* **`Delivery Address` & `Postcode` Nulls (9,358 rows / 55.03%):** Confirmed as expected behavior. All 9,358 nulls belong to Walk-in/Store channels (`8,636 + 247 + 241 + 234 = 9,358`), while Online and Phone orders have 0 missing addresses.
* **Numeric Cast Check:** `Quantity` and `Line Total` have 0 non-numeric values (all rows cast cleanly to `DOUBLE`).

---

## Business Entities & Modelling Notes

### Identified Entities

| Entity | Natural Key | Attributes | Source |
|---|---|---|---|
| **Store** | `store_id` (`S01`–`S03`) *(alternate key: `store_name`)* | `store_id`, `store_name`, `area`, `postcode_district`, `opened_on` | `stores.csv` *(joined to `fish_market_sales.csv` on `Store = store_name`)* |
| **Fish (Product)** | `fish_id` (`F01`–`F10`) *(alternate key: `name`)* | `fish_id`, `name`, `category`, `origin`, `unit`, `msc_certified` | `fish_catalogue.json` *(joined to `fish_market_sales.csv` on standardized `Fish = name`)* |
| **Fish Price (Price History)** | Composite: `(fish_id, valid_from)` | `fish_id` (FK → Fish), `price_gbp`, `valid_from`, `valid_to` | `price_list.json` |
| **Customer** | *None reliable* (`Email` has 2.98% nulls, `Phone` has 2.02% nulls, `Customer Name` is not unique — requires a surrogate key) | `customer_name`, `email`, `phone`, `delivery_address`, `postcode` | `fish_market_sales.csv` |
| **Order** | `order_id` (`FM-000001`, etc.) | `order_id`, `order_date`, `sales_channel`, `payment_method`, `notes`, `customer_id` (FK → Customer), `store_id` (FK → Store) | `fish_market_sales.csv` |
| **Order Line** | Composite: `(order_id, fish_id)` *(after deduplicating the 101 exact duplicate rows; use a surrogate `order_line_id` if the same fish can legitimately appear twice on one order)* | `order_id` (FK → Order), `fish_id` (FK → Fish), `quantity`, `unit_price` *(price at time of sale)*, `discount`, `line_total` | `fish_market_sales.csv` |

### Key Modelling Decisions
* **Optional Lookup Entities:** `Sales Channel` (`Walk-in`, `Online`, `Phone`) and `Payment Method` (3 values) can either remain constrained attributes/enums on `Order` or be broken out into small lookup tables.
* **Redundant Columns to Drop:** `fish` in `price_list.json` is redundant once linked to `Fish` via `fish_id`.
* **Preserving Historical Transaction Prices:** Even though `Fish Price` tracks historical pricing (`valid_from` / `valid_to`), keeping `unit_price` on `Order Line` preserves the exact price charged at the time of sale and allows cross-validation against `price_list.json` using `order_date BETWEEN valid_from AND valid_to`.
* Model can be found in schema.md

### RAW-SCHEMA Decisions
Why This Satisfies 3NF
* 1NF (Atomic values, no repeating groups): Multi-item orders are split into ORDERS (header) and ORDER_LINE (items), and each column holds a single typed value (no £ signs, % strings, or mixed date formats).
* 2NF (No partial dependencies): Attributes that depend only on the fish (category, origin, unit, msc_certified), store (area, postcode_district, opened_on), or customer (email, phone, delivery_address, postcode) are moved out of ORDER_LINE into their own tables.
* 3NF (No transitive or derived dependencies):
    * line_total is omitted from ORDER_LINE because it is derived from quantity * unit_price * (1 - discount_pct)—storing it in the raw spreadsheet is what allowed the 10x calculation bug to happen.
    * unit_price stays on ORDER_LINE to record the exact price charged at checkout, while FISH_PRICE manages the official price schedule over time.
    * ORDERS is named plural to avoid clashing with the SQL ORDER keyword.

## Data Profiling: `customer_reviews.jsonl`

### Dataset Overview
* **Source:** `data/raw/customer_reviews.jsonl` (newline-delimited JSON)
* **Total Rows:** 1,800 (1,800 unique `review_id`s, 0 exact duplicates)
* **Total Fields:** 10 (including nested `photo` struct)
* **Date Range:** `2024-01-01 08:15:00` to `2025-12-31 19:25:00` (1,798 distinct timestamps)

### Field Summary

| Field | DuckDB Type | Non-Null / Nulls | Key Findings |
|---|---|---|---|
| `review_id` | `VARCHAR` | 1,800 / 0 (0.00%) | 1,800 exact distinct — clean primary key |
| `posted_at` | `TIMESTAMP` | 1,800 / 0 (0.00%) | 1,798 distinct timestamps; 2024-01-01 to 2025-12-31 |
| `customer_name` | `VARCHAR` | 1,800 / 0 (0.00%) | 619 exact distinct (namesakes exist vs. 674 `customer_ref`s) |
| `customer_ref` | `VARCHAR` | 1,800 / 0 (0.00%) | 674 exact distinct; **1,798 / 1,800 (99.89%)** match sales email SHA-256 hashes |
| `fish` | `VARCHAR` | 1,654 / 146 (8.11%) | 10 distinct values; 100% of non-null rows match `fish_catalogue.json` verbatim |
| `rating` | `BIGINT` | 1,800 / 0 (0.00%) | Valid 1–5 scale: 1 (`6`), 2 (`115`), 3 (`505`), 4 (`721`), 5 (`453`) |
| `title` | `VARCHAR` | 1,800 / 0 (0.00%) | 11 clean distinct strings, no typos or casing issues |
| `text` | `VARCHAR` | 1,800 / 0 (0.00%) | Free-text body (retained in Silver for optional sentiment scoring) |
| `likes` | `BIGINT` | 1,800 / 0 (0.00%) | Range `0`–`334`, 0 negative values |
| `photo` | `STRUCT` | 570 / 1,230 (68.33%) | `file`, `tags[]`, `width`, `height`; 0 missing files, 0 invalid dimensions |

### Verified Patterns & Minor Findings
* **No dirty values or duplicates:** Unlike `fish_market_sales.csv`, there are 0 duplicate rows, 0 malformed fish names, 0 negative likes, and 0 corrupt photo structs.
* **Null `fish` (146 rows / 8.11%):** Expected general reviews where the customer did not pick a specific fish. Map to `dim_fish.fish_key = -1` (Unknown) in Gold.
* **Unmatched `customer_ref` (2 rows / 0.11%):** Does not match any hashed non-null email in `fish_market_sales.csv` (likely customers whose sales email is `NULL` or absent from the sales export). Map to `dim_customer.customer_key = -1` (Unknown) in Gold.

## Customer Identity Resolution

### Normalisation Rules
* **`norm_email`:** `trim` → `lower` → empty string to `NULL` (0 malformed emails).
* **`norm_phone`:** strip non-digits; convert UK prefixes `0044` (14 digits) or `44` (12 digits) to leading `0` (0 non-11-digit phones).
* **`norm_name`:** `trim` → collapse repeated whitespace → `lower`.
* **`norm_postcode`:** strip all whitespace → `upper`.

### Impact of Normalisation (16,904 Deduplicated Rows)

| Field | Raw Distinct | Normalised Distinct | Variants Removed |
|---|---:|---:|---:|
| `Email` | 899 | 899 | 0 |
| `Phone` | 1,350 | 899 | 451 |
| `Customer Name` | 1,103 | 815 | 288 |
| `Postcode` | 1,446 | 901 | 545 |
| `Delivery Address` | — | 772 | — |

> **Address collision note:** `norm_postcodes` (901) exceeds `clean_addresses` (772) because the same street line is reused across multiple London postcode districts (e.g., `67 Oyster Court, London` appears with `E143DF`, `EC32YY`, `EC39AB`, and `N51UN`). Street address must always be paired with postcode.

### Proposed `customer_id` Waterfall Rule
1. **`norm_email`**, if present.
2. **Phone-to-email bridge:** if `norm_email` is `NULL` and `norm_phone` maps uniquely to exactly 1 `norm_email`, inherit that email.
3. **Unbridged `norm_phone`**, if present (0 rows in current data).
4. **Name + postcode bridge:** if email and phone are `NULL`, and `(norm_name, norm_postcode)` maps uniquely to exactly 1 `norm_email`, inherit that email (otherwise keep as a composite `name|postcode` ID).
5. **Unknown (`dim_customer.customer_key = -1`)** when email, phone, and postcode are all `NULL` (never match on name alone).

### Results & Ambiguous Rows

A naive row-by-row `COALESCE` rule produces **1,234** customers (splitting 330 existing customers when email is blank). Applying the bridged waterfall resolves **899 distinct customers** with zero email↔phone or `(name, postcode)` collisions:

| Resolution Tier | Rows | % of Rows | Distinct IDs | Handling |
|---|---:|---:|---:|---|
| 1. Direct `norm_email` | 16,398 | 97.01% | 899 | Resolved |
| 2. Bridged via `norm_phone` | 493 | 2.92% | (330 of 899) | Resolved |
| 3. Unbridged `norm_phone` | 0 | 0.00% | 0 | — |
| 4. Bridged via `(norm_name, norm_postcode)` | 5 | 0.03% | (5 of 899) | Resolved (`FM-002317`, `FM-007797`, `FM-003368`, `FM-004523`, `FM-007411`) |
| 5. Unresolved (Walk-in, no email/phone/postcode) | 8 | 0.05% | 0 (`-1`) | Map to Unknown sentinel (`-1`) |

* **Namesakes verified:** At least **84** customers share a name (`899` emails vs. `815` distinct `norm_name`s). Four names are shared by 3 distinct customers each (`ben brown`, `lucas ali`, `nadia lewis`, `noah williams`).
* **Ambiguous rows (8 Walk-in rows / 0.05%):**
  * **Hard collision (1 row):** `FM-001809` (`Mohammed Wilson`) matches **2** email-anchored customers (`mohammed.wilson234@example.com`, `mohammed.wilson689@example.com`).
  * **Unsafe single-name matches (7 rows):** `FM-005212` (`Freya Davies`), `FM-002667` (`Hannah Wilson`), `FM-001600` (`Ivy Brown`), `FM-000040` (`Ivy Evans`), `FM-004207` (`Nadia Ahmed`), `FM-004678` (`Priya Hughes`), and `FM-002664` (`Rosa Baker`) each happen to match 1 email-anchored customer by name, but are routed to `customer_key = -1` (Unknown) rather than risking false merges on future namesakes.

## Dimension History & Slowly Changing Dimensions (SCD)

Only **`dim_customer`** and **`dim_fish`** require historical tracking (**SCD Type 2**). The remaining dimensions do not carry meaningful historical state in this dataset and remain Type 0 or Type 1.

### SCD Decision Matrix

| Dimension | Attribute(s) | SCD Type | Rationale |
|---|---|---|---|
| **`dim_customer`** | `delivery_address`, `postcode` | **Type 2** | `DATA_DICTIONARY.md` specifies these as the address *at the time of the order*. Overwriting them (Type 1) would reassign past orders to a customer's new neighbourhood and distort regional or delivery analysis. |
| **`dim_customer`** | `name`, `email`, `phone` *(typos/normalisation)* | **Type 1** | Standardising whitespace/casing or fixing a misspelled name should not split a customer's history into separate versions. |
| **`dim_fish`** | `list_price_gbp` | **Type 2** | `price_list.json` contains **19 historical rows across 10 fish** (7 species changed once, Salmon changed twice, Tuna and Marlin stayed at £100). Overwriting prices (Type 1) would break historical comparisons between checkout `unit_price_gbp` and the official list price on that date. |
| **`dim_fish`** | `name`, `category`, `origin`, `unit`, `msc_certified` | **Type 1** *(Type 2 if `msc_certified` ever changes)* | Static reference metadata from `fish_catalogue.json`; fix typos in place. If sustainability certification ever changes in future, switch `msc_certified` to Type 2 so historical MSC revenue share stays accurate. |
| **`dim_store`** | `store_name`, `area`, `postcode_district`, `opened_on` | **Type 1** | 3 fixed stores (`S01`–`S03`) with no history file; minor renames or corrections overwrite in place. |
| **`dim_channel`** | `channel` | **Type 1** | Small conformed enum (`Walk-in`, `Online`, `Phone`). |
| **`dim_payment_method`** | `payment_method` | **Type 1** | Small conformed enum (`Card`, `Cash`, `Invoice`). |
| **`dim_date`** | All calendar columns | **Type 0 (Static)** | Calendar attributes for `2024-01-01` to `2025-12-31` (731 days, including leap day in 2024) never change. |

### Key Edge Cases for SCD Type 2

* **`dim_customer` — ignore `NULL` addresses:** Walk-in orders always have `NULL` for `delivery_address` and `postcode`. Do not trigger a new Type 2 row when an online customer makes an in-store purchase, or you will generate spurious "moved to `NULL`" history rows.
* **`dim_customer` — prevent `fact_reviews` fan-out:** Because a customer can have multiple `customer_key` rows sharing the same `email_sha256`, `fact_reviews` must join on date (`posted_at::DATE BETWEEN valid_from AND COALESCE(valid_to, DATE '9999-12-31')`) or explicitly filter to `is_current = true`. Joining on `email_sha256` alone duplicates reviews for customers who moved.
* **`dim_fish` — keep `fact_sales.unit_price_gbp` alongside `list_price_gbp`:** `fact_sales.unit_price_gbp` records what the till *actually charged*, while `dim_fish.list_price_gbp` records what `price_list.json` *said it should cost* on that date. Keeping both enables price-discrepancy auditing.

### Example: Carp (`F05`) Price Change on 6 July 2024 in `dim_fish`

Using the dates and prices from `price_list.json` (`fish_key` integers below are **illustrative** surrogate keys; `category`, `origin`, `unit`, and `msc_certified` from `fish_catalogue.json` are copied identically onto both rows):

**Before the price change (as of `2024-07-05`):**

| `fish_key` | `fish_id` | `name` | `list_price_gbp` | `valid_from` | `valid_to` | `is_current` |
|---:|---|---|---:|---|---|---|
| `5` | `F05` | `Carp` | `35.00` | `2024-01-01` | `NULL` | `true` |

**After the price change (from `2024-07-06` onward — both rows retained):**

| `fish_key` | `fish_id` | `name` | `list_price_gbp` | `valid_from` | `valid_to` | `is_current` |
|---:|---|---|---:|---|---|---|
| `5` | `F05` | `Carp` | `35.00` | `2024-01-01` | `2024-07-05` | `false` |
| `11` | `F05` | `Carp` | `15.00` | `2024-07-06` | `NULL` | `true` |

**How the update works:**
1. **Expire the old row (`fish_key = 5`):** Set `valid_to = '2024-07-05'` (inclusive, per `DATA_DICTIONARY.md`) and `is_current = false`. Its surrogate key remains unchanged so historical sales stay tied to £35.00.
2. **Insert the new row (`fish_key = 11`):** Assign a new surrogate key with the same natural key `F05`, `list_price_gbp = 15.00`, `valid_from = '2024-07-06'`, `valid_to = NULL`, and `is_current = true`.
3. **No gaps or overlaps:** `2024-07-05` closes the day before `2024-07-06` opens.

**Joining `fact_sales` across the boundary:**
Join on `fish_id` and `order_date BETWEEN valid_from AND COALESCE(valid_to, DATE '9999-12-31')`:
* A Carp order on **`2024-07-05`** resolves to **`fish_key = 5`** (`list_price_gbp = 35.00`).
* A Carp order on **`2024-07-06`** resolves to **`fish_key = 11`** (`list_price_gbp = 15.00`).
* When aggregating total Carp revenue across the full year in BI, group by **`fish_id` or `name`** (not `fish_key`), otherwise Carp splits into two rows (and Salmon `F07` into three).

> **Open check:** Audit which of the 899 resolved customers actually changed `delivery_address` or `postcode` over time in `fish_market_sales.csv` before building `dim_customer`.

# old notes ignore below here ----------------------------------------------------------

┌──────────────────┬─────────────┬───────────────────────┬───┬───────┬─────────────────┐
│   column_name    │ column_type │          min          │ … │ count │ null_percentage │
│     varchar      │   varchar   │        varchar        │ … │ int64 │  decimal(9,2)   │
├──────────────────┼─────────────┼───────────────────────┼───┼───────┼─────────────────┤
│ Order ID         │ VARCHAR     │ FM-000001             │ … │ 17005 │            0.00 │
│ Order Date       │ VARCHAR     │ 01/01/2024            │ … │ 17005 │            0.00 │
│ Customer Name    │ VARCHAR     │   Adam Hughes         │ … │ 17005 │            0.00 │
│ Email            │ VARCHAR     │ adam.ahmed226@exampl… │ … │ 17005 │            2.98 │
│ Phone            │ VARCHAR     │ 07700 900000          │ … │ 17005 │            2.02 │
│ Delivery Address │ VARCHAR     │ 1 Lighthouse Road, L… │ … │ 17005 │           55.03 │
│ Postcode         │ VARCHAR     │ E1 1NZ                │ … │ 17005 │           55.03 │
│ Fish             │ VARCHAR     │  Carp                 │ … │ 17005 │            0.00 │
│ Quantity         │ VARCHAR     │ -1                    │ … │ 17005 │            0.00 │
│ Unit Price       │ VARCHAR     │ 10.00                 │ … │ 17005 │            0.00 │
│ Discount         │ VARCHAR     │ 10%                   │ … │ 17005 │           93.45 │
│ Line Total       │ VARCHAR     │ -10.00                │ … │ 17005 │            0.00 │
│ Sales Channel    │ VARCHAR     │ Online                │ … │ 17005 │            0.00 │
│ Store            │ VARCHAR     │ Archway Shop          │ … │ 17005 │            0.00 │
│ Payment Method   │ VARCHAR     │ Card                  │ … │ 17005 │            0.00 │
│ Notes            │ VARCHAR     │ Call on arrival       │ … │ 17005 │           82.42 │

memory D SELECT "Fish", count(*) FROM raw GROUP BY ALL ORDER BY 2 DESC;
┌───────────┬──────────────┐
│   Fish    │ count_star() │
│  varchar  │    int64     │
├───────────┼──────────────┤
│ Mackerel  │         2479 │
│ Salmon    │         2430 │
│ Cod       │         2291 │
│ Sea Bass  │         1764 │
│ Trout     │         1632 │
│ Haddock   │         1430 │
│ Tuna      │         1392 │
│ Sardines  │         1246 │
│ Carp      │          897 │
│ Marlin    │          435 │
│ cod       │           69 │
│ MACKEREL  │           55 │
│  Mackerel │           52 │
│ Samon     │           45 │
│ salmon    │           44 │
│  Cod      │           44 │
│  Salmon   │           39 │
│ SALMON    │           34 │
│ Seabass   │           32 │
│ Makerel   │           32 │
│   ·       │            · │
│   ·       │            · │
│   ·       │            · │
│ trout     │           25 │
│ SEA BASS  │           25 │
│ TROUT     │           24 │
│  Sea Bass │           24 │
│ SARDINES  │           24 │
│ Trout     │           23 │
│ sardines  │           21 │
│ Sardine   │           20 │
│ haddock   │           20 │
│ Hadock    │           19 │
│ HADDOCK   │           19 │
│  Haddock  │           18 │
│ marlin    │           17 │
│  Tuna     │           17 │
│ TUNA      │           16 │
│  Sardines │           15 │
│  Carp     │           14 │
│ CARP      │           10 │
│ MARLIN    │            9 │
│  Marlin   │            5 │
└───────────┴──────────────┘
  47 rows        2 columns
  (40 shown)        

  A lot of issues with Mackerel spelling  

SELECT    column_name,    count AS row_count,    approx_unique AS distinct_values,    ROUND(count * null_percentage / 100)::BIGINT AS null_count,    null_percentage FROM (SUMMARIZE raw);      

┌──────────────────┬───────────┬─────────────────┬────────────┬─────────────────┐
│   column_name    │ row_count │ distinct_values │ null_count │ null_percentage │
│     varchar      │   int64   │      int64      │   int64    │  decimal(9,2)   │
├──────────────────┼───────────┼─────────────────┼────────────┼─────────────────┤
│ Order ID         │     17005 │            9280 │          0 │            0.00 │
│ Order Date       │     17005 │            9720 │          0 │            0.00 │
│ Customer Name    │     17005 │            1102 │          0 │            0.00 │
│ Email            │     17005 │             876 │        507 │            2.98 │
│ Phone            │     17005 │            1387 │        344 │            2.02 │
│ Delivery Address │     17005 │             784 │       9358 │           55.03 │
│ Postcode         │     17005 │            1382 │       9358 │           55.03 │
│ Fish             │     17005 │              48 │          0 │            0.00 │
│ Quantity         │     17005 │              28 │          0 │            0.00 │
│ Unit Price       │     17005 │              37 │          0 │            0.00 │
│ Discount         │     17005 │               1 │      15891 │           93.45 │
│ Line Total       │     17005 │             283 │          0 │            0.00 │
│ Sales Channel    │     17005 │              11 │          0 │            0.00 │
│ Store            │     17005 │               3 │          0 │            0.00 │
│ Payment Method   │     17005 │               3 │          0 │            0.00 │
│ Notes            │     17005 │               6 │      14016 │           82.42 │
└──────────────────┴───────────┴─────────────────┴────────────┴─────────────────┘
  16 rows                                                             5 columns

few more data quality issues noted:

1. inconsistent date formats in Order Date e.g. '2024-01-01 17:30' and '01/01/2024'
2. NULLS in email column
3. in concsistent fish names for same fish e.g. Tuna & TUNA
4. Customer Name (  Adam Hughes) and Fish ( Carp) have leading spaces.
5. Quantity has -1 and Line Total has -10.00 (likely returns/refunds or data entry errors).
6. Discount uses percentage strings (10%).
7. Duplicate order Ids


memory D SELECT    column_name,    (SELECT COUNT(*) FROM raw) AS row_count,    COUNT(DISTINCT val) AS exact_distinct,    (SELECT COUNT(*) FROM raw) - COUNT(val) AS exact_nulls FROM (    UNPIVOT raw ON COLUMNS(*) INTO NAME column_name VALUE val) GROUP BY column_name ORDER BY column_name;
┌──────────────────┬───────────┬────────────────┬─────────────┐
│   column_name    │ row_count │ exact_distinct │ exact_nulls │
│     varchar      │   int64   │     int64      │    int64    │
├──────────────────┼───────────┼────────────────┼─────────────┤
│ Customer Name    │     17005 │           1103 │           0 │
│ Delivery Address │     17005 │            772 │        9358 │
│ Discount         │     17005 │              1 │       15892 │
│ Email            │     17005 │            899 │         507 │
│ Fish             │     17005 │             47 │           0 │
│ Line Total       │     17005 │            292 │           0 │
│ Notes            │     17005 │              6 │       14016 │
│ Order Date       │     17005 │           9182 │           0 │
│ Order ID         │     17005 │           9631 │           0 │
│ Payment Method   │     17005 │              3 │           0 │
│ Phone            │     17005 │           1350 │         343 │
│ Postcode         │     17005 │           1446 │        9358 │
│ Quantity         │     17005 │             28 │           0 │
│ Sales Channel    │     17005 │             11 │           0 │
│ Store            │     17005 │              3 │           0 │
│ Unit Price       │     17005 │             36 │           0 │
└──────────────────┴───────────┴────────────────┴─────────────┘
  16 rows                                           4 columns


memory D SELECT "Order ID", COUNT(*) AS cnt FROM raw GROUP BY "Order ID"HAVING cnt > 1ORDER BY cnt DESC LIMIT 10;
┌───────────┬───────┐
│ Order ID  │  cnt  │
│  varchar  │ int64 │
├───────────┼───────┤
│ FM-001703 │     5 │
│ FM-001675 │     5 │
│ FM-007477 │     5 │
│ FM-004383 │     5 │
│ FM-003446 │     5 │
│ FM-008954 │     5 │
│ FM-002149 │     5 │
│ FM-002778 │     5 │
│ FM-003590 │     5 │
│ FM-003320 │     4 │
└───────────┴───────┘

duplicate orderids

memory D SELECT "Sales Channel", COUNT(*) FROM raw GROUP BY ALL ORDER BY 2 DESC;
┌───────────────┬──────────────┐
│ Sales Channel │ count_star() │
│    varchar    │    int64     │
├───────────────┼──────────────┤
│ Walk-in       │         8636 │
│ Online        │         5385 │
│ Phone         │         1645 │
│ walk in       │          247 │
│ Store         │          241 │
│ WALK-IN       │          234 │
│ online        │          180 │
│ Website       │          145 │
│ web           │          142 │
│ phone order   │           81 │
│ Telephone     │           69 │
└───────────────┴──────────────┘
  11 rows            2 columns

sales channels inconsistent

memory D SELECT    "Sales Channel",    COUNT(*) AS total_rows,    COUNT(*) - COUNT("Delivery Address") AS missing_address FROM raw GROUP BY "Sales Channel";
┌───────────────┬────────────┬─────────────────┐
│ Sales Channel │ total_rows │ missing_address │
│    varchar    │   int64    │      int64      │
├───────────────┼────────────┼─────────────────┤
│ Walk-in       │       8636 │            8636 │
│ Website       │        145 │               0 │
│ Online        │       5385 │               0 │
│ walk in       │        247 │             247 │
│ phone order   │         81 │               0 │
│ Phone         │       1645 │               0 │
│ Store         │        241 │             241 │
│ Telephone     │         69 │               0 │
│ web           │        142 │               0 │
│ online        │        180 │               0 │
│ WALK-IN       │        234 │             234 │
└───────────────┴────────────┴─────────────────┘
  11 rows                            3 columns

  memory D SELECT "Unit Price" FROM raw WHERE TRY_CAST("Unit Price" AS DOUBLE) IS NULL LIMIT 10;
┌────────────┐
│ Unit Price │
│  varchar   │
├────────────┤
│ £8.00      │
│ £8.00      │
│ £8.00      │
│ £8.00      │
│ £18.00     │
│ £12.00     │
│ £12.00     │
│ £12.00     │
│ £9.50      │
│ £9.50      │
└────────────┘

memory D SELECT "Quantity" FROM raw WHERE TRY_CAST("Quantity" AS DOUBLE) IS NULL LIMIT 10;
┌──────────┐
│ Quantity │
│ varchar  │
└──────────┘
   0 rows 

memory D SELECT "Line Total" FROM raw WHERE TRY_CAST("Line Total" AS DOUBLE) IS NULL LIMIT 10;
┌────────────┐
│ Line Total │
│  varchar   │
└────────────┘
    0 rows  

memory D SELECT "Order ID", "Quantity", "Unit Price", "Line Total"FROM raw WHERE "Discount" IS NULL  AND ABS(TRY_CAST("Quantity" AS DOUBLE) * TRY_CAST("Unit Price" AS DOUBLE) - TRY_CAST("Line Total" AS DOUBLE)) > 0.01 LIMIT 10;
┌───────────┬──────────┬────────────┬────────────┐
│ Order ID  │ Quantity │ Unit Price │ Line Total │
│  varchar  │ varchar  │  varchar   │  varchar   │
├───────────┼──────────┼────────────┼────────────┤
│ FM-000100 │ 5        │ 8.00       │ 400.00     │
│ FM-000268 │ 2        │ 8.00       │ 160.00     │
│ FM-000373 │ 1        │ 4.50       │ 45.00      │
│ FM-001057 │ 3        │ 14.00      │ 420.00     │
│ FM-001104 │ 1        │ 8.00       │ 80.00      │
│ FM-001120 │ 1        │ 8.00       │ 80.00      │
│ FM-001185 │ 2        │ 14.00      │ 280.00     │
│ FM-001238 │ 2        │ 4.50       │ 90.00      │
│ FM-001254 │ 1        │ 8.00       │ 80.00      │
│ FM-001320 │ 3        │ 9.50       │ 285.00     │
└───────────┴──────────┴────────────┴────────────┘
  10 rows                              4 columns