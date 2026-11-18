#!/usr/bin/env python3
"""The withdrawal 81-map control (DESIGN.md, registered prediction 2): the joint search through the public CLI
against all 3^4 = 81 native whole cards.

The search (`shift_family.py search`, zal/shift-joint-search-request/1) judges three uniform probes at J = {2, 3}
and replays its survivors. The oracle builds each of the 81 whole cards itself from the shipped admissible
`pause-class.json` (its own encoder lookup tree over pause keys 0..3, the card's own #64 decoder) and asks the native
judge (`shift_family.check_path`, first-k, K = 1) for a verdict at C = 2 and C = 3. The control compares, at each
binding and over J, the native Found set with the product of the search's native cell sets, and the search's
survivors with the native family set. It writes one JSON summary; it decides no obligation itself.
"""
import argparse
from copy import deepcopy
import itertools
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
ZAL = ROOT / 'integrations/zal'
sys.path.insert(0, str(ZAL))

import shift_family                                     # noqa: E402
import shift_family_card as cards                       # noqa: E402
from finite_evidence import read_json                   # noqa: E402
from zal_notation.core import canonical                 # noqa: E402

REQUEST = ZAL / 'examples/shift-joint/withdrawal/map81/request.json'
CARD = ZAL / 'examples/shift-families/admissible/pause-class.json'
KEYS = (0, 1, 2, 3)
IMAGE = (0, 1, 2)


def lookup(keys, leaves):
    term = ['const', 'no-table-entry']
    for key, leaf in reversed(list(zip(keys, leaves))):
        term = ['if', ['eq', ['get', ['get', ['var', 'x'], ['const', 'variables']], ['const', 'pause']],
                       ['const', key]], ['const', leaf], term]
    return term


def main(argv=None):
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument('--out', type=Path, required=True, help='New output directory')
    options = options.parse_args(argv)
    out = shift_family.new_destination(options.out)
    out.mkdir(parents=True)
    request = read_json(REQUEST)
    folder = REQUEST.parent
    t0 = time.monotonic()
    run = subprocess.run([sys.executable, '-B', str(ZAL / 'shift_family.py'), 'search', str(REQUEST), '--out',
                          str(out / 'search')], capture_output=True, text=True)
    search_seconds = time.monotonic() - t0
    (out / 'search.stdout.json').write_text(run.stdout)
    (out / 'search.stderr.txt').write_text(run.stderr)
    result = json.loads(run.stdout) if run.stdout else json.loads(run.stderr)
    # The search's own native cell records: A_v at each binding.
    cells = {}
    with open(result['cells']['path']) as stream:
        for line in stream:
            row = json.loads(line)
            for case, cell in row['cells'].items():
                cells[(canonical(row['bindings']), int(case), row['images'][0])] = cell['failing_inputs'] == 0
    bindings = [canonical(b) for b in result['J']]
    allowed = {b: [[q for q in IMAGE if cells[(b, k, q)]] for k in KEYS] for b in bindings}
    predicted = {b: {t for t in itertools.product(*allowed[b])} for b in bindings}
    # The oracle: 81 whole cards from the shipped card.
    base = read_json(CARD)
    for side in ('source', 'target'):
        base[side]['path'] = str((CARD.parent / base[side]['path']).resolve())
    native = {}
    t0 = time.monotonic()
    for table in itertools.product(IMAGE, repeat=len(KEYS)):
        card = deepcopy(base)
        card['id'] = 'map81-' + ''.join(map(str, table))
        card['encoder']['expression'][1]['variables'][1]['pause'] = lookup(KEYS, table)
        nodes = max(cards.expression_nodes(card['encoder']), cards.expression_nodes(card['decoder']['program']))
        card['semantic_bound'] = {'steps': nodes, 'reason': 'Loop-free: the larger node count of the encoder with '
                                                            'its lookup tree and the decoder bounds every evaluation.'}
        path = out / 'oracle-cards' / (card['id'] + '.json')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(card))
        verdict = shift_family.check_path(path, development=folder / request['values']['development'],
                                          held_out=folder / request['values']['held_out'],
                                          budget_work=request['budget_work']['value'],
                                          machine_row_allowance=request['machine_row_allowance']['value'],
                                          out=out / 'oracle-runs' / card['id'], witness_mode='first-k', witnesses=1)
        native[table] = {canonical(i['bindings']): {'verdict': i['verdict'], 'work': i['work']}
                         for i in verdict['development'] + verdict['held_out']}
    oracle_seconds = time.monotonic() - t0
    found = {b: {t for t, row in native.items() if row[b]['verdict'] == 'Found'} for b in bindings}
    family = set.intersection(*found.values())
    survivors = {tuple(d['tables']['pause'][str(k)] for k in KEYS) for d in result['designs']['selected']}
    replay_work = {tuple(r['design']['tables']['pause'][str(k)] for k in KEYS): r['bindings']
                   for r in result['replays']}
    summary = {
        'schema': 'zal/joint-search-map81-control/1', 'authority': 'none',
        'request': str(REQUEST), 'card': str(CARD), 'search_exit': run.returncode, 'search_status': result['status'],
        'search_answer': result.get('answer'),
        'native_found': {b: sorted(found[b]) for b in bindings},
        'predicted_from_cells': {b: sorted(predicted[b]) for b in bindings},
        'per_binding_agrees': {b: found[b] == predicted[b] for b in bindings},
        'native_family': sorted(family), 'search_survivors': sorted(survivors),
        'family_agrees': family == survivors,
        'replay_work_equals_native': all(replay_work[t][b]['work'] == native[t][b]['work']
                                         for t in survivors for b in bindings) if survivors <= set(replay_work) else
        False,
        'search_counts': result.get('evaluation') and {
            'syntactic_count': result['evaluation']['syntactic_count'],
            'syntactic_count_by_binding': result['evaluation']['syntactic_count_by_binding'],
            'joint_function_count': result['evaluation']['joint_function_count'],
            'composed_function_count': result['evaluation']['composed_function_count']},
        'calls': {'search_probe_cards': result['judge_calls']['probe_cards'],
                  'search_probe_instances': result['judge_calls']['probe_instances'],
                  'search_replay_cards': result['judge_calls']['replay_cards'],
                  'search_replay_instances': result['judge_calls']['replay_instances'],
                  'oracle_cards': len(native), 'oracle_instances': len(native) * len(bindings)},
        'seconds': {'search_wall': round(search_seconds, 3), 'search': result['seconds'],
                    'oracle': round(oracle_seconds, 3)},
        'work': {'search_probe_largest': result['budget']['judged']['largest_probe_work'],
                 'oracle_total': sum(row[b]['work'] for row in native.values() for b in bindings)},
    }
    (out / 'summary.json').write_text(json.dumps(summary, indent=1, sort_keys=True) + '\n')
    print(json.dumps({k: summary[k] for k in ('search_status', 'per_binding_agrees', 'family_agrees',
                                              'native_family', 'replay_work_equals_native', 'seconds')}))
    return 0 if all(summary['per_binding_agrees'].values()) and summary['family_agrees'] else 1


if __name__ == '__main__':
    sys.exit(main())
