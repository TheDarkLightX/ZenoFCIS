"""Verdict checks on pinned statements. Route statistics never establish a verdict."""
from copy import deepcopy
from pathlib import Path
import json

from shift_literal import DEFAULT_ENUMERATION_DESIGNS, Grammar

from finite_evidence import read_bytes, sha
from zal_notation.core import canonical, digest, loads, need
import shift_witness


def concrete(failures, unresolved):
    return 'Refuted' if failures else 'Unknown' if unresolved else 'Found'


def design(verdicts):
    return ('Refuted' if 'Refuted' in verdicts else
            'Found' if verdicts and all(v == 'Found' for v in verdicts) else 'Unknown')


def alternatives(verdicts):
    return ('Found' if 'Found' in verdicts else
            'Refuted' if verdicts and all(v == 'Refuted' for v in verdicts) else 'Unknown')


class ConcreteList:
    """Keep each native decision under the member whose admitted bytes were executed."""

    def __init__(self, raw_manifest, members, options):
        entries = loads(raw_manifest.decode())['candidates']
        need([e['id'] for e in entries] == list(members), 'incomplete concrete manifest admission')
        self.members = dict(members)
        self.allowances = {e['id']: e['budget_work'] for e in entries}
        self.options = deepcopy(options)
        self.remaining = self.options.pop('budget_work')
        self.decisions = {}
        self.cache = {}
        self.packets = {}

    def run(self, member, document, base, options, **scratch):
        expected = self.members[member]
        need(digest(document) == expected, 'concrete manifest member changed')
        budget = min(self.remaining, self.allowances[member])
        requested = dict(self.options, budget_work=budget)
        need(member not in self.decisions and canonical(options) == canonical(requested),
             'concrete manifest call differs from its admitted policy or remaining allowance')
        meter = scratch.get('_work')
        try:
            scratch.pop('_verified', None)
            scratch['_cache'] = self.cache
            result = execute(document, expected, base, requested, **scratch)
        finally:
            if meter is not None:
                self.remaining -= meter.used
        if meter is None:
            self.remaining -= result['evidence_card']['evidence']['coverage']['work']
        self.decisions[member] = result['status']
        self.packets[member] = deepcopy(result)
        return result

    def member(self, key, delivered):
        checked = self.packets.get(key)
        if checked is None:
            need(delivered['status'] in ('Unknown', 'NotEvaluated'), 'missing native manifest member')
            return delivered
        need(json.dumps(checked, sort_keys=True) == json.dumps(delivered, sort_keys=True),
             'concrete manifest member differs from the kernel execution')
        return checked

    def verdict(self, replies):
        need([r['id'] for r in replies] == list(self.members), 'incomplete concrete manifest certificate')
        for entry in replies:
            key, result = entry['id'], entry['result']
            actual = self.decisions.get(key, 'Unknown')
            reported = result['status']
            need(result['candidate_sha256'] == self.members[key] and
                 ('Unknown' if reported == 'NotEvaluated' else reported) == actual,
                 'concrete member differs from its native decision')
        return alternatives([self.decisions.get(key, 'Unknown') for key in self.members])


def concrete_evidence(result, expected):
    evidence = result['evidence_card']
    need(result['candidate_sha256'] == expected and evidence['evidence']['membership']['candidate_sha256'] == expected,
         'judge packet or receipt names another concrete card')
    return evidence


