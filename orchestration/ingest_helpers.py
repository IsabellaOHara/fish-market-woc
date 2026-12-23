"""Concurrency-safe, date-parameterised Bronze ingestion helpers for Dagster."""

from __future__ import annotations

import fcntl
import json
import os
import sys
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import ingest_bronze as ib  # noqa: E402

CHECKSUMS_LOCK = ib.META_DIR / ".file_checksums.lock"
WATERMARKS_LOCK = ib.META_DIR / ".watermarks.lock"


def _unique_atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{uuid4().hex[:6]}.tmp")
    tmp_path.write_bytes(data)
    tmp_path.replace(path)


def _unique_atomic_write_json(path: Path, payload: object) -> None:
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    _unique_atomic_write_bytes(path, encoded)


@contextmanager
def _exclusive_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _single_get(url: str, *, params: dict | None = None, timeout: float = 10.0) -> requests.Response:
    """Perform ONE HTTP GET with no internal retries so Dagster RetryPolicy handles them."""
    resp = requests.get(url, params=params, timeout=timeout)
    if resp.status_code in ib.RETRYABLE_STATUSES:
        raise RuntimeError(f"Transient HTTP {resp.status_code} from {url} (params={params})")
    resp.raise_for_status()
    return resp


def run_ingest_files(run_date: str, batch_id: str) -> list[dict]:
    """Ingest local raw/reference files under ingest_date=<run_date>, skipping unchanged SHA-256s."""
    date.fromisoformat(run_date)  # validate YYYY-MM-DD
    results: list[dict] = []

    for source_name, src_path in ib.FILE_SOURCES:
        if not src_path.exists():
            raise FileNotFoundError(f"Missing source file: {src_path}")

        raw_bytes = src_path.read_bytes()
        checksum = ib.sha256_bytes(raw_bytes)

        with _exclusive_lock(CHECKSUMS_LOCK):
            checksums = ib.load_json_state(ib.CHECKSUMS_PATH)
            source_seen = checksums.setdefault(source_name, {})

            if checksum in source_seen:
                results.append(
                    {
                        "source": source_name,
                        "status": "skipped_unchanged",
                        "records_loaded": 0,
                        "sha256": checksum,
                        "bronze_path": source_seen[checksum]["bronze_path"],
                    }
                )
                continue

            ingested_at = ib.utc_now().isoformat()
            target_dir = (
                ib.BRONZE_DIR
                / "files"
                / source_name
                / f"ingest_date={run_date}"
                / batch_id
            )
            data_dest = target_dir / src_path.name
            meta_dest = target_dir / f"{src_path.stem}.meta.json"
            record_count = ib.count_records(src_path, raw_bytes)

            meta = {
                "source_name": source_name,
                "source_file": src_path.name,
                "source_path": str(src_path.relative_to(ROOT)),
                "bronze_path": str(data_dest.relative_to(ROOT)),
                "sha256": checksum,
                "byte_size": len(raw_bytes),
                "record_count": record_count,
                "run_date": run_date,
                "ingested_at": ingested_at,
                "batch_id": batch_id,
            }

            _unique_atomic_write_bytes(data_dest, raw_bytes)
            _unique_atomic_write_json(meta_dest, meta)
            source_seen[checksum] = {
                "batch_id": batch_id,
                "bronze_path": meta["bronze_path"],
                "ingested_at": ingested_at,
                "source_file": src_path.name,
            }
            _unique_atomic_write_json(ib.CHECKSUMS_PATH, checksums)

            results.append(
                {
                    "source": source_name,
                    "status": "loaded",
                    "records_loaded": record_count,
                    "sha256": checksum,
                    "bronze_path": meta["bronze_path"],
                }
            )

    return results


