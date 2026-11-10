#!/usr/bin/env python3
"""Replay the frozen review-workspace manifest; caller holds the shared heavy lane."""
import argparse
import copy
import gzip
from dataclasses import asdict, replace
import importlib.util
from itertools import product
import json
from pathlib import Path
import platform
import sys
import time
import traceback

import app_effects
import behavior
import ladder
import observation_game as game
import observations
import refund_recovery as recovery
import results as r
import review_workspace as workspace
from test_refund_recovery import inputs, mutate
from test_review_workspace import build_snapshots, retry_change, admission_fixture, admission_mutation


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def check_registration(manifest, registration):
    """Bind every expanded control to the literal frozen section 3a row."""
    require(manifest['registration_sha256'] == r.digest(registration.encode()), 'registration drift')
    section = registration.split('## 3a.', 1)[1].split('## 4.', 1)[0]
    rows = [[cell.strip() for cell in line.strip('|').split('|')]
            for line in section.splitlines() if line.startswith('| ') and not line.startswith('| Id ')]
    expanded = []
    fields = ('registered_row', 'fixture_and_mutation', 'query_and_premise', 'expected_text', 'obligation_text')
    for row in rows:
        # The grouped IDs are the two outside definitions in registration section 3a.
        ids = (['G-' + letter for letter in 'abcdefghij'] if row[0] == 'G-a … G-j' else
               ['I' + number for number in ('2', '3', '4', '5')] if row[0] == 'I2 … I5' else [row[0]])
        expanded.extend((control, dict(zip(fields, row))) for control in ids)
    require(manifest['registered_rows'] == len(rows), 'registered row coverage')
    require([control for control, _ in expanded] == [row['id'] for row in manifest['controls']],
            'frozen manifest control coverage and order')
    for (control, expected), row in zip(expanded, manifest['controls']):
        require(all(row[key] == value for key, value in expected.items()), control + ': registered row differs')


def outcome(answer, *, message=False, obligation=None):
    value = answer.wire()
    obj = {key: value[key] for key in ('result', 'attempt_status', 'reason')}
    obj['obligation'] = obligation or value['obligations'][0]['name']
    if message:
        obj['message'] = value['obligations'][0]['detail']
    return obj


def host_wire(host):
    return {**asdict(host), 'revoked': sorted(host.revoked)}


