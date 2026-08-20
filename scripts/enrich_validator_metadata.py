#!/usr/bin/env python3
"""Attach historical validator client metadata to analyzer CSV output."""

from __future__ import annotations

import argparse
import csv
import json
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any


SLOTS_PER_EPOCH = 432_000
DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"
DEFAULT_HISTORY_URL = "https://kobe.mainnet.jito.network/api/v1/validator_history"
USER_AGENT = "solana-bam-validator-enrichment/0.1"
BAM_CLIENT_IDS = {6, 12}
DEFAULT_CLIENT_IDS = (
    Path(__file__).resolve().parents[1] / "config" / "validator-client-ids.csv"
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slots_csv", type=Path)
    parser.add_argument("--transactions-csv", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--rpc-url", default=DEFAULT_RPC_URL)
    parser.add_argument(
        "--vote-accounts-json",
        type=Path,
        help="Reuse a cached getVoteAccounts JSON response instead of calling RPC.",
    )
    parser.add_argument(
        "--kobe-validators-json",
        type=Path,
        help="Optional current Kobe validator snapshot with running_bam fields.",
    )
    parser.add_argument("--history-url", default=DEFAULT_HISTORY_URL)
    parser.add_argument(
        "--client-ids-csv",
        type=Path,
        default=DEFAULT_CLIENT_IDS,
        help="Client ID registry used to replace stale or generic API labels.",
    )
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=30.0)
    return parser.parse_args()


def fetch_json(
    url: str,
    *,
    timeout: float,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": USER_AGENT}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def load_slots(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise SystemExit(f"No slot rows found in {path}")
    required = {"slot", "leader_identity"}
    missing = required.difference(rows[0])
    if missing:
        raise SystemExit(f"{path} is missing columns: {', '.join(sorted(missing))}")
    return rows


def load_client_ids(path: Path) -> dict[int, str]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        required = {"client_id", "client_name"}
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"{path} is missing columns: {', '.join(sorted(missing))}")
        return {
            int(row["client_id"]): row["client_name"].strip()
            for row in reader
            if row["client_id"].strip()
        }


def load_kobe_validators(path: Path | None) -> dict[str, dict[str, Any]]:
    if path is None:
        return {}
    with path.open(encoding="utf-8") as handle:
        response = json.load(handle)
    return {
        row["identity_account"]: row
        for row in response.get("validators", [])
        if row.get("identity_account")
    }


def load_vote_accounts(args: argparse.Namespace, output_dir: Path) -> dict[str, Any]:
    if args.vote_accounts_json:
        with args.vote_accounts_json.open(encoding="utf-8") as handle:
            return json.load(handle)

    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "getVoteAccounts",
        "params": [
            {
                "commitment": "finalized",
                "keepUnstakedDelinquents": True,
            }
        ],
    }
    response = fetch_json(args.rpc_url, timeout=args.timeout, body=payload)
    cache_path = output_dir / "vote-accounts-current.json"
    cache_path.write_text(json.dumps(response, indent=2) + "\n", encoding="utf-8")
    return response


def build_identity_map(
    response: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    if "error" in response:
        raise SystemExit(f"getVoteAccounts failed: {response['error']}")
    result = response.get("result", {})
    accounts = list(result.get("current", [])) + list(result.get("delinquent", []))
    candidates: dict[str, list[dict[str, Any]]] = {}
    for account in accounts:
        node = account.get("nodePubkey")
        if node:
            candidates.setdefault(node, []).append(account)

    identity_map = {}
    candidate_counts = {}
    for node, node_accounts in candidates.items():
        node_accounts.sort(
            key=lambda account: int(account.get("activatedStake", 0)),
            reverse=True,
        )
        identity_map[node] = node_accounts[0]
        candidate_counts[node] = len(node_accounts)
    return identity_map, candidate_counts


def history_cache_path(cache_dir: Path, vote_account: str, epoch: int) -> Path:
    return cache_dir / f"{vote_account}-epoch-{epoch}.json"


def fetch_history(
    history_url: str,
    vote_account: str,
    epoch: int,
    cache_dir: Path,
    timeout: float,
) -> tuple[dict[str, Any] | None, str]:
    path = history_cache_path(cache_dir, vote_account, epoch)
    if path.exists():
        with path.open(encoding="utf-8") as handle:
            response = json.load(handle)
        source = "jito_validator_history_cache"
    else:
        quoted_vote = urllib.parse.quote(vote_account, safe="")
        url = f"{history_url.rstrip('/')}/{quoted_vote}?epoch={epoch}"
        try:
            response = fetch_json(url, timeout=timeout)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            return None, f"history request failed: {error}"
        path.write_text(json.dumps(response, indent=2) + "\n", encoding="utf-8")
        source = "jito_validator_history_api"

    history_rows = response.get("history", [])
    exact = next(
        (row for row in history_rows if int(row.get("epoch", -1)) == epoch),
        None,
    )
    if exact is None:
        return None, "epoch missing from validator history"
    exact = dict(exact)
    exact["_source"] = source
    return exact, ""


def collect_history(
    pairs: set[tuple[str, int]],
    *,
    history_url: str,
    cache_dir: Path,
    workers: int,
    timeout: float,
) -> dict[tuple[str, int], tuple[dict[str, Any] | None, str]]:
    results: dict[tuple[str, int], tuple[dict[str, Any] | None, str]] = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                fetch_history,
                history_url,
                vote_account,
                epoch,
                cache_dir,
                timeout,
            ): (vote_account, epoch)
            for vote_account, epoch in pairs
        }
        for future in as_completed(futures):
            pair = futures[future]
            try:
                results[pair] = future.result()
            except Exception as error:  # Keep partial metadata usable.
                results[pair] = (None, f"unexpected history error: {error}")
    return results


