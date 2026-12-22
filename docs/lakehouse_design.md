# Lake & Lakehouse Storage Design (Module 5)

## 1. Medallion Layers, Naming & Permissions (Task 1)

Stored locally under `lake/` (excluded from Git via `.gitignore`). Mirrors object-storage container/bucket layouts in ADLS Gen2 or S3.

| Layer | Folder Path | Table Naming | Storage Format | Who Can Write | Who Can Read |
|---|---|---|---|---|---|
| **Bronze** | `lake/bronze/` | `bronze.<source>` (raw files under `files/` and `api/`) | Original raw format (CSV, JSON, JSONL) + `.meta.json` sidecars | Ingestion pipeline only (`scripts/ingest_bronze.py`); append-only | Silver transform pipeline & data engineers |
| **Silver** | `lake/silver/` | `silver.<entity>` (e.g., `silver.prices`, `silver.sales`) | Delta Lake (Parquet + `_delta_log/`) | Silver transform pipeline only | Gold build pipeline & data engineers |
| **Gold** | `lake/gold/` | `gold.<fact_or_dim>` (e.g., `gold.fact_sales`, `gold.dim_fish`) | Delta Lake (Parquet + `_delta_log/`) | Gold build pipeline only | Analysts, BI tools, reporting queries (read-only) |

- **Rule:** Downstream tasks read from `lake/bronze/` (not `data/`), so raw source landings remain the single entry point.
- **Scratch space:** Temporary Module 5 benchmarks (raw Parquet copy, monthly-partitioned copy) live under `lake/_experiments/`.

## 2. CSV vs. Parquet Benchmark (Task 2)

Converted Bronze `fish_market_sales.csv` (`17,005` rows, `16` columns) to Parquet using DuckDB with `all_varchar = true` and `hive_partitioning = false` (so DuckDB does not inject `ingest_date` from the Bronze folder path; typing happens in Module 6).

Aggregate query (`GROUP BY "Store", "Fish"`, ordered deterministically by `order_lines DESC, "Store", "Fish"`), **25 timed runs after 3 warm-up runs**:

| Metric | CSV | Parquet | Comparison |
|---|---:|---:|---|
| **File size** | `2,474,526 B` (`2416.5 KiB`) | `350,980 B` (`342.8 KiB`) | **85.8% smaller (7.05x)** |
| **Query median** | `25.91 ms` | `1.42 ms` | **18.24x faster** |
| **Query mean** | `25.99 ms` | `1.43 ms` | Confirmed (`Results match: True`) |

Why Parquet wins: columnar storage compresses repeated values much better than plain-text CSV, and projection pushdown lets DuckDB read only `"Store"` and `"Fish"` instead of parsing all 16 columns on every row.

## 3. Table Format Decision Record (Task 3)

- **Decision:** **Delta Lake** (via Python `deltalake` / `delta-rs` `1.7.0`, read natively by DuckDB `2.0.1`'s `delta` extension).
- **Alternative considered:** Apache Iceberg (`pyiceberg` + local SQLite `SqlCatalog`).
- **Why Delta Lake here:**
  - `deltalake 1.7.0` is already installed in `.venv` (`pyiceberg` is not).
  - Self-contained on disk (Parquet files + `_delta_log/` JSON commits) — no separate catalog server or SQLite database needed locally.
  - Full ACID writes, `UPDATE` / `MERGE`, history logs, versioned time travel, and schema evolution without Spark/JVM.
  - Multi-engine reads via DuckDB's `delta_scan()` (including time travel via `version => N`).
- **Trade-off:** DuckDB's `delta` extension focuses on reads and time travel rather than `UPDATE`/`MERGE`, so mutations execute via Python `deltalake`. In an AWS-native Athena/Glue stack, Iceberg would warrant revisiting.

## 4. Updates, History & Time Travel (Task 4)

Created `lake/silver/prices` from Bronze `price_list.json` (`19` rows) and updated `F01` (`Tuna`, `valid_to IS NULL`) from `100.0` to `105.0`:

| Version | Operation | Detail |
|---:|---|---|
| `0` | `WRITE` (`Overwrite`) | Loaded `19` rows, `5` columns (`fish_id`, `fish`, `price_gbp`, `valid_from`, `valid_to`) |
| `1` | `UPDATE` | `fish_id = 'F01' AND valid_to IS NULL` (`100.0` → `105.0`) |
| `2` | `ADD COLUMN` | Added nullable `is_promotion BOOLEAN` (Task 6) |

**Cross-engine time-travel verification (Stretch: two engines reading the same Delta table):**
- **Python `deltalake 1.7.0`:** `version=0` → `F01 price_gbp = 100.0` | `latest (v1)` → `105.0`
- **DuckDB `2.0.1` (`delta_scan`):** `version => 0` → `('F01', 'Tuna', 100.0, '2024-01-01', None)` | `version => 1` → `('F01', 'Tuna', 105.0, '2024-01-01', None)`

## 5. Monthly Partitioning Experiment (Task 5)

Added a pre-computed `order_month` column (parsing ISO timestamps, UK `DD/MM/YYYY`, and `DD Mon YYYY`) to keep the comparison apples-to-apples, then partitioned by `order_month` under `lake/_experiments/sales_by_month/` (`17,005` rows, `0` unknown).

| Metric | Unpartitioned (w/ `order_month`) | Partitioned by `order_month` | Impact |
|---|---:|---:|---|
| **Files** | `1` | `27` (`24` expected + `3` outlier months) | 27x more files |
| **Total size** | `351,371 B` (`343.1 KiB`) | `673,733 B` (`657.9 KiB`) | **+322,362 B (+91.7% / 1.92x)** |
| **File size range** | `343.1 KiB` | `2.2 KiB` min / `24.4 KiB` avg / `41.3 KiB` max | ~4,000x below DuckDB's 100 MB/partition guidance |
| **Full-table aggregate (median)** | `1.56 ms` | `10.12 ms` | **6.49x slower** |
| **Single-month `2024-06` (median)** | `1.27 ms` | `6.84 ms` | **5.39x slower** |

**Data-quality finding:** Partitioning on raw dates created three 1-row orphan partitions in `2052` (likely typos for `2025` to flag/clean in Module 6):
- `order_month=2052-07` (`1` row, `2,275 B`, `18/07/2052`)
- `order_month=2052-11` (`1` row, `2,265 B`, `2052-11-18 10:17`)
- `order_month=2052-12` (`1` row, `2,285 B`, `2052-12-27 13:15`)

**Conclusion:** At `17,005` rows, partitioning **hurts** both storage (`+91.7%`) and query speed (even single-month filtered queries are `5.39x` slower). Keep tables unpartitioned until partitions reach at least ~100 MB (DuckDB) to ~1 GB (Delta Lake).

## 6. Schema Evolution (Task 6)

Ran `dt.alter.add_columns(Field("is_promotion", "boolean"))` on `lake/silver/prices` (commit version `2`).
- Existing rows are not rewritten; **`19/19` existing rows read back as `NULL` (`None`)** for `is_promotion`.
- Time-traveling to `version => 0` in DuckDB still returns the original **5-column** schema (`fish_id`, `fish`, `price_gbp`, `valid_from`, `valid_to`).