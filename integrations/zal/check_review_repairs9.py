"""Round 9 encoding-boundary controls. Caller holds the heavy lane; offline."""
import copy
import hashlib
import inspect
import json
from unittest.mock import patch

import refund_provenance
import refund_recovery as recovery
import review_workspace as workspace
import results as r
from check_review_repairs4 import row
from check_review_repairs8 import INVALID, brief
from check_review_sweeps import (boundary_wire, mutate, repair_change_hashes,
                                 stage_fixture, stage_mutant)


# Exact inventory positions supplied by the lead's complete round-8 diagnosis.
CONTEXT_CASES = (
    ('after', ('bound',), 151555),
    ('after', ('symbols', 'Complete', 'arity'), 151565),
    ('after', ('symbols', 'Safe', 'arity'), 151575),
    ('before', ('bound',), 168445),
    ('before', ('symbols', 'Complete', 'arity'), 168455),
    ('before', ('symbols', 'Safe', 'arity'), 168465),
)
REFUSED = dict(status='refused', obligation='admission.evidence')
STAGED = dict(status='staged', obligation='admission.stage')


def receipts(change):
    return {key: [(child['legacy_receipt'], child['legacy_sha256'])
                  for child in change[key]['children']]
            for key in ('before', 'after', 'old_reasked', 'receiver_contrast')}


