#!/usr/bin/env python3
"""Recompute chapter 2 tables from portable classified inputs and original BBO receipts."""
import bisect
import csv
import gzip
import json
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = ['BisonFi', 'Tessera', 'Scorch']

def read(path):
    with (gzip.open(path, 'rt', newline='') if path.suffix == '.gz' else path.open(newline='')) as handle:
        return list(csv.DictReader(handle))

def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'wt', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def ordering():
    rows = read(ROOT / 'data/ordering_swaps.csv.gz')
    assert Counter(r['cohort'] for r in rows) == {'historical': 40381, 'matched6400': 13035}
    identities = [(r['cohort'], r['window'], r['signature'], r['program'], r['parent_instruction_index'], r['inner_instruction_index']) for r in rows]
    assert len(set(identities)) == len(rows)
    groups = defaultdict(list)
    for r in rows:
        r['carryover'] = bool(r['prior_update_signature'] and int(r['prior_update_slot']) < int(r['slot']))
        r['same_tick'] = bool(r['prior_update_signature'] and r['tick'] != '' and r['prior_update_tick'] != '' and r['slot'] == r['prior_update_slot'] and r['tick'] == r['prior_update_tick'])
        r['gap_ticks'] = ''
        if r['cohort'] == 'historical' and r['prior_update_signature'] and r['tick'] != '' and r['prior_update_tick'] != '':
            r['gap_ticks'] = 64 * (int(r['slot']) - int(r['prior_update_slot'])) + int(r['tick']) - int(r['prior_update_tick'])
            assert r['gap_ticks'] >= 0
        assert r['same_slot_relation'] in {'scope_unresolved', 'no_update', 'following_only', 'preceding_exists', 'same_position_unresolved'}
        assert (r['same_slot_relation'] == 'scope_unresolved') == (not r['market_scope'])
        groups[r['cohort'], r['program'], r['client']].append(r)
    coactivity, ticks = [], []
    for key, rs in sorted(groups.items()):
        base = dict(zip(['cohort', 'program', 'client'], key), policy='broad_signed', universe='SOL_USDC')
        n = len(rs)
        prior = [r for r in rs if r['prior_update_signature']]
        known = [float(r['gap_ticks']) for r in prior if r['gap_ticks'] != '']
        same = [float(r['gap_ticks']) for r in prior if r['gap_ticks'] != '' and not r['carryover']]
        shared = key[1] == 'Scorch'
        ticks.append(dict(base, swap_n=n, gap_known_n=len(known), scope_unresolved_n=sum(not r['market_scope'] for r in rs), left_censored_known_scope_n=sum(bool(r['market_scope']) and not r['prior_update_signature'] for r in rs), same_slot_gap_known_n=len(same), **{f'same_slot_gap_p{q}': float(np.percentile(same, q)) if same else '' for q in [50, 90, 95, 99]}, same_tick_pct=100 * sum(r['same_tick'] for r in rs) / len(known) if known else '', carryover_pct=100 * sum(r['carryover'] for r in rs) / len(prior) if prior else '', **{f'gap_p{q}': float(np.percentile(known, q)) if known else '' for q in [50, 90, 95, 99]}, shared_state_proxy=shared))
        counts = Counter(r['same_slot_relation'] for r in rs)
        active = n - counts['no_update'] - counts['scope_unresolved']
        coactivity.append(dict(base, unit='slot', swap_n=n, scope_unresolved_n=counts['scope_unresolved'], no_update_n=counts['no_update'], following_only_n=counts['following_only'], preceding_exists_n=counts['preceding_exists'], same_position_unresolved_n=counts['same_position_unresolved'], coactive_swap_n=active, preceding_in_coactive_pct=100 * counts['preceding_exists'] / active if active else '', shared_state_proxy=shared))
    write(ROOT / 'build/ordering/coactivity_summary.csv', coactivity)
    write(ROOT / 'build/ordering/tick_summary.csv', ticks)
    return rows

def bbo():
    quotes = []
    for r in read(ROOT / 'data/native_bbo.csv.gz'):
        if r['exchange'] != 'binance' or r['symbol'] != 'SOLUSDC':
            continue
        try:
            bid, ask, time = Decimal(r['bid_price']), Decimal(r['ask_price']), int(r['local_timestamp'])
        except (InvalidOperation, ValueError):
            continue
        if bid <= 0 or ask <= 0 or bid > ask:
            continue
        quotes.append(dict(event_time_us=time, bid_price=bid, ask_price=ask, mid_price=(bid + ask) / Decimal(2)))
    quotes.sort(key=lambda r: r['event_time_us'])
    assert len(quotes) == 14451
    times = [r['event_time_us'] for r in quotes]
    def latest(anchor):
        index = bisect.bisect_right(times, anchor) - 1
        if index < 0 or anchor - times[index] > 1000000:
            return None
        return quotes[index] | {'age_us': anchor - times[index]}
    return latest

