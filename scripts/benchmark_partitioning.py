"""Module 5 Task 5: Partition raw sales Parquet by order_month (apples-to-apples)."""

from __future__ import annotations

import shutil
import statistics
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
UNPART_RAW_PATH = ROOT / "lake" / "_experiments" / "fish_market_sales_raw.parquet"
UNPART_MONTH_PATH = ROOT / "lake" / "_experiments" / "fish_market_sales_with_month.parquet"
PART_DIR = ROOT / "lake" / "_experiments" / "sales_by_month"

WARMUP_RUNS = 3
TIMED_RUNS = 25


def time_query(con: duckdb.DuckDBPyConnection, sql: str) -> tuple[float, list]:
    result = []
    for _ in range(WARMUP_RUNS):
        result = con.execute(sql).fetchall()
    timings_ms: list[float] = []
    for _ in range(TIMED_RUNS):
        t0 = time.perf_counter()
        result = con.execute(sql).fetchall()
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(timings_ms), result


def main() -> None:
    if not UNPART_RAW_PATH.exists():
        raise FileNotFoundError(
            f"Run scripts/benchmark_csv_vs_parquet.py first (missing {UNPART_RAW_PATH})"
        )

    con = duckdb.connect()

    # Parse mixed raw date formats (ISO timestamps, UK DD/MM/YYYY, DD Mon YYYY).
    order_month_expr = """
        COALESCE(
            strftime(
                COALESCE(
                    TRY_STRPTIME("Order Date", '%Y-%m-%d %H:%M'),
                    TRY_STRPTIME("Order Date", '%Y-%m-%d %H:%M:%S'),
                    TRY_STRPTIME("Order Date", '%d/%m/%Y'),
                    TRY_STRPTIME("Order Date", '%d %b %Y'),
                    TRY_STRPTIME("Order Date", '%Y-%m-%d')
                ),
                '%Y-%m'
            ),
            'unknown'
        )
    """

    # 1. Unpartitioned baseline WITH pre-computed order_month (apples-to-apples).
    con.execute(
        f"""
        COPY (
            SELECT *, {order_month_expr} AS order_month
            FROM read_parquet('{UNPART_RAW_PATH}')
        )
        TO '{UNPART_MONTH_PATH}' (FORMAT PARQUET)
        """
    )

    # 2. Clean target directory and write Hive-partitioned copy.
    if PART_DIR.exists():
        shutil.rmtree(PART_DIR)

    con.execute(
        f"""
        COPY (
            SELECT * FROM read_parquet('{UNPART_MONTH_PATH}')
        )
        TO '{PART_DIR}' (FORMAT PARQUET, PARTITION_BY (order_month), OVERWRITE)
        """
    )

    parquet_files = sorted(PART_DIR.rglob("*.parquet"))
    file_sizes = [p.stat().st_size for p in parquet_files]
    total_bytes = sum(file_sizes)
    single_size = UNPART_MONTH_PATH.stat().st_size

    part_rows = con.execute(
        f"SELECT COUNT(*) FROM read_parquet('{PART_DIR}/**/*.parquet', hive_partitioning = true)"
    ).fetchone()[0]
    unknown_count = con.execute(
        f"""
        SELECT COUNT(*) FROM read_parquet('{PART_DIR}/**/*.parquet', hive_partitioning = true)
        WHERE order_month = 'unknown'
        """
    ).fetchone()[0]

    months = sorted(
        p.name for p in PART_DIR.iterdir() if p.is_dir() and p.name.startswith("order_month=")
    )

    print("=== PARTITIONING OUTPUT ===")
    print(f"Unpartitioned (w/ month): 1 file, {single_size:,} bytes ({single_size / 1024:.1f} KiB)")
    print(f"Partitioned folder      : {PART_DIR.relative_to(ROOT)}")
    print(f"Partition dirs          : {len(months)} ({months[0]} .. {months[-1]})")
    print(f"Parquet files           : {len(parquet_files)}")
    print(f"Total size              : {total_bytes:,} bytes ({total_bytes / 1024:.1f} KiB)")
    print(
        f"Size overhead           : +{(total_bytes - single_size):,} bytes "
        f"({((total_bytes / single_size) - 1) * 100:.1f}% vs single file)"
    )
    print(
        f"File sizes              : min={min(file_sizes):,} B ({min(file_sizes)/1024:.1f} KiB) | "
        f"avg={total_bytes/len(file_sizes):,.0f} B ({total_bytes/len(file_sizes)/1024:.1f} KiB) | "
        f"max={max(file_sizes):,} B ({max(file_sizes)/1024:.1f} KiB)"
    )
    print(f"Total rows              : {part_rows:,} | 'unknown' month rows: {unknown_count}")

    # Report any remaining unparsed date formats.
    if unknown_count > 0:
        print("\n=== REMAINING UNKNOWN ORDER DATES (top 10) ===")
        rows = con.execute(
            f"""
            SELECT "Order Date", COUNT(*) AS n
            FROM read_parquet('{PART_DIR}/order_month=unknown/*.parquet')
            GROUP BY "Order Date"
            ORDER BY n DESC
            LIMIT 10
            """
        ).fetchall()
        for val, n in rows:
            print(f"  {val!r:<24} {n}")

    # Report any partitions outside expected 2024-01 .. 2025-12 range (e.g. 2052-*).
    outliers = con.execute(
        f"""
        SELECT order_month, COUNT(*) AS rows, MIN("Order Date") AS sample_min, MAX("Order Date") AS sample_max
        FROM read_parquet('{PART_DIR}/**/*.parquet', hive_partitioning = true)
        WHERE order_month = 'unknown' OR order_month < '2024-01' OR order_month > '2025-12'
        GROUP BY order_month
        ORDER BY order_month
        """
    ).fetchall()
    if outliers:
        print("\n=== OUTLIER PARTITIONS (outside 2024-01..2025-12) ===")
        for om, rows, smin, smax in outliers:
            p_bytes = sum(p.stat().st_size for p in (PART_DIR / f"order_month={om}").rglob("*.parquet"))
            print(f"  order_month={om:<8} rows={rows:<5} size={p_bytes:,} B | dates: {smin} .. {smax}")

    # Benchmark 1: Full-table aggregate.
    unpart_full = f"""
        SELECT "Store", "Fish", COUNT(*) AS n
        FROM read_parquet('{UNPART_MONTH_PATH}')
        GROUP BY "Store", "Fish"
        ORDER BY n DESC, "Store", "Fish"
    """
    part_full = f"""
        SELECT "Store", "Fish", COUNT(*) AS n
        FROM read_parquet('{PART_DIR}/**/*.parquet', hive_partitioning = true)
        GROUP BY "Store", "Fish"
        ORDER BY n DESC, "Store", "Fish"
    """

    # Benchmark 2: Single-month aggregate (both filter directly on order_month).
    target_month = "2024-06"
    unpart_month = f"""
        SELECT "Store", "Fish", COUNT(*) AS n
        FROM read_parquet('{UNPART_MONTH_PATH}')
        WHERE order_month = '{target_month}'
        GROUP BY "Store", "Fish"
        ORDER BY n DESC, "Store", "Fish"
    """
    part_month = f"""
        SELECT "Store", "Fish", COUNT(*) AS n
        FROM read_parquet('{PART_DIR}/**/*.parquet', hive_partitioning = true)
        WHERE order_month = '{target_month}'
        GROUP BY "Store", "Fish"
        ORDER BY n DESC, "Store", "Fish"
    """

    uf_med, uf_res = time_query(con, unpart_full)
    pf_med, pf_res = time_query(con, part_full)
    um_med, um_res = time_query(con, unpart_month)
    pm_med, pm_res = time_query(con, part_month)

    print(f"\n=== APPLES-TO-APPLES QUERY COMPARISON ({TIMED_RUNS} runs after {WARMUP_RUNS} warm-up) ===")
    print(f"Full-table aggregate   : unpartitioned={uf_med:.2f} ms | partitioned={pf_med:.2f} ms (match={uf_res == pf_res})")
    print(f"Single-month ({target_month}): unpartitioned={um_med:.2f} ms | partitioned={pm_med:.2f} ms (match={um_res == pm_res})")


if __name__ == "__main__":
    main()