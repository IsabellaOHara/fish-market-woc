### 000 Template
- Date
- Options:
- Decision:
- Why:
- Consequences:

### 001 Platform
- Date: 21/12/2026
- Options: Azure, AWS, Local
- Decision: Azure
- Why: I work on HMCTS and that's the platform they use so I want to get more familiar with it
- Consequences: must use azure stack from now on 

### 002 SCDs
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

### 003 Bronze Layer Design & Decision Record

## Purpose
Land every file and API source in Bronze unchanged, with full traceability (source name, checksum, batch ID, ingestion timestamp), reliable retry/watermark handling, and idempotent re-runs so downstream layers never need to re-read source systems.

## Directory Layout (`lake/bronze/`)

Stored under `lake/` because `.gitignore` excludes `lake/` from version control while keeping documentation and scripts in Git.

```text
lake/bronze/
├── files/
│   ├── fish_market_sales/
│   │   └── ingest_date=YYYY-MM-DD/
│   │       └── <batch_id>/
│   │           ├── fish_market_sales.csv          # exact unmodified copy
│   │           └── fish_market_sales.meta.json    # sidecar load metadata
│   ├── stores/
│   │   └── ingest_date=YYYY-MM-DD/<batch_id>/
│   ├── fish_catalogue/
│   │   └── ingest_date=YYYY-MM-DD/<batch_id>/
│   └── price_list/
│       └── ingest_date=YYYY-MM-DD/<batch_id>/
├── api/
│   ├── fish/
│   │   └── ingest_date=YYYY-MM-DD/
│   │       └── <batch_id>/
│   │           ├── response.json                  # exact API payload
│   │           └── response.meta.json
│   ├── prices/
│   │   └── ingest_date=YYYY-MM-DD/<batch_id>/
│   └── reviews/
│       └── ingest_date=YYYY-MM-DD/
│           └── <batch_id>/
│               ├── reviews.jsonl                  # 1 unmodified review JSON per line
│               └── reviews.meta.json
└── _meta/
    ├── file_checksums.json                        # seen SHA-256 hashes per file/snapshot API
    ├── watermarks.json                            # latest committed posted_at for /reviews
    └── run_reports/
        └── <batch_id>.json                        # per-run counts, retries, duration, status
```
## Key Design Decisions

| Decision | Choice | Rationale |
|---|---|---|
| **Storage path** | `lake/bronze/<kind>/<source>/ingest_date=YYYY-MM-DD/<batch_id>/` | Matches repo `.gitignore` (`lake/`); Hive-style `ingest_date=` partitioning works natively with DuckDB; `<batch_id>/` subfolder keeps exact original filenames without overwriting earlier versions if a file changes twice on the same day. |
| **Raw fidelity + metadata** | Unmodified file/payload + `.meta.json` sidecar | Guarantees Bronze never alters quoting, encoding, types, or dirty rows (CSV stays CSV, JSON stays JSON), while recording `source_name`, `source_file`/`url`, `sha256`, `byte_size`, `record_count`, `ingested_at` (UTC), and `batch_id`. |
| **Tool choice** | Python stdlib + `requests` (already installed) | Minimal local footprint, explicit per-retry logging for HTTP 503s, and full control over atomic writes and watermark commit timing. Alternatives considered: `tenacity` (cleaner retry decorator for larger projects) or `dlt` / Airbyte (declarative connectors; potential stretch comparison). |
| **Atomic writes** | Write to `.<name>.tmp`, then `Path.replace()` | Prevents half-written files or corrupted state JSON if a run crashes mid-write. |
| **Idempotency** | SHA-256 checksum skipping for files and snapshot APIs (`/fish`, `/prices`); watermark + key-safe design for `/reviews` | Running ingestion twice produces zero duplicate copies or rows. Changed files land in a new `<batch_id>/` folder so history is preserved (useful for schema-change testing). |
| **Watermark safety (`/reviews`)** | Store latest `posted_at` in `_meta/watermarks.json`, updated **only after** all pages land on disk | If a run fails halfway through pagination, the watermark does not advance and the next run safely re-fetches from the last committed watermark. Note: `mock_api.py` filters `posted_at > since` strictly, so deduplicating `reviews.jsonl` on `review_id` remains a Silver safety net in case of same-timestamp boundaries. |