def bind(result, expected, *, budget_work, machine_row_allowance=None, witness_mode=None,
         witness_seed=None, witnesses=None, case_split=None):
    """Compare the native receipt to the call, including omitted options."""
    evidence = concrete_evidence(result, expected)
    detail = evidence['evidence']
    coverage = detail['coverage']
    need(type(coverage['work']) is int and 0 <= coverage['work'] <= budget_work and
         type(coverage['budget_work']) is int and coverage['budget_work'] == budget_work,
         'native verification work allowance mismatch')
    need(canonical(evidence['execution_semantics'].get('machine_row_allowance')) == canonical(machine_row_allowance),
         'native machine row allowance mismatch')
    mode, count = shift_witness.resolve(witness_mode, witnesses)
    policy = shift_witness.policy(mode, witness_seed, count, case_split)
    recorded = detail.get('witness_policy', {'mode': 'first'})
    need(canonical({k: v for k, v in recorded.items() if k != 'implementation_sha256'}) == canonical(policy),
         'native case split or witness policy mismatch')
    if mode != 'first':
        from shift_check import identity
        need(recorded.get('implementation_sha256') == identity(witness_mode=mode),
             'native witness policy implementation mismatch')
    if mode in shift_witness.FALLBACK:
        from shift_check import MAX_BYTES
        fallback = detail.get('witness_fallback')
        if fallback is not None:
            reason = fallback.get('exchange_refusal')
            measured = fallback.get('framed_bytes')
            need(fallback.get('mode') == 'first' and fallback.get('reason') == 'report-exceeds-exchange-bound'
                 and type(fallback.get('exchange_byte_bound')) is int and fallback['exchange_byte_bound'] == MAX_BYTES
                 and type(measured) is int and measured > 0 and type(reason) is str and bool(reason),
                 'invalid witness fallback cause')
            if reason in ('serialized data budget exceeded', 'framed JSON exceeds exchange byte allowance'):
                need(measured > MAX_BYTES, 'claimed fallback packet fits the byte allowance')
        else:
            need('failure_counts' in detail, 'missing rich report or fallback cause')
    if case_split is not None:
        report = detail['case_report']
        if report.get('cases') is not None:
            need(canonical([e['case'] for e in report['cases']]) == canonical(case_split['cases']),
                 'native case labels differ from the requested split')
    need(result['status'] == evidence['result']['answer'], 'native receipt verdict mismatch')
    if result['status'] == 'Refuted':
        need(bool(counterexamples(evidence)), 'refutation requires a concrete counterexample')
    if result['status'] == 'Found':
        need(coverage['completed'] is True and not evidence['result']['unresolved_obligations'],
             'positive certificate has incomplete coverage')
    return evidence


def counterexamples(evidence):
    detail = evidence['evidence']
    return detail.get('witnesses', []) or ([detail['counterexample']] if 'counterexample' in detail else [])


def whole(raw, base, options):
    """One kernel execution, interpreting the admitted bytes on their own digest-checked endpoints."""
    from shift_check import interpret_card
    document = loads(raw.decode('utf-8'))
    result = interpret_card(document, base=base, **options)
    bind(result, digest(document), **options)
    return result


def execute(document, expected, base, options, **scratch):
    """Check a concrete delivery against a fresh native execution, including typed witnesses."""
    import shift_check
    # Each native execution starts at the same cache and meter position. Only the
    # kernel's execution can advance the manifest's shared cache and meters.
    raw = canonical(document)
    initial = deepcopy(scratch)
    checked = shift_check.interpret_card(loads(raw), base=base, **options, **scratch)
    try:
        proposed = shift_check.check(loads(raw), base=base, witness_mode=options.get('witness_mode'),
                                     **{k: v for k, v in options.items() if k != 'witness_mode'}, **initial)
        bind(proposed, expected, **options)
        bind(checked, expected, **options)
        # First-mode diagnostics may exceed the transport profile before a writer
        # frames them. Compare type-preserving JSON without imposing a second limit.
        need(json.dumps(proposed, sort_keys=True) == json.dumps(checked, sort_keys=True),
             'native whole-card replay mismatch')
    except (ValueError, KeyError, TypeError) as error:
        raise DeliveryMismatch(str(error)) from error
    return checked


class Unavailable(ValueError):
    """A certificate could not be completed within the admitted scope."""


