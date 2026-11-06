"""Repair round 2 controls. Caller holds the shared heavy lane."""
import argparse
import copy
from itertools import product
from pathlib import Path
import traceback

import results as r
import review_workspace as workspace
from check_review_repairs import outcome, require
from test_review_workspace import build_snapshots, retry_change, admission_fixture


def controls_b21(snapshots, change, out, packet):
    rows = []
    premise = 'public amount before action; isolated recovery case'
    for label, name in (('cached-answer', 'candidate-N'), ('erased-premise', 'candidate-D'),
                        ('obligations', 'candidate-D'), ('evidence', 'candidate-D')):
        original = snapshots[name]
        data = original.wire()
        if label == 'cached-answer':
            data['answer']['result'] = 'holds'
        elif label == 'erased-premise':
            data['answer']['scope']['assumptions'].remove(premise)
        elif label == 'obligations':
            data['obligations'].pop()
        else:
            data['answer']['evidence'] = []
        for kind, snap in (('unchanged', original), ('mutated', r.Record.of(data))):
            displays = [workspace.cards(snap, expanded=layout).wire()
                        for layout in product((False, True), repeat=len(workspace.CARDS))]
            if kind == 'unchanged':
                display_ok = all(r.Record.of(d['result']) == r.Record.of(original.wire()['answer']) and
                    premise in d['text'] and d['cards'][3]['summary']['freshness'] == 'current'
                    for d in displays)
            else:
                display_ok = all(d['result']['result'] == 'unknown' and
                    d['result']['attempt_status'] == 'invalid or stale evidence' and
                    d['result']['reason'] == 'search incomplete' and
                    d['result']['obligations'][0]['name'] == 'results.binding' and
                    d['cards'][3]['summary']['freshness'] != 'current' and premise in d['text']
                    for d in displays)
            c = workspace.review_change(snapshots['base-D'] if name == 'candidate-D' else original,
                                        snap, original)
            host, grant, approval = admission_fixture(c)
            stage = workspace.stage(c, grant, approval, host).wire()
            expected = dict(current=kind == 'unchanged', all_layouts_checked=True,
                stage=dict(status='staged' if kind == 'unchanged' else 'refused',
                           obligation='admission.stage' if kind == 'unchanged' else 'admission.evidence'))
            rows.append(dict(id='B21-'+label+'-'+kind, expected=expected,
                observed=dict(current=workspace.current(snap), all_layouts_checked=display_ok,
                    stage={key: stage[key] for key in ('status', 'obligation')})))
            (out/('B21-'+label+'-'+kind+'.json')).write_bytes(r.encode(dict(
                snapshot=snap.wire(), collapsed=displays[0], stage=stage)))
    return rows


GROUPS = {'B2-1': controls_b21}


def run(snapshots, change, out, packet, groups=None):
    rows = []
    for name in groups or GROUPS:
        try:
            records = GROUPS[name](snapshots, change, out, packet)
            for row in records:
                row['matched'] = row['observed'] == row['expected']
            rows += records
        except Exception:
            rows.append(dict(id=name, matched=False, error=traceback.format_exc()))
    (out/'repair2-results.json').write_bytes(r.encode(rows))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--packet', required=True, type=Path)
    parser.add_argument('--group', action='append', choices=GROUPS)
    args = parser.parse_args()
    args.out.mkdir()
    snapshots = build_snapshots(args.out/'scenarios')
    rows = run(snapshots, retry_change(snapshots), args.out, args.packet, args.group)
    failed = [row for row in rows if not row['matched']]
    for row in failed:
        print(r.encode(row).decode(), end='')
    print(f'Repair round 2 controls: {len(rows)-len(failed)}/{len(rows)} matched')
    return bool(failed)


if __name__ == '__main__':
    raise SystemExit(main())
