#!/usr/bin/env python3
"""A joint search through the public CLI against the native flat enumeration of its whole grammar.

For a tiny request only: every (decoder, tables) design is built as a whole card by the test suite's own oracle
(test_shift_joint.flat: its own lookup trees and decoder fills) and judged by the native judge (first-k, K = 1) at
every binding of J. Writes one JSON summary comparing the native passing set with the search's counts; decides no
obligation itself. Used for DESIGN.md's registered prediction 3 (the eight-card shared-decoder contradiction).
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
sys.path.insert(0, str(ZAL))

import shift_family                                     # noqa: E402
import test_shift_joint as oracle                       # noqa: E402


def main(argv=None):
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument('request', type=Path)
    options.add_argument('--out', type=Path, required=True, help='New output directory')
    options = options.parse_args(argv)
    out = shift_family.new_destination(options.out)
    out.mkdir(parents=True)
    t0 = time.monotonic()
    run = subprocess.run([sys.executable, '-B', str(ZAL / 'shift_family.py'), 'search', str(options.request),
                          '--out', str(out / 'search')], capture_output=True, text=True)
    search_seconds = time.monotonic() - t0
    (out / 'search.stdout.json').write_text(run.stdout)
    (out / 'search.stderr.txt').write_text(run.stderr)
    result = json.loads(run.stdout) if run.stdout else json.loads(run.stderr)
    t0 = time.monotonic()
    truth, keys = oracle.flat(options.request.resolve(), out / 'oracle')
    oracle_seconds = time.monotonic() - t0
    passing = sorted([list(texts), [list(t) for t in table]] for (texts, table), row in truth.items()
                     if all(v == 'Found' for v in row['verdicts'].values()))
    evaluation = result.get('evaluation') or {}
    summary = {
        'schema': 'zal/joint-search-flat-control/1', 'authority': 'none', 'request': str(options.request.resolve()),
        'search_exit': run.returncode, 'search_status': result.get('status'), 'search_answer': result.get('answer'),
        'native_cards': len(truth),
        'native_verdicts': [{'decoder': list(texts), 'tables': [list(t) for t in table], 'verdicts': row['verdicts']}
                            for (texts, table), row in sorted(truth.items())],
        'native_passing': passing,
        'search': {k: evaluation.get(k) for k in ('exists', 'syntactic_count', 'joint_function_count',
                                                   'composed_function_count', 'smallest', 'pareto', 'local')},
        'agrees': evaluation.get('syntactic_count') == len(passing),
        'calls': {'search': result.get('judge_calls'), 'oracle_cards': len(truth),
                  'oracle_instances': sum(len(row['verdicts']) for row in truth.values())},
        'seconds': {'search_wall': round(search_seconds, 3), 'search': result.get('seconds'),
                    'oracle': round(oracle_seconds, 3)}}
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, sort_keys=True) + '\n')
    print(json.dumps({k: summary[k] for k in ('search_status', 'native_cards', 'native_passing', 'agrees',
                                              'seconds')}))
    return 0 if summary['agrees'] else 1


if __name__ == '__main__':
    sys.exit(main())