def build_metadata(
    slots: list[dict[str, str]],
    identity_map: dict[str, dict[str, Any]],
    candidate_counts: dict[str, int],
    history: dict[tuple[str, int], tuple[dict[str, Any] | None, str]],
    client_ids: dict[int, str],
    kobe_validators: dict[str, dict[str, Any]],
) -> dict[tuple[str, int], dict[str, Any]]:
    block_counts = Counter(
        (row["leader_identity"], int(row["slot"]) // SLOTS_PER_EPOCH)
        for row in slots
        if row["leader_identity"]
    )
    metadata = {}
    for (leader, epoch), block_count in sorted(block_counts.items()):
        vote = identity_map.get(leader)
        kobe = kobe_validators.get(leader)
        warnings = []
        mapping_sources = []
        if vote is not None:
            mapping_sources.append("current_getVoteAccounts")
        elif kobe and kobe.get("vote_account"):
            vote = {
                "votePubkey": kobe["vote_account"],
                "activatedStake": kobe.get("active_stake", 0),
            }
            mapping_sources.append("current_kobe_validators")
        if vote is None:
            warnings.append("leader absent from current identity/vote mappings")
            vote_account = ""
            history_row = None
            history_warning = ""
        else:
            vote_account = str(vote.get("votePubkey", ""))
            if candidate_counts.get(leader, 0) > 1:
                warnings.append(
                    "multiple current vote accounts; selected highest activated stake"
                )
            if kobe and kobe.get("vote_account") != vote_account:
                warnings.append("current RPC and Kobe vote-account mappings disagree")
            history_row, history_warning = history.get(
                (vote_account, epoch),
                (None, "validator history was not requested"),
            )
        if history_warning:
            warnings.append(history_warning)
        client_type_id = (
            int(history_row["client_type_id"])
            if history_row and history_row.get("client_type_id") is not None
            else None
        )
        client_type_reported = (
            str(history_row.get("client_type", "")) if history_row else ""
        )
        client_type = (
            client_ids.get(client_type_id, client_type_reported)
            if client_type_id is not None
            else client_type_reported
        )
        bam_cohort = (
            "BAM-family client"
            if client_type_id in BAM_CLIENT_IDS
            else "Non-BAM client"
            if client_type_id is not None
            else ""
        )

        metadata[(leader, epoch)] = {
            "epoch": epoch,
            "leader_identity": leader,
            "vote_account": vote_account,
            "client_type": client_type,
            "client_type_id": client_type_id if client_type_id is not None else "",
            "client_type_reported": client_type_reported,
            "bam_cohort": bam_cohort,
            "version": history_row.get("version", "") if history_row else "",
            "activated_stake_lamports": (
                history_row.get("activated_stake_lamports", "") if history_row else ""
            ),
            "blocks_in_sample": block_count,
            "identity_vote_mapping_source": "+".join(mapping_sources),
            "validator_history_source": (
                history_row.get("_source", "") if history_row else ""
            ),
            "running_jito_current": (
                kobe.get("running_jito", "") if kobe is not None else ""
            ),
            "running_bam_current": (
                kobe.get("running_bam", "") if kobe is not None else ""
            ),
            "bam_connection_rate_current": (
                kobe.get("bam_connection_rate", "") if kobe is not None else ""
            ),
            "warning": "; ".join(warnings),
        }
    return metadata


def write_dict_rows(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_outputs(
    slots: list[dict[str, str]],
    metadata: dict[tuple[str, int], dict[str, Any]],
    output_dir: Path,
    transactions_csv: Path | None,
) -> None:
    metadata_fields = [
        "epoch",
        "leader_identity",
        "vote_account",
        "client_type",
        "client_type_id",
        "client_type_reported",
        "bam_cohort",
        "version",
        "activated_stake_lamports",
        "blocks_in_sample",
        "identity_vote_mapping_source",
        "validator_history_source",
        "running_jito_current",
        "running_bam_current",
        "bam_connection_rate_current",
        "warning",
    ]
    write_dict_rows(
        output_dir / "validator_metadata.csv",
        list(metadata.values()),
        metadata_fields,
    )

    slot_metadata_rows = []
    enriched_slots = []
    extra_fields = [
        "vote_account",
        "client_type_id",
        "client_type_reported",
        "bam_cohort",
        "client_version",
        "metadata_epoch",
        "running_bam_current",
        "bam_connection_rate_current",
        "metadata_warning",
    ]
    for row in slots:
        enriched = dict(row)
        epoch = int(row["slot"]) // SLOTS_PER_EPOCH
        item = metadata.get((row["leader_identity"], epoch), {})
        enriched["client_type"] = item.get("client_type", "")
        enriched["vote_account"] = item.get("vote_account", "")
        enriched["client_type_id"] = item.get("client_type_id", "")
        enriched["client_type_reported"] = item.get("client_type_reported", "")
        enriched["bam_cohort"] = item.get("bam_cohort", "")
        enriched["client_version"] = item.get("version", "")
        enriched["metadata_epoch"] = item.get("epoch", epoch)
        enriched["running_bam_current"] = item.get("running_bam_current", "")
        enriched["bam_connection_rate_current"] = item.get(
            "bam_connection_rate_current", ""
        )
        enriched["metadata_warning"] = item.get("warning", "")
        enriched_slots.append(enriched)
        slot_metadata_rows.append(
            {
                "slot": row["slot"],
                "leader_identity": row["leader_identity"],
                "client_type": item.get("client_type", ""),
            }
        )

    slot_fields = list(slots[0])
    for field in extra_fields:
        if field not in slot_fields:
            slot_fields.append(field)
    write_dict_rows(output_dir / "slots_enriched.csv", enriched_slots, slot_fields)
    write_dict_rows(
        output_dir / "slot_metadata.csv",
        slot_metadata_rows,
        ["slot", "leader_identity", "client_type"],
    )

    if transactions_csv is None:
        return

    output_path = output_dir / "transactions_enriched.csv"
    with transactions_csv.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames:
            raise SystemExit(f"{transactions_csv} has no header")
        fields = list(reader.fieldnames)
        for field in extra_fields:
            if field not in fields:
                fields.append(field)
        with output_path.open("w", newline="", encoding="utf-8") as target:
            writer = csv.DictWriter(target, fieldnames=fields)
            writer.writeheader()
            for row in reader:
                epoch = int(row["slot"]) // SLOTS_PER_EPOCH
                item = metadata.get((row["leader_identity"], epoch), {})
                row["client_type"] = item.get("client_type", "")
                row["vote_account"] = item.get("vote_account", "")
                row["client_type_id"] = item.get("client_type_id", "")
                row["client_type_reported"] = item.get(
                    "client_type_reported", ""
                )
                row["bam_cohort"] = item.get("bam_cohort", "")
                row["client_version"] = item.get("version", "")
                row["metadata_epoch"] = item.get("epoch", epoch)
                row["running_bam_current"] = item.get(
                    "running_bam_current", ""
                )
                row["bam_connection_rate_current"] = item.get(
                    "bam_connection_rate_current", ""
                )
                row["metadata_warning"] = item.get("warning", "")
                writer.writerow(row)


def main() -> None:
    args = parse_args()
    if args.workers <= 0:
        raise SystemExit("--workers must be positive")
    output_dir = args.output_dir or args.slots_csv.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = output_dir / "validator-history-cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    slots = load_slots(args.slots_csv)
    client_ids = load_client_ids(args.client_ids_csv)
    kobe_validators = load_kobe_validators(args.kobe_validators_json)
    vote_response = load_vote_accounts(args, output_dir)
    identity_map, candidate_counts = build_identity_map(vote_response)

    pairs = set()
    for row in slots:
        leader = row["leader_identity"]
        vote = identity_map.get(leader)
        if vote is None:
            kobe = kobe_validators.get(leader)
            if kobe and kobe.get("vote_account"):
                vote = {"votePubkey": kobe["vote_account"]}
        if vote:
            pairs.add((str(vote["votePubkey"]), int(row["slot"]) // SLOTS_PER_EPOCH))

    history = collect_history(
        pairs,
        history_url=args.history_url,
        cache_dir=cache_dir,
        workers=args.workers,
        timeout=args.timeout,
    )
    metadata = build_metadata(
        slots,
        identity_map,
        candidate_counts,
        history,
        client_ids,
        kobe_validators,
    )
    write_outputs(slots, metadata, output_dir, args.transactions_csv)

    mapped = sum(bool(item["vote_account"]) for item in metadata.values())
    classified = sum(bool(item["client_type"]) for item in metadata.values())
    print(
        f"Wrote metadata for {len(metadata)} leader/epoch pairs "
        f"({mapped} vote-account mappings, {classified} client classifications)"
    )


if __name__ == "__main__":
    main()
