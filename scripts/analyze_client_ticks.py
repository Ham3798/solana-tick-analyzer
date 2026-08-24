#!/usr/bin/env python3
"""Compare block-normalized tick distributions across validator client groups."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib.pyplot as plt


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "transactions_csv",
        type=Path,
        nargs="+",
        help="one or more transaction CSV files to combine",
    )
    parser.add_argument("--output", type=Path, default=Path("client-tick-distribution.png"))
    parser.add_argument("--summary", type=Path, default=Path("client-tick-summary.csv"))
    parser.add_argument("--group-by", default="client_type")
    parser.add_argument(
        "--group-labels",
        type=Path,
        help=(
            "optional JSON object mapping group keys to display labels; "
            "summary CSV keys remain unchanged"
        ),
    )
    parser.add_argument("--ticks-per-slot", type=int, default=64)
    parser.add_argument("--include-votes", action="store_true")
    parser.add_argument("--successful-only", action="store_true")
    parser.add_argument("--include-unclassified", action="store_true")
    parser.add_argument("--min-blocks", type=int, default=4)
    parser.add_argument(
        "--min-leaders",
        type=int,
        default=2,
        help=(
            "minimum distinct leaders required for the shared-y-axis comparison; "
            "smaller groups use independent-y-axis panels (default: 2)"
        ),
    )
    parser.add_argument("--title")
    return parser.parse_args()


def load_group_labels(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    with path.open(encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in raw.items()
    ):
        raise SystemExit("--group-labels must contain a JSON object of string labels")
    return {key: value.strip() for key, value in raw.items() if value.strip()}


def display_group(group: str, group_labels: dict[str, str]) -> str:
    if group in group_labels:
        return group_labels[group]
    if group_labels and len(group) > 20:
        return f"{group[:8]}…{group[-6:]}"
    return group


def truthy(value: str) -> bool:
    return value.strip().lower() in {"true", "1", "yes"}


def load_blocks(
    args: argparse.Namespace,
) -> tuple[
    dict[str, dict[int, Counter[int]]],
    dict[str, set[str]],
]:
    blocks: dict[str, dict[int, Counter[int]]] = defaultdict(
        lambda: defaultdict(Counter)
    )
    leaders: dict[str, set[str]] = defaultdict(set)

    for transactions_csv in args.transactions_csv:
        with transactions_csv.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            required = {
                "slot",
                "leader_identity",
                "tick_in_slot",
                "is_vote",
                "success",
                args.group_by,
            }
            missing = required.difference(reader.fieldnames or [])
            if missing:
                raise SystemExit(
                    f"{transactions_csv} is missing columns: "
                    f"{', '.join(sorted(missing))}"
                )

            for row in reader:
                if not row["tick_in_slot"]:
                    continue
                if not args.include_votes and truthy(row["is_vote"]):
                    continue
                if args.successful_only and not truthy(row["success"]):
                    continue

                group = row[args.group_by].strip()
                if not group:
                    if not args.include_unclassified:
                        continue
                    group = "Unclassified"

                tick = int(row["tick_in_slot"])
                if not 0 <= tick < args.ticks_per_slot:
                    continue
                slot = int(row["slot"])
                blocks[group][slot][tick] += 1
                leaders[group].add(row["leader_identity"])

    if not blocks:
        raise SystemExit("No matching transaction rows found")
    return blocks, leaders


def normalize(counter: Counter[int], ticks_per_slot: int) -> list[float]:
    total = sum(counter.values())
    if total == 0:
        return [0.0] * ticks_per_slot
    return [counter[tick] / total for tick in range(ticks_per_slot)]


def percentile_tick(distribution: list[float], percentile: float) -> int:
    cumulative = 0.0
    for tick, fraction in enumerate(distribution):
        cumulative += fraction
        if cumulative >= percentile:
            return tick
    return len(distribution) - 1


def summarize(
    args: argparse.Namespace,
    blocks: dict[str, dict[int, Counter[int]]],
    leaders: dict[str, set[str]],
) -> tuple[list[dict[str, object]], dict[str, dict[str, object]]]:
    summaries = []
    plot_data: dict[str, dict[str, object]] = {}
    for group, group_blocks in sorted(blocks.items()):
        if len(group_blocks) < args.min_blocks:
            continue
        slots = sorted(group_blocks)
        distributions = [
            normalize(group_blocks[slot], args.ticks_per_slot) for slot in slots
        ]
        totals = [sum(group_blocks[slot].values()) for slot in slots]
        mean_distribution = [
            statistics.fmean(row[tick] for row in distributions)
            for tick in range(args.ticks_per_slot)
        ]
        standard_errors = []
        for tick in range(args.ticks_per_slot):
            values = [row[tick] for row in distributions]
            standard_errors.append(
                statistics.stdev(values) / math.sqrt(len(values))
                if len(values) > 1
                else 0.0
            )

        mean_tick = sum(
            tick * fraction for tick, fraction in enumerate(mean_distribution)
        )
        quarter = args.ticks_per_slot // 4
        quarter_shares = [
            sum(mean_distribution[index * quarter : (index + 1) * quarter])
            for index in range(4)
        ]
        summaries.append(
            {
                "client_group": group,
                "blocks": len(slots),
                "leaders": len(leaders[group]),
                "transactions": sum(totals),
                "mean_transactions_per_block": f"{statistics.fmean(totals):.3f}",
                "median_transactions_per_block": f"{statistics.median(totals):.3f}",
                "mean_tick": f"{mean_tick:.3f}",
                "p50_tick": percentile_tick(mean_distribution, 0.5),
                "p90_tick": percentile_tick(mean_distribution, 0.9),
                "share_ticks_0_15": f"{quarter_shares[0]:.6f}",
                "share_ticks_16_31": f"{quarter_shares[1]:.6f}",
                "share_ticks_32_47": f"{quarter_shares[2]:.6f}",
                "share_ticks_48_63": f"{quarter_shares[3]:.6f}",
                "first_slot": slots[0],
                "last_slot": slots[-1],
            }
        )
        plot_data[group] = {
            "mean": mean_distribution,
            "se": standard_errors,
            "blocks": len(slots),
            "leaders": len(leaders[group]),
        }

    if not summaries:
        raise SystemExit(f"No group has at least {args.min_blocks} blocks")
    summaries.sort(key=lambda row: (-int(row["blocks"]), str(row["client_group"])))
    return summaries, plot_data


def write_summary(path: Path, summaries: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summaries[0]))
        writer.writeheader()
        writer.writerows(summaries)


def plot(
    args: argparse.Namespace,
    summaries: list[dict[str, object]],
    plot_data: dict[str, dict[str, object]],
    group_labels: dict[str, str],
) -> None:
    groups = [str(row["client_group"]) for row in summaries]
    shared_groups = [
        group
        for group in groups
        if int(plot_data[group]["leaders"]) >= args.min_leaders
    ]
    small_sample_groups = [group for group in groups if group not in shared_groups]
    if not shared_groups:
        raise SystemExit(
            f"No group has at least {args.min_leaders} distinct leaders for the "
            "shared-y-axis comparison"
        )

    ticks = list(range(args.ticks_per_slot))
    if small_sample_groups:
        small_sample_columns = min(3, len(small_sample_groups))
        small_sample_rows = math.ceil(
            len(small_sample_groups) / small_sample_columns
        )
        figure_height = 8.5 + 1.8 * small_sample_rows
        fig = plt.figure(figsize=(12, figure_height))
        grid = fig.add_gridspec(
            2 + small_sample_rows,
            small_sample_columns,
            height_ratios=[2, 1] + [1.35] * small_sample_rows,
            hspace=0.46,
            wspace=0.28,
        )
        density_axis = fig.add_subplot(grid[0, :])
        cumulative_axis = fig.add_subplot(grid[1, :], sharex=density_axis)
        small_sample_axes = [
            fig.add_subplot(
                grid[2 + index // small_sample_columns, index % small_sample_columns]
            )
            for index in range(len(small_sample_groups))
        ]
    else:
        fig, (density_axis, cumulative_axis) = plt.subplots(
            2,
            1,
            figsize=(12, 8),
            sharex=True,
            gridspec_kw={"height_ratios": [2, 1]},
        )
        small_sample_axes = []

    colors = plt.get_cmap("tab10").colors
    group_colors = {
        group: colors[index % len(colors)] for index, group in enumerate(groups)
    }

    for group in shared_groups:
        data = plot_data[group]
        mean = data["mean"]
        se = data["se"]
        color = group_colors[group]
        label = (
            f"{display_group(group, group_labels)} "
            f"({data['blocks']} blocks, {data['leaders']} leaders)"
        )
        density_axis.plot(ticks, mean, color=color, linewidth=1.8, label=label)
        lower = [max(0.0, value - 1.96 * error) for value, error in zip(mean, se)]
        upper = [value + 1.96 * error for value, error in zip(mean, se)]
        density_axis.fill_between(ticks, lower, upper, color=color, alpha=0.12)

        cumulative = []
        total = 0.0
        for value in mean:
            total += value
            cumulative.append(total)
        cumulative_axis.plot(ticks, cumulative, color=color, linewidth=1.8)

    for group, axis in zip(small_sample_groups, small_sample_axes):
        data = plot_data[group]
        mean = data["mean"]
        se = data["se"]
        color = group_colors[group]
        lower = [max(0.0, value - 1.96 * error) for value, error in zip(mean, se)]
        upper = [value + 1.96 * error for value, error in zip(mean, se)]
        axis.plot(ticks, mean, color=color, linewidth=1.6)
        axis.fill_between(ticks, lower, upper, color=color, alpha=0.12)
        axis.set_title(
            f"{display_group(group, group_labels)}\n"
            f"{data['blocks']} blocks, {data['leaders']} leaders",
            fontsize=10,
        )
        axis.set_xlabel("Tick")
        axis.set_ylabel("Mean fraction")
        axis.grid(alpha=0.25)

    transaction_label = "all transactions" if args.include_votes else "non-vote transactions"
    title = args.title or (
        f"Block-normalized tick distribution by {args.group_by.replace('_', ' ')}"
    )
    fig.suptitle(title, fontsize=15)
    density_axis.set_ylabel(f"Mean fraction of {transaction_label} per block")
    density_axis.legend(loc="upper left", fontsize=9)
    density_axis.grid(alpha=0.25)
    cumulative_axis.set_ylabel("Cumulative fraction")
    if not small_sample_groups:
        cumulative_axis.set_xlabel(f"Tick in slot (0-{args.ticks_per_slot - 1})")
    cumulative_axis.set_ylim(0, 1.02)
    cumulative_axis.grid(alpha=0.25)
    if small_sample_groups:
        cumulative_axis.set_title(
            f"Shared-y-axis groups: at least {args.min_leaders} distinct leaders",
            fontsize=10,
        )
    fig.text(
        0.5,
        0.01,
        "Shading is a descriptive 95% normal interval across blocks; consecutive "
        "leader slots are not independent. Small-sample panels use independent "
        "y-axes.",
        ha="center",
        fontsize=9,
    )
    if small_sample_groups:
        fig.subplots_adjust(left=0.08, right=0.98, bottom=0.09, top=0.92)
    else:
        fig.tight_layout(rect=(0, 0.04, 1, 0.96))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=180)
    print(f"Wrote {args.output}")


def main() -> None:
    args = parse_args()
    if args.ticks_per_slot <= 0:
        raise SystemExit("--ticks-per-slot must be positive")
    if args.min_blocks <= 0:
        raise SystemExit("--min-blocks must be positive")
    if args.min_leaders <= 0:
        raise SystemExit("--min-leaders must be positive")
    group_labels = load_group_labels(args.group_labels)
    blocks, leaders = load_blocks(args)
    summaries, plot_data = summarize(args, blocks, leaders)
    write_summary(args.summary, summaries)
    print(f"Wrote {args.summary}")
    plot(args, summaries, plot_data, group_labels)


if __name__ == "__main__":
    main()