class Replay:
    """One publication's file pins and measured independent native calls."""

    def __init__(self):
        self.pins = {}
        self.instances = self.work = 0
        self.unmeasured = 0

    def pin(self, path, data):
        value = sha(data)
        need(self.pins.setdefault(Path(path), value) == value, 'certificate bytes changed: ' + str(path))

    def check_files(self):
        for path, value in self.pins.items():
            need(sha(read_bytes(path)) == value, 'confirmed input or receipt changed: ' + str(path))

    def run(self, raw, directory, options):
        self.instances += 1
        try:
            result = whole(raw, directory, options)
        except (ValueError, OSError):
            self.unmeasured += 1
            raise
        self.work += result['evidence_card']['evidence']['coverage']['work']
        return result['evidence_card']

    def costs(self):
        return {'instances': self.instances, 'verification_work': self.work,
                **({'unmeasured_instances': self.unmeasured} if self.unmeasured else {})}

    def instance(self, family, base, binding, directory, options, cap=None):
        import shift_family_card as cards
        from shift_family import bind_case_split
        files, _ = cards.instance_files(family, binding, base=base)
        for filename, contents in files.items():
            path = directory / filename
            if not path.is_file():
                raise Unavailable('refutation-replay-disagrees')
            data = read_bytes(path)
            need(data == contents.encode(), 'certificate differs from the instantiated card or endpoint')
            self.pin(path, data)
        path = directory / 'evidence.json'
        if not path.is_file():
            raise Unavailable('refutation-replay-disagrees')
        receipt = read_bytes(path)
        self.pin(path, receipt)
        expected = loads(receipt.decode())
        options = dict(options)
        if options.get('case_split') is not None:
            options['case_split'] = bind_case_split(options['case_split'], binding)
        recorded = expected['evidence']['coverage']
        need(recorded['budget_work'] == options['budget_work'], 'native verification work allowance mismatch')
        if cap is not None:
            options['budget_work'] = min(options['budget_work'], cap)
            if recorded['work'] > options['budget_work']:
                raise Unavailable('refutation-replay-budget-exhausted')
        evidence = self.run(files['card.json'].encode(), directory, options)
        if options['budget_work'] != recorded['budget_work']:
            if evidence['evidence'].get('case_report', {}).get('reason') == 'reporting-allowance-exhausted':
                raise Unavailable('reporting-allowance-exhausted')
            recorded['budget_work'] = options['budget_work']
        need(canonical(evidence) == canonical(expected), 'whole-card certificate replay mismatch')
        need(receipt == (canonical(loads(receipt.decode())) + '\n').encode(), 'noncanonical replay receipt')
        return evidence

    def family(self, raw, base, snapshots, directory, options, phases=None, rows=None):
        document = loads(raw.decode())
        statuses = []
        for name, snapshot in zip(('development', 'held-out'), snapshots, strict=True):
            role = name.replace('-', '_')
            bindings = snapshot.values()
            if phases is not None:
                need(len(phases[role]) == len(bindings), 'family phase length mismatch')
            for i, binding in enumerate(bindings):
                relative = Path(name) / str(i)
                dest = directory / relative
                try:
                    receipt = self.instance(document, base, binding, dest, options)
                except Unavailable:
                    if phases is not None:
                        import shift_family_card as cards
                        files, _ = cards.instance_files(document, binding, base=base)
                        expected_raw = files['card.json'].encode()
                        for filename, contents in files.items():
                            self.pin(dest / filename, contents.encode())
                        try:
                            self.run(expected_raw, dest, options)
                        except ValueError as error:
                            import shift_check
                            record = dict(bindings=binding, verdict='Unknown', refusal=str(error),
                                obligations={'required': sorted(shift_check.admit_candidate(loads(expected_raw.decode()))[0]),
                                             'status': 'unresolved:judge-refusal'}, checked_parts=None, coverage=None, work=None,
                                witnesses=[], unresolved_obligations=['judge-refusal'], artifacts=str(relative))
                            need(canonical(record) == canonical(phases[role][i]), 'family refusal differs from replay')
                            phases[role][i] = record
                            if rows is not None: rows[canonical(binding)] = record
                        else:
                            raise Unavailable('missing family evidence')
                    statuses.append('Unknown')
                    continue
                record = phase(receipt, binding, self.pins[dest / 'card.json'], self.pins[dest / 'evidence.json'])
                record['artifacts'] = str(relative)
                if phases is not None:
                    need(canonical(record) == canonical(phases[role][i]), 'family phase differs from replay')
                    phases[role][i] = record
                if rows is not None:
                    rows[canonical(binding)] = record
                statuses.append(record['verdict'])
        return design(statuses)


