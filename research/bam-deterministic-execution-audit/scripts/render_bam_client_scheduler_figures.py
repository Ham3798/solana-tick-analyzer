#!/usr/bin/env python3
"""Render client-specific MPP scheduling figures for the BAM vision report.

Client labels are current identity-level getClusterNodes observations. They are
descriptive proxies, not historical binary attestations. Maker updates are
restricted to successful transactions that exactly match the public MPP config.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


CORAL = "#ff6b6b"
TEAL = "#4ecdc4"
PURPLE = "#8b5cf6"
INK = "#111827"
GREY = "#667085"
GRID = "#d9dee7"
EMPIRICAL_PERIOD_TICKS = 6.28
RNG_SEED = 20260825
BOOTSTRAP_DRAWS = 2_000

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
        help="raw analysis directory containing labeled_transactions.csv",
    )
    parser.add_argument(
        "--profiles-input",
        type=Path,
        help="committed compact tick profiles; skips loading raw transaction rows",
    )
    parser.add_argument(
        "--profiles-output",
        type=Path,
        help="write compact tick profiles while rendering from raw rows",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--metrics-output", type=Path)
    parser.add_argument("--bootstrap-draws", type=int, default=BOOTSTRAP_DRAWS)
    args = parser.parse_args()
    if args.input_dir is None and args.profiles_input is None:
        parser.error("pass either --input-dir or --profiles-input")
    if args.input_dir is not None and args.profiles_input is not None:
        parser.error("--input-dir and --profiles-input are mutually exclusive")
    return args


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def normalized_hist(ticks: list[int]) -> np.ndarray:
    counts = np.bincount(np.asarray(ticks, dtype=int), minlength=64).astype(float)
    return counts / counts.sum() if counts.sum() else counts


def phase_coherence(ticks: list[int], period: float = EMPIRICAL_PERIOD_TICKS) -> float:
    """Circular mean resultant length after folding ticks by a fixed period."""
    if not ticks:
        return float("nan")
    values = np.asarray(ticks, dtype=float)
    return float(abs(np.mean(np.exp(2j * np.pi * values / period))))


def cluster_interval(
    ticks_by_leader: dict[str, list[int]], metric, draws: int, seed_offset: int
) -> tuple[float, float, float]:
    identities = np.asarray(sorted(ticks_by_leader), dtype=object)
    leader_values = np.asarray([metric(ticks_by_leader[str(identity)]) for identity in identities])
    estimate = float(np.mean(leader_values))
    rng = np.random.default_rng(RNG_SEED + seed_offset)
    samples = np.empty(draws, dtype=float)
    for index in range(draws):
        samples[index] = float(np.mean(rng.choice(leader_values, size=len(leader_values), replace=True)))
    low, high = np.percentile(samples, [2.5, 97.5])
    return estimate, float(low), float(high)


def prepare(rows: list[dict[str, str]]) -> list[dict]:
    prepared = []
    for row in rows:
        client = CLIENT_REMAP.get(row["client_id_current"], row["client_id_current"])
        if client not in CLIENTS or row["success"] != "True":
            continue
        tx_type = row["tx_type"]
        if tx_type == "maker_update" and row["mpp_config_exact"] != "True":
            continue
        if tx_type not in {"maker_update", "ordinary_swap"}:
            continue
        prepared.append(
            {
                "client": client,
                "tx_type": tx_type,
                "leader_identity": row["leader_identity"],
                "tick": int(row["tick_in_slot"]),
            }
        )
    return prepared


def profile_rows(rows: list[dict], draws: int) -> list[dict]:
    output = []
    for client_index, client in enumerate(CLIENTS):
        for type_index, tx_type in enumerate(["maker_update", "ordinary_swap"]):
            group = [row for row in rows if row["client"] == client and row["tx_type"] == tx_type]
            ticks_by_leader: dict[str, list[int]] = defaultdict(list)
            for row in group:
                ticks_by_leader[row["leader_identity"]].append(row["tick"])
            if not ticks_by_leader:
                continue
            p50 = cluster_interval(
                ticks_by_leader,
                lambda ticks: float(np.median(ticks)),
                draws,
                10 * client_index + type_index,
            )
            coherence = cluster_interval(
                ticks_by_leader,
                phase_coherence,
                draws,
                100 + 10 * client_index + type_index,
            )
            all_ticks = [row["tick"] for row in group]
            output.append(
                {
                    "client": client,
                    "tx_type": tx_type,
                    "transactions": len(group),
                    "leaders": len(ticks_by_leader),
                    "pooled_p50_tick": round(float(np.median(all_ticks)), 3),
                    "pooled_early_share": round(float(np.mean(np.asarray(all_ticks) < 8)), 6),
                    "pooled_late_share": round(float(np.mean(np.asarray(all_ticks) >= 56)), 6),
                    "leader_equal_p50": round(p50[0], 6),
                    "leader_equal_p50_ci_low": round(p50[1], 6),
                    "leader_equal_p50_ci_high": round(p50[2], 6),
                    "leader_equal_phase_coherence_p6_28": round(coherence[0], 6),
                    "leader_equal_phase_coherence_ci_low": round(coherence[1], 6),
                    "leader_equal_phase_coherence_ci_high": round(coherence[2], 6),
                }
            )
    return output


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


def add_title(fig: plt.Figure, title: str, subtitle: str) -> None:
    fig.suptitle(title, fontsize=21, fontweight="bold", y=0.995)
    subtitle_y = 0.966 if fig.get_figheight() >= 9 else 0.925
    fig.text(0.5, subtitle_y, subtitle, ha="center", va="top", fontsize=10, color=GREY)


def render_distributions(rows: list[dict], output: Path) -> None:
    fig, axes = plt.subplots(4, 2, figsize=(15, 13), sharex=True)
    for axis, client in zip(axes.flat, CLIENTS, strict=True):
        for tx_type, color, linestyle in [
            ("maker_update", CORAL, "-"),
            ("ordinary_swap", TEAL, "--"),
        ]:
            ticks = [row["tick"] for row in rows if row["client"] == client and row["tx_type"] == tx_type]
            axis.step(
                np.arange(64),
                100 * normalized_hist(ticks),
                where="mid",
                linewidth=2.0,
                color=color,
                linestyle=linestyle,
                label=("MPP-eligible update" if tx_type == "maker_update" else "ordinary swap") + f" (n={len(ticks):,})",
            )
        suffix = " · BAM" if client in {"AgaveBam", "FireBAM"} else ""
        axis.set_title(f"{client}{suffix}", fontsize=14, fontweight="bold", color=PURPLE if suffix else INK)
        leaders = len({row["leader_identity"] for row in rows if row["client"] == client})
        axis.text(0.99, 0.92, f"{leaders} leader identities", transform=axis.transAxes, ha="right", fontsize=8.5, color=GREY)
        axis.set_xlim(-0.5, 63.5)
        axis.set_ylim(bottom=0)
        axis.grid(linestyle="--", alpha=0.45, color=GRID)
        axis.spines[["top", "right"]].set_visible(False)
        axis.set_ylabel("share within flow (%)")
        axis.legend(frameon=False, fontsize=8, loc="upper left")
    for axis in axes[-1]:
        axis.set_xlabel("PoH tick in the current 350ms slot (0–63)")
    add_title(
        fig,
        "MPP-eligible updates meet different validator-client schedulers",
        "BisonFi · Scorch · Tessera · successful included transactions · current client-ID proxy · epoch 1020",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def distribution_profile_rows(rows: list[dict]) -> list[dict]:
    profiles: list[dict] = []
    for client in CLIENTS:
        for tx_type in ["maker_update", "ordinary_swap"]:
            group = [
                row
                for row in rows
                if row["client"] == client and row["tx_type"] == tx_type
            ]
            if not group:
                continue
            distribution = normalized_hist([row["tick"] for row in group])
            leaders = len({row["leader_identity"] for row in group})
            for tick, share in enumerate(distribution):
                profiles.append(
                    {
                        "client": client,
                        "tx_type": tx_type,
                        "tick": tick,
                        "share": round(float(share), 10),
                        "transactions": len(group),
                        "leaders": leaders,
                    }
                )
    return profiles


def render_distributions_from_profiles(profiles: list[dict[str, str]], output: Path) -> None:
    fig, axes = plt.subplots(4, 2, figsize=(15, 13), sharex=True)
    for axis, client in zip(axes.flat, CLIENTS, strict=True):
        selected_client = [row for row in profiles if row["client"] == client]
        for tx_type, color, linestyle in [
            ("maker_update", CORAL, "-"),
            ("ordinary_swap", TEAL, "--"),
        ]:
            selected = sorted(
                (row for row in selected_client if row["tx_type"] == tx_type),
                key=lambda row: int(row["tick"]),
            )
            if not selected:
                continue
            axis.step(
                [int(row["tick"]) for row in selected],
                [100 * float(row["share"]) for row in selected],
                where="mid",
                linewidth=2.0,
                color=color,
                linestyle=linestyle,
                label=(
                    "MPP-eligible update"
                    if tx_type == "maker_update"
                    else "ordinary swap"
                )
                + f" (n={int(selected[0]['transactions']):,})",
            )
        suffix = " · BAM" if client in {"AgaveBam", "FireBAM"} else ""
        axis.set_title(
            f"{client}{suffix}",
            fontsize=14,
            fontweight="bold",
            color=PURPLE if suffix else INK,
        )
        leaders = max((int(row["leaders"]) for row in selected_client), default=0)
        axis.text(
            0.99,
            0.92,
            f"{leaders} leader identities",
            transform=axis.transAxes,
            ha="right",
            fontsize=8.5,
            color=GREY,
        )
        axis.set_xlim(-0.5, 63.5)
        axis.set_ylim(bottom=0)
        axis.grid(linestyle="--", alpha=0.45, color=GRID)
        axis.spines[["top", "right"]].set_visible(False)
        axis.set_ylabel("share within flow (%)")
        axis.legend(frameon=False, fontsize=8, loc="upper left")
    for axis in axes[-1]:
        axis.set_xlabel("PoH tick in the current 350ms slot (0–63)")
    add_title(
        fig,
        "MPP-eligible updates meet different validator-client schedulers",
        "BisonFi · Scorch · Tessera · successful included transactions · current client-ID proxy · epoch 1020",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_position_vs_cadence(profiles: list[dict], output: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(15, 6.8), sharex=True, sharey=True)
    offsets = {
        "maker_update": {
            "AgaveBam": (8, 7),
            "FireBAM": (8, 9),
            "JitoLabs": (8, -14),
            "HarmonicAgave": (-62, 9),
            "Frankendancer": (8, -14),
            "Firedancer": (8, -15),
            "HarmonicFrankendancer": (8, 10),
            "Rakurai": (8, -4),
        },
        "ordinary_swap": {
            "AgaveBam": (8, 7),
            "FireBAM": (8, -10),
            "JitoLabs": (8, -13),
            "HarmonicAgave": (-76, 8),
            "Frankendancer": (8, 7),
            "Firedancer": (8, -15),
            "HarmonicFrankendancer": (-92, 8),
            "Rakurai": (8, 7),
        },
    }
    for axis, tx_type in zip(axes, ["maker_update", "ordinary_swap"], strict=True):
        selected = [row for row in profiles if row["tx_type"] == tx_type]
        for row in selected:
            x = float(row["leader_equal_p50"])
            y = float(row["leader_equal_phase_coherence_p6_28"])
            xerr = [[x - float(row["leader_equal_p50_ci_low"])], [float(row["leader_equal_p50_ci_high"]) - x]]
            yerr = [
                [y - float(row["leader_equal_phase_coherence_ci_low"])],
                [float(row["leader_equal_phase_coherence_ci_high"]) - y],
            ]
            is_bam = row["client"] in {"AgaveBam", "FireBAM"}
            axis.errorbar(
                x,
                y,
                xerr=xerr,
                yerr=yerr,
                fmt="o" if row["client"] != "FireBAM" else "D",
                markersize=9 if is_bam else 7,
                color=CORAL if is_bam else TEAL,
                markeredgecolor=INK,
                markeredgewidth=0.7,
                ecolor="#9aa3b2",
                elinewidth=1.2,
                capsize=3,
                zorder=3,
            )
            axis.annotate(
                row["client"],
                (x, y),
                xytext=offsets[tx_type][row["client"]],
                textcoords="offset points",
                fontsize=8.5,
                color=INK,
            )
        axis.set_title("MPP-eligible maker updates" if tx_type == "maker_update" else "ordinary swaps", fontsize=14, fontweight="bold")
        axis.set_xlabel("leader-equal median PoH tick")
        axis.grid(linestyle="--", alpha=0.5, color=GRID)
        axis.spines[["top", "right"]].set_visible(False)
        axis.set_xlim(15, 52)
        axis.set_ylim(0, 0.55)
    axes[0].set_ylabel(
        f"phase coherence at P={EMPIRICAL_PERIOD_TICKS:.2f} ticks\n"
        "(circular mean resultant length, 0–1)"
    )
    axes[0].text(0.02, 0.96, "earlier  ←", transform=axes[0].transAxes, va="top", fontsize=9, color=GREY)
    axes[1].text(0.98, 0.96, "→  later", transform=axes[1].transAxes, ha="right", va="top", fontsize=9, color=GREY)
    add_title(
        fig,
        "Execution position and alignment with the observed periodic component are different properties",
        "P=6.28 ticks was estimated from pooled BAM-listed updates; it is not the documented 50ms MPP round",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.865))
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def write_profiles(path: Path, profiles: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(profiles[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(profiles)


def main() -> None:
    args = parse_args()
    style()
    if args.profiles_input is not None:
        profiles = read_csv(args.profiles_input)
        render_distributions_from_profiles(
            profiles,
            args.output_dir / "fig05_client_scheduler_fingerprints.png",
        )
        return

    rows = prepare(read_csv(args.input_dir / "labeled_transactions.csv"))
    profiles = profile_rows(rows, args.bootstrap_draws)
    if args.metrics_output is not None:
        write_profiles(args.metrics_output, profiles)
    if args.profiles_output is not None:
        write_profiles(args.profiles_output, distribution_profile_rows(rows))
    render_distributions(rows, args.output_dir / "fig05_client_scheduler_fingerprints.png")
    if args.metrics_output is not None:
        render_position_vs_cadence(
            profiles,
            args.output_dir / "fig06_position_vs_cadence.png",
        )


if __name__ == "__main__":
    main()
