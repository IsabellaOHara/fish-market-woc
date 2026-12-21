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
`Order Date` mixes multiple date/timestamp formats in the same column (e.g., `'2024-01-01 17:30'` and `'01/01/2024'`), preventing direct date casting.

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

### SCHEMA Decisions
Why This Satisfies 3NF
* 1NF (Atomic values, no repeating groups): Multi-item orders are split into ORDERS (header) and ORDER_LINE (items), and each column holds a single typed value (no £ signs, % strings, or mixed date formats).
* 2NF (No partial dependencies): Attributes that depend only on the fish (category, origin, unit, msc_certified), store (area, postcode_district, opened_on), or customer (email, phone, delivery_address, postcode) are moved out of ORDER_LINE into their own tables.
* 3NF (No transitive or derived dependencies):
    * line_total is omitted from ORDER_LINE because it is derived from quantity * unit_price * (1 - discount_pct)—storing it in the raw spreadsheet is what allowed the 10x calculation bug to happen.
    * unit_price stays on ORDER_LINE to record the exact price charged at checkout, while FISH_PRICE manages the official price schedule over time.
    * ORDERS is named plural to avoid clashing with the SQL ORDER keyword.

### old notes ignore below here ----------------------------------------------------------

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