### 004 Lake & Lakehouse storage design

## 1. Medallion Layers, Naming & Permissions

Stored locally under `lake/` (excluded from Git via `.gitignore`). Mirrors object-storage container/bucket layouts in ADLS Gen2 or S3.

| Layer | Folder Path | Table Naming | Storage Format | Who Can Write | Who Can Read |
|---|---|---|---|---|---|
| **Bronze** | `lake/bronze/` | `bronze.<source>` (raw files under `files/` and `api/`) | Original raw format (CSV, JSON, JSONL) + `.meta.json` sidecars | Ingestion pipeline only (`scripts/ingest_bronze.py`); append-only | Silver transform pipeline & data engineers |
| **Silver** | `lake/silver/` | `silver.<entity>` (e.g., `silver.prices`, `silver.sales`) | Delta Lake (Parquet + `_delta_log/`) | Silver transform pipeline only | Gold build pipeline & data engineers |
| **Gold** | `lake/gold/` | `gold.<fact_or_dim>` (e.g., `gold.fact_sales`, `gold.dim_fish`) | Delta Lake (Parquet + `_delta_log/`) | Gold build pipeline only | Analysts, BI tools, reporting queries (read-only) |

* **Rule:** Downstream tasks read from `lake/bronze/` (not `data/`), so raw source landings remain the single entry point.
* **Scratch space:** Temporary Module 5 benchmarks (raw Parquet copy, monthly-partitioned copy) live under `lake/_experiments/` so `silver/` and `gold/` only hold proper lakehouse tables.

## 2. Table Format Decision Record: Delta Lake vs Apache Iceberg

- **Decision:** **Delta Lake** (via Python `deltalake` / `delta-rs` `1.7.0`, read natively by DuckDB's `delta` extension).
- **Alternatives considered:** Apache Iceberg (`pyiceberg` + local SQLite `SqlCatalog`).
- **Why Delta Lake wins here:**
  - **Already available & zero-server setup:** `deltalake 1.7.0` is pre-installed in `.venv` (`pyiceberg` is not). A Delta table is self-contained on disk as Parquet files plus a `_delta_log/` transaction log—no separate catalog DB required.
  - **Full local feature coverage:** Supports ACID commits, `UPDATE` / `MERGE`, history logs, versioned time travel, and schema evolution without Spark or a JVM.
  - **Multi-engine reads:** DuckDB's `delta` extension reads local Delta tables (including time travel via `version => N` and `ATTACH ... (TYPE delta)`), enabling cross-engine verification alongside Python `deltalake`.
- **Trade-offs to note:** DuckDB's `delta` extension focuses on reads, time travel, and blind inserts rather than `UPDATE`/`DELETE`/`MERGE`, so writes/mutations run through Python `deltalake`. In an AWS-centric environment (Athena/Glue) or multi-vendor catalog setup, Iceberg would warrant revisiting.

### 

Option	Latest Version	Local Runtime	Fit with Your .venv (dbt-core 1.12.8, Python 3.11)
Dagster 
	1.13.35 (dagster-dbt 0.29.35)	d
    agster dev (UI + daemon on port 3000)	
     — dbt-core 1.12 support landed in 1.13.23. Native lineage graph, RetryPolicy (max_retries, delay, backoff/jitter), date partitions/backfills, and failure hooks/sensors.
Apache Airflow	3.4.1
	airflow standalone (SQLite, port 8080)	
    Strongest industry name recognition, but Airflow 2 hit EOL in April 2026, Airflow 3 uses from airflow.sdk import dag, task, and Airflow constraint files commonly clash with dbt-core on shared pins like protobuf if installed in the same .venv.
Prefect	v3 (Python 3.11+)
	prefect server start (SQLite, port 4200)
	Clean Python decorator UX, though less built-in table/asset lineage and partition-backfill tooling than Dagster out of the box (note: Prefect announced its acquisition of Dagster Labs in July 2026, while keeping Dagster open source under its own name and roadmap).