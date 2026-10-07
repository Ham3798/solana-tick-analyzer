#!/usr/bin/env python3
"""Compare complete recomputed tables with frozen references, including missing values."""
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOLERANCE = 1e-9
TABLES = [
    ('coactivity_summary.csv', 'ordering', ('cohort', 'program', 'client', 'policy', 'universe', 'unit')),
    ('tick_summary.csv', 'ordering', ('cohort', 'program', 'client', 'policy', 'universe')),
    ('client_cost_percentiles.csv', 'economics', ('scenario', 'program', 'client')),
]

def read(path):
    with path.open(newline='') as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)

def equal(a, b):
    if a == '' or b == '':
        return a == b
    if a in {'True', 'False'} or b in {'True', 'False'}:
        return a == b
    try:
        x, y = float(a), float(b)
    except ValueError:
        return a == b
    return math.isfinite(x) and math.isfinite(y) and math.isclose(x, y, rel_tol=0, abs_tol=TOLERANCE)

def main():
    lineage = json.loads((ROOT / 'data/lineage.json').read_text())
    for item in lineage['sources']:
        p = ROOT / item['file']
        assert hashlib.sha256(p.read_bytes()).hexdigest() == item['sha256'], f'Input/reference changed: {item["file"]}'
    results = []
    for name, directory, keys in TABLES:
        expected_fields, expected = read(ROOT / 'expected' / name)
        actual_fields, actual = read(ROOT / 'build' / directory / name)
        assert expected_fields == actual_fields, f'{name}: field order/schema differs'
        def index(rows):
            output = {tuple(r[k] for k in keys): r for r in rows}
            assert len(output) == len(rows), f'{name}: duplicate key'
            return output
        ei, ai = index(expected), index(actual)
        assert ei.keys() == ai.keys(), f'{name}: row key set differs'
        mismatches = [(key, field, row[field], ai[key][field]) for key, row in ei.items() for field in expected_fields if not equal(row[field], ai[key][field])]
        assert not mismatches, f'{name}: {len(mismatches)} mismatches; first={mismatches[:5]}'
        results.append(dict(table=name, rows=len(actual), fields=len(actual_fields), cells_checked=len(actual) * len(actual_fields)))
    report = dict(status='PASS', absolute_numeric_tolerance=TOLERANCE, missing_values='must match exactly', booleans='must match exactly', hashed_inputs_and_references=len(lineage['sources']), tables=results, total_cells_checked=sum(r['cells_checked'] for r in results), boundary='Verifies reference numerical reproduction; upstream raw transfer and update classification are not rerun.')
    (ROOT / 'build/table_verification.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))

if __name__ == '__main__':
    main()
