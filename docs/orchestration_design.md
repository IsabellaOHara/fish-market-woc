# Orchestration Design & Decision Record (Module 7)

## 1. Orchestrator Decision Record

- **Decision:** **Dagster** (`dagster` + `dagster-webserver`, local `dagster dev` against `.dagster_home/`) running in the project's existing `.venv`.
- **Alternatives considered:**
  - **Apache Airflow (`airflow standalone`):** Widely adopted, but Airflow 2 reached end of life on 22 April 2026, and Airflow 3 relies on strict constraint files that can conflict when co-installed with other tools in the same virtual environment.
  - **Prefect:** Clean Python decorator ergonomics, while Dagster provides stronger built-in asset lineage, time-based partitions/backfills, and native UI retry visibility out of the box.
- **Why Dagster wins here:**
  - 100% local, zero Docker or cloud accounts required (`dagster dev` starts both the webserver UI on port `3000` and the background daemon for schedules and sensors).
  - First-class `DailyPartitionsDefinition(timezone="Europe/London")`, UI backfills, `RetryPolicy` (`max_retries`, `delay`, `Backoff.EXPONENTIAL`), and `@run_failure_sensor` alerting.
  - Invokes existing `scripts/ingest_bronze.py` helpers and the local `dbt` CLI (`staging` + `silver` -> `gold` -> `test`) as discrete steps, keeping the DAG aligned to Module 7's exact 6-stage graph.

## 2. Pipeline Graph

    ingest_files ─┐
                  ├─▶ bronze_to_silver ─▶ silver_to_gold ─▶ run_tests ─▶ publish_report
    ingest_api   ──┘

- `ingest_files` and `ingest_api` execute in parallel; file locks (`fcntl.flock`) protect `lake/bronze/_meta/file_checksums.json` (and `watermarks.json`) against concurrent writes.
- `bronze_to_silver` -> `silver_to_gold` -> `run_tests` run sequentially so DuckDB (`lake/warehouse.duckdb`) always has a single writer.

## 3. Schedule, Retries, Parameterisation & Alerting

| Concern | Design |
|---|---|
| **Schedule** | `@schedule(cron_schedule="0 6 * * *", execution_timezone="Europe/London", default_status=RUNNING)` — runs daily at 06:00 UK time (GMT/BST aware) for the previous completed day (`run_date = scheduled_date - 1`). |
| **Retries** | `RetryPolicy(max_retries=4, delay=1, backoff=Backoff.EXPONENTIAL)` on `ingest_api`. `ingest_api` makes a single HTTP attempt per Dagster attempt so HTTP 503 failures surface as real Dagster retries in the UI and logs. |
| **Date Parameter / Backfill** | Shared `DailyPartitionsDefinition(start_date="2024-01-01", timezone="Europe/London")`. Files are SHA-256 deduplicated; `/reviews` queries `[run_date-1 23:59:59, run_date 23:59:59]`, deduplicates by SHA-256, keeps `watermarks.json` monotonic, and `silver.reviews` deduplicates by `review_id`. |
| **Alerting** | Zero-external-account `@run_failure_sensor` (`default_status=RUNNING`, `minimum_interval_seconds=5`): logs an `ERROR` alert banner and writes structured JSON alerts to `lake/orchestration/alerts/<run_id>.json` and `alerts.jsonl`. |
| **Run Report** | `publish_report` records row counts across Bronze/Silver/Gold, test pass/fail/warn totals from `dbt/target/run_results.json`, and run duration to `lake/orchestration/run_reports/<run_date>_<run_id>.json` and Dagster asset metadata. |