def economics():
    latest = bbo()
    blocks = read(ROOT / 'data/blocks.csv.gz')
    assert len(blocks) == len({r['slot'] for r in blocks}) == 6400
    for b in blocks:
        b['primary_bbo_available'] = latest(int(b['block_time']) * 1000000) is not None
    rows = read(ROOT / 'data/execution_swaps.csv.gz')
    assert len(rows) == len({r['invocation_id'] for r in rows}) == 13035
    assert Counter(r['program'] for r in rows) == {'BisonFi': 9739, 'Tessera': 2979, 'Scorch': 317}
    for r in rows:
        r['sol_amount'] = float(r['sol_amount'])
        anchor = int(r['block_time']) * 1000000
        q = latest(anchor)
        signed = ''
        if q and r['taker_direction'] in ('buy_base', 'sell_base'):
            signed = float((Decimal(r['execution_price_usdc_per_sol']) / q['mid_price'] - 1) * 10000 * (1 if r['taker_direction'] == 'buy_base' else -1))
        r.update(anchor_us=anchor, time_offset_seconds=0, max_age_ms=1000, bbo_covered=q is not None, bbo_receive_time_us=q['event_time_us'] if q else '', bbo_age_ms=q['age_us'] / 1000 if q else '', bbo_mid_usdc_per_sol=str(q['mid_price']) if q else '', signed_taker_cost_bps=signed)
        if q:
            assert q['event_time_us'] <= anchor and 0 <= q['age_us'] <= 1000000
    assert sum(r['signed_taker_cost_bps'] != '' for r in rows) == 8965
    clients = sorted({b['client'] for b in blocks})
    summary = []
    for program in PROGRAMS:
        for client in clients:
            rs = [r for r in rows if r['program'] == program and r['client'] == client]
            cs = [r for r in rs if r['signed_taker_cost_bps'] != '']
            vs = [r['signed_taker_cost_bps'] for r in cs]
            bb = [b for b in blocks if b['client'] == client]
            z = dict(scenario='primary', program=program, client=client, verified_sol_usdc_legs=len(rs), quote_covered=sum(r['bbo_covered'] for r in rs), signed_n=len(vs), unknown_side_n=sum(r['taker_direction'] == 'unknown' for r in rs), signed_blocks=len({r['slot'] for r in cs}), signed_leaders=len({r['leader'] for r in cs}), captured_blocks=len(bb), quote_available_blocks=sum(b['primary_bbo_available'] for b in bb), captured_leaders=len({b['leader'] for b in bb}), buy_n=sum(r['taker_direction'] == 'buy_base' for r in cs), sell_n=sum(r['taker_direction'] == 'sell_base' for r in cs))
            z.update({f'p{int(q * 100)}_bps': float(np.quantile(vs, q)) if vs else '' for q in [.5, .9, .95, .99]})
            z.update(mean_bps=float(np.mean(vs)) if vs else '', positive_cost_share=float(np.mean(np.array(vs) > 0)) if vs else '', median_sol_size=float(np.median([r['sol_amount'] for r in cs])) if cs else '', total_sol=sum(r['sol_amount'] for r in cs))
            summary.append(z)
    write(ROOT / 'build/economics/client_cost_percentiles.csv', summary)
    write(ROOT / 'build/economics/tidy_joined.csv.gz', rows)
    write(ROOT / 'build/economics/block_metadata.csv', blocks)
    return rows

def tick_histograms():
    rows = read(ROOT / 'data/tick_positions.csv')
    groups = defaultdict(list)
    for r in rows:
        groups[r['program'], r['client'], r['event_kind']].append(r)
    out = []
    for key, rs in groups.items():
        rs.sort(key=lambda r: int(r['tick']))
        assert [int(r['tick']) for r in rs] == list(range(64))
        n = int(rs[0]['invocation_n'])
        assert all(int(r['invocation_n']) == n for r in rs)
        assert sum(int(r['tick_count']) for r in rs) == n
        cumulative = 0
        for r in rs:
            cumulative += int(r['tick_count'])
            out.append(r | {'cdf_pct': 100 * cumulative / n if n else 0.0})
    write(ROOT / 'build/ordering/tick_positions.csv', out)


def main():
    ordering_rows = ordering()
    economic_rows = economics()
    tick_histograms()
    report = dict(status='PASS', ordering_swaps=len(ordering_rows), historical_swaps=40381, matched_swaps=13035, signed_cost_swaps=sum(r['signed_taker_cost_bps'] != '' for r in economic_rows), quote_clock='local receipt UTC microseconds', anchor='integer-second blockTime', max_age_ms=1000, scope='compact classified input reproduction; no raw-chain reclassification')
    (ROOT / 'build/recompute_validation.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))

if __name__ == '__main__':
    main()
