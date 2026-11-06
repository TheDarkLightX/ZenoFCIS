"""Repair round 2 controls. Caller holds the shared heavy lane."""
import argparse
import copy
import json
import importlib.util
from itertools import product
from pathlib import Path
import traceback
from unittest.mock import patch

import results as r
import observations
import refund_recovery as recovery
import review_workspace as workspace
from check_review_repairs import outcome, require
from test_review_workspace import build_snapshots, retry_change, admission_fixture


def controls_b21(snapshots, change, out, packet):
    rows = []
    premise = 'public amount before action; isolated recovery case'
    for label, name in (('cached-answer', 'candidate-N'), ('erased-premise', 'candidate-D'),
                        ('obligations', 'candidate-D'), ('evidence', 'candidate-D'),
                        ('missing-answer', 'candidate-N')):
        original = snapshots[name]
        data = original.wire()
        if label == 'cached-answer':
            data['answer']['result'] = 'holds'
        elif label == 'erased-premise':
            data['answer']['scope']['assumptions'].remove(premise)
        elif label == 'obligations':
            data['obligations'].pop()
        elif label == 'missing-answer':
            data.pop('answer')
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
            # Admission consumes current after regenerating consequences. For a
            # missing cache, retain the genuine comparison and bind the altered
            # snapshot explicitly so detector regeneration itself can refuse.
            c = workspace.review_change(snapshots['base-D'] if name == 'candidate-D' else original,
                                        original if label == 'missing-answer' else snap, original,
                                        snapshots['candidate-N'] if name == 'candidate-D' else None)
            if label == 'missing-answer' and kind == 'mutated':
                modified = c.wire(); modified['after'] = snap.wire(); c = r.Record.of(modified)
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


def controls_b22(snapshots, change, out, packet):
    s = snapshots['candidate-D'].wire()
    adapter, validation = r.Record.of(s['adapter']), r.Record.of(s['validation'])
    rows = []
    for index, value in ((0, False), (1, True)):
        children = copy.deepcopy(s['children'])
        children[0]['report']['packet']['certificate']['winning'][index] = value
        snap = workspace.snapshot(adapter, validation, children)
        answer = snap.wire()['answer']
        c = workspace.review_change(snapshots['base-D'], snap, snapshots['candidate-D'], snapshots['candidate-N'])
        host, grant, approval = admission_fixture(c)
        staged = workspace.stage(c, grant, approval, host).wire()
        display = workspace.cards(snap, expanded=(True,)*len(workspace.CARDS)).wire()
        observed = dict(answer=outcome(r.Record.of(answer)), current=workspace.current(snap),
            stage={key: staged[key] for key in ('status','obligation')},
            no_payload=answer['payload'] is None, display_unknown=display['result']['result']=='unknown')
        expected = dict(answer=dict(result='unknown', attempt_status='invalid or stale evidence',
            reason='search incomplete', obligation='results.binding', detail='receipt bytes, digest and report disagree'),
            current=False, stage=dict(status='refused', obligation='admission.evidence'),
            no_payload=True, display_unknown=True)
        rows.append(dict(id='B22-boolean-alias-'+str(index), expected=expected, observed=observed))
        (out/('B22-boolean-alias-'+str(index)+'.json')).write_bytes(r.encode(dict(snapshot=snap.wire(), stage=staged)))
    children = copy.deepcopy(s['children'])
    raw = ('  '+json.dumps(children[0]['report'], indent=4, sort_keys=False)+'  \n').encode('ascii')
    children[0].update(legacy_receipt=raw.decode('ascii'), legacy_sha256=r.digest(raw))
    snap = workspace.snapshot(adapter, validation, children)
    answer = snap.wire()['answer']
    decoded = [observations.decode(child['legacy_receipt'].encode('ascii')) for child in children]
    c = workspace.review_change(snapshots['base-D'], snap, snapshots['candidate-D'], snapshots['candidate-N'])
    host, grant, approval = admission_fixture(c)
    display = workspace.cards(snap, expanded=(True,)*len(workspace.CARDS)).wire()
    rows.append(dict(id='B22-noncanonical-positive', expected=dict(result='holds', current=True, staged=True,
        receipt_preserved=True, payload_from_receipt=True, display_from_receipt=True), observed=dict(
        result=answer['result'], current=workspace.current(snap),
        staged=workspace.stage(c, grant, approval, host).wire()['status']=='staged',
        receipt_preserved=snap.wire()['children'][0]['legacy_receipt'].encode('ascii')==raw and
            answer['legacy_receipts'][0]['sha256']==r.digest(raw),
        payload_from_receipt=r.encode(answer['payload']['value'])==r.encode([
            dict(amount=c['amount'],packet=d['packet']) for c,d in zip(children,decoded)]),
        display_from_receipt=r.encode(display['cards'][3]['details']['certificates'])==r.encode(decoded))))
    (out/'B22-noncanonical-receipt.json').write_bytes(raw)
    return rows


