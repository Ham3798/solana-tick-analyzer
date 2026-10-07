#!/usr/bin/env python3
"""Source-backed chapter figures reusing the original section 2.1 Matplotlib style."""
import csv
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[1]
import style as section21
REFERENCE_RENDERER = ROOT / 'scripts/style.py'
BASE = ROOT / 'build'
OUT = BASE / 'figures'
PROGRAMS = ['BisonFi', 'Tessera', 'Scorch']
CLIENT_ORDER = ['AgaveBam', 'FireBAM', 'JitoLabs', 'HarmonicAgave', 'Agave',
                'Firedancer', 'Frankendancer', 'HarmonicFiredancer',
                'HarmonicFrankendancer', 'Rakurai', 'Raiku']
MARKS = [('p50', 'o', section21.TEAL), ('p90', 'D', section21.GREY),
         ('p95', 's', section21.CORAL), ('p99', '^', section21.PURPLE)]
SOURCES = set()
MANIFEST = []
CORE_PAGES = []
APPENDIX_PAGES = []


def read(path):
    path = BASE / path
    SOURCES.add(path)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', newline='') as f:
        return list(csv.DictReader(f))


def clients(rows):
    available = {r['client'] for r in rows}
    return [c for c in CLIENT_ORDER if c in available] + sorted(available - set(CLIENT_ORDER))


def write(name, rows):
    with (OUT / f'{name}.csv').open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def save(fig, name, caption, rows, appendix=False):
    fig.text(.035, .014, caption, va='bottom', fontsize=9, color='#555555')
    for ext in ['png', 'pdf', 'svg']:
        fig.savefig(OUT / f'{name}.{ext}', dpi=180, facecolor='white', bbox_inches='tight')
    write(name, rows)
    (APPENDIX_PAGES if appendix else CORE_PAGES).append(fig)
    MANIFEST.append({'name': name, 'appendix': appendix, 'caption': caption,
                     'chart_rows': len(rows)})


def program_title(program):
    return program + (' · shared-state proxy' if program == 'Scorch' else ' · market account')


def coactivity(all_rows, cohort, appendix=False):
    rs = [r for r in all_rows if r['cohort'] == cohort and r['policy'] == 'broad_signed'
          and r['universe'] == 'SOL_USDC' and r['unit'] == 'slot']
    cs = clients(rs)
    bykey = {(r['program'], r['client']): r for r in rs}
    fig, axes = plt.subplots(1, 3, figsize=(17, 9), sharey=True)
    kinds = [('preceding_exists_n', 'Prior update in slot', section21.TEAL, ''),
             ('following_only_n', 'Following updates only', section21.CORAL, '//'),
             ('no_update_n', 'No update in slot', '#D7DADD', ''),
             ('scope_unresolved_n', 'Scope unresolved', section21.PURPLE, 'xx'),
             ('same_position_unresolved_n', 'Order unresolved', section21.GREY, '..')]
    chart = []
    for ax, program in zip(axes, PROGRAMS):
        for i, c in enumerate(cs):
            r = bykey.get((program, c))
            n = int(r['swap_n']) if r else 0
            if not n:
                ax.text(2, i, 'No verified swaps', va='center', fontsize=9)
                empty = {k: '' for k in rs[0]}
                empty.update(cohort=cohort, program=program, client=c, policy='broad_signed',
                             universe='SOL_USDC', unit='slot', swap_n=0,
                             shared_state_proxy=program == 'Scorch')
                for k, _, _, _ in kinds:
                    empty[k] = 0
                    empty[k.replace('_n', '_pct_all_swaps')] = ''
                empty['coactive_swap_n'] = 0
                chart.append(empty)
                continue
            left = 0
            record = dict(r)
            assert sum(int(r[k]) for k, _, _, _ in kinds) == n
            for k, _, color, hatch in kinds:
                share = 100 * int(r[k]) / n
                ax.barh(i, share, left=left, color=color, hatch=hatch,
                        edgecolor='white', linewidth=.7, height=.64)
                record[k.replace('_n', '_pct_all_swaps')] = share
                left += share
            ax.text(102, i, f'{n:,} / {int(r["coactive_swap_n"]):,}', va='center', fontsize=8)
            chart.append(record)
        ax.set(title=program, xlim=(0, 126), xticks=[0, 25, 50, 75, 100],
               yticks=range(len(cs)), yticklabels=[section21.DISPLAY_CLIENT.get(c, c) for c in cs], ylim=(len(cs)-.5, -.5),
               xlabel='Share of swaps (%)')
        ax.text(102, -.92, 'All / coactive', fontsize=8)
        ax.grid(axis='x', linestyle='--', alpha=.45, color=section21.GRID)
        ax.set_axisbelow(True)
    handles = [Patch(facecolor=color, hatch=hatch, label=label) for _, label, color, hatch in kinds]
    fig.legend(handles=handles, loc='lower center', bbox_to_anchor=(.5, .09), ncol=3,
               frameon=False, fontsize=10)
    title = '1 · Update Placement'
    if appendix:
        title = 'A1 · Same-slot update placement in the new 6,400-block cohort'
    section21.add_title(fig, title, 'SOL/USDC · Same-slot order')
    fig.subplots_adjust(left=.14, right=.985, top=.87, bottom=.22, wspace=.18)
    save(fig, 'appendix01_new_cohort_placement' if appendix else 'fig01_update_placement',
         ('6,400 blocks' if appendix else '7,188 slots') + ' · Counts: all / coactive swaps · Signed update candidates · Scorch: shared-state proxy', chart, appendix)


