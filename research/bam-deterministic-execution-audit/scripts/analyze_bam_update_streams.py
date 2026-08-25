#!/usr/bin/env python3
"""Analyze BAM update streams at the market-slot grain and render report figures.

The public ledger does not attest that a transaction entered through MPP's PTPU.
Accordingly, this script calls the rows "config-associated update candidates" and
uses a market-slot as the primary unit. Duplicate candidates recorded at the same
tick are collapsed when measuring checkpoint positions and adjacent tick gaps.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median

import matplotlib.pyplot as plt
import numpy as np


CORAL = "#ff6b6b"
TEAL = "#4ecdc4"
PURPLE = "#8b5cf6"
INK = "#111827"
GREY = "#667085"
GRID = "#d9dee7"
PROGRAMS = ["BisonFi", "Scorch", "Tessera"]
ENVIRONMENTS = ["stable_bam", "stable_other"]
ENV_LABELS = {"stable_bam": "BAM-listed", "stable_other": "non-BAM control"}
CLIENT_REMAP = {
    "Unknown(8)": "Rakurai",
    "Unknown(9)": "HarmonicFiredancer",
    "Unknown(10)": "HarmonicAgave",
    "Unknown(11)": "HarmonicFrankendancer",
    "Unknown(12)": "FireBAM",
}
CLIENTS = [
    "AgaveBam",
    "FireBAM",
    "JitoLabs",
    "HarmonicAgave",
    "Frankendancer",
    "Firedancer",
    "HarmonicFrankendancer",
    "Rakurai",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input-dir",
        type=Path,
        help="raw analysis directory containing labeled_transactions.csv and update_swap_pairs.csv",
    )
    parser.add_argument(
        "--from-metrics",
        action="store_true",
        help="render figures from the committed compact metric CSVs instead of raw rows",
    )
    parser.add_argument("--figure-dir", type=Path, required=True)
    parser.add_argument("--metrics-dir", type=Path, required=True)
    args = parser.parse_args()
    if not args.from_metrics and args.input_dir is None:
        parser.error("--input-dir is required unless --from-metrics is used")
    return args


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"refusing to write empty CSV: {path}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def percentile(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    return float(np.percentile(np.asarray(values, dtype=float), q))


def style() -> None:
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


def add_title(fig: plt.Figure, title: str, subtitle: str, y: float = 0.995) -> None:
    fig.suptitle(title, fontsize=22, fontweight="bold", y=y)
    fig.text(0.5, y - 0.035, subtitle, ha="center", va="top", fontsize=10.5, color=GREY)


def explode_updates(rows: list[dict[str, str]]) -> list[dict]:
    exploded: list[dict] = []
    for row in rows:
        if (
            row["program"] not in PROGRAMS
            or row["environment"] not in ENVIRONMENTS
            or row["tx_type"] != "maker_update"
            or row["success"] != "True"
            or row["mpp_config_exact"] != "True"
        ):
            continue
        markets = [value.strip() for value in row["market_ids"].split("|") if value.strip()]
        for market_id in markets:
            exploded.append(
                {
                    "program": row["program"],
                    "market_id": market_id,
                    "slot": int(row["slot"]),
                    "tick": int(row["tick_in_slot"]),
                    "environment": row["environment"],
                    "client": CLIENT_REMAP.get(row["client_id_current"], row["client_id_current"]),
                    "leader_identity": row["leader_identity"],
                    "signature": row["signature"],
                }
            )
    return exploded


def market_slot_groups(rows: list[dict], by_client: bool = False) -> dict[tuple, list[dict]]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        prefix = (row["client"],) if by_client else (row["environment"],)
        key = prefix + (row["program"], row["market_id"], row["slot"])
        groups[key].append(row)
    return groups


def stream_summary(rows: list[dict]) -> list[dict]:
    groups = market_slot_groups(rows)
    result: list[dict] = []
    for environment in ENVIRONMENTS:
        for program in PROGRAMS:
            selected = [group for key, group in groups.items() if key[0] == environment and key[1] == program]
            if not selected:
                continue
            candidate_counts = [len(group) for group in selected]
            distinct_counts = [len({row["tick"] for row in group}) for group in selected]
            duplicate_counts = [a - b for a, b in zip(candidate_counts, distinct_counts, strict=True)]
            result.append(
                {
                    "environment": environment,
                    "program": program,
                    "update_candidate_rows": sum(candidate_counts),
                    "market_slots": len(selected),
                    "updates_per_market_slot_p50": round(percentile(candidate_counts, 50), 3),
                    "updates_per_market_slot_p95": round(percentile(candidate_counts, 95), 3),
                    "updates_per_market_slot_p99": round(percentile(candidate_counts, 99), 3),
                    "updates_per_market_slot_max": max(candidate_counts),
                    "distinct_ticks_per_market_slot_p50": round(percentile(distinct_counts, 50), 3),
                    "distinct_ticks_per_market_slot_p95": round(percentile(distinct_counts, 95), 3),
                    "same_tick_excess_share": round(sum(duplicate_counts) / sum(candidate_counts), 6),
                }
            )
    return result


def tick_profiles(rows: list[dict]) -> list[dict]:
    groups = market_slot_groups(rows)
    profiles: list[dict] = []
    for environment in ENVIRONMENTS:
        for program in PROGRAMS:
            totals = np.zeros(64, dtype=float)
            count = 0
            for key, group in groups.items():
                if key[0] != environment or key[1] != program:
                    continue
                ticks = sorted({row["tick"] for row in group})
                if not ticks:
                    continue
                count += 1
                weight = 1.0 / len(ticks)
                for tick in ticks:
                    totals[tick] += weight
            shares = totals / count if count else totals
            for tick, share in enumerate(shares):
                profiles.append(
                    {
                        "environment": environment,
                        "program": program,
                        "market_slots": count,
                        "tick": tick,
                        "market_slot_equal_share": round(float(share), 8),
                    }
                )
    return profiles


def client_gap_regularity(rows: list[dict]) -> list[dict]:
    groups = market_slot_groups(rows, by_client=True)
    result: list[dict] = []
    for client in CLIENTS:
        for program in PROGRAMS:
            slot_shares: list[float] = []
            all_gaps: list[int] = []
            market_slots = 0
            for key, group in groups.items():
                if key[0] != client or key[1] != program:
                    continue
                market_slots += 1
                ticks = sorted({row["tick"] for row in group})
                gaps = [right - left for left, right in zip(ticks, ticks[1:])]
                if gaps:
                    slot_shares.append(sum(gap in {6, 7} for gap in gaps) / len(gaps))
                    all_gaps.extend(gaps)
            if market_slots == 0:
                continue
            result.append(
                {
                    "client": client,
                    "program": program,
                    "market_slots": market_slots,
                    "market_slots_with_gap": len(slot_shares),
                    "adjacent_distinct_tick_gaps": len(all_gaps),
                    "market_slot_equal_gap_6_7_share": round(float(np.mean(slot_shares)) if slot_shares else 0.0, 6),
                    "pooled_gap_6_7_share": round(sum(gap in {6, 7} for gap in all_gaps) / len(all_gaps), 6) if all_gaps else 0.0,
                    "pooled_gap_median": round(float(median(all_gaps)), 3) if all_gaps else "",
                }
            )
    return result


def state_freshness(rows: list[dict[str, str]]) -> list[dict]:
    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if row["program"] in PROGRAMS and row["environment"] in ENVIRONMENTS:
            grouped[(row["program"], row["environment"])].append(row)
    result: list[dict] = []
    for program in PROGRAMS:
        for environment in ENVIRONMENTS:
            group = grouped[(program, environment)]
            ages = [int(row["state_age_ticks"]) for row in group]
            result.append(
                {
                    "program": program,
                    "environment": environment,
                    "paired_swaps": len(group),
                    "state_age_p50": round(percentile(ages, 50), 3),
                    "state_age_p95": round(percentile(ages, 95), 3),
                    "state_age_p99": round(percentile(ages, 99), 3),
                    "within_8_ticks_share": round(sum(age <= 8 for age in ages) / len(ages), 6),
                    "within_16_ticks_share": round(sum(age <= 16 for age in ages) / len(ages), 6),
                    "same_slot_share": round(sum(row["same_slot"] == "True" for row in group) / len(group), 6),
                }
            )
    return result


def render_stream_grain(summary: list[dict], output: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(15, 6.8), sharey=True)
    for axis, environment in zip(axes, ENVIRONMENTS, strict=True):
        selected = [row for row in summary if row["environment"] == environment]
        y = np.arange(len(PROGRAMS))
        for index, row in enumerate(selected):
            p50 = float(row["updates_per_market_slot_p50"])
            p95 = float(row["updates_per_market_slot_p95"])
            distinct_p50 = float(row["distinct_ticks_per_market_slot_p50"])
            distinct_p95 = float(row["distinct_ticks_per_market_slot_p95"])
            axis.plot([p50, p95], [index + 0.12, index + 0.12], color=CORAL, linewidth=5, solid_capstyle="round")
            axis.scatter([p50, p95], [index + 0.12, index + 0.12], color=CORAL, s=55, zorder=3)
            axis.plot([distinct_p50, distinct_p95], [index - 0.12, index - 0.12], color=TEAL, linewidth=5, solid_capstyle="round")
            axis.scatter([distinct_p50, distinct_p95], [index - 0.12, index - 0.12], color=TEAL, s=55, zorder=3)
            axis.text(p95 + 0.35, index + 0.12, f"{p50:g}–{p95:g}", va="center", fontsize=9, color=CORAL)
            axis.text(distinct_p95 + 0.35, index - 0.12, f"{distinct_p50:g}–{distinct_p95:g}", va="center", fontsize=9, color=TEAL)
        axis.set_yticks(y, PROGRAMS)
        axis.invert_yaxis()
        axis.set_title(ENV_LABELS[environment], fontsize=15, fontweight="bold", color=PURPLE if environment == "stable_bam" else INK)
        axis.set_xlabel("per market-slot: P50 → P95")
        axis.set_xlim(0, 22)
        axis.grid(axis="x", linestyle="--", alpha=0.5, color=GRID)
        axis.spines[["top", "right", "left"]].set_visible(False)
    axes[0].plot([], [], color=CORAL, linewidth=5, label="update candidates")
    axes[0].plot([], [], color=TEAL, linewidth=5, label="distinct recorded ticks")
    axes[0].legend(frameon=False, loc="lower right")
    add_title(
        fig,
        "An update stream is not one transaction per market per slot",
        "Successful config-associated update candidates · market×slot is the unit · labels show P50–P95",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_tick_profiles(profiles: list[dict], output: Path) -> None:
    fig, axes = plt.subplots(3, 1, figsize=(15, 10.5), sharex=True)
    for axis, program in zip(axes, PROGRAMS, strict=True):
        for environment, color, linestyle in [
            ("stable_bam", CORAL, "-"),
            ("stable_other", TEAL, "--"),
        ]:
            selected = sorted(
                [row for row in profiles if row["program"] == program and row["environment"] == environment],
                key=lambda row: int(row["tick"]),
            )
            x = [int(row["tick"]) for row in selected]
            y = [100 * float(row["market_slot_equal_share"]) for row in selected]
            n = int(selected[0]["market_slots"])
            axis.step(x, y, where="mid", color=color, linestyle=linestyle, linewidth=2.2, label=f"{ENV_LABELS[environment]} (n={n:,} market-slots)")
        axis.set_title(program, fontsize=15, fontweight="bold")
        axis.set_ylabel("mean share\nwithin market-slot (%)")
        axis.set_xlim(-0.5, 63.5)
        axis.set_ylim(bottom=0)
        axis.grid(linestyle="--", alpha=0.45, color=GRID)
        axis.spines[["top", "right"]].set_visible(False)
        axis.legend(frameon=False, fontsize=9, loc="upper right")
    axes[-1].set_xlabel("PoH tick in the current 350ms slot (0–63)")
    add_title(
        fig,
        "BAM-listed market streams revisit a smaller set of execution checkpoints",
        "Each market-slot has equal weight · same-tick duplicate candidates collapsed · this is outcome position, not PTPU arrival",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_client_regularity(rows: list[dict], output: Path) -> None:
    matrix = np.full((len(CLIENTS), len(PROGRAMS)), np.nan)
    sample_matrix = np.zeros_like(matrix)
    lookup = {(row["client"], row["program"]): row for row in rows}
    for i, client in enumerate(CLIENTS):
        for j, program in enumerate(PROGRAMS):
            row = lookup.get((client, program))
            if row:
                matrix[i, j] = 100 * float(row["market_slot_equal_gap_6_7_share"])
                sample_matrix[i, j] = int(row["market_slots_with_gap"])
    fig, axis = plt.subplots(figsize=(11.5, 8.2))
    image = axis.imshow(matrix, cmap="YlOrRd", vmin=0, vmax=80, aspect="auto")
    for i in range(len(CLIENTS)):
        for j in range(len(PROGRAMS)):
            if np.isnan(matrix[i, j]):
                continue
            axis.text(j, i - 0.08, f"{matrix[i, j]:.1f}%", ha="center", va="center", fontsize=11, fontweight="bold", color=INK)
            axis.text(j, i + 0.20, f"n={int(sample_matrix[i, j]):,}", ha="center", va="center", fontsize=8, color=GREY)
    axis.set_xticks(np.arange(len(PROGRAMS)), PROGRAMS, fontsize=11)
    axis.set_yticks(np.arange(len(CLIENTS)), CLIENTS, fontsize=10)
    for label in axis.get_yticklabels()[:2]:
        label.set_color(PURPLE)
        label.set_fontweight("bold")
    axis.set_xlabel("program update stream")
    axis.set_ylabel("current validator-client label (historical proxy)")
    colorbar = fig.colorbar(image, ax=axis, fraction=0.035, pad=0.03)
    colorbar.set_label("market-slot-equal share of adjacent distinct-tick gaps equal to 6 or 7 (%)")
    add_title(
        fig,
        "The strongest short-interval checkpoint regularity sits in AgaveBAM",
        "Same-tick duplicates collapsed · n is market-slots with at least two distinct checkpoints · FireBAM remains a small sample",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.91))
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_state_freshness(rows: list[dict], output: Path) -> None:
    lookup = {(row["program"], row["environment"]): row for row in rows}
    fig, axes = plt.subplots(1, 2, figsize=(15, 6.8))
    y = np.arange(len(PROGRAMS))
    for offset, environment, color in [(-0.13, "stable_bam", CORAL), (0.13, "stable_other", TEAL)]:
        for index, program in enumerate(PROGRAMS):
            row = lookup[(program, environment)]
            p50 = float(row["state_age_p50"])
            p95 = float(row["state_age_p95"])
            axes[0].plot([p50, p95], [index + offset, index + offset], color=color, linewidth=4.5, solid_capstyle="round")
            axes[0].scatter([p50, p95], [index + offset, index + offset], color=color, s=52, zorder=3)
            axes[0].text(p95 + 1.4, index + offset, f"{p50:g}–{p95:g}", va="center", fontsize=9, color=color)
        values = [100 * float(lookup[(program, environment)]["within_8_ticks_share"]) for program in PROGRAMS]
        axes[1].barh(y + offset, values, height=0.22, color=color, alpha=0.95, label=ENV_LABELS[environment])
        for index, value in enumerate(values):
            axes[1].text(value + 1.0, index + offset, f"{value:.1f}%", va="center", fontsize=9, color=color)
    axes[0].set_yticks(y, PROGRAMS)
    axes[1].set_yticks(y, PROGRAMS)
    for axis in axes:
        axis.invert_yaxis()
        axis.grid(axis="x", linestyle="--", alpha=0.5, color=GRID)
        axis.spines[["top", "right", "left"]].set_visible(False)
    axes[0].set_title("Previous recorded update → swap age", fontsize=14, fontweight="bold")
    axes[0].set_xlabel("state-age ticks: P50 → P95")
    axes[0].set_xlim(0, 82)
    axes[1].set_title("Swap within 8 ticks of a recorded update", fontsize=14, fontweight="bold")
    axes[1].set_xlabel("share of paired swaps (%)")
    axes[1].set_xlim(0, 108)
    axes[1].legend(frameon=False, loc="lower right")
    add_title(
        fig,
        "A regular update lane reaches application state unevenly",
        "Each swap is paired to the latest recorded update for the same market · state age is a ledger proxy, not a read-set proof",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.90))
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> None:
    args = parse_args()
    style()
    if args.from_metrics:
        summaries = read_csv(args.metrics_dir / "market_slot_stream_summary.csv")
        profiles = read_csv(args.metrics_dir / "market_slot_tick_profiles.csv")
        regularity = read_csv(args.metrics_dir / "client_gap_regularity.csv")
        freshness = read_csv(args.metrics_dir / "state_freshness_summary.csv")
        update_count = sum(int(row["update_candidate_rows"]) for row in summaries)
    else:
        transactions = read_csv(args.input_dir / "labeled_transactions.csv")
        paired_swaps = read_csv(args.input_dir / "update_swap_pairs.csv")
        updates = explode_updates(transactions)
        if not updates:
            raise RuntimeError("no config-associated successful update candidates found")

        summaries = stream_summary(updates)
        profiles = tick_profiles(updates)
        regularity = client_gap_regularity(updates)
        freshness = state_freshness(paired_swaps)
        update_count = len(updates)

        write_csv(args.metrics_dir / "market_slot_stream_summary.csv", summaries)
        write_csv(args.metrics_dir / "market_slot_tick_profiles.csv", profiles)
        write_csv(args.metrics_dir / "client_gap_regularity.csv", regularity)
        write_csv(args.metrics_dir / "state_freshness_summary.csv", freshness)

    render_stream_grain(summaries, args.figure_dir / "fig04_update_stream_grain.png")
    render_tick_profiles(profiles, args.figure_dir / "fig05_market_slot_tick_profiles.png")
    render_client_regularity(regularity, args.figure_dir / "fig06_client_update_regularity.png")
    render_state_freshness(freshness, args.figure_dir / "fig07_state_freshness.png")

    print(f"update candidate market rows: {update_count:,}")
    print(f"wrote 4 metric tables to {args.metrics_dir}")
    print(f"wrote 4 figures to {args.figure_dir}")


if __name__ == "__main__":
    main()
