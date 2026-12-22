"""Module 5 Tasks 3, 4 & 6: Delta Lake table, UPDATE, time travel, and schema evolution."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import duckdb
import pyarrow as pa
from deltalake import DeltaTable, Field, write_deltalake

ROOT = Path(__file__).resolve().parent.parent
BRONZE_PRICES_DIR = ROOT / "lake" / "bronze" / "files" / "price_list"
TABLE_PATH = ROOT / "lake" / "silver" / "prices"

PRICES_SCHEMA = pa.schema(
    [
        pa.field("fish_id", pa.string(), nullable=False),
        pa.field("fish", pa.string(), nullable=False),
        pa.field("price_gbp", pa.float64(), nullable=False),
        pa.field("valid_from", pa.string(), nullable=False),
        pa.field("valid_to", pa.string(), nullable=True),
    ]
)


def latest_bronze_prices_json() -> Path:
    matches = sorted(BRONZE_PRICES_DIR.rglob("price_list.json"))
    if not matches:
        raise FileNotFoundError(
            f"No price_list.json found under {BRONZE_PRICES_DIR}"
        )
    return matches[-1]


def print_history(dt: DeltaTable) -> None:
    for entry in list(dt.history()):
        print(
            f"  version={entry.get('version')} | op={entry.get('operation')} "
            f"| params={entry.get('operationParameters')}"
        )


def main() -> None:
    src_path = latest_bronze_prices_json()
    records = json.loads(src_path.read_text(encoding="utf-8"))
    arrow_table = pa.Table.from_pylist(records, schema=PRICES_SCHEMA)

    # Reset the demo table cleanly so re-running always starts at version 0.
    if TABLE_PATH.exists():
        print(f"Resetting existing table at {TABLE_PATH.relative_to(ROOT)}")
        shutil.rmtree(TABLE_PATH)
    TABLE_PATH.parent.mkdir(parents=True, exist_ok=True)

    # --- Task 3: Create silver.prices Delta table (version 0) ---
    write_deltalake(str(TABLE_PATH), arrow_table, mode="overwrite")
    dt = DeltaTable(str(TABLE_PATH))
    print("=== TASK 3: CREATED DELTA TABLE (version 0) ===")
    print(f"Source  : {src_path.relative_to(ROOT)}")
    print(f"Table   : {TABLE_PATH.relative_to(ROOT)}")
    print(f"Version : {dt.version()} | Rows: {dt.to_pyarrow_table().num_rows}")

    # Check how many rows match F01 before updating.
    con = duckdb.connect()
    f01_before = [
        r for r in records if r["fish_id"] == "F01"
    ]
    print(f"F01 rows in source: {len(f01_before)} -> {f01_before}")

    # --- Task 4: UPDATE one price (version 1) ---
    dt.update(
        predicate="fish_id = 'F01' AND valid_to IS NULL",
        new_values={"price_gbp": 105.0},
    )
    print("\n=== TASK 4: UPDATED F01 PRICE (100.0 -> 105.0) ===")
    print(f"Current version: {dt.version()}")
    print("\n--- Delta History ---")
    print_history(dt)

    # Python deltalake time travel: version 0 vs latest.
    dt_v0 = DeltaTable(str(TABLE_PATH), version=0)
    print("\n--- Python deltalake: F01 at version 0 vs version 1 ---")
    for label, table_obj in [("version 0", dt_v0), ("latest (v1)", dt)]:
        rows = [
            r
            for r in table_obj.to_pyarrow_table().to_pylist()
            if r["fish_id"] == "F01"
        ]
        print(f"  {label}: {rows}")

    # Cross-engine read: DuckDB delta_scan (stretch check + classroom screenshot).
    table_uri = TABLE_PATH.resolve().as_uri()
    print(f"\n--- DuckDB delta_scan ({table_uri}) ---")
    v0_row = con.execute(
        f"""
        SELECT fish_id, fish, price_gbp, valid_from, valid_to
        FROM delta_scan('{table_uri}', version => 0)
        WHERE fish_id = 'F01'
        """
    ).fetchall()
    v1_row = con.execute(
        f"""
        SELECT fish_id, fish, price_gbp, valid_from, valid_to
        FROM delta_scan('{table_uri}', version => 1)
        WHERE fish_id = 'F01'
        """
    ).fetchall()
    print(f"  DuckDB version 0: {v0_row}")
    print(f"  DuckDB version 1: {v1_row}")

    # --- Task 6: Schema evolution — add is_promotion (version 2) ---
    dt.alter.add_columns(Field("is_promotion", "boolean"))
    dt_after_alter = DeltaTable(str(TABLE_PATH))
    print("\n=== TASK 6: SCHEMA EVOLUTION (added is_promotion BOOLEAN) ===")
    print(f"Current version: {dt_after_alter.version()}")
    print("\n--- Schema (latest / v2) ---")
    print(dt_after_alter.schema())

    print("\n--- Old rows read with new schema (DuckDB latest) ---")
    sample_latest = con.execute(
        f"""
        SELECT fish_id, fish, price_gbp, is_promotion
        FROM delta_scan('{table_uri}')
        ORDER BY fish_id, valid_from
        LIMIT 5
        """
    ).fetchall()
    null_count, total_count = con.execute(
        f"""
        SELECT COUNT(*) FILTER (WHERE is_promotion IS NULL), COUNT(*)
        FROM delta_scan('{table_uri}')
        """
    ).fetchone()
    for row in sample_latest:
        print(f"  {row}")
    print(f"  is_promotion IS NULL: {null_count}/{total_count} existing rows")

    print("\n--- Schema at version 0 (still 5 columns) ---")
    print(
        con.execute(
            f"DESCRIBE SELECT * FROM delta_scan('{table_uri}', version => 0)"
        ).fetchall()
    )

    print("\n--- Final Delta History ---")
    print_history(dt_after_alter)


if __name__ == "__main__":
    main()