def run_ingest_api(
    run_date: str,
    batch_id: str,
    *,
    base_url: str = "http://localhost:8000",
    page_size: int = 200,
) -> list[dict]:
    """Ingest /fish, /prices, and day-windowed /reviews (single HTTP attempt per call)."""
    run_dt = date.fromisoformat(run_date)
    results: list[dict] = []

    # 1. API snapshot endpoints (/fish, /prices)
    for state_key, folder_name, endpoint in ib.API_SNAPSHOT_SOURCES:
        url = f"{base_url.rstrip('/')}{endpoint}"
        resp = _single_get(url)
        raw_bytes = resp.content
        checksum = ib.sha256_bytes(raw_bytes)

        with _exclusive_lock(CHECKSUMS_LOCK):
            checksums = ib.load_json_state(ib.CHECKSUMS_PATH)
            source_seen = checksums.setdefault(state_key, {})

            if checksum in source_seen:
                results.append(
                    {
                        "source": state_key,
                        "status": "skipped_unchanged",
                        "records_loaded": 0,
                        "sha256": checksum,
                        "bronze_path": source_seen[checksum]["bronze_path"],
                    }
                )
                continue

            payload = json.loads(raw_bytes.decode("utf-8"))
            items = payload.get("data", [])
            record_count = len(items) if isinstance(items, list) else None
            ingested_at = ib.utc_now().isoformat()

            target_dir = (
                ib.BRONZE_DIR
                / "api"
                / folder_name
                / f"ingest_date={run_date}"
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
                "run_date": run_date,
                "ingested_at": ingested_at,
                "batch_id": batch_id,
            }
            _unique_atomic_write_bytes(data_dest, raw_bytes)
            _unique_atomic_write_json(meta_dest, meta)
            source_seen[checksum] = {
                "batch_id": batch_id,
                "bronze_path": meta["bronze_path"],
                "ingested_at": ingested_at,
            }
            _unique_atomic_write_json(ib.CHECKSUMS_PATH, checksums)

            results.append(
                {
                    "source": state_key,
                    "status": "loaded",
                    "records_loaded": record_count,
                    "sha256": checksum,
                    "bronze_path": meta["bronze_path"],
                }
            )

    # 2. Day-windowed /reviews pull: (run_date - 1 23:59:59, run_date 23:59:59]
    window_since = f"{(run_dt - timedelta(days=1)).isoformat()}T23:59:59"
    window_until = f"{run_dt.isoformat()}T23:59:59"
    url = f"{base_url.rstrip('/')}/reviews"
    all_reviews: list[dict] = []
    expected_total: int | None = None
    page = 1

    while True:
        params = {
            "since": window_since,
            "until": window_until,
            "page": page,
            "page_size": page_size,
        }
        resp = _single_get(url, params=params)
        payload = resp.json()
        if expected_total is None:
            expected_total = payload["total"]
        all_reviews.extend(payload.get("data", []))
        next_page = payload.get("next_page")
        if next_page is None:
            break
        page = int(next_page)

    if expected_total is not None and len(all_reviews) != expected_total:
        raise RuntimeError(
            f"Incomplete /reviews pull for {run_date}: got {len(all_reviews)}, expected {expected_total}"
        )

    if not all_reviews:
        results.append(
            {
                "source": "api_reviews",
                "status": "no_new_data",
                "records_loaded": 0,
                "window_since": window_since,
                "window_until": window_until,
            }
        )
        return results

    jsonl_text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in all_reviews)
    raw_bytes = jsonl_text.encode("utf-8")
    checksum = ib.sha256_bytes(raw_bytes)
    new_watermark = max(r["posted_at"] for r in all_reviews)

    with _exclusive_lock(CHECKSUMS_LOCK):
        checksums = ib.load_json_state(ib.CHECKSUMS_PATH)
        daily_seen = checksums.setdefault("api_reviews_daily", {})

        if checksum in daily_seen:
            results.append(
                {
                    "source": "api_reviews",
                    "status": "skipped_unchanged",
                    "records_loaded": 0,
                    "rows_in_window": len(all_reviews),
                    "sha256": checksum,
                    "bronze_path": daily_seen[checksum]["bronze_path"],
                }
            )
            return results

        ingested_at = ib.utc_now().isoformat()
        target_dir = (
            ib.BRONZE_DIR
            / "api"
            / "reviews"
            / f"ingest_date={run_date}"
            / f"day_{run_date}_{checksum[:8]}"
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
            "run_date": run_date,
            "window_since": window_since,
            "window_until": window_until,
            "ingested_at": ingested_at,
            "batch_id": batch_id,
        }
        _unique_atomic_write_bytes(data_dest, raw_bytes)
        _unique_atomic_write_json(meta_dest, meta)
        daily_seen[checksum] = {
            "batch_id": batch_id,
            "run_date": run_date,
            "bronze_path": meta["bronze_path"],
            "ingested_at": ingested_at,
        }
        _unique_atomic_write_json(ib.CHECKSUMS_PATH, checksums)

    # Keep watermark monotonic so historical backfills never roll it backwards.
    with _exclusive_lock(WATERMARKS_LOCK):
        watermarks = ib.load_json_state(ib.WATERMARKS_PATH)
        current_wm = watermarks.get("reviews", {}).get("latest_posted_at")
        committed_wm = max(current_wm, new_watermark) if current_wm else new_watermark
        if committed_wm != current_wm:
            watermarks["reviews"] = {
                "latest_posted_at": committed_wm,
                "last_batch_id": batch_id,
                "updated_at": ib.utc_now().isoformat(),
            }
            _unique_atomic_write_json(ib.WATERMARKS_PATH, watermarks)

    results.append(
        {
            "source": "api_reviews",
            "status": "loaded",
            "records_loaded": len(all_reviews),
            "sha256": checksum,
            "bronze_path": meta["bronze_path"],
        }
    )
    return results
