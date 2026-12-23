# Transformation Design & Tool Decision Record (Module 6)

## 1. Tool Decision Record

- **Decision:** **dbt Core (`1.12.8`) with `dbt-duckdb` (`1.12.0`)** running locally against `lake/warehouse.duckdb` (`duckdb 2.0.1`), reading `lake/bronze/` directly as external sources.
- **Alternatives considered:**
  - **Plain SQL scripts:** Works for 17k rows, but gives no built-in DAG dependency resolution, YAML data-test runner, or auto-generated lineage/data dictionary.
  - **PySpark / Spark SQL:** Heavy JVM/runtime overhead for a dataset of 17,005 sales rows and 1,800 reviews with no distributed cluster needed.
  - **dbt v2 (Fusion):** Built-in DuckDB driver does not load extensions without installing a separate system driver via `dbc`, and static analysis can warn/error on flat-file reader calls (`read_csv()`, `read_parquet()`, `read_json()`).
- **Why `dbt-duckdb` wins here:**
  - 100% local, zero cloud credentials, reads Bronze CSV/JSON/JSONL directly via `external_location`.
  - Built-in `dbt seed`, `dbt run`, `dbt test` (YAML `data_tests:` + custom SQL tests), `dbt docs generate` / `serve`, and `dbt snapshot` (for the SCD2 stretch task).
  - Supports `delete+insert`, `append`, `merge`, and `microbatch` incremental strategies (for the incremental Gold stretch task).

## 2. Schema Layout

| Schema | Materialisation | Purpose |
|---|---|---|
| `staging` | View | Latest-batch deduplicated Bronze views and row-level validation rules |
| `silver` | Table | `silver.sales`, `silver.sales_rejected` (quarantine), `silver.reviews` |
| `gold` | Table | Star schema (`dim_date`, `dim_store`, `dim_channel`, `dim_payment_method`, `dim_fish`, `dim_customer`, `fact_sales`, `fact_reviews`) + Q1–Q4 analytical models |

## 3. Intentional Deviations from Module 3 Docs

| Topic | Module 3 Doc | Module 6 Implementation | Rationale |
|---|---|---|---|
| **Channel values** | `Walk-in`, `Online`, `Phone` | `walk_in`, `online`, `phone` | Matches Module 6 prompt and `stream/order_events.jsonl` in `DATA_DICTIONARY.md` for seamless future batch+stream unioning. |
| **Table names** | `silver_sales`, `silver_sales_quarantine` | `silver.sales`, `silver.sales_rejected` | Uses DuckDB schemas and matches Module 6 naming directly. |
| **Impossible dates (`2052`)** | Flagged in Module 5 as likely `2025` typos | **Quarantined** in `silver.sales_rejected` (`BAD_ORDER_DATE`) | Never silently rewrite dates without upstream confirmation; preserves full raw row for replay/review. |