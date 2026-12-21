# Silver Data Contract: `silver_sales`

This document defines the schema, types, nullability, allowed values, and validation rules for the cleaned `silver_sales` table. Module 6 will implement and test these rules as automated pipeline checks.

## Table-Level Contract

| Property | Specification |
|---|---|
| **Table Name** | `silver_sales` |
| **Source** | `bronze_sales` (loaded from `data/raw/fish_market_sales.csv`, all `VARCHAR`) + reference joins to `fish_catalogue.json`, `price_list.json`, `stores.csv` |
| **Grain** | One row per deduplicated order line item (one fish type per order). Refunds stay in (`is_refund = true`). |
| **Primary Key** | `(order_id, fish_id)` — *verify in Module 6 whether a sale and a refund for the same fish can share one `order_id`; if so, widen PK to `(order_id, fish_id, is_refund)`.* |
| **Deduplication Rule** | Remove exact duplicate rows from `bronze_sales` before validation (expected: 17,005 raw rows minus 101 exact duplicates = **16,904** rows). |
| **Bad-Row Policy** | **Hard failures (`QUARANTINE`)** are routed to `silver_sales_quarantine` with the failing rule ID and reason—never silently dropped or coerced. **Soft discrepancies (`FLAG`)** stay in `silver_sales` with an explicit boolean audit column. |
| **Expected Date Span** | `2024-01-01` through `2025-12-31` (matching `DATA_DICTIONARY.md`). |

---

## Column-Level Schema & Rules

*Severity legend: **QUARANTINE** = move row to `silver_sales_quarantine` | **FIX** = deterministically clean/derive during load | **FLAG** = retain row and populate audit flag | **ALLOW** = valid edge case.*

### 1. Order, Store, Product & Channel Columns

| Column | DuckDB Type | Nullable | Allowed Values / Format | Transformation & Validation Rule | On Failure |
|---|---|---|---|---|---|
| `order_id` | `VARCHAR` | NO | Regex `^FM-[0-9]{6}$` | `upper(trim("Order ID"))`. Must match exact format and be non-empty. | **QUARANTINE** (`BAD_ORDER_ID`) |
| `order_date` | `DATE` | NO | `2024-01-01` to `2025-12-31` | Parse across all 3 observed formats (`YYYY-MM-DD HH:MM`, `DD/MM/YYYY`, `DD Mon YYYY`); keep calendar date. Fail if unparseable or out of range (if ingesting `2026+` later, widen max bound to current load date). | **QUARANTINE** (`BAD_ORDER_DATE`) |
| `order_ts` | `TIMESTAMP` | YES | Timestamp on same calendar date as `order_date` | Populate only when raw `Order Date` includes a time component; keep `NULL` for date-only strings (avoids inventing fake `00:00:00` times). | **FIX** (set `NULL` if date-only) / **QUARANTINE** if time part invalid |
| `store_id` | `VARCHAR` | NO | `S01`, `S02`, `S03` (FK → `stores.csv`) | `trim("Store")` joined to `stores.csv.store_name` (`Archway Shop`, `City Stall`, `Riverside Shop`). | **QUARANTINE** (`UNKNOWN_STORE`) |
| `fish_id` | `VARCHAR` | NO | `F01`–`F10` (FK → `fish_catalogue.json`) | Conform raw `Fish` (trim, collapse spaces, case-fold, fix known typos/aliases) and join to `fish_catalogue.json.name`. | **QUARANTINE** (`UNKNOWN_FISH`) |
| `fish_name` | `VARCHAR` | NO | Canonical `name` from `fish_catalogue.json` (`Tuna`, `Marlin`, `Mackerel`, `Sea Bass`, `Carp`, `Trout`, `Salmon`, `Cod`, `Sardines`, `Haddock`) | Copied from `fish_catalogue.json` after conforming `fish_id` (single vocabulary downstream). | **QUARANTINE** (inherits `UNKNOWN_FISH`) |
| `sales_channel` | `VARCHAR` | NO | `Walk-in`, `Online`, `Phone` | Map case/punctuation variants (e.g., `walk_in`, `WALK-IN`, `store`) to the 3 canonical values. | **QUARANTINE** (`UNKNOWN_CHANNEL`) |
| `payment_method` | `VARCHAR` | NO | `Card`, `Cash`, `Invoice` | Trim and map casing variants to the 3 canonical values from `DATA_DICTIONARY.md`. | **QUARANTINE** (`UNKNOWN_PAYMENT_METHOD`) |

