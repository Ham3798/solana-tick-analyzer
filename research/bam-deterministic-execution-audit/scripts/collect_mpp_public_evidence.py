#!/usr/bin/env python3
"""Join a stratified ledger sample to BAM's public MPP evidence endpoints."""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


BASE = "https://explorer.bam.dev/api/v1/mpp"


def truth(value) -> bool:
    return value is True or str(value).lower() == "true"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--per-program-window", type=int, default=5)
    parser.add_argument("--workers", type=int, default=6)
    return parser.parse_args()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    fieldnames = fields or (list(rows[0]) if rows else [])
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def request_json(url: str) -> tuple[int, dict | list | None, str]:
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "bam-public-audit/1.0"})
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.load(response), ""
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt < 3:
                time.sleep(1.5 * (attempt + 1))
                continue
            return error.code, None, str(error)
        except Exception as error:  # network evidence must retain failures
            if attempt < 3:
                time.sleep(0.5 * (attempt + 1))
                continue
            return 0, None, str(error)
    return 0, None, "unreachable"


def extract_events(payload: dict | list | None) -> list[dict]:
    if payload is None:
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    for key in ("events", "data", "result"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = extract_events(value)
            if nested:
                return nested
    return [payload]


def event_name(event: dict) -> str:
    return str(event.get("event") or event.get("event_type") or event.get("type") or "").lower()


def find_value(event: dict, *keys: str):
    for key in keys:
        if key in event:
            return event[key]
    for value in event.values():
        if isinstance(value, dict):
            found = find_value(value, *keys)
            if found is not None:
                return found
    return None


def transaction_record(row: dict[str, str]) -> dict:
    signature = row["signature"]
    url = f"{BASE}/transaction?{urllib.parse.urlencode({'txSignature': signature})}"
    status, payload, error = request_json(url)
    events = extract_events(payload)
    names = [event_name(event) for event in events]
    entrypoints = {str(find_value(event, "entrypoint") or "").lower() for event in events}
    batch_uuid = next((find_value(event, "batch_uuid", "batchUuid") for event in events if find_value(event, "batch_uuid", "batchUuid")), None)
    evidence_slot = next((find_value(event, "slot") for event in reversed(events) if find_value(event, "slot") is not None), None)
    return {
        "program": row["program"],
        "sampling_window": row["sampling_window"],
        "ledger_slot": row["slot"],
        "ledger_tick": row["tick_in_slot"],
        "signature": signature,
        "http_status": status,
        "mpp_evidence_found": bool(events) and status == 200,
        "ptpu_received": "ptpu" in entrypoints and any("receive" in name for name in names),
        "forwarded": any("forward" in name for name in names),
        "commit_attempted": any("commit" in name for name in names),
        "event_count": len(events),
        "batch_uuid": batch_uuid or "",
        "evidence_slot": evidence_slot if evidence_slot is not None else "",
        "error": error,
        "raw_json": json.dumps(payload, separators=(",", ":"), ensure_ascii=False) if payload is not None else "",
    }


def batch_record(slot: str, batch_uuid: str) -> dict:
    url = f"{BASE}/batch/{slot}/{batch_uuid}"
    status, payload, error = request_json(url)
    source = payload[0] if isinstance(payload, list) and payload and isinstance(payload[0], dict) else payload
    source = source if isinstance(source, dict) else {}
    if isinstance(source.get("data"), dict):
        source = source["data"]
    start = find_value(source, "batch_start_time", "batchStartTime", "start_time")
    end = find_value(source, "batch_end_time", "batchEndTime", "end_time")
    duration_ms = ""
    if start is not None and end is not None:
        duration_ms = (int(end) - int(start)) / 1_000_000
    return {
        "slot": slot,
        "batch_uuid": batch_uuid,
        "http_status": status,
        "batch_start_time_ns": start if start is not None else "",
        "batch_end_time_ns": end if end is not None else "",
        "batch_duration_ms": duration_ms,
        "error": error,
        "raw_json": json.dumps(payload, separators=(",", ":"), ensure_ascii=False) if payload is not None else "",
    }


def main() -> None:
    args = parse_args()
    source = read_csv(args.input)
    eligible = [
        row for row in source
        if row["success"] == "True"
        and row["tx_type"] == "maker_update"
        and row["mpp_config_exact"] == "True"
        and row["environment"] == "stable_bam"
    ]
    strata: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in eligible:
        strata[(row["program"], row["sampling_window"])].append(row)
    sample = []
    for key in sorted(strata):
        sample.extend(sorted(strata[key], key=lambda row: row["signature"])[: args.per_program_window])

    cached_transactions: dict[str, dict] = {}
    cached_transaction_path = args.output_dir / "transaction_events.csv"
    if cached_transaction_path.exists():
        cached_transactions = {
            row["signature"]: row
            for row in read_csv(cached_transaction_path)
            if row["http_status"] == "200"
        }
    pending = [row for row in sample if row["signature"] not in cached_transactions]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(transaction_record, row) for row in pending]
        fresh_transactions = [future.result() for future in as_completed(futures)]
    selected_signatures = {row["signature"] for row in sample}
    transactions = [row for signature, row in cached_transactions.items() if signature in selected_signatures]
    transactions.extend(fresh_transactions)
    transactions.sort(key=lambda row: (row["program"], row["sampling_window"], row["signature"]))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    # Persist transaction evidence before batch lookups so a later network or
    # parsing failure does not discard completed public-endpoint work.
    write_csv(args.output_dir / "transaction_events.csv", transactions)

    unique_batches = sorted({
        (str(row["evidence_slot"] or row["ledger_slot"]), str(row["batch_uuid"]))
        for row in transactions if row["batch_uuid"]
    })
    cached_batches: dict[tuple[str, str], dict] = {}
    cached_batch_path = args.output_dir / "batches.csv"
    if cached_batch_path.exists():
        cached_batches = {
            (row["slot"], row["batch_uuid"]): row
            for row in read_csv(cached_batch_path)
            if row["http_status"] == "200"
        }
    pending_batches = [item for item in unique_batches if item not in cached_batches]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(batch_record, slot, uuid) for slot, uuid in pending_batches]
        fresh_batches = [future.result() for future in as_completed(futures)]
    batches = [cached_batches[item] for item in unique_batches if item in cached_batches]
    batches.extend(fresh_batches)
    batches.sort(key=lambda row: (int(row["slot"]), int(row["batch_start_time_ns"] or 0)))

    duration_values = [float(row["batch_duration_ms"]) for row in batches if row["batch_duration_ms"] != ""]
    evidence = [row for row in transactions if truth(row["mpp_evidence_found"])]
    ptpu = [row for row in transactions if truth(row["ptpu_received"])]
    successful_queries = [row for row in transactions if int(row["http_status"]) == 200]
    summary = [{
        "sampled_config_eligible_transactions": len(transactions),
        "successful_transaction_queries": len(successful_queries),
        "public_mpp_evidence_found": len(evidence),
        "evidence_rate_among_successful_queries": len(evidence) / len(successful_queries) if successful_queries else "",
        "ptpu_received": len(ptpu),
        "ptpu_rate_among_successful_queries": len(ptpu) / len(successful_queries) if successful_queries else "",
        "unique_batches": len(batches),
        "batch_duration_observations": len(duration_values),
        "batch_duration_p50_ms": sorted(duration_values)[len(duration_values) // 2] if duration_values else "",
        "batch_duration_min_ms": min(duration_values) if duration_values else "",
        "batch_duration_max_ms": max(duration_values) if duration_values else "",
        "warning": "batch duration is not the interval between consecutive batch starts",
    }]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(args.output_dir / "batches.csv", batches)
    write_csv(args.output_dir / "summary.csv", summary)
    (args.output_dir / "manifest.json").write_text(json.dumps({
        "source": str(args.input),
        "selection": f"first {args.per_program_window} signatures lexicographically per program and sampling window",
        "strata": len(strata),
        "transaction_endpoint": f"{BASE}/transaction",
        "batch_endpoint": f"{BASE}/batch/{{slot}}/{{batch_uuid}}",
        "collected_at_unix": int(time.time()),
    }, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