def phase(receipt, binding, card_hash, evidence_hash):
    detail = receipt['evidence']
    obligations = receipt['shift_obligations']
    return {'evidence_sha256': evidence_hash, 'concrete_sha256': card_hash, 'bindings': deepcopy(binding),
            'verdict': receipt['result']['answer'], 'obligations': deepcopy(obligations),
            'checked_parts': deepcopy(obligations['checked_parts']), 'coverage': deepcopy(detail['coverage']),
            'work': detail['coverage']['work'], 'witnesses': deepcopy(detail['witnesses']),
            'unresolved_obligations': deepcopy(receipt['result']['unresolved_obligations']),
            **{k: deepcopy(detail[k]) for k in ('counterexample', 'case_report') if k in detail}}


def finite_scope(parameters, snapshots):
    from shift_family import checked_scope
    return checked_scope(parameters, [{'bindings': b} for snapshot in snapshots for b in snapshot.values()])


def summarize(phases, parameters):
    records = phases['development'] + phases['held_out']
    status = design([r['verdict'] for r in records])
    failures = [r for r in records if r['verdict'] == 'Refuted']
    from shift_family import checked_scope
    scope = (checked_scope(parameters, records) if status == 'Found' else
             'declared bindings only; no positive family claim; no claim for other values')
    return dict(status=status, scope=scope, refuted_values=[r['bindings'] for r in failures],
                unknown_values=[r['bindings'] for r in records if r['verdict'] == 'Unknown'],
                refutations=[dict(bindings=r['bindings'], witness=w) for r in failures
                             for w in counterexamples({'evidence': r})])


def checked_family_packet(raw, member, snapshots, directory, options, ledger, child, value_paths, rows=None):
    import shift_family_card as cards
    data = read_bytes(child)
    packet = loads(data.decode())
    ledger.pin(child, data)
    source = cards.template(loads(raw.decode())['source'], member.parent)
    initial = ledger.costs()
    status = ledger.family(raw, member.parent, snapshots, directory, options, packet, rows)
    summary = summarize(packet, source.parameters)
    # A list's child runs once as a native member. A separately invoked family judge
    # can also have verified its own phases under the same options.
    child_cost = Replay().costs()
    if rows is not None and canonical(packet['kernel_replay']) != canonical(child_cost):
        child_cost = {k: v - initial.get(k, 0) for k, v in ledger.costs().items()
                      if k in child_cost or v != initial.get(k, 0)}
    expected = dict(schema='zal/shift-family-result/1', authority='none', kernel_replay=child_cost, **summary, family={'path': str(member.absolute()), 'sha256': sha(raw)},
                    budget_work_per_instance=options['budget_work'], machine_row_allowance=options['machine_row_allowance'],
                    parameters=[key for key, _ in source.parameters],
                    witness_options=dict(mode=options.get('witness_mode'), seed=options.get('witness_seed'),
                        witnesses=options.get('witnesses'), **({'case_split': options['case_split']} if options.get('case_split') else {})))
    need(set(packet) == set(expected) | {'value_sets', 'development', 'held_out'},
         'unrecognized or missing family result fields')
    need(set(packet['value_sets']) == {'development', 'held_out'}, 'family result has unregistered value roles')
    need(status == summary['status'] and all(canonical(packet[k]) == canonical(v) for k, v in expected.items()),
         'family summary differs from its whole-card replay')
    for role, snapshot, path in zip(('development', 'held_out'), snapshots, value_paths, strict=True):
        value_set = packet['value_sets'][role]
        ledger.pin(path, snapshot.raw)
        need(canonical(value_set) == canonical(snapshot.packet(path)), 'family value set differs from replay')
    return dict(packet, **expected)


def list_budget(options):
    return {'confirmation': {'budget_work_per_instance': options['budget_work'],
                             'reason': 'The caller’s per-instance --budget-work also caps confirmations.'}}