### 2. Customer Identity Columns

| Column | DuckDB Type | Nullable | Allowed Values / Format | Transformation & Validation Rule | On Failure |
|---|---|---|---|---|---|
| `customer_id` | `VARCHAR` | YES | Format `^C-[a-f0-9]{12}$` (or `NULL` only when unresolved) | Built via bridged waterfall: (1) `norm_email`, (2) unique `norm_phone` → `norm_email`, (3) unbridged `norm_phone`, (4) unique `(norm_name, norm_postcode)` → `norm_email` (else `name_pc:` key), (5) `NULL` if all three missing. Hash resolved key as `'C-' \|\| left(sha256(encode(key)), 12)`. | **FLAG** (allow `NULL` on Tier 5; expected: 8 Walk-in rows / 0.05%) |
| `customer_match_tier` | `VARCHAR` | NO | `1_email`, `2_phone_bridged_to_email`, `3_phone_only`, `4_name_postcode`, `5_unresolved` | Audit trail showing which waterfall step resolved `customer_id`. | **QUARANTINE** (`BAD_MATCH_TIER`) |
| `customer_name` | `VARCHAR` | NO | Non-empty string, single spaces | `trim` and collapse internal whitespace (`\s+` to `' '`). Preserve display casing; use `lower(...)` only for matching. | **QUARANTINE** (`MISSING_CUSTOMER_NAME`) |
| `email` | `VARCHAR` | YES | Generic email `^[^@\s]+@[^@\s]+\.[^@\s]+$` (lowercase) | `nullif(lower(trim("Email")), '')`. Expect `@example.com` per `DATA_DICTIONARY.md` (flag non-`example.com` domains as warning, not quarantine). | **QUARANTINE** (`MALFORMED_EMAIL`) if non-null and fails format |
| `email_sha256` | `VARCHAR` | YES | 64-char lowercase hex `^[a-f0-9]{64}$` | `sha256(encode(email))` when `email IS NOT NULL`, else `NULL`. Matches `customer_reviews.jsonl.customer_ref`. | **QUARANTINE** (`BAD_EMAIL_HASH`) |
| `phone` | `VARCHAR` | YES | 11-digit UK format `^0[0-9]{10}$` | Strip non-digits; rewrite leading `0044` (14 digits) or `44` (12 digits) to `0`. Expect `07700900xxx` per `DATA_DICTIONARY.md` (warn if outside prefix). | **QUARANTINE** (`MALFORMED_PHONE`) if non-null and fails 11-digit rule |
| `delivery_address` | `VARCHAR` | YES | Non-empty trimmed string, or `NULL` | `nullif(regexp_replace(trim("Delivery Address"), '\s+', ' ', 'g'), '')`. | **ALLOW** (`NULL` expected on `Walk-in`) |
| `postcode` | `VARCHAR` | YES | Compact UK postcode `^[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2}$` (5–7 chars) | `upper(nullif(regexp_replace("Postcode", '\s+', '', 'g'), ''))`. | **QUARANTINE** (`MALFORMED_POSTCODE`) if non-null and fails regex |

### 3. Quantities, Pricing, Amounts & Lineage Columns