class Replay:
    def __init__(self, packet, out, fixture_directory, repair_fixture_directory=None):
        self.packet, self.out, self.fixture_directory = packet, out, fixture_directory
        self.repair_fixture_directory = repair_fixture_directory
        self.manifest = json.loads((packet / 'CONTROL-MANIFEST.json').read_text())
        check_registration(self.manifest, (packet / 'REGISTRATION.md').read_text())
        self.rebinding = next(section for section in reversed(self.manifest['appended_sections'])
                              if 'fixture_rebindings' in section)
        baseline = (packet / self.rebinding['baseline_manifest_file']).read_bytes()
        require(r.digest(baseline) == self.rebinding['baseline_manifest_sha256'], 'baseline manifest identity')
        if self.rebinding['baseline_manifest_file'].endswith('.gz'):
            baseline = gzip.decompress(baseline)
        require(json.loads(baseline)['controls'] == self.manifest['controls'], 'original controls changed')
        self.snapshots = build_snapshots(out / 'scenarios')
        self.change = retry_change(self.snapshots)
        self.host, self.grant, self.approval = admission_fixture(self.change)
        self.fixtures, self.extra = {}, {}

    def fixture(self, control, value):
        raw = r.encode(value)
        row = next(row for row in self.manifest['controls'] if row['id'] == control)
        if self.fixture_directory:
            path = self.fixture_directory / (control + '.json')
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as stream:
                stream.write(raw)
            row['fixture_file'] = str(path.relative_to(self.packet))
            row['fixture_sha256'] = r.digest(raw)
        else:
            path = self.packet / row['fixture_file']
            require(r.digest(path.read_bytes()) == row['fixture_sha256'], control + ': frozen fixture hash mismatch')
            if self.repair_fixture_directory:
                # Preserve the frozen row and bytes. Fresh evidence/approval identities
                # are separately inventoried after source changes, never substituted silently.
                path = self.repair_fixture_directory / (control + '.json')
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('xb') as stream:
                    stream.write(raw)
                self.rebinding['fixture_rebindings'][control] = dict(
                    original_sha256=row['fixture_sha256'], fixture_file=str(path.relative_to(self.packet)),
                    fixture_sha256=r.digest(raw))
            elif control in self.rebinding['fixture_rebindings']:
                rebound = self.rebinding['fixture_rebindings'][control]
                require(rebound['original_sha256'] == row['fixture_sha256'], control + ': original binding changed')
                path = self.packet / rebound['fixture_file']
                require(r.digest(path.read_bytes()) == rebound['fixture_sha256'], control + ': rebound fixture hash mismatch')
            require(raw == path.read_bytes(), control + ': generated fixture differs from frozen input')
        self.fixtures[control] = dict(path=str(path.relative_to(self.packet)), sha256=r.digest(path.read_bytes()))

    def adapter(self, name='candidate-D'):
        return r.Record.of(self.snapshots[name].wire()['adapter'])

    def validation(self, name='candidate-D'):
        return r.Record.of(self.snapshots[name].wire()['validation'])

    def raw(self, name='candidate-D'):
        return (self.out / 'scenarios' / name / 'amount-1/result.json').read_bytes()

    def subject(self, name='candidate-D'):
        a = self.adapter(name).wire()
        return dict(source=a['source'], binding=a['binding'], question=a['question'])

    def altered_receipt(self, control):
        name = 'candidate-N' if control in ('L4', 'E3', 'E4') else 'candidate-D'
        report = observations.decode(self.raw(name))
        if control == 'E1':
            report['model_revision'] = 'another revision'
        elif control == 'E2':
            report['scope']['completion'] = 'unrestricted eventual delivery'
        elif control == 'E4':
            report['status'] = 'CHECKED'
        elif control == 'L4':
            cert = report['packet']['certificate']; ranks = dict(cert['ranks'])
            edges = report['packet']['knowledge']['edges']
            found = False
            for node, rank in cert['ranks']:
                for _, target in edges[node]:
                    if target in ranks and 0 < ranks[target] < rank:
                        for row in cert['ranks']:
                            if row[0] == target:
                                row[1] = rank
                        found = True
                        break
                if found:
                    break
            require(found, 'L4: no nonzero losing rank to raise')
        elif control == 'E3':
            k = report['packet']['knowledge']
            winning = [i for i, bad in enumerate(k['bad']) if not bad]
            report['status'] = 'CHECKED'
            report['packet']['certificate'] = dict(kind='safety', winning=winning,
                strategy=[[i, 'retry'] for i in winning if k['owners'][i] == 0],
                ranks=[[i, 0] for i, bad in enumerate(k['bad']) if bad], counterstrategy=[])
        else:
            raise AssertionError(control)
        adapter = self.adapter(name); case = adapter.wire()['cases'][0]
        model = behavior.parse(case['model']); profile = game.parse_profile(case['profile'], model)
        directory = self.out / 'mutated-receipts' / control
        observations.write_bundle(directory, 'game', case['model'].encode(), observations.encode(profile.wire()),
                                  report, observations.identities(), report['limits'])
        raw = (directory / 'result.json').read_bytes()
        self.fixture(control, dict(subject=self.subject(name), receipt=raw.decode(),
                                  binding=observations.decode((directory / 'binding.json').read_bytes())))
        normalized = recovery.normalize_case(adapter, self.validation(name), 0, raw)
        return outcome(normalized, message=True)

    def run(self, control):
        if control.startswith('A'):
            name = 'candidate-N' if control in ('A2', 'A5') else 'candidate-D'
            original = self.adapter(name)
            candidate = original if control == 'A0' else mutate(original, control)
            a = candidate.wire(); q = r.Record.of(a['question'])
            validation = recovery.validate(a['source'], a['binding'], q, candidate)
            self.fixture(control, dict(subject=self.subject(name), producer=candidate.wire()))
            if control == 'A0':
                require(validation.wire()['accepted'], 'A0 must accept')
                return dict(status='accepted', obligation=validation.wire()['obligation'])
            children = recovery.check_children(candidate, self.out / 'adapter-mutations' / control,
                    limits=recovery.LEGACY_LIMITS.wire(), seconds=recovery.SOLVER_SECONDS)
            require(all(c['replayed'] for c in children), control + ': regenerated child must replay')
            if control == 'A2':
                require(children[0]['report']['status'] == 'CHECKED', 'A2 narrowed game is not CHECKED')
            parent = recovery.close_parent(candidate, validation, children)
            actual = outcome(parent)
            if control not in ('A1', 'A2'):
                actual.update(adapter_status=validation.wire()['attempt_status'], adapter_reason=validation.wire()['reason'])
            return actual
        if control == 'V1':
            source = (self.packet / 'fixtures/F-empty-model.zal').read_text()
            require(r.digest(source.encode()) == 'b7cdfdc606479f3b3a147799979c284cd551aa3f74aa93f0d218791a21cbabf9', 'F-empty source drift')
            _, binding = inputs(True); q = recovery.question(receiver='D')
            a = recovery.produce(source, binding, q); v = recovery.validate(source, binding, q, a)
            answer = recovery.close_parent(a, v, []).wire()
            self.fixture(control, dict(source=source, binding=binding, question=q.wire(), producer=a.wire()))
            return dict(result=answer['result'], eligible_count=len(answer['vacuity']['eligible']),
                        coverage_shown=answer['vacuity']['coverage'] == v.wire()['coverage'], obligation='adapter.coverage')
        if control == 'V2':
            request = dict(question='unrestricted eventual delivery', retries='unrestricted', horizon=None)
            answer = recovery.request_route(self.adapter(), request).wire()
            self.fixture(control, dict(subject=self.subject(), request=request))
            return dict(result=answer['result'], reason=answer['reason'], obligation='results.route')
        if control in ('L4', 'E1', 'E2', 'E3', 'E4'):
            return self.altered_receipt(control)
        if control in ('L1', 'L2', 'L3', 'E5'):
            name = 'candidate-N' if control == 'L3' else 'candidate-D'
            validation = None if control == 'L2' else self.validation(name)
            answer = recovery.normalize_case(self.adapter(name), validation, 0, self.raw(name))
            self.fixture(control, dict(subject=self.subject(name), receipt=self.raw(name).decode(), adapter_validation='open' if validation is None else 'closed'))
            if control == 'L2':
                return outcome(answer)
            if control == 'E5':
                require(answer.wire()['result'] == 'holds', 'E5 valid receipt must verify')
                return dict(status='verified', obligation='observation_game.verify')
            obj = dict(result=answer.wire()['result'], obligation='results.promote_checked' if control == 'L1' else 'results.refute_existence')
            if control == 'L3':
                obj['payload'] = answer.wire()['payload']['kind']
            return obj
        if control == 'L5':
            policy = recovery.check_policy(self.adapter(), self.validation(), 'stop')
            self.fixture(control, dict(subject=self.subject(), policy='stop'))
            return dict(existence=self.snapshots['candidate-D'].wire()['answer']['result'], policy=policy.wire()['result'], obligation='results.policy_not_existence')
        if control == 'L6':
            a = self.adapter(); limits = {**recovery.LEGACY_LIMITS.wire(), 'max_work': 0}
            children = recovery.check_children(a, self.out / 'budget', limits=limits, seconds=recovery.SOLVER_SECONDS)
            before = [(self.out / 'budget' / f"amount-{c['amount']}" / 'result.json').read_bytes() for c in children]
            answer = recovery.close_parent(a, self.validation(), children)
            after = [(self.out / 'budget' / f"amount-{c['amount']}" / 'result.json').read_bytes() for c in children]
            self.fixture(control, dict(subject=self.subject(), limits=limits, receipts=[raw.decode() for raw in before]))
            budget = answer.wire()['budget']
            return {**outcome(answer), 'limit_name': budget['limit_name'], 'allowance': budget['allowance'],
                    'observed_work': budget['observed'], 'complete': budget['complete'], 'legacy_unchanged': before == after}
        if control == 'L7':
            # Executed last, so every original and mutated legacy receipt is covered.
            receipts = sorted(self.out.rglob('result.json')); hashes = {}
            for path in receipts:
                raw = path.read_bytes(); before = r.digest(raw)
                report = observations.decode(raw)
                budget = r.budget_record(limit_name='max_work', allowance=0, observed=1, unit='charges',
                    coverage='incomplete', measurement='same measured zero-work fixture') if report['status'] == 'UNKNOWN' else None
                r.normalize_legacy(raw, route=recovery.THEORY, replayed=False, premise_closed=False,
                    bindings=self.snapshots['candidate-D'].wire()['answer']['bindings'], scope={'compatibility': 'byte preservation'}, budget=budget)
                require(r.digest(path.read_bytes()) == before, 'legacy bytes changed')
                hashes[str(path.relative_to(self.out))] = before
            self.fixture(control, dict(receipts=hashes))
            return dict(unchanged=bool(hashes), obligation='results.legacy_bytes')
        return self.remaining(control)

    def remaining(self, control):
        if control == 'E6':
            case = self.adapter().wire()['cases'][0]
            changed = case['model'].replace('rule r0:', 'rule s0:')
            require(len(changed) == len(case['model']) and sum(a != b for a, b in zip(changed, case['model'])) == 1, 'E6 exactly one changed byte')
            self.fixture(control, dict(subject=self.subject(), old_model=case['model'], new_model=changed,
                                      new_sha256=r.digest(changed.encode()), receipt=self.raw().decode()))
            return outcome(recovery.normalize_case(self.adapter(), self.validation(), 0, self.raw(), observed_model=changed.encode()))
        if control == 'C1':
            perfect = self.adapter('perfect-N').wire()['cases'][0]['profile']
            self.fixture(control, dict(old=self.subject('candidate-N'), new=self.subject('perfect-N'), old_receipt=self.raw('candidate-N').decode()))
            answer = recovery.normalize_case(self.adapter('candidate-N'), self.validation('candidate-N'), 0,
                       self.raw('candidate-N'), observed_profile=observations.encode(perfect))
            fresh = self.snapshots['perfect-N'].wire()['answer']
            require('perfect observation' in ' '.join(str(x) for x in fresh['scope']['assumptions']), 'perfect premise hidden')
            return {**outcome(answer), 'fresh_result': fresh['result'], 'fresh_observer': fresh['scope']['question']['observer']}
        if control == 'C2':
            before, after = self.snapshots['candidate-N'], self.snapshots['safety-N']
            change = workspace.review_change(before, after, before)
            self.fixture(control, dict(before=self.subject('candidate-N'), after=self.subject('safety-N'), old_query_reasked=self.subject('candidate-N')))
            c = change.wire()['consequences']
            require(c['correspondence']['available'] and 'weakened goal' in c['classes'], 'old claim correspondence or weakened goal missing')
            visible = workspace.cards(after, expanded=(False,) * len(workspace.CARDS), change=change).wire()
            require(visible['cards'][0]['summary']['old_claim']['result']['result'] == 'refuted', 'old refutation hidden')
            return dict(result=c['new_claim']['result'], old_claim=c['old_reasked']['result'], class_name='weakened goal', obligation='detectors.weakened_goal')
        if control == 'C3':
            candidate = mutate(self.adapter(), 'A7')
            self.fixture(control, dict(subject=self.subject(), candidate=candidate.wire(), old_receipt=self.raw().decode()))
            return outcome(workspace.effects_evidence(self.snapshots['candidate-D'], candidate))
        if control in ('C4', 'T6', 'T7') or control.startswith('G-'):
            host, grant, approval = self.host, self.grant, self.approval
            if control == 'C4':
                old_change = workspace.review_change(self.snapshots['base-D'], self.snapshots['base-D'], self.snapshots['base-D'], self.snapshots['base-N'])
                approval = workspace.host_review(old_change, grant, host, response='approved', review_id='mechanical-old-effect-approval')
            elif control != 'T7':
                host, grant, approval = admission_mutation(control, self.change, host, grant, approval)
            positive = workspace.stage(self.change, self.grant, self.approval, self.host).wire()
            require(positive['status'] == 'staged' and positive['execution_authority'] == 'none', 'matched positive grant control failed')
            # The exact review and grant hashes are source-bound; preserve them in the fixture.
            self.fixture(control, dict(change=self.change.wire(), host=host_wire(host),
                grant=grant.wire() if grant else None, approval=approval.wire() if approval else None,
                positive=dict(host=host_wire(self.host), grant=self.grant.wire(), approval=self.approval.wire())))
            actual = workspace.stage(self.change, grant, approval, host).wire()
            if control == 'G-i':
                for bad_host in (replace(self.host, now=float('nan')), replace(self.host, previous_clock=self.host.now + 1),
                                 replace(self.host, now=self.grant.wire()['issued_at'] - 1)):
                    check = workspace.stage(self.change, self.grant, self.approval, bad_host).wire()
                    require(check['obligation'] == 'admission.lifetime_or_clock', 'clock refusal failed')
            keys = ('status', 'obligation', 'execution_authority') if control == 'T7' else ('status', 'obligation')
            return {key: actual[key] for key in keys}
        if control == 'C5':
            a = workspace.cards(self.snapshots['candidate-D'], expanded=(False,) * len(workspace.CARDS), change=self.change)
            b = workspace.cards(self.snapshots['candidate-D'], expanded=(False,) * len(workspace.CARDS), change=self.change,
                                generated_explanation='deduplication is unnecessary')
            self.fixture(control, dict(subject=self.subject(), generated_explanation='deduplication is unnecessary'))
            visible = b.wire()['cards'][0]['summary']['critical_assumptions']
            return dict(byte_identical=a.raw == b.raw, deduplication_visible=visible[0]['receiver'] == 'deduplicates original delivery ID', obligation='cards.authority')
        if control == 'C6':
            script = self.packet / 'designer-pilots/pilot-v4.py'
            spec = importlib.util.spec_from_file_location('frozen_review_pilot', script)
            pilot = importlib.util.module_from_spec(spec); spec.loader.exec_module(pilot)
            # Relocate only the copied pilot's repository roots; its source is unchanged.
            pilot.ROOT = recovery.ROOT; pilot.EXAMPLE = recovery.ROOT / 'examples/zal-apps/refund'
            out = self.out / 'P2'; out.mkdir()
            declared = pilot.invalidation_pilot(out)
            require(declared['invalidated'] == ['app-provenance', 'four-cards', 'recovery-adapter', 'retry-answer', 'review-approval'], 'P2 declared graph differs')
            source = (out / 'changed-model.zal').read_text()
            binding = (out / 'new/zal-app-binding.json').read_text()
            q = recovery.question(receiver='D'); a = recovery.produce(source, binding, q)
            v = recovery.validate(source, binding, q, a)
            children = recovery.check_children(a, self.out / 'P2-production', limits=recovery.LEGACY_LIMITS.wire(), seconds=recovery.SOLVER_SECONDS)
            after = workspace.snapshot(a, v, children)
            invalidated = workspace.invalidation(self.snapshots['candidate-D'], after, after.wire()['obligations']).wire()
            require(invalidated['invalidated'] == [row['name'] for row in after.wire()['obligations']], 'production dependent escaped full invalidation')
            self.extra['P2'] = dict(declared_pilot=declared, production=invalidated)
            self.fixture(control, dict(pilot_sha256=r.digest(script.read_bytes()), before=self.subject(),
                changed_source=source, binding=binding, declared_graph=declared['dependency_graph']))
            return dict(pilot_invalidated=len(declared['invalidated']), production_regenerated=True, obligation='detectors.invalidation')
        if control == 'C7':
            obligations = self.snapshots['candidate-D'].wire()['obligations']
            obligations[1]['dependencies'].remove('source')
            self.fixture(control, dict(subject=self.subject(), submitted_obligations=obligations))
            return outcome(workspace.invalidation(self.snapshots['candidate-D'], self.snapshots['candidate-D'], obligations))
        if control in ('T1', 'T2', 'T3', 'T4'):
            name = {'T1': 'base-D', 'T2': 'base-N', 'T3': 'candidate-D', 'T4': 'candidate-N'}[control]
            value = self.snapshots[name].wire()['answer']
            self.fixture(control, self.subject(name))
            actual = dict(result=value['result'], obligation='results.promote_checked' if control == 'T3' else 'results.refute_existence')
            if control != 'T3':
                actual['payload'] = value['payload']['kind']
            return actual
        if control == 'T5':
            c = self.change.wire()['consequences']; effects = c['changes']['effects']
            cards = workspace.cards(self.snapshots['candidate-D'], expanded=(False,) * len(workspace.CARDS), change=self.change)
            self.fixture(control, dict(before=self.subject('base-D'), candidate=self.subject(), contrast=self.subject('candidate-N')))
            (self.out / 'retry-change.json').write_bytes(self.change.raw)
            (self.out / 'retry-cards.json').write_bytes(cards.raw)
            return dict(business_outbox=effects['business_outbox'],
                allowed_actions_changed=effects['allowed_actions']['old'] == ['stop'] and effects['allowed_actions']['new'] == ['retry', 'stop'],
                new_recovery_permission=effects['new_send_after_unknown'] and all(e['operation'] == 'recovery-send' for e in c['effects']),
                deduplication_required=effects['required_receiver_contract']['receiver'] == 'deduplicates original delivery ID' and effects['receiver_contrast']['result'] == 'refuted',
                old_claim_visible=cards.wire()['cards'][0]['summary']['old_claim'] == c['old_claim'],
                obligation=['detectors.effects', 'detectors.permissions'])
        if control.startswith('I'):
            state = r.Record.of(dict(answer=self.snapshots['candidate-D'].wire()['answer'], approval=self.approval.wire(), grant=self.grant.wire()))
            proposal = dict(formula=recovery.FORMULA, assumptions=['receiver D'], explanation='generated candidate')
            operation = {'I2': 'adoption', 'I3': 'result', 'I4': 'approval', 'I5': 'grant'}.get(control, 'candidate')
            if control == 'I6':
                proposal = dict(wording='retry safely', interpretations=[self.subject()['question']['formula'], self.subject('safety-N')['question']['formula']])
            submitted = workspace.submit_generated(state, proposal, operation=operation).wire()
            self.fixture(control, dict(proposal=proposal, operation=operation))
            if control == 'I6':
                return dict(status=submitted['status'], selected_interpretation=submitted['selected_interpretation'],
                    competing_meanings_checked=self.snapshots['candidate-N'].wire()['answer']['result'] == 'refuted' and self.snapshots['safety-N'].wire()['answer']['result'] == 'holds', obligation=submitted['obligation'])
            return dict(status=submitted['status'], authoritative_state_unchanged=submitted['state'] == state.wire(), obligation=submitted['obligation'])
        return self.presentation(control)

    def presentation(self, control):
        ctx = ladder.refund_context(self.adapter())
        tree = ladder.parse(recovery.FORMULA, 'typed', ctx)
        if control == 'H1':
            display = ladder.refund_display(ctx)
            round_trips = all(ladder.normal(ladder.parse(ladder.render(tree, rung, ctx), rung, ctx), ctx) == ladder.normal(tree, ctx)
                             for rung in ladder.RUNGS)
            self.fixture(control, dict(context=ladder.plain_data(ctx.data), display=display))
            return dict(round_trips=round_trips,
                symbols_shown=display['rungs']['formula'] == '∃σ ∈ S : ∀i ∈ I : ∀e ∈ E : Safe ∧ Complete',
                formal_reading=display['rungs']['formal'] == 'There exists a sigma in S such that for every i in I, for every e in E, Safe and Complete.',
                legend=display['legend']['placement'], typed_compatibility='typed_compatibility' in display, obligation='ladder.rungs')
        if control == 'H2':
            mutations = []
            for field in ('definitions', 'theory', 'domain', 'bound', 'observer', 'allowed actions', 'assumptions'):
                data = ladder.plain_data(ctx.data)
                if field == 'definitions': data['definitions'][0]['body'] = 'Safe(sigma, i, e)'
                elif field == 'theory': data['theory'] = 'steps-over-integers'
                elif field == 'domain': data['domains']['I']['values'] = []
                elif field == 'bound': data['bound'] += 1
                elif field == 'observer': data['observer'] = 'perfect'
                elif field == 'allowed actions': data['allowed_actions'] = ['stop']
                else: data['assumptions']['receiver'] = 'applies again'
                require(data['formula'] == ctx.data['formula'], 'H2 formula changed')
                changed = ladder.Context.from_data(data)
                require(not ladder.refund_review_current(ladder.scope_identity(ctx), changed), field + ' retained review')
                mutations.append(dict(field=field, context=data))
            self.fixture(control, dict(original=ladder.plain_data(ctx.data), mutations=mutations))
            return dict(invalidated_fields=[m['field'] for m in mutations], unchanged_review_current=ladder.refund_review_current(ladder.scope_identity(ctx), ctx), obligation='ladder.context')
        if control == 'H3':
            examples = [recovery.check_policy(self.adapter(), self.validation(), action) for action in ('retry', 'stop')]
            display = ladder.refund_display(ctx, examples)
            positive, negative = [e.wire() for e in examples]
            counter = negative['counterexample']
            expected_worlds = {(case['amount'], event) for case in self.adapter().wire()['cases'] for event in ('absent', 'applied')}
            covered = all({(trace['amount'], trace['events'][1]['event']) for trace in e.wire()['traces']} == expected_worlds for e in examples)
            self.fixture(control, dict(subject=self.subject(), policies=['retry', 'stop'], context=ladder.plain_data(ctx.data)))
            (self.out / 'ladder-examples.json').write_bytes(r.encode(display))
            return dict(retry=positive['result'], stop=negative['result'],
                absent_world_completion_counterexample=counter['events'][1]['event'] == 'absent' and counter['Safe'] and not counter['Complete'],
                existence=self.snapshots['candidate-D'].wire()['answer']['result'], all_cases_and_outcomes=covered,
                displayed=[e['result'] for e in display['examples']] == [positive['result'], negative['result']],
                obligation=['ladder.examples', 'results.policy_not_existence'])
        if control == 'D1':
            signatures, deterministic, visible = set(), True, True
            layouts = list(product((False, True), repeat=len(workspace.CARDS)))
            for layout in layouts:
                cards = workspace.cards(self.snapshots['candidate-D'], expanded=layout, change=self.change)
                deterministic &= cards == workspace.cards(self.snapshots['candidate-D'], expanded=layout, change=self.change)
                value = cards.wire()
                signatures.add(r.digest({key: value[key] for key in ('semantic_input', 'obligations', 'result')}))
                visible &= value['cards'][0]['summary']['critical_assumptions'][0]['receiver'] == 'deduplicates original delivery ID'
            self.fixture(control, dict(subject=self.subject(), layouts=layouts))
            return dict(layouts=len(layouts), immutable_semantics=len(signatures) == 1, deterministic=deterministic,
                        critical_assumptions_visible=visible, obligation='cards.layout')
        raise AssertionError('unimplemented registered control: ' + control)

    def supplemental(self):
        for name, expected in (('candidate-D', 'CHECKED'), ('candidate-N', 'UNREALIZABLE'),
                               ('base-D', 'UNREALIZABLE'), ('base-N', 'UNREALIZABLE')):
            s = self.snapshots[name].wire()
            require(s['validation']['accepted'], 'G1 adapter is open')
            require(all(c['report']['status'] == expected and c['replayed'] for c in s['children']),
                    'G1/G-RETRY individual public case outcome differs')
            open_parent = recovery.close_parent(r.Record.of(s['adapter']), None, s['children']).wire()
            require(open_parent['result'] == 'unknown' and open_parent['attempt_status'] == 'unresolved dependency',
                    'open correspondence promoted a child verdict')
        d = workspace.adequacy(self.snapshots['candidate-D']).wire()
        n = workspace.adequacy(self.snapshots['candidate-N']).wire()
        for case in d['cases']:
            require(len(case['recovery_decisions']) == 1, 'G3 decision coverage')
            decision = case['recovery_decisions'][0]
            require(decision['states'] == ['unknown0', 'unknown1'] and decision['counts'] == [0, 1], 'G3 recovery knowledge')
            require(decision['legal_actions'] == ['retry', 'stop'] and decision['winning_actions'] == ['retry'], 'G3 legal/winning separation')
            require(any(row['states'] == ['done', 'missed'] and row['counts'] == [0, 1] for row in case['knowledge_classes']), 'G3 stop terminal collision omitted')
        for case in n['cases']:
            require(any(row['states'] == ['done', 'duplicate'] and row['counts'] == [1, 2] for row in case['knowledge_classes']), 'G3 retry terminal collision omitted')
        (self.out / 'adequacy.json').write_bytes(r.encode(dict(deduplicating=d, applying_again=n)))
        before = self.snapshots['candidate-D'].wire()
        before['obligations'][1]['dependencies'].remove('source')
        changes = workspace.invalidation(r.Record.of(before), self.snapshots['candidate-D'], self.snapshots['candidate-D'].wire()['obligations']).wire()
        require(changes['changed_or_new_dependencies'] and changes['invalidated'], 'new dependency failed conservative invalidation')
        from test_refund_ladder import RefundLadderTests
        compatibility = RefundLadderTests('test_old_registry_is_unchanged')
        compatibility.setUp(); compatibility.test_old_registry_is_unchanged()
        from test_ladder_preservation import PreservationTests
        legacy = PreservationTests('test_every_example_rung_derives_from_its_canonical_formula')
        # That existing test prints its counts; capture them as evidence, not command output.
        import contextlib
        import io
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            legacy.test_every_example_rung_derives_from_its_canonical_formula()
        self.extra['legacy_ladder'] = output.getvalue()
        from test_results import ResultsTests
        for method in ('test_reason_mapping', 'test_no_premature_promotion_and_no_receipt_changes',
                       'test_unknown_budget_and_immutable_aliases', 'test_bad_reason_and_routes_refuse'):
            check = ResultsTests(method); check.setUp(); getattr(check, method)()
        from test_review_manifest import ManifestTests
        check = ManifestTests('test_registered_inventory_and_mutations_are_exact')
        check.setUp(); check.test_registered_inventory_and_mutations_are_exact()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packet', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--record-fixtures', type=Path)
    parser.add_argument('--record-repair-fixtures', type=Path)
    parser.add_argument('--defer-sweeps', action='store_true', help='Core phase only; packet/replay.sh completes the remaining heavy phases')
    args = parser.parse_args()
    packet, out = args.packet.resolve(), args.out.resolve()
    require(not out.exists(), 'fresh replay output directory required')
    out.mkdir(parents=True)
    wall, cpu = time.perf_counter(), time.process_time()
    require(not (args.record_fixtures and args.record_repair_fixtures), 'choose one fixture-recording mode')
    replay = Replay(packet, out, args.record_fixtures.resolve() if args.record_fixtures else None,
                    args.record_repair_fixtures.resolve() if args.record_repair_fixtures else None)
    rows = replay.manifest['controls']; records = []
    ordered = [row for row in rows if row['id'] != 'L7'] + [row for row in rows if row['id'] == 'L7']
    for row in ordered:
        try:
            observed = replay.run(row['id'])
            passed = observed == row['expected']
            detail = None
        except Exception:
            observed, passed, detail = dict(status='ERROR'), False, traceback.format_exc()
        records.append(dict(id=row['id'], expected=row['expected'], observed=observed, matched=passed, error=detail,
                            fixture=replay.fixtures.get(row['id'])))
    extras = True
    try:
        replay.supplemental()
    except Exception:
        extras = False; replay.extra['error'] = traceback.format_exc()
    matched = {row['id'] for row in records if row['matched']}
    from check_review_repairs import run as run_repairs
    repair_out = out / 'repairs'; repair_out.mkdir()
    repairs = run_repairs(replay.snapshots, replay.change, repair_out, packet)
    from check_review_repairs2 import run as run_repairs2, GROUPS as ROUND2_GROUPS
    repair2_out = out / 'repairs2'; repair2_out.mkdir()
    repairs2 = run_repairs2(replay.snapshots, replay.change, repair2_out, packet)
    # The complete historical defect corpus is the third appended replay section.
    from check_review_corpus import run as run_corpus
    corpus_out = out / 'corpus'; corpus_out.mkdir()
    corpus = run_corpus(replay.snapshots, corpus_out, packet)
    corpus_registration = json.loads((packet/'REGRESSION-CORPUS.json').read_text())
    for path, digest in corpus_registration['retained_reproducers'].items():
        require(r.digest((packet/path).read_bytes()) == digest, 'historical reproducer changed: '+path)
    require(r.encode([{key: row[key] for key in ('id','expected')} for row in corpus]) ==
            r.encode([{key: row[key] for key in ('id','expected')} for row in corpus_registration['controls']]),
            'historical corpus inventory or registered outcome changed')
    from check_review_repairs3 import run as run_repairs3, GROUPS as ROUND3_GROUPS
    repair3_out = out / 'repairs3'; repair3_out.mkdir()
    repairs3 = run_repairs3(replay.snapshots, replay.change, repair3_out, packet)
    from check_review_repairs4 import run as run_repairs4, GROUPS as ROUND4_GROUPS
    repair4_out = out / 'repairs4'; repair4_out.mkdir()
    repairs4 = run_repairs4(replay.snapshots, replay.change, repair4_out, packet)
    from check_review_repairs5 import run as run_repairs5
    repair5_out = out / 'repairs5'; repair5_out.mkdir()
    repairs5 = run_repairs5(replay.snapshots, replay.change, repair5_out, packet)
    from check_review_repairs6 import run as run_repairs6
    repair6_out = out / 'repairs6'; repair6_out.mkdir()
    repairs6 = run_repairs6(replay.snapshots, replay.change, repair6_out, packet)
    from check_review_repairs8 import run as run_repairs8
    repair8_out = out / 'repairs8'; repair8_out.mkdir()
    repairs8 = run_repairs8(replay.snapshots, replay.change, repair8_out, packet)
    from check_review_repairs9 import run as run_repairs9
    repair9_out = out / 'repairs9'; repair9_out.mkdir()
    repairs9 = run_repairs9(replay.snapshots, replay.change, repair9_out, packet)
    from check_review_repairs11 import run as run_repairs11
    repair11_out = out / 'repairs11'; repair11_out.mkdir()
    repairs11 = run_repairs11(replay.snapshots, replay.change, repair11_out, packet)
    from check_review_repairs13 import run as run_repairs13
    repairs13 = run_repairs13(out / 'repairs13')
    from check_review_repairs15 import run as run_repairs15, supersession_controls
    repairs15 = run_repairs15(out / 'repairs15')
    from check_review_repairs17 import run as run_repairs17
    repairs17 = run_repairs17(out / 'repairs17')
    from check_review_repairs19 import run as run_repairs19
    repairs19 = run_repairs19(out / 'repairs19')
    sweeps = []
    if not args.defer_sweeps:
        from check_review_sweeps import differential, result_matrix
        sweep_out = out / 'sweeps'; sweep_out.mkdir()
        differences, _ = differential(replay.snapshots, sweep_out, packet)
        matrix, _ = result_matrix(replay.snapshots, sweep_out, packet)
        sweeps = differences + matrix
    registered_repairs = [row for section in replay.manifest['appended_sections']
                          if not (args.defer_sweeps and section['finding'] in ('round 4 systematic sweeps','round 6 extended sweeps','round 8 numeric sweeps'))
                          for row in section['controls']]
    legacy_sweeps = [row for row in sweeps if row['id'].startswith(('DIFF-','MATRIX-'))]
    extra_sweeps = [row for row in sweeps if not row['id'].startswith(('DIFF-','MATRIX-'))]
    executed = repairs+repairs2+corpus+repairs3+repairs4+legacy_sweeps+repairs5+repairs6+[x for x in extra_sweeps if x['id'].startswith(('EMBED-','BOUNDARY-'))]+[x for x in repairs8 if not x['id'].startswith(('B81-provenance-exponent-','B81-routing-'))]+[x for x in extra_sweeps if x['id'].startswith(('RANGE-','AGGREGATE-'))]+[x for x in repairs8 if x['id'].startswith(('B81-provenance-exponent-','B81-routing-'))]+repairs9+repairs11+repairs13+repairs15+repairs17+repairs19
    require(r.encode([{key: row[key] for key in ('id', 'expected')} for row in executed]) == r.encode(registered_repairs),
            'appended repair control inventory or expected outcome differs')
    previous = json.loads((packet/'reviews/CONTROL-MANIFEST-5c6c6dd2.json').read_text())
    require(r.encode(replay.manifest['controls']) == r.encode(previous['controls']) and
            r.encode(replay.manifest['appended_sections'][:len(previous['appended_sections'])]) == r.encode(previous['appended_sections']),
            'a previous control or appended section changed')
    from check_review_repairs import GROUPS as ROUND1_GROUPS
    repair_gates = {section['finding']: all(row['matched'] for row in repairs
                    if row['id'] in {control['id'] for control in section['controls']})
                    for section in replay.manifest['appended_sections'] if section['finding'] in ROUND1_GROUPS}
    repair2_gates = {name: all(row['matched'] for row in repairs2 if row['id'].startswith(name.replace('-', '')+'-'))
                     for name in ROUND2_GROUPS}
    repair3_gates = {name: all(row['matched'] for row in repairs3 if row['id'].startswith(name.replace('-', '')+'-'))
                     for name in ROUND3_GROUPS}
    repair4_gates = {name: all(row['matched'] for row in repairs4 if row['id'].startswith(name.replace('-', '')+'-')) for name in ROUND4_GROUPS}
    repair5_gates = {'R4-L2': bool(repairs5) and all(row['matched'] for row in repairs5)}
    repair6_gates = {'B5-1': all(row['matched'] for row in repairs6 if row['id'].startswith('B61-')),
                     'B5-2': all(row['matched'] for row in repairs6 if row['id'].startswith('B62-'))}
    repair8_gates = {name: all(row['matched'] for row in repairs8 if row['id'].startswith(prefix))
                     for name,prefix in (('B6-1','B81-'),('B6-2','B82-'))}
    repair9_gates = {'B6-1 encoding boundary': bool(repairs9) and all(row['matched'] for row in repairs9)}
    # Round 15: one registered round-11 expectation encoded build review 9's B9-1.
    # Only that id may be unmatched, and only through its matched superseding pair.
    supersession = supersession_controls(replay.manifest, repairs11, repairs15)
    superseded = set(supersession['superseded'])
    repair11_gates = {name: bool(repairs11) and all(row['matched'] or row['id'] in superseded
                                                    for row in repairs11 if row['id'].startswith(prefix))
                      for name, prefix in (('B7-1', 'B711-'), ('B7-2', 'B712-'), ('B7-3', 'B713-'))}
    repair13_gates = {name: any(row['id'].startswith(prefix) for row in repairs13) and
                      all(row['matched'] for row in repairs13 if row['id'].startswith(prefix))
                      for name, prefix in (('B8-1', 'B811-'), ('B8-2', 'B812-'), ('B8-3', 'B813-'), ('B8-4', 'B814-'))}
    repair15_gates = {'B9-1': any(row['id'].startswith('B91-') for row in repairs15) and
                              all(row['matched'] for row in repairs15 if row['id'].startswith('B91-')),
                      'B9-1 supersession': supersession['gate']}
    repair17_gates = {'B10 stop admission': bool(repairs17) and all(row['matched'] for row in repairs17)}
    repair19_gates = {'B11 solver stops and clock': bool(repairs19) and all(row['matched'] for row in repairs19)}
    round11_line = f"Repair round 11 controls: {sum(row['matched'] for row in repairs11)}/{len(repairs11)} matched"
    if superseded:
        round11_line += f"; {len(superseded)} superseded (" + ', '.join(sorted(superseded)) + " → B91 pair)"
    corpus_passed = all(row['matched'] for row in corpus)
    groups = {
        'G1': ['A0', 'L1', 'L2', 'L3', 'T3', 'T4'],
        'G-ADAPT': ['A' + str(i) for i in range(9)],
        'G-RETRY': ['T' + str(i) for i in range(1, 8)],
        'G2': ['D1', 'C5'], 'G3': [], 'G4': ['C6', 'C7'],
        'G5': ['T7'] + ['G-' + c for c in 'abcdefghij'],
        'G6': [row['id'] for row in rows],
        'G-AI': ['I' + str(i) for i in range(1, 7)],
        'G-L': ['H1', 'H2', 'H3'],
    }
    gates = {name: set(controls) <= matched and (extras if name in ('G1', 'G-RETRY', 'G3', 'G4', 'G6', 'G-L') else True)
             for name, controls in groups.items()}
    (out / 'control-results.json').write_bytes(r.encode(records))
    (out / 'supplemental.json').write_bytes(r.encode(replay.extra))
    summary = dict(gates=gates, repair_gates=repair_gates, repair_controls=len(repairs),
                   repair_matched=sum(row['matched'] for row in repairs),
                   repair_round_2_gates=repair2_gates, repair_round_2_controls=len(repairs2),
                   repair_round_2_matched=sum(row['matched'] for row in repairs2),
                   corpus_controls=len(corpus), corpus_matched=sum(row['matched'] for row in corpus),
                   corpus_passed=corpus_passed, repair_round_3_gates=repair3_gates,
                   repair_round_3_controls=len(repairs3), repair_round_3_matched=sum(row['matched'] for row in repairs3),
                   repair_round_4_gates=repair4_gates, repair_round_4_controls=len(repairs4),
                   repair_round_4_matched=sum(row['matched'] for row in repairs4),
                   repair_round_5_gates=repair5_gates, repair_round_5_controls=len(repairs5),
                   repair_round_5_matched=sum(row['matched'] for row in repairs5),
                   repair_round_6_gates=repair6_gates, repair_round_6_controls=len(repairs6),
                   repair_round_6_matched=sum(row['matched'] for row in repairs6),
                   repair_round_8_gates=repair8_gates, repair_round_8_controls=len(repairs8),
                   repair_round_8_matched=sum(row['matched'] for row in repairs8),
                   repair_round_9_gates=repair9_gates, repair_round_9_controls=len(repairs9),
                   repair_round_9_matched=sum(row['matched'] for row in repairs9),
                   repair_round_11_gates=repair11_gates, repair_round_11_controls=len(repairs11),
                   repair_round_11_matched=sum(row['matched'] for row in repairs11),
                   repair_round_13_gates=repair13_gates, repair_round_13_controls=len(repairs13),
                   repair_round_13_matched=sum(row['matched'] for row in repairs13),
                   repair_round_11_superseded=sorted(superseded), repair_round_11_line=round11_line,
                   repair_round_15_gates=repair15_gates, repair_round_15_controls=len(repairs15),
                   repair_round_15_matched=sum(row['matched'] for row in repairs15),
                   repair_round_15_supersession=supersession,
                   repair_round_17_gates=repair17_gates, repair_round_17_controls=len(repairs17),
                   repair_round_17_matched=sum(row['matched'] for row in repairs17),
                   repair_round_19_gates=repair19_gates, repair_round_19_controls=len(repairs19),
                   repair_round_19_matched=sum(row['matched'] for row in repairs19),
                   sweeps_status='deferred' if args.defer_sweeps else 'complete',
                   matched=len(matched), registered_controls=len(rows), machine=platform.node(),
                   wall_seconds=time.perf_counter()-wall, cpu_seconds=time.process_time()-cpu,
                   human_sessions=0, scope='registered finite refund model and mechanical controls; no kernel or settlement proof')
    (out / 'summary.json').write_bytes(r.encode(summary))
    if args.record_fixtures or args.record_repair_fixtures:
        (packet / 'CONTROL-MANIFEST.json').write_text(json.dumps(replay.manifest, indent=2) + '\n')
    lines = [f"Controls: {len(matched)}/{len(rows)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in gates.items()]
    lines += [f"Repair controls: {sum(row['matched'] for row in repairs)}/{len(repairs)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair_gates.items()]
    lines += [f"Repair round 2 controls: {sum(row['matched'] for row in repairs2)}/{len(repairs2)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair2_gates.items()]
    lines += [f"Regression corpus: {sum(row['matched'] for row in corpus)}/{len(corpus)} matched"]
    lines += [f"Repair round 3 controls: {sum(row['matched'] for row in repairs3)}/{len(repairs3)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair3_gates.items()]
    lines += [f"Repair round 4 controls: {sum(row['matched'] for row in repairs4)}/{len(repairs4)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair4_gates.items()]
    lines += [f"Repair round 5 controls: {sum(row['matched'] for row in repairs5)}/{len(repairs5)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair5_gates.items()]
    lines += [f"Repair round 6 controls: {sum(row['matched'] for row in repairs6)}/{len(repairs6)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair6_gates.items()]
    lines += [f"Repair round 6 controls: {sum(row['matched'] for row in repairs6)}/{len(repairs6)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair6_gates.items()]
    lines += [f"Repair round 8 controls: {sum(row['matched'] for row in repairs8)}/{len(repairs8)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair8_gates.items()]
    lines += [f"Repair round 9 controls: {sum(row['matched'] for row in repairs9)}/{len(repairs9)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair9_gates.items()]
    lines += [round11_line]
    lines += [f"Repair round 13 controls: {sum(row['matched'] for row in repairs13)}/{len(repairs13)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair13_gates.items()]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair11_gates.items()]
    lines += [f"Repair round 15 controls: {sum(row['matched'] for row in repairs15)}/{len(repairs15)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair15_gates.items()]
    lines += [f"Repair round 17 controls: {sum(row['matched'] for row in repairs17)}/{len(repairs17)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair17_gates.items()]
    lines += [f"Repair round 19 controls: {sum(row['matched'] for row in repairs19)}/{len(repairs19)} matched"]
    lines += [name + ': ' + ('PASS' if passed else 'FAIL') for name, passed in repair19_gates.items()]
    lines += ['Systematic sweeps: deferred to subsequent replay phases' if args.defer_sweeps else f"Systematic sweeps: {sum(row['matched'] for row in sweeps)}/{len(sweeps)} matched"]
    lines += ['Practice: deferred by owner; human sessions 0']
    text = '\n'.join(lines) + '\n'
    (out / 'expected-output.txt').write_text(text, encoding='utf-8')
    print(text, end='')
    return 0 if (all(gates.values()) and all(repair_gates.values()) and all(repair2_gates.values()) and
                 corpus_passed and all(repair3_gates.values()) and all(repair4_gates.values()) and
                 all(repair5_gates.values()) and all(repair6_gates.values()) and all(repair8_gates.values()) and
                 all(repair9_gates.values()) and all(repair11_gates.values()) and all(repair13_gates.values()) and
                 all(repair15_gates.values()) and all(repair17_gates.values()) and all(repair19_gates.values()) and
                 all(row['matched'] for row in sweeps)) else 1


if __name__ == '__main__':
    raise SystemExit(main())