def quantile_legend():
    return [Line2D([], [], marker=m, ls='', color=color, label=q.upper(), markersize=7)
            for q, m, color in MARKS]


def draw_quantiles(ax, i, r, prefix, suffix, n, scale=1):
    values = [float(r[f'{prefix}{q}{suffix}']) * scale for q, _, _ in MARKS]
    assert np.all(np.isfinite(values)) and all(a <= b for a, b in zip(values, values[1:]))
    ax.hlines(i, values[0], values[-1], color='#B5B9BD', lw=1)
    for value, (_, marker, color) in zip(values, MARKS):
        ax.scatter(value, i, marker=marker, s=37, edgecolors=color,
                   facecolors=color if n >= 100 else 'white', linewidths=1.25, zorder=3)


def tick_gaps(all_rows):
    rs = [r for r in all_rows if r['cohort'] == 'historical' and r['policy'] == 'broad_signed'
          and r['universe'] == 'SOL_USDC']
    cs = clients(rs)
    bykey = {(r['program'], r['client']): r for r in rs}
    fig, axes = plt.subplots(1, 3, figsize=(17, 9), sharey=True)
    for ax, program in zip(axes, PROGRAMS):
        for i, c in enumerate(cs):
            r = bykey.get((program, c))
            n = int(r['same_slot_gap_known_n']) if r else 0
            if n:
                draw_quantiles(ax, i, r, 'same_slot_gap_', '', n)
            else:
                ax.text(.02, i, 'No observations', transform=ax.get_yaxis_transform(),
                        va='center', fontsize=9)
            ax.text(1.015, i, f'{n:,}', transform=ax.get_yaxis_transform(), va='center', fontsize=8)
        ax.set(title=program, yticks=range(len(cs)),
               yticklabels=[section21.DISPLAY_CLIENT.get(c, c) for c in cs],
               ylim=(len(cs)-.5, -.5), xlim=(0, 64), xticks=[0, 16, 32, 48, 64],
               xlabel='Update-to-swap gap (ticks)')
        ax.grid(axis='x', linestyle='--', alpha=.45, color=section21.GRID)
    fig.legend(handles=quantile_legend(), loc='lower center', bbox_to_anchor=(.5, .075),
               ncol=4, frameon=False, fontsize=11)
    section21.add_title(fig, '2 · Update-to-Swap Gap', 'SOL/USDC · Same slot')
    fig.subplots_adjust(left=.14, right=.96, top=.87, bottom=.20, wspace=.25)
    save(fig, 'fig02_update_swap_tick_gaps',
         'Last preceding update candidate · Counts: linked swaps · Hollow markers: n < 100 · Scorch: shared-state proxy', rs)


def execution_cost(rows):
    rs = [r for r in rows if r['scenario'] == 'primary']
    cs = clients(rs)
    bykey = {(r['program'], r['client']): r for r in rs}
    vals = [float(r[k]) for r in rs if int(r['signed_n']) for k in ['p50_bps', 'p99_bps']]
    lo, hi = min(vals + [0]), max(vals + [0])
    margin = (hi - lo) * .09 or 1
    fig, axes = plt.subplots(1, 3, figsize=(17, 9), sharey=True, sharex=True)
    for ax, program in zip(axes, PROGRAMS):
        for i, c in enumerate(cs):
            r = bykey[(program, c)]
            n = int(r['signed_n'])
            if n:
                draw_quantiles(ax, i, r, '', '_bps', n)
            else:
                ax.text(.02, i, 'No priced swaps', transform=ax.get_yaxis_transform(),
                        va='center', fontsize=8)
            ax.text(1.02, i, f'{n:,} / {int(r["signed_blocks"])} / {int(r["signed_leaders"])}',
                    transform=ax.get_yaxis_transform(), va='center', fontsize=8)
        ax.set(title=program, xlim=(lo - margin, hi + margin), yticks=range(len(cs)),
               yticklabels=[section21.DISPLAY_CLIENT.get(c, c) for c in cs], ylim=(len(cs)-.5, -.5), xlabel='Execution cost (bps)')
        ax.text(1.02, -.92, 'Legs / blocks / leaders', transform=ax.get_yaxis_transform(), fontsize=8)
        ax.axvline(0, color=section21.GREY, lw=1)
        ax.grid(axis='x', linestyle='--', alpha=.45, color=section21.GRID)
    fig.legend(handles=quantile_legend(), loc='lower center', bbox_to_anchor=(.5, .095),
               ncol=4, frameon=False, fontsize=11)
    section21.add_title(fig, '3 · Execution Cost',
                        'SOL/USDC · Binance BBO mid')
    fig.subplots_adjust(left=.14, right=.87, top=.87, bottom=.22, wspace=.58)
    save(fig, 'fig03_binance_mid_execution_cost',
         '6,400 blocks · BlockTime anchor, BBO age ≤ 1 s · Negative = better · Hollow markers: n < 100', rs)