def run(snapshots, change, out, packet):
    rows = []
    baseline = change.wire()
    prepared = stage_fixture(workspace, change)
    for side, field, first_index in CONTEXT_CASES:
        path = (side, 'context', *field)
        name = side + '-' + '-'.join(field)
        for offset, (sign, literal) in enumerate((('positive', '1e309'), ('negative', '-1e309'))):
            data = mutate(boundary_wire(baseline), path, 'range-overflow-exponent',
                          dict(json_number=literal))
            hostile = r.Record(boundary_wire(data))
            (out / ('inventory-' + str(first_index + offset) + '.json')).write_bytes(hostile.raw)

            def observe(hostile=hostile):
                data = hostile.wire()
                _, failure = workspace.checked_change(hostile)
                displayed = r.Record(boundary_wire(data['after']))
                expanded = workspace.cards(displayed, expanded=(True,) * len(workspace.CARDS), change=hostile)
                collapsed = workspace.cards(displayed, expanded=(False,) * len(workspace.CARDS), change=hostile)
                # This exact helper previously escaped while hashing context,
                # before either staging predicate could consume the mutant.
                repair_change_hashes(data, recovery, path)
                retained = r.Record.of(data)
                stage = stage_mutant(workspace, retained, change, prepared)
                return dict(checked=brief(failure), expanded=brief(expanded.wire()['result']),
                    collapsed=brief(collapsed.wire()['result']),
                    cards_render=bool(expanded.wire()['text']) and bool(collapsed.wire()['text']),
                    stage={key: stage[key] for key in ('status', 'obligation')},
                    receipt_bytes_kept=receipts(retained.wire()) == receipts(baseline),
                    serializable=r.encode(retained.wire()) == retained.raw)

            rows.append(row('B91-context-' + name + '-' + sign,
                dict(checked=INVALID, expanded=INVALID, collapsed=INVALID, cards_render=True,
                     stage=REFUSED, receipt_bytes_kept=True, serializable=True), observe))

        # These fields assert the exact registered context. Their genuine source
        # value is the positive; a different finite value is still stale evidence.
        def observe_positive(path=path):
            data = copy.deepcopy(baseline)
            node = data
            for part in path:
                node = node[part]
            positive = r.Record(boundary_wire(data))
            comparison, failure = workspace.checked_change(positive)
            cards = workspace.cards(snapshots['candidate-D'], expanded=(True,) * len(workspace.CARDS), change=positive)
            stage = stage_mutant(workspace, positive, change, prepared)
            return dict(value=node, accepted=failure is None and comparison is not None,
                bytes_unchanged=positive.raw == change.raw,
                cards_unchanged=cards == workspace.cards(snapshots['candidate-D'], expanded=(True,) * len(workspace.CARDS), change=change),
                stage={key: stage[key] for key in ('status', 'obligation')},
                receipt_bytes_kept=receipts(positive.wire()) == receipts(baseline))

        rows.append(row('B91-context-' + name + '-legal',
            dict(value=recovery.HORIZON, accepted=True, bytes_unchanged=True,
                 cards_unchanged=True, stage=STAGED, receipt_bytes_kept=True), observe_positive))

    tagged = lambda text: dict(schema='zal/rejected-number/1', value=text)
    hostile_numbers = dict(nested=([float('inf'), float('-inf'), float('nan'), 10**309, -(10**309)],),
                           receipt=' {"value":1e309,"negative":-1e309} \n')
    expected_numbers = dict(nested=[[tagged('+infinity'), tagged('-infinity'), tagged('nan'),
        tagged(hex(10**309)), tagged(hex(-(10**309)))]], receipt=hostile_numbers['receipt'])
    expected_bytes = (json.dumps(expected_numbers, sort_keys=True, ensure_ascii=True, separators=(',', ':')) + '\n').encode()
    rows.append(row('B91-encoding-owned-record', dict(exact=True, idempotent=True, receipt_bytes_kept=True),
        lambda: dict(exact=r.Record.of(hostile_numbers).raw == expected_bytes,
            idempotent=r.encode(r.Record.of(hostile_numbers).wire()) == expected_bytes,
            receipt_bytes_kept=r.Record.of(hostile_numbers).wire()['receipt'] == hostile_numbers['receipt'])))
    rows.append(row('B91-encoding-formatted-json', dict(exact=True),
        lambda: dict(exact=r.json_text(hostile_numbers, sort_keys=True, indent=2) ==
                     json.dumps(expected_numbers, sort_keys=True, indent=2))))
    rows.append(row('B91-encoding-bindings', dict(exact=True),
        lambda: dict(exact=all(value['sha256'] == hashlib.sha256(expected_bytes).hexdigest()
            for value in r.bind({key: hostile_numbers for key in r.BINDINGS}).values()))))
    bindings = r.bind({key: None for key in r.BINDINGS})
    rows.append(row('B91-encoding-refusal-scope', dict(exact=True, outcome=INVALID),
        lambda: dict(exact=r.unknown('invalid or stale evidence', 'results.binding', bindings=bindings,
            scope=hostile_numbers, detail=hostile_numbers).wire()['scope'] == expected_numbers,
            outcome=brief(r.check_binding({}, hostile_numbers, bindings=bindings, scope=hostile_numbers)))))
    legal = dict(numbers=[0, -1, 0.5, r.MAX_FINITE_REAL, int(r.MAX_FINITE_REAL)], receipt=hostile_numbers['receipt'])
    rows.append(row('B91-encoding-legal-bytes', dict(exact=True), lambda: dict(exact=r.encode(legal) ==
        (json.dumps(legal, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False) + '\n').encode())))
    rows.append(row('B91-encoding-inert-candidate', dict(status='unresolved', authority_unchanged=True, exact=True),
        lambda: dict(status=workspace.submit_generated(change, dict(formula='unresolved', explanation=hostile_numbers)).wire()['status'],
            authority_unchanged=workspace.submit_generated(change, dict(formula='unresolved', explanation=hostile_numbers)).wire()['state'] == baseline,
            exact=workspace.submit_generated(change, dict(formula='unresolved', explanation=hostile_numbers)).wire()['candidate']['explanation'] == expected_numbers)))

    for label, path in (
        ('reasked-context', ('old_reasked', 'context', 'bound')),
        ('contrast-context', ('receiver_contrast', 'context', 'bound')),
        ('consequence-cache', ('consequences', 'changes', 'effects', 'new_send_after_unknown')),
        ('audit-identity', ('audit', 'previous_snapshot')),
    ):
        def observe_envelope(path=path):
            data = mutate(boundary_wire(baseline), path, 'range-overflow-exponent', dict(json_number='1e309'))
            retained = r.Record.of(data)
            _, failure = workspace.checked_change(retained)
            cards = workspace.cards(snapshots['candidate-D'], expanded=(True,) * len(workspace.CARDS), change=retained)
            # Keep the literal hostile input for the actual consumer as well as
            # the canonical retained representation. Neither can stage.
            raw = r.Record(boundary_wire(data))
            staged = stage_mutant(workspace, raw, change, prepared)
            return dict(outcome=brief(failure), cards=brief(cards.wire()['result']),
                stage={key: staged[key] for key in ('status', 'obligation')},
                receipt_bytes_kept=receipts(retained.wire()) == receipts(baseline))
        rows.append(row('B91-envelope-' + label,
            dict(outcome=INVALID, cards=INVALID, stage=REFUSED, receipt_bytes_kept=True), observe_envelope))

    # Exercise every independent-validator text encoder on an actual admitted
    # source. The trace proves coverage; equality with the established format
    # checks the independent source identity, UI, policy and Rust fixture bytes.
    source_lines = inspect.getsourcelines(refund_provenance.check)
    sites = [source_lines[1] + offset for offset, line in enumerate(source_lines[0]) if 'r.json_text(' in line]
    for site in sites:
        def observe_site(site=site):
            calls = []
            formatter = r.json_text
            def traced(value, **formatting):
                caller = inspect.currentframe().f_back
                if caller.f_code.co_filename == refund_provenance.__file__ and caller.f_lineno == site:
                    calls.append(value)
                return formatter(value, **formatting)
            a = r.Record.of(snapshots['candidate-D'].wire()['adapter']); data = a.wire()
            with patch.object(r, 'json_text', new=traced):
                validation = recovery.validate(data['source'], data['binding'], r.Record.of(data['question']), a).wire()
            return dict(accepted=validation['accepted'], site_executed=bool(calls),
                legacy_format_unchanged=all(formatter(value, sort_keys=True) == json.dumps(value, sort_keys=True) for value in calls))
        rows.append(row('B91-encoding-validator-line-' + str(site),
                        dict(accepted=True, site_executed=True, legacy_format_unchanged=True), observe_site))
    for name in ('nested-json.receipt', 'decoder-recursion.receipt'):
        raw = (packet / 'reviews/build-review-3-probes' / name).read_bytes()
        rows.append(row('B91-encoding-depth-' + name.removesuffix('.receipt'), dict(exact=True),
            lambda raw=raw: dict(exact=r.encode(json.loads(raw)) == raw + b'\n')))
    (out / 'repair9-results.json').write_bytes(r.encode(rows))
    return rows
