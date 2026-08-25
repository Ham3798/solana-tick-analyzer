#!/usr/bin/env python3
"""Validate the update-stream revision of the BAM deterministic execution report."""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path


REPORT_DIR = Path(__file__).resolve().parents[1]
METRICS_DIR = REPORT_DIR / "data"


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    report = (REPORT_DIR / "report.md").read_text(encoding="utf-8")
    stream = read_rows(METRICS_DIR / "market_slot_stream_summary.csv")
    gaps = read_rows(METRICS_DIR / "client_gap_regularity.csv")
    freshness = read_rows(METRICS_DIR / "state_freshness_summary.csv")
    public_evidence = read_rows(METRICS_DIR / "public_evidence_summary.csv")[0]
    client_profiles = read_rows(METRICS_DIR / "client_tick_profiles.csv")
    data_quality = read_rows(METRICS_DIR / "data_quality_summary.csv")
    artifact = json.loads((REPORT_DIR / "artifact.json").read_text(encoding="utf-8"))

    stream_lookup = {(row["environment"], row["program"]): row for row in stream}
    gap_lookup = {(row["client"], row["program"]): row for row in gaps}
    fresh_lookup = {(row["environment"], row["program"]): row for row in freshness}

    assert int(stream_lookup[("stable_bam", "Scorch")]["updates_per_market_slot_p50"].split(".")[0]) == 12
    assert round(100 * float(gap_lookup[("AgaveBam", "Scorch")]["market_slot_equal_gap_6_7_share"]), 1) == 74.4
    assert round(100 * float(gap_lookup[("AgaveBam", "Tessera")]["market_slot_equal_gap_6_7_share"]), 1) == 51.7
    assert round(100 * float(fresh_lookup[("stable_bam", "Scorch")]["within_8_ticks_share"]), 1) == 99.2
    assert float(fresh_lookup[("stable_bam", "Tessera")]["state_age_p95"]) == 71.0
    assert int(public_evidence["sampled_config_eligible_transactions"]) == 420
    assert int(public_evidence["successful_transaction_queries"]) == 394
    assert int(public_evidence["public_mpp_evidence_found"]) == 305
    assert round(float(public_evidence["batch_duration_p50_ms"]), 1) == 15.5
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

    images = re.findall(r"!\[[^]]*\]\(([^)]+)\)", report)
    assert len(images) == 9
    assert all((REPORT_DIR / image).exists() for image in images)
    for number in range(1, 10):
        assert f"Figure {number}." in report

    required = [
        "같은 거래 흐름이 여덟 scheduler를 만났다",
        "가장 빠른 경로보다 선택적인 실행 구간",
        "규칙은 보이지만 아직 receipt는 없다",
        "254,818건",
        "6–7 tick",
        "PTPU ingress",
        "상태 신선도",
        "ordered stream",
        "이식성",
    ]
    assert not [phrase for phrase in required if phrase not in report]
    forbidden = [
        "6.28-tick",
        "MPP 공식 주기는 6~7 tick",
        "74.4%의 MPP 준수율",
        "BAM이 역선택을 줄였다",
        "BAM이 더 좋은 호가를 만들었다",
        "균일하게 도착한 traffic도 validator client와 scheduler를 만나",
        "ordinary swap",
        "BAM-listed",
        "execution surface",
        "rule determinism",
        "recorded-position regularity",
        "application outcome stability",
        "MPP 등록 조건 일치 update",
    ]
    assert not [phrase for phrase in forbidden if phrase in report]
    assert "부록" not in report
    assert "Figure 10" not in report
    assert len(report.split()) >= 5_000

    print("PASSED: report grain, metrics, figures, claim boundaries, and length validated")


if __name__ == "__main__":
    main()
