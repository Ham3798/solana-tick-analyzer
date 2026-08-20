#!/usr/bin/env python3
"""Plot transaction counts by tick from the Rust analyzer CSV output."""

from __future__ import annotations

import argparse
import csv
import math
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib.pyplot as plt


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transactions_csv", type=Path)
    parser.add_argument("--output", type=Path, default=Path("ticks.png"))
    parser.add_argument(
        "--group-by",
        choices=("leader_identity", "client_type"),
        default="leader_identity",
    )
    parser.add_argument("--ticks-per-slot", type=int, default=64)
    parser.add_argument(
        "--use-slot-delay",
        action="store_true",
        help="Use x=tick+ticks_per_slot*slot_delay (requires probe target_slot metadata).",
    )
    parser.add_argument("--min-slot-delay", type=int, default=0)
    parser.add_argument("--max-slot-delay", type=int, default=1)
    parser.add_argument("--exclude-votes", action="store_true")
    parser.add_argument("--successful-only", action="store_true")
    parser.add_argument(
        "--include-unclassified",
        action="store_true",
        help="Keep rows whose selected grouping field is empty.",
    )
    parser.add_argument("--title", default=None)
    return parser.parse_args()


def truthy(value: str) -> bool:
    return value.strip().lower() in {"true", "1", "yes"}


def load_counts(args: argparse.Namespace):
    counts: dict[str, Counter[tuple[int, int | None]]] = defaultdict(Counter)
    totals: Counter[str] = Counter()

    with args.transactions_csv.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        required = {"tick_in_slot", args.group_by, "is_vote", "success", "slot_delay"}
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise SystemExit(f"CSV is missing columns: {', '.join(sorted(missing))}")

        for row in reader:
            if not row["tick_in_slot"]:
                continue
            if args.exclude_votes and truthy(row["is_vote"]):
                continue
            if args.successful_only and not truthy(row["success"]):
                continue

            group = row[args.group_by].strip()
            if not group:
                if not args.include_unclassified:
                    continue
                group = "Unclassified"

            tick = int(row["tick_in_slot"])
            delay: int | None = None
            x = tick
            if args.use_slot_delay:
                if not row["slot_delay"]:
                    continue
                delay = int(row["slot_delay"])
                if not args.min_slot_delay <= delay <= args.max_slot_delay:
                    continue
                x = tick + args.ticks_per_slot * delay

            counts[group][(x, delay)] += 1
            totals[group] += 1

    if not counts:
        raise SystemExit(
            "No plottable rows found. For --use-slot-delay, transactions must contain "
            "the rate-latency probe memo with target_slot."
        )
    return counts, totals


def plot(args: argparse.Namespace, counts, totals) -> None:
    groups = sorted(counts, key=lambda group: (-totals[group], group))
    columns = 2 if len(groups) > 1 else 1
    rows = math.ceil(len(groups) / columns)
    fig, axes = plt.subplots(
        rows,
        columns,
        figsize=(8 * columns, 3.8 * rows),
        sharex=True,
        squeeze=False,
    )

    colors = ["#ff6b6b", "#4ecdc4", "#5b8ff9", "#f6bd16", "#9270ca"]
    if args.use_slot_delay:
        min_x = args.ticks_per_slot * args.min_slot_delay
        max_x = args.ticks_per_slot * (args.max_slot_delay + 1) - 1
    else:
        min_x = 0
        max_x = args.ticks_per_slot - 1

    for index, group in enumerate(groups):
        axis = axes[index // columns][index % columns]
        if args.use_slot_delay:
            for delay in range(args.min_slot_delay, args.max_slot_delay + 1):
                xs = list(range(args.ticks_per_slot * delay, args.ticks_per_slot * (delay + 1)))
                ys = [counts[group][(x, delay)] for x in xs]
                axis.bar(
                    xs,
                    ys,
                    width=0.9,
                    color=colors[(delay - args.min_slot_delay) % len(colors)],
                    edgecolor="black",
                    linewidth=0.35,
                    label=f"slot_delay = {delay}",
                )
            for delay in range(args.min_slot_delay + 1, args.max_slot_delay + 1):
                axis.axvline(
                    args.ticks_per_slot * delay - 0.5,
                    color="#4a90e2",
                    linestyle="--",
                    linewidth=1.4,
                )
            axis.legend(loc="upper right")
        else:
            xs = list(range(args.ticks_per_slot))
            ys = [counts[group][(x, None)] for x in xs]
            axis.bar(xs, ys, width=0.9, color="#4ecdc4", edgecolor="black", linewidth=0.35)

        axis.set_title(f"{group} ({totals[group]} txs)", fontweight="bold")
        axis.set_ylabel("Number of transactions")
        axis.set_xlim(min_x - 0.75, max_x + 0.75)
        axis.grid(axis="y", linestyle="--", alpha=0.3)

    for index in range(len(groups), rows * columns):
        axes[index // columns][index % columns].set_visible(False)

    x_label = (
        f"tick across slot delays ({min_x}-{max_x})"
        if args.use_slot_delay
        else f"tick in slot (0-{args.ticks_per_slot - 1})"
    )
    for axis in axes[-1]:
        if axis.get_visible():
            axis.set_xlabel(x_label)

    title = args.title or f"Ticks for transactions per {args.group_by.replace('_', ' ')}"
    fig.suptitle(title, fontsize=17)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=180)
    print(f"Wrote {args.output}")


def main() -> None:
    args = parse_args()
    if args.ticks_per_slot <= 0:
        raise SystemExit("--ticks-per-slot must be positive")
    if args.min_slot_delay > args.max_slot_delay:
        raise SystemExit("--min-slot-delay must be <= --max-slot-delay")
    counts, totals = load_counts(args)
    plot(args, counts, totals)


if __name__ == "__main__":
    main()

