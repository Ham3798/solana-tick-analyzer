#!/usr/bin/env python3
"""Verify rendered artifacts and the frozen case against recomputed swaps."""
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import matplotlib.image as image
ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build'
def read(path):
    with (gzip.open(path, 'rt', newline='') if path.suffix == '.gz' else path.open(newline='')) as f:
        return list(csv.DictReader(f))
for name, digest in json.loads((ROOT / 'data/case/sha256.json').read_text()).items():
    assert hashlib.sha256((ROOT / 'data/case' / name).read_bytes()).hexdigest() == digest
core = json.loads((BUILD / 'figures/validation.json').read_text())
case = json.loads((BUILD / 'ten_slot_case/validation.json').read_text())
assert core['core_figure_count'] == 3 and core['appendix_figure_count'] == 2
assert case['event_invocations'] == 49 and case['verified_swap_invocations'] == 31
assert case['signed_swap_annotations'] == 26 and not case['ticks_available']
slots = read(BUILD / 'ten_slot_case/slots.csv')
assert sorted(int(r['slot']) for r in slots) == list(range(454140917, 454140927))
joined = {r['invocation_id']: r for r in read(BUILD / 'economics/tidy_joined.csv.gz')}
for row in read(BUILD / 'ten_slot_case/swaps.csv'):
    other = joined[row['invocation_id']]
    for field in ('slot', 'transaction_index', 'client', 'taker_direction'):
        assert row[field] == other[field], (field, row['invocation_id'])
    for field in ('execution_price_usdc_per_sol', 'bbo_mid_usdc_per_sol', 'signed_taker_cost_bps'):
        assert (row[field] == '') == (other[field] == ''), field
        if row[field]:
            assert math.isclose(float(row[field]), float(other[field]), rel_tol=0, abs_tol=1e-9), field
    if row['signed_taker_cost_bps']:
        assert row['taker_direction'] == 'sell_base'
for manifest in (core, case):
    for name, digest in manifest['source_sha256'].items():
        assert not Path(name).is_absolute()
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
names = [BUILD/'figures'/name for name in ('fig01_update_placement', 'fig02_update_swap_tick_gaps',
         'fig03_binance_mid_execution_cost', 'appendix01_new_cohort_placement', 'appendix02_verified_tick_positions')]
names.append(BUILD/'ten_slot_case/ten_slots_order_bbo')
for stem in names:
    pixels = image.imread(stem.with_suffix('.png'))
    assert pixels.shape[0] > 500 and pixels.shape[1] > 500
    assert stem.with_suffix('.pdf').read_bytes().startswith(b'%PDF')
    assert '<svg' in stem.with_suffix('.svg').read_text()
case_svg = names[-1].with_suffix('.svg').read_text()
for removed in ('Actual local receipt', 'BBO evolves', 'Within each slot:'):
    assert removed not in case_svg
result = {'status': 'PASS', 'rendered_figures': len(names), 'main_figures': 4,
          'case_costs_match_recomputed_native_bbo': True, 'case_signed_sell_n': 26,
          'no_measured_intrablock_ticks': True}
(BUILD/'figure_verification.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result, indent=2))