def controls_b23(snapshots, change, out, packet):
    a = r.Record.of(snapshots['candidate-D'].wire()['adapter'])
    data = a.wire(); q = r.Record.of(data['question'])
    path = packet/'reviews/build-review-2-probes/app_effects_witness_mutant.py'
    spec = importlib.util.spec_from_file_location('repair_witness_mutant', path)
    mutant = importlib.util.module_from_spec(spec); spec.loader.exec_module(mutant)
    with patch.object(recovery, 'app_effects', mutant):
        bad = recovery.produce(data['source'], data['binding'], q)
        shared = recovery.validate(data['source'], data['binding'], q, bad).wire()
    restored = recovery.validate(data['source'], data['binding'], q, bad).wire()
    expected = dict(accepted=False, obligation='adapter.emission', attempt_status='candidate-rejected',
                    reason='certificate rejected')
    keys = tuple(expected)
    rows = [dict(id='B23-witness-plant-'+label, expected=expected,
                 observed={k: value[k] for k in keys}) for label, value in (('shared',shared),('restored',restored))]
    (out/'B23-witness-mutant-adapter.json').write_bytes(bad.raw)
    # Lead R4-L2, 2026-11-06: a different valid witness keeps truthful auxiliary
    # reference bytes. Neither that table nor the submitted maps is an oracle.
    positive = a.wire()
    plan = json.loads(positive['provenance']['zal-effect-plan.json'])
    model, _, _, _, _, _ = recovery.app_effects.parse(data['source'])
    domain = recovery.witness_domain(model, json.loads(data['binding']), data['table'])
    witness = plan['rules'][0]['witness']
    encoded, source_row = next((key, value) for key, value in reversed(list(domain.items()))
        if value['result']['rule'] == plan['rules'][0]['rule'] and value['emitted'] and
        ' '.join(map(str, key)) != witness['input'])
    witness.update(input=' '.join(map(str, encoded)), deliveries=source_row['emitted'])
    positive['provenance']['zal-effect-plan.json'] = json.dumps(plan, indent=2)+'\n'
    mapping = json.loads(positive['provenance']['zal-source-map.json'])
    mapping['effect_plan_sha256'] = r.digest(positive['provenance']['zal-effect-plan.json'].encode())
    mapping['states'] = {}; mapping['events'] = {}
    positive['provenance']['zal-source-map.json'] = json.dumps(mapping,indent=2)+'\n'
    with patch.object(recovery.app_effects, 'lower', side_effect=AssertionError('validator called lower')):
        valid = recovery.validate(data['source'],data['binding'],q,r.Record.of(positive)).wire()
    (out/'B23-independent-valid-witness-adapter.json').write_bytes(r.Record.of(positive).raw)
    rows.append(dict(id='B23-independent-valid-witness', expected=dict(accepted=True,obligation='adapter.validate'),
        observed={k:valid[k] for k in ('accepted','obligation')}))
    for label, input_text in (('trailing-field','152 0 120 1 1 0'),('missing-field','152 0 120 1'),
                              ('bad-boolean','152 0 120 1 2'),('unknown-state','999 0 120 1 1'),
                              ('invalid-integer','152 0 120 1 false')):
        malformed = copy.deepcopy(data)
        plan = json.loads(malformed['provenance']['zal-effect-plan.json'])
        plan['rules'][0]['witness']['input'] = input_text
        malformed['provenance']['zal-effect-plan.json'] = json.dumps(plan,indent=2)+'\n'
        mapping = json.loads(malformed['provenance']['zal-source-map.json'])
        mapping['effect_plan_sha256'] = r.digest(malformed['provenance']['zal-effect-plan.json'].encode())
        malformed['provenance']['zal-source-map.json'] = json.dumps(mapping,indent=2)+'\n'
        invalid = recovery.validate(data['source'],data['binding'],q,r.Record.of(malformed)).wire()
        rows.append(dict(id='B23-'+label,expected=expected,observed={k:invalid[k] for k in keys}))
    return rows


