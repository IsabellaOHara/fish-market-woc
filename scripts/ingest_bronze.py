#!/usr/bin/env python3
"""Module 4 batch ingestion pipeline: files + flaky paginated API into Bronze."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
BRONZE_DIR = ROOT / "lake" / "bronze"
META_DIR = BRONZE_DIR / "_meta"
CHECKSUMS_PATH = META_DIR / "file_checksums.json"
WATERMARKS_PATH = META_DIR / "watermarks.json"
RUN_REPORTS_DIR = META_DIR / "run_reports"

RETRYABLE_STATUSES = {429, 500, 502, 503, 504}

FILE_SOURCES: list[tuple[str, Path]] = [
    ("fish_market_sales", DATA_DIR / "raw" / "fish_market_sales.csv"),
    ("stores", DATA_DIR / "reference" / "stores.csv"),
    ("fish_catalogue", DATA_DIR / "reference" / "fish_catalogue.json"),
    ("price_list", DATA_DIR / "reference" / "price_list.json"),
]

API_SNAPSHOT_SOURCES: list[tuple[str, str, str]] = [
    # (state_key, bronze_folder, endpoint)
    ("api_fish", "fish", "/fish"),
    ("api_prices", "prices", "/prices"),
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def make_batch_id(ts: datetime) -> str:
    return f"{ts.strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:6]}"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp")
    tmp_path.write_bytes(data)
    tmp_path.replace(path)


def atomic_write_json(path: Path, payload: object) -> None:
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    atomic_write_bytes(path, encoded)


def load_json_state(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def count_records(source_path: Path, raw_bytes: bytes) -> int | None:
    """Count rows/items read-only without modifying raw bytes."""
    suffix = source_path.suffix.lower()
    if suffix == ".csv":
        text = raw_bytes.decode("utf-8")
        reader = csv.reader(io.StringIO(text, newline=""))
        non_empty_rows = sum(1 for row in reader if row)
        return max(0, non_empty_rows - 1)  # exclude header row
    if suffix == ".json":
        parsed = json.loads(raw_bytes.decode("utf-8"))
        if isinstance(parsed, list):
            return len(parsed)
    return None


def fetch_with_retries(
    session: requests.Session,
    url: str,
    stats: dict,
    *,
    params: dict | None = None,
    max_attempts: int = 5,
    backoff_base: float = 0.5,
    timeout: float = 10.0,
) -> requests.Response:
    """GET with exponential backoff on transient errors; logs every retry."""
    for attempt in range(1, max_attempts + 1):
        try:
            resp = session.get(url, params=params, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if attempt >= max_attempts:
                print(f"[retry] FAILED {url} after {attempt} attempts: {exc}")
                raise
            delay = backoff_base * (2 ** (attempt - 1))
            stats["retries"] += 1
            print(
                f"[retry] {url} params={params} raised {type(exc).__name__} — "
                f"retry {attempt}/{max_attempts - 1} in {delay:.1f}s"
            )
            time.sleep(delay)
            continue

        if resp.status_code in RETRYABLE_STATUSES:
            if attempt >= max_attempts:
                print(
                    f"[retry] FAILED {url} with HTTP {resp.status_code} "
                    f"after {attempt} attempts"
                )
                resp.raise_for_status()
            delay = backoff_base * (2 ** (attempt - 1))
            stats["retries"] += 1
            print(
                f"[retry] {url} params={params} returned HTTP {resp.status_code} — "
                f"retry {attempt}/{max_attempts - 1} in {delay:.1f}s"
            )
            time.sleep(delay)
            continue

        resp.raise_for_status()
        return resp

    raise RuntimeError(f"Unreachable retry state for {url}")


def ingest_files(batch_id: str, run_ts: datetime) -> list[dict]:
    checksums = load_json_state(CHECKSUMS_PATH)
    ingest_date = run_ts.strftime("%Y-%m-%d")
    results: list[dict] = []

    for source_name, src_path in FILE_SOURCES:
        if not src_path.exists():
            raise FileNotFoundError(f"Missing source file: {src_path}")

        raw_bytes = src_path.read_bytes()
        checksum = sha256_bytes(raw_bytes)
        source_seen = checksums.setdefault(source_name, {})

        if checksum in source_seen:
            print(
                f"[file] {source_name}: skipped (unchanged, sha256={checksum[:12]}...)"
            )
            results.append(
                {
                    "source": source_name,
                    "kind": "file",
                    "status": "skipped_unchanged",
                    "records_loaded": 0,
                    "retries": 0,
                    "sha256": checksum,
                }
            )
            continue

        ingested_at = utc_now().isoformat()
        target_dir = (
            BRONZE_DIR
            / "files"
            / source_name
            / f"ingest_date={ingest_date}"
            / batch_id
        )
        data_dest = target_dir / src_path.name
        meta_dest = target_dir / f"{src_path.stem}.meta.json"
        record_count = count_records(src_path, raw_bytes)

        meta = {
            "source_name": source_name,
            "source_file": src_path.name,
            "source_path": str(src_path.relative_to(ROOT)),
            "bronze_path": str(data_dest.relative_to(ROOT)),
            "sha256": checksum,
            "byte_size": len(raw_bytes),
            "record_count": record_count,
            "ingested_at": ingested_at,
            "batch_id": batch_id,
        }

        atomic_write_bytes(data_dest, raw_bytes)
        atomic_write_json(meta_dest, meta)

        source_seen[checksum] = {
            "batch_id": batch_id,
            "bronze_path": meta["bronze_path"],
            "ingested_at": ingested_at,
            "source_file": src_path.name,
        }
        atomic_write_json(CHECKSUMS_PATH, checksums)

        print(
            f"[file] {source_name}: landed {record_count} records "
            f"({len(raw_bytes):,} bytes, sha256={checksum[:12]}...)"
        )
        results.append(
            {
                "source": source_name,
                "kind": "file",
                "status": "loaded",
                "records_loaded": record_count,
                "retries": 0,
                "sha256": checksum,
                "bronze_path": meta["bronze_path"],
            }
        )

    return results


def ingest_api_snapshots(
    session: requests.Session,
    base_url: str,
    batch_id: str,
    run_ts: datetime,
    *,
    max_attempts: int,
    backoff_base: float,
    results: list[dict],
) -> None:
    checksums = load_json_state(CHECKSUMS_PATH)
    ingest_date = run_ts.strftime("%Y-%m-%d")

    for state_key, folder_name, endpoint in API_SNAPSHOT_SOURCES:
        entry = {
            "source": state_key,
            "kind": "api_snapshot",
            "status": "in_progress",
            "records_loaded": 0,
            "retries": 0,
        }
        results.append(entry)

        url = f"{base_url.rstrip('/')}{endpoint}"
        resp = fetch_with_retries(
            session,
            url,
            entry,
            max_attempts=max_attempts,
            backoff_base=backoff_base,
        )
        raw_bytes = resp.content
        checksum = sha256_bytes(raw_bytes)
        source_seen = checksums.setdefault(state_key, {})

        if checksum in source_seen:
            entry["status"] = "skipped_unchanged"
            entry["sha256"] = checksum
            print(
                f"[api] {endpoint}: skipped (unchanged, sha256={checksum[:12]}..., "
                f"retries={entry['retries']})"
            )
            continue

        payload = json.loads(raw_bytes.decode("utf-8"))
        items = payload.get("data", [])
        record_count = len(items) if isinstance(items, list) else None
        ingested_at = utc_now().isoformat()

        target_dir = (
            BRONZE_DIR
            / "api"
            / folder_name
            / f"ingest_date={ingest_date}"
            / batch_id
        )
        data_dest = target_dir / "response.json"
        meta_dest = target_dir / "response.meta.json"

        meta = {
            "source_name": state_key,
            "source_url": url,
            "bronze_path": str(data_dest.relative_to(ROOT)),
            "sha256": checksum,
            "byte_size": len(raw_bytes),
            "record_count": record_count,
            "retries": entry["retries"],
            "ingested_at": ingested_at,
            "batch_id": batch_id,
        }

        atomic_write_bytes(data_dest, raw_bytes)
        atomic_write_json(meta_dest, meta)

        source_seen[checksum] = {
            "batch_id": batch_id,
            "bronze_path": meta["bronze_path"],
            "ingested_at": ingested_at,
        }
        atomic_write_json(CHECKSUMS_PATH, checksums)

        entry["status"] = "loaded"
        entry["records_loaded"] = record_count
        entry["sha256"] = checksum
        entry["bronze_path"] = meta["bronze_path"]
        print(
            f"[api] {endpoint}: landed {record_count} records "
            f"({len(raw_bytes):,} bytes, retries={entry['retries']})"
        )


def ingest_api_reviews(
    session: requests.Session,
    base_url: str,
    batch_id: str,
    run_ts: datetime,
    *,
    page_size: int,
    max_attempts: int,
    backoff_base: float,
    results: list[dict],
) -> None:
    watermarks = load_json_state(WATERMARKS_PATH)
    watermark_before: str | None = watermarks.get("reviews", {}).get("latest_posted_at")

    entry = {
        "source": "api_reviews",
        "kind": "api_paginated",
        "status": "in_progress",
        "records_loaded": 0,
        "retries": 0,
        "pages_fetched": 0,
        "watermark_before": watermark_before,
        "watermark_after": watermark_before,
    }
    results.append(entry)

    url = f"{base_url.rstrip('/')}/reviews"
    all_reviews: list[dict] = []
    expected_total: int | None = None
    page = 1

    while True:
        params: dict[str, object] = {"page": page, "page_size": page_size}
        if watermark_before:
            params["since"] = watermark_before

        resp = fetch_with_retries(
            session,
            url,
            entry,
            params=params,
            max_attempts=max_attempts,
            backoff_base=backoff_base,
        )
        payload = resp.json()
        entry["pages_fetched"] += 1

        if expected_total is None:
            expected_total = payload["total"]

        page_rows = payload.get("data", [])
        all_reviews.extend(page_rows)
        next_page = payload.get("next_page")
        print(
            f"[api] /reviews page={page}: got {len(page_rows)} rows "
            f"(running={len(all_reviews)}/{expected_total}, next_page={next_page})"
        )

        if next_page is None:
            break
        page = int(next_page)

    # Guard against missing rows across pagination before committing watermark.
    if expected_total is not None and len(all_reviews) != expected_total:
        raise RuntimeError(
            f"Incomplete /reviews pull: got {len(all_reviews)}, expected {expected_total}"
        )

    if not all_reviews:
        entry["status"] = "no_new_data"
        print(
            f"[api] /reviews: 0 new reviews since watermark={watermark_before} "
            f"(retries={entry['retries']})"
        )
        return

    jsonl_text = "".join(
        json.dumps(row, ensure_ascii=False) + "\n" for row in all_reviews
    )
    raw_bytes = jsonl_text.encode("utf-8")
    checksum = sha256_bytes(raw_bytes)
    new_watermark = max(r["posted_at"] for r in all_reviews)
    committed_watermark = (
        max(watermark_before, new_watermark) if watermark_before else new_watermark
    )

    ingest_date = run_ts.strftime("%Y-%m-%d")
    ingested_at = utc_now().isoformat()
    target_dir = (
        BRONZE_DIR
        / "api"
        / "reviews"
        / f"ingest_date={ingest_date}"
        / batch_id
    )
    data_dest = target_dir / "reviews.jsonl"
    meta_dest = target_dir / "reviews.meta.json"

    meta = {
        "source_name": "api_reviews",
        "source_url": url,
        "bronze_path": str(data_dest.relative_to(ROOT)),
        "sha256": checksum,
        "byte_size": len(raw_bytes),
        "record_count": len(all_reviews),
        "pages_fetched": entry["pages_fetched"],
        "watermark_before": watermark_before,
        "watermark_after": committed_watermark,
        "retries": entry["retries"],
        "ingested_at": ingested_at,
        "batch_id": batch_id,
    }

    # Write data and metadata FIRST; advance watermark ONLY after both succeed.
    atomic_write_bytes(data_dest, raw_bytes)
    atomic_write_json(meta_dest, meta)

    watermarks["reviews"] = {
        "latest_posted_at": committed_watermark,
        "last_batch_id": batch_id,
        "updated_at": ingested_at,
    }
    atomic_write_json(WATERMARKS_PATH, watermarks)

    entry["status"] = "loaded"
    entry["records_loaded"] = len(all_reviews)
    entry["watermark_after"] = committed_watermark
    entry["sha256"] = checksum
    entry["bronze_path"] = meta["bronze_path"]
    print(
        f"[api] /reviews: landed {len(all_reviews)} reviews across "
        f"{entry['pages_fetched']} page(s) (watermark {watermark_before} -> "
        f"{committed_watermark}, retries={entry['retries']})"
    )


def print_run_report(report: dict) -> None:
    print("\n=== RUN REPORT ===")
    print(
        f"Batch ID : {report['batch_id']}\n"
        f"Status   : {report['status']}\n"
        f"Duration : {report['duration_seconds']:.3f}s\n"
        f"Records  : {report['total_records_loaded']}\n"
        f"Retries  : {report['total_retries']}"
    )
    print(f"\n{'Source':<20} {'Status':<18} {'Records':>8} {'Retries':>8}")
    print("-" * 58)
    for src in report["sources"]:
        print(
            f"{src['source']:<20} {src['status']:<18} "
            f"{src['records_loaded']:>8} {src['retries']:>8}"
        )
    if report.get("error"):
        print(f"\nError: {report['error']}")
    print(f"\nSaved report -> {report['report_path']}")


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--page-size", type=int, default=200)
    ap.add_argument("--max-attempts", type=int, default=5)
    ap.add_argument("--backoff-base", type=float, default=0.5)
    return ap.parse_args()


def main() -> None:
    args = parse_args()
    run_ts = utc_now()
    batch_id = make_batch_id(run_ts)
    start_mono = time.monotonic()
    sources: list[dict] = []
    status = "success"
    error_msg: str | None = None

    print(f"=== Bronze ingestion batch {batch_id} ===")

    try:
        sources.extend(ingest_files(batch_id, run_ts))
        with requests.Session() as session:
            ingest_api_snapshots(
                session,
                args.base_url,
                batch_id,
                run_ts,
                max_attempts=args.max_attempts,
                backoff_base=args.backoff_base,
                results=sources,
            )
            ingest_api_reviews(
                session,
                args.base_url,
                batch_id,
                run_ts,
                page_size=args.page_size,
                max_attempts=args.max_attempts,
                backoff_base=args.backoff_base,
                results=sources,
            )
    except Exception as exc:
        status = "failed"
        error_msg = f"{type(exc).__name__}: {exc}"
        for src in sources:
            if src["status"] == "in_progress":
                src["status"] = "failed"
    finally:
        finished_ts = utc_now()
        report_path = RUN_REPORTS_DIR / f"{batch_id}.json"
        report = {
            "batch_id": batch_id,
            "status": status,
            "started_at": run_ts.isoformat(),
            "finished_at": finished_ts.isoformat(),
            "duration_seconds": round(time.monotonic() - start_mono, 3),
            "api_base_url": args.base_url,
            "total_records_loaded": sum(s["records_loaded"] for s in sources),
            "total_retries": sum(s["retries"] for s in sources),
            "error": error_msg,
            "sources": sources,
            "report_path": str(report_path.relative_to(ROOT)),
        }
        atomic_write_json(report_path, report)
        print_run_report(report)

    if status != "success":
        sys.exit(1)


if __name__ == "__main__":
    main()