def family_list(raw_manifest, prepared, snapshots, selected, out, options, ledger, replies=None, value_paths=()):
    """A list explicitly names each whole design. Replay its complete reported phases."""
    entries = loads(raw_manifest.decode())['candidates']
    need(canonical(entries) == canonical([entry for entry, _, _, _ in prepared]),
         'incomplete family manifest certificate')
    need(replies is not None and [r['id'] for r in replies] == [e['id'] for e in entries],
         'published family list differs from the admitted order')
    checked, witnesses = [], []
    for i, (entry, member, raw, _) in enumerate(prepared):
        need(sha(raw) == entry['sha256'], 'family list member differs from its pin')
        ledger.pin(member, raw)
        result = replies[i]['result']
        child = out / str(i) / 'result.json'
        verified = checked_family_packet(raw, member, snapshots, out / str(i), options, ledger, child, value_paths)
        need(canonical(result) == canonical(verified), 'delivered family member differs from native replay')
        import shift_family_card as cards
        document = loads(raw.decode())
        replies[i] = dict(id=entry['id'], sha256=sha(raw), artifacts=str(i), result=verified,
                         expression_nodes={'encoder': cards.expression_nodes(document['encoder']),
                                           'decoder': cards.expression_nodes(document['decoder']['program'])
                                           if 'decoder' in document else None},
                         target_grows_with_parameters=document['target']['kind'] == cards.TEMPLATE_KIND)
        status = verified['status']
        checked.append(status)
        if status == 'Refuted':
            phase = next(r for role in ('development', 'held_out') for r in verified[role] if r['verdict'] == 'Refuted')
            path = out / str(i) / phase['artifacts'] / 'evidence.json'
            witness = counterexamples({'evidence': phase})[0]
            witnesses.append(dict(candidate=entry['id'], bindings=phase['bindings'], obligation=witness['obligation'],
                                  witness=witness, evidence=str(path), evidence_sha256=ledger.pins[path],
                                  concrete_sha256=phase['concrete_sha256']))
    first = next((e['id'] for e, v in zip(entries, checked) if v == 'Found'), None)
    need(selected == first, 'selected family list member differs from replay')
    status = alternatives(checked)
    if status == 'Refuted':
        for reply, proof in zip(replies, witnesses, strict=True):
            reply['refutation'] = proof
    ledger.check_files()
    return status


def enumerate_grammar(admitted, out, ledger):
    """Run the whole native card until each literal design has a listed counterexample."""
    import shift_family_card as cards
    from factory import write_new
    grammar = Grammar(admitted)
    request = grammar.request
    limit = DEFAULT_ENUMERATION_DESIGNS
    if 'enumeration_allowance' in request:
        registration = request['enumeration_allowance']
        need(type(registration) is dict and set(registration) == {'value', 'reason'},
             'invalid enumeration allowance registration')
        need(type(registration['reason']) is str and registration['reason'].strip(), 'enumeration allowance needs a reason')
        limit = registration['value']
    need(type(limit) is int and limit > 0, 'positive enumeration allowance required')
    result = dict(status='Unknown', designs=grammar.count, allowance=limit, designs_checked=0, witnesses=[])
    if grammar.count > limit:
        return dict(result, reason='kernel-enumeration-allowance-exceeded')
    bindings = [b for r in ('development', 'replay_held_out') for b in admitted['snapshots'][r].values()]
    options = dict(budget_work=request['replay_budget_work']['value'],
                   machine_row_allowance=request['machine_row_allowance']['value'], witness_mode='first-k', witnesses=1)
    for i, selection in enumerate(grammar.selections()):
        # Use the family's already admitted ID. The private directory identifies the enumeration ordinal.
        document, description = grammar.compile(selection, 'e')
        family_path = out / 'enumeration' / str(i) / 'family.json'
        family_text = cards.exchange_text(document)
        write_new({'family.json': family_text}, family_path.parent, exact_utf8=True)
        ledger.pin(family_path, family_text.encode())
        statuses = []
        for j, binding in enumerate(bindings):
            dest = out / 'enumeration' / str(i) / str(j)
            files, _ = cards.instance_files(document, binding, base=grammar.base.parent)
            write_new(files, dest, exact_utf8=True)
            for file, content in files.items():
                ledger.pin(dest / file, content.encode())
            receipt = ledger.run(files['card.json'].encode(), dest, options)
            status = receipt['result']['answer']
            statuses.append(status)
            if status == 'Refuted':
                data = cards.exchange_text(receipt).encode()
                path = dest / 'evidence.json'
                path.write_bytes(data)
                ledger.pin(path, data)
                witness = counterexamples(receipt)[0]
                result['witnesses'].append(dict(design=i, selection=description, family=str(family_path), family_sha256=ledger.pins[family_path],
                    bindings=binding, obligation=witness['obligation'],
                    witness=witness, evidence=str(path), evidence_sha256=sha(data), concrete_sha256=ledger.pins[dest / 'card.json']))
                break
        result['designs_checked'] += 1
        if design(statuses) != 'Refuted':
            return dict(result, reason='literal-design-' + design(statuses).lower())
    need(result['designs_checked'] == grammar.count == len(result['witnesses']), 'incomplete literal enumeration')
    ledger.check_files()
    return dict(result, status='Refuted')