def controls_b24(snapshots, change, out, packet):
    s = snapshots['candidate-D'].wire()
    adapter, validation = r.Record.of(s['adapter']), r.Record.of(s['validation'])
    rows = []
    samples = [('invalid-json', b'{\n', None, 'JSONDecodeError'),
               ('array', b'[]\n', [], 'must be an object'),
               ('null', b'null\n', None, 'must be an object'),
               ('empty-object', b'{}\n', {}, 'schema or status'),
               ('nul-byte', b'\x00', None, 'JSONDecodeError')]
    for field in ('packet','compilation','scope'):
        report = copy.deepcopy(s['children'][0]['report']); report[field] = []
        samples.append(('shape-'+field, r.encode(report), report, field+' must be an object'))
    report = copy.deepcopy(s['children'][0]['report']); report.update(status='UNKNOWN',stop=[])
    samples.append(('shape-stop',r.encode(report),report,'stop must be a string'))
    for label, raw, report, diagnostic in samples:
        children = copy.deepcopy(s['children'])
        children[0].update(legacy_receipt=raw.decode('ascii'), legacy_sha256=r.digest(raw), report=report)
        answers = [('parent', recovery.close_parent(adapter,validation,children)),
                   ('case', recovery.normalize_case(adapter,validation,0,raw))]
        (out/('B24-'+label+'.receipt')).write_bytes(raw)
        for route, answer in answers:
            value = answer.wire()
            observed = {key:value[key] for key in ('result','attempt_status','reason')}
            observed.update(obligation=value['obligations'][0]['name'],
                diagnostic_retained=diagnostic in value['obligations'][0]['detail'],
                exact_byte_identity=value['legacy_receipts'][0]==dict(sha256=r.digest(raw),bytes=len(raw)) and
                    (out/('B24-'+label+'.receipt')).read_bytes()==raw,
                source_only_bindings=all(value['bindings'][key] == dict(schema='zal/result-binding/1',sha256=r.digest([]))
                                         for key in ('arena','certificates')))
            expected = dict(result='unknown',attempt_status='invalid or stale evidence',reason='search incomplete',
                obligation='results.binding',diagnostic_retained=True,exact_byte_identity=True,source_only_bindings=True)
            rows.append(dict(id='B24-'+label+'-'+route,expected=expected,observed=observed))
            (out/('B24-'+label+'-'+route+'.json')).write_bytes(answer.raw)
        snap = workspace.snapshot(adapter,validation,children)
        display = workspace.cards(snap,expanded=(False,)*len(workspace.CARDS)).wire()
        require(display['result']['result']=='unknown' and display['cards'][3]['summary']['freshness']!='current',
                'malformed evidence displayed as current')
    raw = b'\xff\xfe{'
    answer = recovery.normalize_case(adapter,validation,0,raw).wire()
    (out/'B24-invalid-unicode.receipt').write_bytes(raw)
    rows.append(dict(id='B24-invalid-unicode-case', expected=dict(result='unknown',
        attempt_status='invalid or stale evidence',reason='search incomplete',obligation='results.binding',
        diagnostic_retained=True,exact_byte_identity=True), observed=dict(
        **{key:answer[key] for key in ('result','attempt_status','reason')},
        obligation=answer['obligations'][0]['name'],
        diagnostic_retained='UnicodeDecodeError' in answer['obligations'][0]['detail'],
        exact_byte_identity=answer['legacy_receipts'][0]==dict(sha256=r.digest(raw),bytes=len(raw)))))
    for route, answer in (('parent', recovery.close_parent(adapter,validation,s['children'])),
                          ('case', recovery.normalize_case(adapter,validation,0,s['children'][0]['legacy_receipt'].encode('ascii')))):
        value=answer.wire()
        rows.append(dict(id='B24-valid-'+route, expected=dict(result='holds',attempt_status=None,reason=None,
            exact_byte_identity=True), observed=dict(
            **{key:value[key] for key in ('result','attempt_status','reason')},
            exact_byte_identity=value['legacy_receipts'][0]['sha256']==s['children'][0]['legacy_sha256'])))
    # The registered L6 zero-work fixture is an outside definition, not a new limit.
    children = recovery.check_children(adapter,out/'B24-budget',
        limits={**recovery.LEGACY_LIMITS.wire(),'max_work':0},seconds=recovery.SOLVER_SECONDS)
    snap = workspace.snapshot(adapter,validation,children)
    display = workspace.cards(snap,expanded=(False,)*len(workspace.CARDS)).wire()
    value = display['result']
    rows.append(dict(id='B24-budget-cards',expected=dict(result='unknown',attempt_status='budget',reason='budget',
        allowance=0,observed=1),observed=dict(**{key:value[key] for key in ('result','attempt_status','reason')},
        allowance=value['budget']['allowance'] if value['budget'] else None,
        observed=value['budget']['observed'] if value['budget'] else None)))
    return rows


GROUPS = {'B2-1': controls_b21, 'B2-2': controls_b22, 'B2-3': controls_b23, 'B2-4': controls_b24}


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
