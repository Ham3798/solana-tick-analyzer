#!/usr/bin/env python3
"""Render the nominal Scorch update-to-next-swap interval by client."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


PURPLE = "#8b5cf6"
INK = "#111827"
GREY = "#667085"
LIGHT_GREY = "#d9dee7"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--metrics-input", type=Path, required=True)
    parser.add_argument("--figure-output", type=Path, required=True)
    parser.add_argument("--minimum-n", type=int, default=50)
    return parser.parse_args()


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def render(rows: list[dict[str, str]], output: Path, minimum_n: int) -> None:
    plt.rcParams.update(
        {
            "font.family": ["Comic Sans MS", "Apple SD Gothic Neo", "DejaVu Sans"],
            "axes.edgecolor": "#b8bec8",
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )
    rows = [row for row in rows if int(row["same_slot_pairs"]) >= minimum_n]
    rows.sort(key=lambda row: float(row["gap_ms_p95_nominal"]))
    y = np.arange(len(rows))
    p50 = np.asarray([float(row["gap_ms_p50_nominal"]) for row in rows])
    p95 = np.asarray([float(row["gap_ms_p95_nominal"]) for row in rows])

    fig, axis = plt.subplots(figsize=(11.5, 6.8))
    axis.hlines(y, p50, p95, color=LIGHT_GREY, linewidth=5, zorder=1)
    for index, row in enumerate(rows):
        median = float(row["gap_ms_p50_nominal"])
        tail = float(row["gap_ms_p95_nominal"])
        is_bam = row["client"] in {"AgaveBam", "FireBAM"}
        color = PURPLE if is_bam else GREY
        axis.scatter(
            [median], [index], s=75, c="white", edgecolor=color, linewidth=2, zorder=2
        )
        axis.scatter(
            [tail],
            [index],
            s=140 if row["client"] == "FireBAM" else 125,
            c=color,
            marker="D" if row["client"] == "FireBAM" else "o",
            edgecolor="white",
            linewidth=1.2,
            zorder=2,
        )
        sample_note = (
            f" · n={int(row['same_slot_pairs']):,}"
            if int(row["same_slot_pairs"]) < 100
            else ""
        )
        axis.text(
            tail + 3,
            index,
            f"P50 {median:.0f} ms  ·  P95 {tail:.0f} ms{sample_note}",
            va="center",
            fontsize=11,
            color=color if is_bam else INK,
            fontweight="bold" if is_bam else "normal",
        )

    labels = ["AgaveBAM" if row["client"] == "AgaveBam" else row["client"] for row in rows]
    axis.set_yticks(y, labels)
    axis.set_xlabel("Nominal update → next same-slot swap interval (ms)", fontsize=12)
    axis.set_xlim(0, max(p95.max() * 1.35, 150))
    axis.grid(axis="x", color=LIGHT_GREY, linestyle="--", alpha=0.65)
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.tick_params(axis="y", length=0)

    fig.suptitle(
        "The scheduler changes the update-to-swap state-transition window",
        fontsize=19,
        fontweight="bold",
        y=0.975,
    )
    fig.text(
        0.5,
        0.915,
        "Scorch same-slot update → next swap · P50 to P95 · 350ms / 64-tick nominal conversion",
        ha="center",
        fontsize=10.5,
        color=GREY,
    )
    fig.text(
        0.5,
        0.035,
        "Recorded PoH positions, not wall-clock latency · filled point = P95 · hollow point = P50",
        ha="center",
        fontsize=9.5,
        color=GREY,
    )
    fig.tight_layout(rect=(0.07, 0.075, 0.97, 0.88))
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> None:
    args = parse_args()
    render(read_rows(args.metrics_input), args.figure_output, args.minimum_n)


if __name__ == "__main__":
    main()