class SearchVerifier:
    def __init__(self, admitted):
        import shift_family_card as cards
        self.admitted = admitted
        document = loads(admitted['base_raw'].decode())
        self.parameters = cards.template(document['source'], admitted['base_path'].parent).parameters
        self.selection = []
        self.status = 'Unknown'
        self.ledger = Replay()
        self._enumeration = None

    @property
    def enumeration(self):
        return deepcopy(self._enumeration)

    def decide(self, out, rows, enumerate_all=False):
        try:
            if enumerate_all:
                self._enumeration = enumerate_grammar(self.admitted, out, self.ledger)
                self.status = self._enumeration['status']
                return self.status, self.ledger.costs(), self._enumeration.get('reason')
            replayed = deepcopy(rows)
            status, cost, reason = selected(self.admitted, out, replayed, self.ledger)
            self.status, self.selection = status, replayed
            return status, cost, reason
        except (Unavailable, OSError) as error:
            return 'Unknown', self.ledger.costs(), str(error)


    def publish(self, out, packet):
        from shift_family_card import exchange_text
        # The writer installs the verifier-owned decisions after proposer diagnostics are assembled.
        # A blocked search may still show individually replayed designs.
        packet['status'] = self.status if not packet['blocked'] else 'Unknown'
        packet['kernel_replay'] = self.ledger.costs()
        packet['enumeration'] = self.enumeration
        packet['refutation'] = (self.enumeration['witnesses'][0] if packet['status'] == 'Refuted' else None)
        packet['replays'] = deepcopy(self.selection)
        request = loads(self.admitted['raw'].decode())
        budget = packet['budget']
        budget['confirmation'] = {'budget_work_per_instance': request['replay_budget_work']['value'],
                                  'reason': request['replay_budget_work']['reason']}
        budget['replay']['replay_budget_work'] = request['replay_budget_work']['value']
        budget['judged']['budget_work'] = request['budget_work']['value']
        projected = ('largest_probe_work', 'product_bound', 'shared_work') if 'encoder_axes' in request else (
            'largest_product_work', 'largest_combined_work')
        budget['judged'] = {k: budget['judged'][k] for k in (*projected, 'could_bind', 'check', 'budget_work')}
        rule = ('each replay is its own judge run under replay_budget_work: a replay the budget stops is Unknown, '
                'never Found')
        if 'encoder_axes' not in request:
            rule += '; no product-wide bound is claimed at values the search did not judge'
        budget['replay'] = {'replay_budget_work': request['replay_budget_work']['value'], 'check': rule}
        packet['budget'] = budget = {k: budget[k] for k in ('confirmation', 'judged', 'replay')}
        packet['request'] = {'path': str(self.admitted['path'].absolute()), 'sha256': sha(self.admitted['raw'])}
        packet['value_sets'] = {}
        for role, snapshot in self.admitted['snapshots'].items():
            source = self.admitted['path'].parent / request['values'][role]
            staged = out / 'values' / (role + '.json')
            self.ledger.pin(staged, snapshot.raw)
            packet['value_sets'][role] = dict(path=str(source.absolute()), snapshot=str(staged),
                                              sha256=sha(snapshot.raw), bindings=snapshot.values())
        snapshots = self.admitted['snapshots']
        parameters = self.parameters
        judged = finite_scope(parameters, (snapshots['development'], snapshots['held_out'])).removeprefix('finite checked at ')
        if 'encoder_axes' in request:
            packet['J'] = snapshots['development'].values() + snapshots['held_out'].values()
            packet['R'] = [b for b in snapshots['replay_held_out'].values()
                           if canonical(b) not in snapshots['held_out'].bindings + snapshots['development'].bindings]
        else:
            parameter = parameters[0][0]
            judged_values = {b[parameter] for role in ('development', 'held_out') for b in snapshots[role].values()}
            replay_values = {loads(b)[parameter] for row in self.selection for b in row['bindings']}
            budget['judged']['values'] = sorted(judged_values)
            budget['replay']['values'] = sorted(replay_values)
            budget['replay']['values_never_judged_in_search'] = sorted(replay_values - judged_values)
        if packet['status'] == 'Found':
            passing = [r for r in self.selection if r['status'] == 'Found']
            packet['scope'] = passing[0]['scope']
            packet['answer'] = 'found and replayed'
        elif packet['status'] == 'Refuted':
            packet['answer'] = 'none in this grammar: each of ' + str(self.enumeration['designs_checked']) + ' whole designs has a listed counterexample'
        else:
            packet['answer'] = ('blocked: ' + ', '.join(packet['blocked']) if packet['blocked'] else
                                'no selected design is Found at every replay binding')
            if 'source-not-one-answer-per-input' in packet['blocked']:
                packet['answer'] += '. Slot attribution needs one answer per input.'
        if packet['status'] != 'Found':
            packet['scope'] = ('no positive claim; folds at ' + judged + ' only' if 'encoder_axes' in request else
                               'declared ' + judged + ('; grammar refuted by replay-confirmed witnesses' if
                               packet['status'] == 'Refuted' else '; search unresolved'))
        packet['proposal_statistics'] = [key for key in ('evaluation', 'proposed_evaluation', 'judge_calls',
            'frontier', 'per_case', 'cells', 'negatives', 'refutations', 'replay_counts', 'not_replayed', 'seconds')
            if key in packet]
        packet['proposal_statistics'].extend('budget.judged.' + key for key in budget['judged']
                                              if key not in ('budget_work', 'values'))
        packet['checked_allowances'] = {k: deepcopy(request[k]) for k in
                                        ('budget_work', 'replay_budget_work', 'machine_row_allowance')}
        if 'designs' in packet:
            packet['designs']['selected'] = [row['design'] for row in self.selection]
        encoded = exchange_text(packet)
        self.ledger.check_files()
        (out / 'result.json').write_text(encoded, encoding='utf-8')
        return packet


