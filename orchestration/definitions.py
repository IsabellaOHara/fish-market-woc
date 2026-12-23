"""Dagster orchestration for the Fish Market lakehouse (Module 7)."""

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import dagster as dg
import duckdb

from orchestration.ingest_helpers import (
    _unique_atomic_write_json,
    run_ingest_api,
    run_ingest_files,
)

ROOT = Path(__file__).resolve().parent.parent
DBT_DIR = ROOT / "dbt"
WAREHOUSE_PATH = ROOT / "lake" / "warehouse.duckdb"
RUN_RESULTS_PATH = DBT_DIR / "target" / "run_results.json"
REPORTS_DIR = ROOT / "lake" / "orchestration" / "run_reports"
ALERTS_DIR = ROOT / "lake" / "orchestration" / "alerts"

LONDON_TZ = ZoneInfo("Europe/London")

daily_partitions = dg.DailyPartitionsDefinition(
    start_date="2024-01-01",
    timezone="Europe/London",
)


def _run_dbt(args: list[str], context: dg.AssetExecutionContext) -> str:
    """Invoke the local dbt CLI from dbt/ and forward output to Dagster logs."""
    cmd = [str(Path(sys.executable).parent / "dbt"), *args, "--profiles-dir", "."]
    context.log.info(f"Running: {' '.join(cmd)} (cwd={DBT_DIR})")
    proc = subprocess.run(
        cmd,
        cwd=str(DBT_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.stdout:
        context.log.info(proc.stdout)
    if proc.stderr:
        context.log.warning(proc.stderr)
    if proc.returncode != 0:
        raise RuntimeError(
            f"dbt command failed (exit {proc.returncode}): {' '.join(cmd)}"
        )
    return proc.stdout


@dg.asset(partitions_def=daily_partitions, group_name="bronze")
def ingest_files(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    """Land raw/reference files into Bronze (SHA-256 deduplicated, partition-aware)."""
    run_date = context.partition_key
    batch_id = f"{run_date}_{context.run_id[:8]}"
    results = run_ingest_files(run_date=run_date, batch_id=batch_id)
    for item in results:
        context.log.info(
            f"[file] {item['source']}: {item['status']} "
            f"(records_loaded={item['records_loaded']})"
        )
    loaded = sum(r["records_loaded"] or 0 for r in results)
    skipped = sum(1 for r in results if r["status"] == "skipped_unchanged")
    return dg.MaterializeResult(
        metadata={
            "run_date": run_date,
            "sources_checked": len(results),
            "sources_skipped_unchanged": skipped,
            "records_loaded": loaded,
        }
    )


@dg.asset(
    partitions_def=daily_partitions,
    group_name="bronze",
    retry_policy=dg.RetryPolicy(
        max_retries=4,
        delay=1,
        backoff=dg.Backoff.EXPONENTIAL,
    ),
)
def ingest_api(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    """Ingest /fish, /prices, and day-windowed /reviews from the mock API with retries."""
    run_date = context.partition_key
    batch_id = f"{run_date}_{context.run_id[:8]}"
    base_url = os.environ.get("FISH_MARKET_API_URL", "http://localhost:8000")
    attempt_num = context.retry_number + 1
    context.log.info(
        f"ingest_api run_date={run_date} base_url={base_url} attempt={attempt_num}"
    )

    results = run_ingest_api(run_date=run_date, batch_id=batch_id, base_url=base_url)
    for item in results:
        context.log.info(
            f"[api] {item['source']}: {item['status']} "
            f"(records_loaded={item['records_loaded']})"
        )
    loaded = sum(r["records_loaded"] or 0 for r in results)
    return dg.MaterializeResult(
        metadata={
            "run_date": run_date,
            "api_base_url": base_url,
            "attempt": attempt_num,
            "records_loaded": loaded,
        }
    )


@dg.asset(
    deps=[ingest_files, ingest_api],
    partitions_def=daily_partitions,
    group_name="silver",
)
def bronze_to_silver(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    """Load dbt seeds and build staging + silver models."""
    _run_dbt(["seed"], context)
    _run_dbt(["run", "--select", "staging", "silver"], context)

    with duckdb.connect(str(WAREHOUSE_PATH), read_only=True) as con:
        counts = {
            "silver.sales": con.execute("SELECT COUNT(*) FROM silver.sales").fetchone()[0],
            "silver.sales_rejected": con.execute("SELECT COUNT(*) FROM silver.sales_rejected").fetchone()[0],
            "silver.reviews": con.execute("SELECT COUNT(*) FROM silver.reviews").fetchone()[0],
        }
    return dg.MaterializeResult(
        metadata={"run_date": context.partition_key, **counts}
    )


@dg.asset(
    deps=[bronze_to_silver],
    partitions_def=daily_partitions,
    group_name="gold",
)
def silver_to_gold(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    """Build Gold star schema dimensions, facts, and Q1-Q4 analytical models."""
    _run_dbt(["run", "--select", "gold"], context)

    with duckdb.connect(str(WAREHOUSE_PATH), read_only=True) as con:
        counts = {
            "gold.dim_customer": con.execute("SELECT COUNT(*) FROM gold.dim_customer").fetchone()[0],
            "gold.dim_fish": con.execute("SELECT COUNT(*) FROM gold.dim_fish").fetchone()[0],
            "gold.fact_sales": con.execute("SELECT COUNT(*) FROM gold.fact_sales").fetchone()[0],
            "gold.fact_reviews": con.execute("SELECT COUNT(*) FROM gold.fact_reviews").fetchone()[0],
        }
    return dg.MaterializeResult(
        metadata={"run_date": context.partition_key, **counts}
    )


@dg.asset(
    deps=[silver_to_gold],
    partitions_def=daily_partitions,
    group_name="quality",
)
def run_tests(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    """Run all dbt data tests across Silver and Gold and record pass/fail counts."""
    _run_dbt(["test"], context)

    results = json.loads(RUN_RESULTS_PATH.read_text(encoding="utf-8"))
    statuses = [r["status"] for r in results.get("results", [])]
    passed = statuses.count("pass")
    failed = statuses.count("fail") + statuses.count("error")
    warned = statuses.count("warn")
    return dg.MaterializeResult(
        metadata={
            "run_date": context.partition_key,
            "tests_passed": passed,
            "tests_failed": failed,
            "tests_warned": warned,
            "tests_total": len(statuses),
            "dbt_elapsed_seconds": round(results.get("elapsed_time", 0.0), 3),
        }
    )


@dg.asset(
    deps=[run_tests],
    partitions_def=daily_partitions,
    group_name="reporting",
)
def publish_report(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    """Write a persisted JSON summary: row counts per layer, test results, and duration."""
    run_date = context.partition_key
    latest_sales_csv = sorted(
        (ROOT / "lake" / "bronze" / "files" / "fish_market_sales").rglob("fish_market_sales.csv")
    )[-1]

    with duckdb.connect(str(WAREHOUSE_PATH), read_only=True) as con:
        bronze_sales = con.execute(
            f"SELECT COUNT(*) FROM read_csv('{latest_sales_csv}', all_varchar=true, header=true, hive_partitioning=false)"
        ).fetchone()[0]
        layer_counts = {
            "bronze_sales_raw": bronze_sales,
            "silver_sales": con.execute("SELECT COUNT(*) FROM silver.sales").fetchone()[0],
            "silver_sales_rejected": con.execute("SELECT COUNT(*) FROM silver.sales_rejected").fetchone()[0],
            "silver_reviews": con.execute("SELECT COUNT(*) FROM silver.reviews").fetchone()[0],
            "gold_dim_customer": con.execute("SELECT COUNT(*) FROM gold.dim_customer").fetchone()[0],
            "gold_dim_fish": con.execute("SELECT COUNT(*) FROM gold.dim_fish").fetchone()[0],
            "gold_fact_sales": con.execute("SELECT COUNT(*) FROM gold.fact_sales").fetchone()[0],
            "gold_fact_reviews": con.execute("SELECT COUNT(*) FROM gold.fact_reviews").fetchone()[0],
        }

    dbt_results = json.loads(RUN_RESULTS_PATH.read_text(encoding="utf-8"))
    statuses = [r["status"] for r in dbt_results.get("results", [])]
    tests_summary = {
        "passed": statuses.count("pass"),
        "failed": statuses.count("fail") + statuses.count("error"),
        "warned": statuses.count("warn"),
        "total": len(statuses),
    }

    run_record = context.instance.get_run_record_by_id(context.run_id)
    if run_record and run_record.start_time:
        duration_seconds = round(time.time() - run_record.start_time, 3)
    else:
        duration_seconds = round(dbt_results.get("elapsed_time", 0.0), 3)

    report = {
        "run_id": context.run_id,
        "run_date": run_date,
        "published_at_utc": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": duration_seconds,
        "layer_row_counts": layer_counts,
        "tests": tests_summary,
        "status": "success" if tests_summary["failed"] == 0 else "failed",
    }

    report_path = REPORTS_DIR / f"{run_date}_{context.run_id[:8]}.json"
    _unique_atomic_write_json(report_path, report)
    context.log.info(
        f"Published run report -> {report_path.relative_to(ROOT)}\n"
        + json.dumps(report, indent=2)
    )
    return dg.MaterializeResult(
        metadata={
            "run_date": run_date,
            "report_path": str(report_path.relative_to(ROOT)),
            "duration_seconds": duration_seconds,
            "tests_passed": tests_summary["passed"],
            "tests_failed": tests_summary["failed"],
            **layer_counts,
        }
    )


fish_market_pipeline = dg.define_asset_job(
    name="fish_market_pipeline",
    selection=dg.AssetSelection.all(),
    partitions_def=daily_partitions,
)


@dg.schedule(
    job=fish_market_pipeline,
    cron_schedule="0 6 * * *",
    execution_timezone="Europe/London",
    default_status=dg.DefaultScheduleStatus.RUNNING,
)
def daily_0600_uk(context: dg.ScheduleEvaluationContext):
    """Trigger the full pipeline daily at 06:00 UK time for the previous day."""
    scheduled_uk = context.scheduled_execution_time.astimezone(LONDON_TZ)
    run_date = (scheduled_uk.date() - timedelta(days=1)).isoformat()
    return dg.RunRequest(
        run_key=f"daily_{run_date}",
        partition_key=run_date,
        tags={"trigger": "schedule", "run_date": run_date},
    )


@dg.run_failure_sensor(
    default_status=dg.DefaultSensorStatus.RUNNING,
    minimum_interval_seconds=5,
)
def local_failure_alert(context: dg.RunFailureSensorContext) -> None:
    """Zero-account local failure alerting: loud log banner + persisted JSON alert."""
    alert = {
        "alert_id": f"alert_{context.dagster_run.run_id[:8]}",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "status": "ALERT_FIRED",
        "job_name": context.dagster_run.job_name,
        "run_id": context.dagster_run.run_id,
        "partition_key": context.dagster_run.tags.get("dagster/partition"),
        "error": context.failure_event.message if context.failure_event else "Unknown error",
    }
    ALERTS_DIR.mkdir(parents=True, exist_ok=True)
    alert_file = ALERTS_DIR / f"{context.dagster_run.run_id}.json"
    _unique_atomic_write_json(alert_file, alert)
    with (ALERTS_DIR / "alerts.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(alert) + "\n")

    context.log.error(
        f"\n{'=' * 60}\n"
        f"[ALERT] PIPELINE FAILURE DETECTED\n"
        f"Job       : {alert['job_name']}\n"
        f"Run ID    : {alert['run_id']}\n"
        f"Partition : {alert['partition_key']}\n"
        f"Error     : {alert['error']}\n"
        f"Saved to  : {alert_file.relative_to(ROOT)}\n"
        f"{'=' * 60}"
    )


defs = dg.Definitions(
    assets=[
        ingest_files,
        ingest_api,
        bronze_to_silver,
        silver_to_gold,
        run_tests,
        publish_report,
    ],
    jobs=[fish_market_pipeline],
    schedules=[daily_0600_uk],
    sensors=[local_failure_alert],
)
