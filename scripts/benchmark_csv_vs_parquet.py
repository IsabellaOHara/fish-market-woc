#!/usr/bin/env python3
"""Module 5 Task 2: Convert raw sales CSV from Bronze to Parquet and benchmark both."""

from __future__ import annotations

import statistics
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
BRONZE_SALES_DIR = ROOT / "lake" / "bronze" / "files" / "fish_market_sales"
OUT_DIR = ROOT / "lake" / "_experiments"
PARQUET_PATH = OUT_DIR / "fish_market_sales_raw.parquet"

WARMUP_RUNS = 3
TIMED_RUNS = 25


def latest_bronze_sales_csv() -> Path:
    matches = sorted(BRONZE_SALES_DIR.rglob("fish_market_sales.csv"))
    if not matches:
        raise FileNotFoundError(
            f"No fish_market_sales.csv found under {BRONZE_SALES_DIR}"
        )
    return matches[-1]


def time_query(con: duckdb.DuckDBPyConnection, sql: str) -> tuple[float, float, list]:
    result = []
    for _ in range(WARMUP_RUNS):
        result = con.execute(sql).fetchall()

    timings_ms: list[float] = []
    for _ in range(TIMED_RUNS):
        t0 = time.perf_counter()
        result = con.execute(sql).fetchall()
        timings_ms.append((time.perf_counter() - t0) * 1000.0)

    return statistics.median(timings_ms), statistics.mean(timings_ms), result


def main() -> None:
    csv_path = latest_bronze_sales_csv()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect()

    # Convert with all columns kept as VARCHAR.
    con.execute(
        f"""
        COPY (
            SELECT * FROM read_csv('{csv_path}', all_varchar = true, header = true, hive_partitioning = false)
        )
        TO '{PARQUET_PATH}' (FORMAT PARQUET)
        """
    )

    # Confirm schema types are all VARCHAR and row counts match.
    parquet_schema = con.execute(
        f"DESCRIBE SELECT * FROM read_parquet('{PARQUET_PATH}')"
    ).fetchall()
    non_varchar = [row[0] for row in parquet_schema if row[1] != "VARCHAR"]
    csv_rows = con.execute(
        f"SELECT COUNT(*) FROM read_csv('{csv_path}', all_varchar = true, header = true, hive_partitioning = false)"
    ).fetchone()[0]
    pq_rows = con.execute(
        f"SELECT COUNT(*) FROM read_parquet('{PARQUET_PATH}')"
    ).fetchone()[0]

    csv_size = csv_path.stat().st_size
    pq_size = PARQUET_PATH.stat().st_size
    size_reduction_pct = (1.0 - (pq_size / csv_size)) * 100.0

    # Aggregate query reading only 2 columns.
    csv_sql = f"""
        SELECT "Store", "Fish", COUNT(*) AS order_lines
        FROM read_csv('{csv_path}', all_varchar = true, header = true, hive_partitioning = false)
        GROUP BY "Store", "Fish"
        ORDER BY order_lines DESC, "Store", "Fish"
    """
    pq_sql = f"""
        SELECT "Store", "Fish", COUNT(*) AS order_lines
        FROM read_parquet('{PARQUET_PATH}')
        GROUP BY "Store", "Fish"
        ORDER BY order_lines DESC, "Store", "Fish"
    """

    csv_med, csv_mean, csv_res = time_query(con, csv_sql)
    pq_med, pq_mean, pq_res = time_query(con, pq_sql)
    speedup = csv_med / pq_med if pq_med > 0 else float("inf")

    print("=== SOURCE & CONVERSION ===")
    print(f"CSV path     : {csv_path.relative_to(ROOT)}")
    print(f"Parquet path : {PARQUET_PATH.relative_to(ROOT)}")
    print(f"Columns      : {len(parquet_schema)} (non-VARCHAR: {non_varchar})")
    print(f"Row count    : CSV={csv_rows:,} | Parquet={pq_rows:,} (match={csv_rows == pq_rows})")
    print(f"Results match: {csv_res == pq_res}")

    print("\n=== FILE SIZE COMPARISON ===")
    print(f"CSV size     : {csv_size:,} bytes ({csv_size / 1024:.1f} KiB)")
    print(f"Parquet size : {pq_size:,} bytes ({pq_size / 1024:.1f} KiB)")
    print(f"Size change  : {size_reduction_pct:.1f}% smaller ({csv_size / pq_size:.2f}x smaller)")

    print(f"\n=== AGGREGATE QUERY TIME ({TIMED_RUNS} runs after {WARMUP_RUNS} warm-up) ===")
    print(f"CSV     : median={csv_med:.2f} ms | mean={csv_mean:.2f} ms")
    print(f"Parquet : median={pq_med:.2f} ms | mean={pq_mean:.2f} ms")
    print(f"Speedup : {speedup:.2f}x faster (median)")

    print("\n=== TOP 5 AGGREGATE ROWS ===")
    for row in pq_res[:5]:
        print(f"  {row[0]:<16} {row[1]:<12} {row[2]:>5}")


if __name__ == "__main__":
    main()