def position_heatmap():
    path = ROOT / 'data/tick_positions.csv'
    SOURCES.add(path)
    with path.open(newline='') as handle:
        rs = list(csv.DictReader(handle))
    cs = clients(rs)
    counts = {}
    for row in rs:
        key = row['program'], row['client'], row['event_kind']
        counts.setdefault(key, np.zeros(64, dtype=int))[int(row['tick'])] = int(row['tick_count'])
    fig, axes = plt.subplots(2, 3, figsize=(17, 12), sharex=True, sharey=True)
    chart = []
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list('section21_teal', ['#ffffff', section21.TEAL, '#186b65'])
    cmap.set_bad('#EEEEEE')
    for row, kind in enumerate(['update', 'swap']):
        for ax, program in zip(axes[row], PROGRAMS):
            matrix = []
            for c in cs:
                arr = counts.get((program, c, kind), np.zeros(64, dtype=int))
                n = int(arr.sum())
                cdf = np.cumsum(arr) / n * 100 if n else np.full(64, np.nan)
                matrix.append(cdf)
                ax.text(65, len(matrix)-1, f'{n:,}', va='center', fontsize=8)
                for tick in range(64):
                    chart.append(dict(program=program, client=c, event_kind=kind, tick=tick,
                                      invocation_n=n, tick_count=int(arr[tick]),
                                      cdf_pct=float(cdf[tick]) if n else ''))
            im = ax.imshow(np.ma.masked_invalid(matrix), aspect='auto', vmin=0, vmax=100,
                           cmap=cmap, interpolation='nearest', extent=(-.5, 63.5, len(cs)-.5, -.5))
            ax.set(title=f'{program} · {kind} invocations', yticks=range(len(cs)), yticklabels=[section21.DISPLAY_CLIENT.get(c, c) for c in cs],
                   xlim=(-.5, 82), xticks=[0, 16, 32, 48, 63],
                   xlabel='Normalized PoH record position (ticks)')
    section21.add_title(fig, 'A2 · Recorded update and actual swap positions across client cohorts',
                        'Invocation-level cumulative distributions · multi-market updates count once')
    fig.subplots_adjust(left=.14, right=.9, bottom=.11, top=.89, wspace=.12, hspace=.28)
    cax = fig.add_axes([.925, .18, .012, .66])
    fig.colorbar(im, cax=cax, label='Cumulative share within event type (%)')
    save(fig, 'appendix02_verified_tick_positions',
         'Historical cohort; update-shape candidate invocations versus verified economic SOL/USDC swap invocations. Each type has its own denominator.\n'
         'Row-end counts = invocations; multi-market batches count once. Grey cells = no observations. Record position is not arrival time or execution latency.', chart, True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    section21.style()
    plt.rcParams.update({'font.size': 10, 'axes.spines.top': False,
                         'axes.spines.right': False, 'axes.titleweight': 'bold',
                         'text.color': section21.INK, 'svg.fonttype': 'none'})
    co = read('ordering/coactivity_summary.csv')
    tick = read('ordering/tick_summary.csv')
    costs = read('economics/client_cost_percentiles.csv')
    coactivity(co, 'historical')
    tick_gaps(tick)
    execution_cost(costs)
    coactivity(co, 'matched6400', True)
    position_heatmap()
    for name, pages in [('chapter2_core_figures', CORE_PAGES), ('chapter2_appendix_figures', APPENDIX_PAGES)]:
        with PdfPages(OUT / f'{name}.pdf') as pdf:
            for fig in pages:
                pdf.savefig(fig, bbox_inches='tight')
    sources = sorted(SOURCES | {Path(__file__).resolve(), REFERENCE_RENDERER})
    validation = dict(status='rendered_numeric_checks_pass', core_figure_count=len(CORE_PAGES),
                      appendix_figure_count=len(APPENDIX_PAGES), manifests=MANIFEST,
                      style_reference=str(REFERENCE_RENDERER.relative_to(ROOT)),
                      style_reused=['style', 'add_title', 'palette', 'display_client'],
                      source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                      quantile_order_checked=True, placement_denominators_checked=True,
                      actual_execution_ms=False, causal_BAM_effect_estimated=False)
    (OUT / 'validation.json').write_text(json.dumps(validation, indent=2) + '\n')
    print(json.dumps({'core_figures': len(CORE_PAGES), 'appendix_figures': len(APPENDIX_PAGES)}))


if __name__ == '__main__':
    main()