| Column | DuckDB Type | Nullable | Allowed Values / Format | Transformation & Validation Rule | On Failure |
|---|---|---|---|---|---|
| `quantity` | `INTEGER` | NO | Non-zero integer (negative allowed for refunds) | Parse clean integer; reject `0`, decimals, or non-numeric strings. | **QUARANTINE** (`BAD_QUANTITY`) |
| `is_refund` | `BOOLEAN` | NO | `true`, `false` | Derived strictly as `quantity < 0`. | **FIX** (recompute deterministically) |
| `unit_price_gbp` | `DECIMAL(10,2)` | NO | Strictly positive (`0.01` to `500.00` sanity guard; catalogue spans `4.50`–`100.00`) | Strip `£`, commas, and whitespace; cast to `DECIMAL(10,2)`. Retain actual checkout price (do **not** overwrite with `price_list.json`). | **QUARANTINE** (`BAD_UNIT_PRICE`) if null, unparseable, zero, or negative |
| `list_price_gbp` | `DECIMAL(10,2)` | NO | Official price from `price_list.json` (`4.50`–`100.00`) | Lookup by `fish_id` where `order_date BETWEEN valid_from AND COALESCE(valid_to, DATE '9999-12-31')` inclusive. | **QUARANTINE** (`MISSING_PRICE_LIST_MATCH`) |
| `price_matches_list` | `BOOLEAN` | NO | `true`, `false` | `unit_price_gbp = list_price_gbp`. Keeps checkout vs. official price disagreements visible without dropping rows. | **FLAG** (`false` triggers Module 6 audit warning) |
| `discount_pct` | `DECIMAL(5,4)` | NO | `0.0000` to `1.0000` (expected values: `0.0000` or `0.1000`) | Empty/`NULL` becomes `0.0000`; strip `%` and divide by 100 (e.g., `'10%'` → `0.1000`). If decimal already between 0 and 1, keep as fraction. | **QUARANTINE** (`BAD_DISCOUNT`) if outside `0.0000`–`1.0000` |
| `gross_amount_gbp` | `DECIMAL(10,2)` | NO | Non-zero (same sign as `quantity`) | Derived: `ROUND(quantity * unit_price_gbp, 2)`. | **FIX** (recompute deterministically) |
| `discount_amount_gbp` | `DECIMAL(10,2)` | NO | `0.00` or same sign as `quantity` | Derived: `ROUND(gross_amount_gbp * discount_pct, 2)`. | **FIX** (recompute deterministically) |
| `line_total_gbp` | `DECIMAL(10,2)` | NO | Non-zero (same sign as `quantity`) | Derived: `ROUND(gross_amount_gbp - discount_amount_gbp, 2)`. Recalculated from clean inputs so raw 10× scaling bugs cannot propagate into Gold. | **FIX** (recompute deterministically) |
| `raw_line_total_gbp` | `DECIMAL(10,2)` | YES | Parsed numeric from raw `Line Total` | Strip `£`/commas and cast with `TRY_CAST` for audit comparison against `line_total_gbp`. | **FLAG** (`NULL` if raw string unparseable) |
| `raw_line_total_matches` | `BOOLEAN` | NO | `true`, `false` | `true` when `raw_line_total_gbp` is non-null and `ABS(raw_line_total_gbp - line_total_gbp) <= 0.01`. Isolates the raw 10× math error rows for reporting. | **FLAG** (`false` triggers audit warning; row still uses recomputed `line_total_gbp`) |
| `notes` | `VARCHAR` | YES | Trimmed free text (82.42% null in raw) | `nullif(trim("Notes"), '')`. | **ALLOW** |
| `_source_file` | `VARCHAR` | NO | e.g., `fish_market_sales.csv` | Lineage metadata copied from `bronze_sales`. | **QUARANTINE** (pipeline bug if missing) |
| `_bronze_row_hash` | `VARCHAR` | NO | 64-char lowercase hex SHA-256 | Hash of raw row payload from `bronze_sales` for idempotency and traceability. | **QUARANTINE** (pipeline bug if missing) |
| `_silver_loaded_at` | `TIMESTAMP` | NO | UTC timestamp of Silver run | Populated at pipeline execution time. | **QUARANTINE** (pipeline bug if missing) |

