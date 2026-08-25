#!/usr/bin/env python3
"""Validate the compact BAM/MPP scheduling analysis bundle."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path


ANALYSIS_DIR = Path(__file__).resolve().parents[1]
METRICS_DIR = ANALYSIS_DIR / "data"


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    stream = read_rows(METRICS_DIR / "market_slot_stream_summary.csv")
    gaps = read_rows(METRICS_DIR / "client_gap_regularity.csv")
    transition_window = read_rows(METRICS_DIR / "client_state_transition_window.csv")
    client_profiles = read_rows(METRICS_DIR / "client_tick_profiles.csv")
    data_quality = read_rows(METRICS_DIR / "data_quality_summary.csv")
    artifact = json.loads((ANALYSIS_DIR / "artifact.json").read_text(encoding="utf-8"))

    stream_lookup = {(row["environment"], row["program"]): row for row in stream}
    gap_lookup = {(row["client"], row["program"]): row for row in gaps}
    transition_lookup = {row["client"]: row for row in transition_window}

    assert int(stream_lookup[("stable_bam", "Scorch")]["updates_per_market_slot_p50"].split(".")[0]) == 12
    assert round(100 * float(gap_lookup[("AgaveBam", "Scorch")]["market_slot_equal_gap_6_7_share"]), 1) == 74.4
    assert round(100 * float(gap_lookup[("AgaveBam", "Tessera")]["market_slot_equal_gap_6_7_share"]), 1) == 51.7
    assert int(transition_lookup["AgaveBam"]["same_slot_pairs"]) == 5_288
    assert float(transition_lookup["AgaveBam"]["gap_ms_p95_nominal"]) == 32.81
    assert float(transition_lookup["JitoLabs"]["gap_ms_p95_nominal"]) == 92.97
    assert float(transition_lookup["Firedancer"]["gap_ms_p95_nominal"]) == 136.72
    assert all(row["program"] == "Scorch" for row in transition_window)
    assert artifact["base_commit"].startswith("1a92579")
    assert artifact["sampled_slots"] == 7_200
    assert all(
        row["passed"] == "True"
        for row in data_quality
        if row["severity_if_failed"] == "critical"
    )

    profile_sums: dict[tuple[str, str], float] = defaultdict(float)
    profile_ticks: dict[tuple[str, str], set[int]] = defaultdict(set)
    for row in client_profiles:
        key = (row["client"], row["tx_type"])
        profile_sums[key] += float(row["share"])
        profile_ticks[key].add(int(row["tick"]))
    assert len(profile_sums) == 16
    assert all(abs(value - 1.0) < 1e-6 for value in profile_sums.values())
    assert all(ticks == set(range(64)) for ticks in profile_ticks.values())

    figures = [
        "fig01_many_solana_clocks.png",
        "fig05_client_scheduler_fingerprints.png",
        "fig05_market_slot_tick_profiles.png",
        "fig06_client_update_regularity.png",
        "fig07_state_transition_window.png",
    ]
    assert all((ANALYSIS_DIR / "figures" / name).exists() for name in figures)

    print("PASSED: BAM analysis metrics and figures validated")


if __name__ == "__main__":
    main()