def prepare_search(admit, path):
    from shift_family import VALUE_ROLES
    raw = read_bytes(path)
    a = admit(path)
    request = loads(raw.decode())
    need(a['raw'] == raw and a['path'] == Path(path), 'search admission changed the request')
    verifier = SearchVerifier(a)
    verifier.ledger.pin(path, raw)
    base = Path(path).parent / request['base']['path']
    need(base == a['base_path'] and sha(a['base_raw']) == request['base']['sha256'], 'search base pin mismatch')
    verifier.ledger.pin(base, a['base_raw'])
    for role in (*VALUE_ROLES, 'replay_held_out'):
        snapshot = a['snapshots'][role]
        value_path = Path(path).parent / request['values'][role]
        need(canonical(loads(snapshot.raw.decode())['values']) == canonical(snapshot.values()), 'value snapshot mismatch')
        verifier.ledger.pin(value_path, snapshot.raw)
    snapshots = a['snapshots']
    need(set(snapshots['held_out'].bindings) <= set(snapshots['replay_held_out'].bindings),
         'kernel replay must cover every judged held-out binding')
    verifier.ledger.check_files()
    return deepcopy(a), verifier


def selected(admitted, out, replays, ledger):
    grammar = Grammar(admitted)
    snapshots = tuple(admitted['snapshots'][role] for role in ('development', 'replay_held_out'))
    judged = {b for role in ('development', 'held_out') for b in admitted['snapshots'][role].bindings}
    options = dict(budget_work=grammar.request['replay_budget_work']['value'],
                   machine_row_allowance=grammar.request['machine_row_allowance']['value'], witness_mode='first-k', witnesses=1)
    found = False
    for i, row in enumerate(replays):
        allowed = ({'design', 'agrees_at_J'} if grammar.axes else {'decoder', 'pieces', 'nodes', 'represents'})
        need(set(row) <= allowed | {'card', 'card_sha256', 'status', 'bindings', 'agrees', 'scope', 'receipts'},
             'unrecognized selected design fields')
        document = grammar.selected(row, i)
        data = (canonical(document) + '\n').encode()
        path = out / 'replay-cards' / (document['id'] + '.json')
        need(str(path) == row['card'] and sha(data) == row['card_sha256'] and read_bytes(path) == data,
             'selected family changed or differs from the admitted grammar')
        ledger.pin(path, data)
        records = {}
        family_dir = out / 'replays' / str(i)
        checked = checked_family_packet(data, path, snapshots, family_dir, options, ledger, family_dir / 'result.json',
                                        (out / 'values/development.json', out / 'values/replay_held_out.json'), records)
        status = checked['status']
        if status != row['status'] or set(records) != set(row['bindings']):
            raise Unavailable('selected bindings or status differ from replay')
        for b, record in records.items():
            entry = row['bindings'][b]
            expected = dict(verdict=record['verdict'], work=record['work'], judged_in_search=b in judged,
                            predicted=entry['predicted'])
            if b not in judged or 'slots' in grammar.decoder:
                need(entry['predicted'] is None, 'unexpected work prediction')
            if canonical(entry) != canonical(expected):
                raise Unavailable('replay-disagrees')
            if status == 'Found' and b in judged and 'slots' not in grammar.decoder:
                need(type(entry['predicted']) is int and entry['predicted'] == record['work'],
                     'selected design work prediction differs from native replay')
            row['bindings'][b] = expected
        row['receipts'] = [dict(bindings=r['bindings'], verdict=r['verdict'], coverage=r['coverage'],
                                evidence=str(family_dir / r['artifacts'] / 'evidence.json'),
                                evidence_sha256=r['evidence_sha256'], concrete_sha256=r['concrete_sha256'],
                                witnesses=counterexamples({'evidence': r})) for r in records.values() if 'evidence_sha256' in r]
        if 'agrees_at_J' in row:
            agrees_at_j = all(records[b]['verdict'] == 'Found' and row['bindings'][b]['predicted'] == records[b]['work']
                              for b in judged)
            need(row['agrees_at_J'] is agrees_at_j, 'selected design misstates judged bindings')
            row['agrees_at_J'] = agrees_at_j
        if status != 'Found':
            row['scope'] = ('no expanded scope: not Found at every replay binding' if grammar.axes else checked['scope'])
        if status == 'Found':
            scope = checked['scope']
            need(row['scope'] == scope, 'selected design claims a scope different from its checked bindings')
            need(row['agrees'] is True, 'unchecked selected success')
            row['scope'] = scope
            found = True
        else:
            need(row['agrees'] is False, 'unsuccessful design marked as agreeing')
        row['status'] = status
    ledger.check_files()
    return ('Found' if found else 'Unknown', ledger.costs(), None if replays else 'kernel-certificate-incomplete')


def search(admitted, out, replays, *, negative=None, headline=None):
    # Historical API: exclusion certificates have no acceptance path.
    if negative is not None or headline is not None:
        return 'Unknown', Replay().costs(), 'exclusion-certificates-unsupported'
    _, verifier = prepare_search(lambda _: admitted, admitted['path'])
    return verifier.decide(out, replays)


class DeliveryMismatch(ValueError):
    """A returned native packet belongs to a different admitted call."""
