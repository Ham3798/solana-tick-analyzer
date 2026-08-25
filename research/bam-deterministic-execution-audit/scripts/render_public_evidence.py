#!/usr/bin/env python3
"""Render the public BAM evidence-chain figure from the committed summary."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


INK = "#111827"
PURPLE = "#8b5cf6"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def rounded_box(
    axis: plt.Axes,
    origin: tuple[float, float],
    width: float,
    height: float,
    title: str,
    color: str,
    note: str,
) -> None:
    x, y = origin
    axis.add_patch(
        FancyBboxPatch(
            (x, y),
            width,
            height,
            boxstyle="round,pad=0.02,rounding_size=0.03",
            facecolor=color,
            edgecolor=INK,
            linewidth=1.4,
        )
    )
    axis.text(x + width / 2, y + 0.19, title, ha="center", fontsize=13, fontweight="bold")
    axis.text(x + width / 2, y + 0.09, note, ha="center", fontsize=8.5, color="#596273")


def arrow(axis: plt.Axes, start: tuple[float, float], end: tuple[float, float]) -> None:
    axis.add_patch(
        FancyArrowPatch(
            start,
            end,
            arrowstyle="-|>",
            mutation_scale=15,
            linewidth=1.5,
            color=INK,
        )
    )


def main() -> None:
    args = parse_args()
    with args.summary.open(newline="", encoding="utf-8") as handle:
        evidence = next(csv.DictReader(handle))

    sampled = int(evidence["sampled_config_eligible_transactions"])
    successful = int(evidence["successful_transaction_queries"])
    found = int(evidence["public_mpp_evidence_found"])
    duration_count = int(evidence["batch_duration_observations"])
    duration_p50 = float(evidence["batch_duration_p50_ms"])

    plt.rcParams.update(
        {
            "font.family": ["Comic Sans MS", "Apple SD Gothic Neo", "DejaVu Sans"],
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )
    fig, axis = plt.subplots(figsize=(14, 5.5))
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1)
    axis.axis("off")
    stages = [
        ("Leader capability", "#fff4d6", "partial\npublic snapshots"),
        ("MPP ingress", "#e5f8f5", f"public\n{found}/{successful} successful queries"),
        ("Batch timing", "#e5f8f5", f"public\n{duration_count} durations · P50 {duration_p50:.1f}ms"),
        ("Ordered stream", "#fff4d6", "partial\nfull lineage not reconstructed"),
        ("Final outcome", "#e5f8f5", "public\nentry · tick · index"),
    ]
    centers = [0.1, 0.3, 0.5, 0.7, 0.9]
    for index, ((title, color, note), center) in enumerate(zip(stages, centers, strict=True)):
        rounded_box(axis, (center - 0.075, 0.35), 0.15, 0.3, title, color, note)
        if index < len(stages) - 1:
            arrow(axis, (center + 0.075, 0.5), (centers[index + 1] - 0.075, 0.5))

    axis.text(
        0.5,
        0.18,
        "Public MPP endpoints close the ingress gap for a subset; they still do not expose the complete ordered stream used for transaction-level compliance.",
        ha="center",
        fontsize=12,
        fontweight="bold",
        color=PURPLE,
    )
    fig.suptitle(
        "A public evidence chain exists—but it is not yet a full execution receipt",
        fontsize=22,
        fontweight="bold",
        y=0.985,
    )
    fig.text(
        0.5,
        0.91,
        f"{sampled} stratified signatures · {sampled-successful} rate-limited responses excluded from the path rate",
        ha="center",
        color="#667085",
        fontsize=10.5,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