---

## Cross-Column & Business Rule Tests

Module 6 should also assert these cross-column and reconciliation rules:

| Rule ID | Assertion | Action on Failure |
|---|---|---|
| `CC_01` | **Discount policy (`DATA_DICTIONARY.md`):** `discount_pct = 0.1000` when `sales_channel = 'Phone'` and `ABS(quantity) >= 10`; `discount_pct = 0.0000` otherwise (refunds keep their line's discount). | **FLAG / WARN** (surface violations before assuming all mismatches are bugs) |
| `CC_02` | **Store opening date:** `order_date >= stores.opened_on` (`S01`: `2019-05-01`, `S02`: `2021-09-15`, `S03`: `2023-03-01`). | **QUARANTINE** (`PRE_OPENING_ORDER`) |
| `CC_03` | **Channel vs. address completeness:** `Walk-in` rows have `delivery_address IS NULL` and `postcode IS NULL`; `Online` and `Phone` rows have both non-null. | **FLAG / WARN** |
| `CC_04` | **Email ↔ hash consistency:** `(email IS NULL) = (email_sha256 IS NULL)`, and when non-null, `email_sha256 = sha256(encode(email))`. | **QUARANTINE** (`HASH_MISMATCH`) |
| `CC_05` | **Customer ID ↔ tier consistency:** `(customer_id IS NULL) = (customer_match_tier = '5_unresolved')`. | **QUARANTINE** (`CUSTOMER_TIER_MISMATCH`) |
| `CC_06` | **Sign & refund consistency:** `is_refund = (quantity < 0)`, and `gross_amount_gbp` and `line_total_gbp` share the same sign as `quantity`. | **QUARANTINE** (`SIGN_MISMATCH`) |
| `CC_07` | **Refund notes check:** Report count of rows where `is_refund = true` vs. `lower(notes) LIKE '%refund%'` (expect high alignment, not necessarily 100%). | **INFO / WARN** |
| `CC_08` | **No unbridged email↔phone collisions:** Every non-null `phone` maps to at most 1 distinct `email` within `silver_sales`, and vice versa (verifies Tier 2 bridge safety on future loads). | **FAIL BUILD** (re-evaluate identity bridge if violated) |
| `CC_09` | **Exact reconciliation:** `COUNT(bronze_sales) = exact_duplicates_removed + COUNT(silver_sales) + COUNT(silver_sales_quarantine)`. No row vanishes silently. | **FAIL BUILD** |

---

## Quarantine Table Companion: `silver_sales_quarantine`

Keep rejected rows intact so failures can be inspected and replayed without re-reading raw files:

| Column | DuckDB Type | Notes |
|---|---|---|
| `_bronze_row_hash` | `VARCHAR` | Links back to `bronze_sales` |
| `_source_file` | `VARCHAR` | Source filename |
| `raw_payload` | `JSON` (or raw `VARCHAR` columns) | Exact unmodified row as received |
| `failed_rule_ids` | `VARCHAR[]` | Array of all failed rule codes (e.g., `['BAD_ORDER_DATE', 'UNKNOWN_FISH']`) |
| `quarantine_reason` | `VARCHAR` | Human-readable summary of failures |
| `_quarantined_at` | `TIMESTAMP` | UTC timestamp when rejected |

---

## Implementation Note on Pre-Silver Auditing

Because `bronze_sales` has `17,005` rows and `101` exact duplicates, your first Module 6 test run should log the row counts for the **three `FLAG` checks** (`price_matches_list = false`, `raw_line_total_matches = false`, and `CC_01` discount violations). Once you confirm whether those are genuine upstream data-entry bugs (keep & flag) or systematic issues requiring a rule change, lock those thresholds as regression checks in your test suite.