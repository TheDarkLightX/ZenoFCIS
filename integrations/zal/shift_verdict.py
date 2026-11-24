"""Verdict checks on pinned statements. Route statistics never establish a verdict."""

from copy import deepcopy
from pathlib import Path
import model_work

import json

from shift_literal import Grammar, size

from finite_evidence import read_bytes, sha
from zal_notation.core import MAX_BYTES, canonical, digest, keys, loads, name, need
import shift_witness


FRAMING = '\n'


def new_destination(path):
    path = Path(path).absolute()
    need(not any(p.is_symlink() for p in (path, *path.parents)), 'family output path contains symbolic link')
    need(not path.exists(), 'family output directory must be new: ' + str(path))
    return path


def exchange_text(value):
    """The text of the file that exchanges `value`: its canonical body and FRAMING, or a named refusal.

    One size contract for output and input: the emitted file is at most MAX_BYTES bytes, which is exactly what the
    bounded reader accepts. A canonical body of MAX_BYTES bytes is refused, since its file would be one byte over.
    """
    data = canonical(value) + FRAMING
    if len(data.encode('utf-8')) > MAX_BYTES:
        raise ValueError('framed JSON exceeds exchange byte allowance')
    return data


def concrete(failures, unresolved):
    return 'Refuted' if failures else 'Unknown' if unresolved else 'Found'


def design(verdicts):
    return (
        'Refuted'
        if 'Refuted' in verdicts
        else 'Found'
        if verdicts and all(v == 'Found' for v in verdicts)
        else 'Unknown'
    )


def alternatives(verdicts):
    return (
        'Found'
        if 'Found' in verdicts
        else 'Refuted'
        if verdicts and all(v == 'Refuted' for v in verdicts)
        else 'Unknown'
    )


def concrete_evidence(result, expected):
    evidence = result['evidence_card']
    need(
        result['candidate_sha256'] == expected
        and evidence['evidence']['membership']['candidate_sha256'] == expected,
        'judge packet or receipt names another concrete card',
    )
    return evidence


def bind(
    result,
    expected,
    *,
    budget_work,
    machine_row_allowance=None,
    witness_mode=None,
    witness_seed=None,
    witnesses=None,
    case_split=None,
    reporting_limit=None,
):
    """Compare the native receipt to the call, including omitted options."""
    evidence = concrete_evidence(result, expected)
    detail = evidence['evidence']
    coverage = detail['coverage']
    need(
        type(coverage['work']) is int
        and 0 <= coverage['work'] <= budget_work
        and type(coverage['budget_work']) is int
        and coverage['budget_work'] == budget_work,
        'native verification work allowance mismatch',
    )
    need(
        canonical(evidence['execution_semantics'].get('machine_row_allowance'))
        == canonical(machine_row_allowance),
        'native machine row allowance mismatch',
    )
    mode, count = shift_witness.resolve(witness_mode, witnesses)
    policy = shift_witness.policy(mode, witness_seed, count, case_split)
    recorded = detail.get('witness_policy', {'mode': 'first'})
    need(
        canonical({k: v for k, v in recorded.items() if k != 'implementation_sha256'}) == canonical(policy),
        'native case split or witness policy mismatch',
    )
    if mode != 'first':
        from shift_check import identity

        need(
            recorded.get('implementation_sha256') == identity(witness_mode=mode),
            'native witness policy implementation mismatch',
        )
    if mode in ('reasons', 'repair') and 'witness_fallback' not in detail:
        reported = coverage.get('witness_work')
        limit = budget_work if reporting_limit is None else reporting_limit
        need(type(reported) is int and 0 <= reported <= limit, 'native reporting work allowance mismatch')
    if mode in shift_witness.FALLBACK:
        from shift_check import MAX_BYTES

        fallback = detail.get('witness_fallback')
        if fallback is not None:
            reason = fallback.get('exchange_refusal')
            measured = fallback.get('framed_bytes')
            need(
                set(fallback) == {'mode', 'reason', 'exchange_byte_bound', 'framed_bytes', 'exchange_refusal'}
                and fallback['mode'] == 'first'
                and fallback['reason'] == 'report-exceeds-exchange-bound'
                and type(fallback['exchange_byte_bound']) is int
                and fallback['exchange_byte_bound'] == MAX_BYTES
                and type(measured) is int
                and measured > MAX_BYTES
                and type(reason) is str
                and bool(reason),
                'invalid witness fallback cause or framed byte count',
            )
        else:
            need('failure_counts' in detail, 'missing rich report or fallback cause')
    if case_split is not None:
        report = detail['case_report']
        if report.get('cases') is not None:
            need(
                canonical([e['case'] for e in report['cases']]) == canonical(case_split['cases']),
                'native case labels differ from the requested split',
            )
    need(result['status'] == evidence['result']['answer'], 'native receipt verdict mismatch')
    if result['status'] == 'Refuted':
        need(bool(counterexamples(evidence)), 'refutation requires a concrete counterexample')
    if result['status'] == 'Found':
        need(
            coverage['completed'] is True and not evidence['result']['unresolved_obligations'],
            'positive certificate has incomplete coverage',
        )
    return evidence


def counterexamples(evidence):
    detail = evidence['evidence']
    return detail.get('witnesses', []) or ([detail['counterexample']] if 'counterexample' in detail else [])


def phase(receipt, binding, card_hash, evidence_hash):
    detail = receipt['evidence']
    obligations = receipt['shift_obligations']
    return {
        'evidence_sha256': evidence_hash,
        'concrete_sha256': card_hash,
        'bindings': deepcopy(binding),
        'verdict': receipt['result']['answer'],
        'obligations': deepcopy(obligations),
        'checked_parts': deepcopy(obligations['checked_parts']),
        'coverage': deepcopy(detail['coverage']),
        'work': detail['coverage']['work'],
        'witnesses': deepcopy(detail['witnesses']),
        'unresolved_obligations': deepcopy(receipt['result']['unresolved_obligations']),
        **{k: deepcopy(detail[k]) for k in ('counterexample', 'case_report') if k in detail},
    }


class Replay:
    """Own immutable input bytes and account for native calls in one invocation."""

    def __init__(self, registered=None):
        self._registered = registered
        self._inputs = {}
        self._stamps = {}
        self.pins = {}
        self.instances = self.work = self.refusals = 0

    @staticmethod
    def _stamp(path):
        need(
            path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)),
            'ordinary source file required: ' + str(path),
        )
        info = path.stat()
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    def read(self, path, maximum=MAX_BYTES):
        path = Path(path).absolute()
        stamp = self._stamp(path)
        key = path.resolve()
        if key not in self._inputs:
            data = (self._registered.registered_bytes(path, maximum)
                    if self._registered is not None and key in self._registered._inputs
                    else read_bytes(path, maximum))
            need(self._stamp(path) == stamp, 'input changed during registration: ' + str(path))
            self._inputs[key] = data
        need(self._stamps.setdefault(path, stamp) == stamp, 'registered input changed: ' + str(path))
        data = self._inputs[key]
        need(len(data) <= maximum, 'source exceeds requested byte allowance')
        return data

    def registered_bytes(self, path, maximum=MAX_BYTES):
        need(Path(path).resolve() in self._inputs, 'file outside registered inputs: ' + str(path))
        return self.read(path, maximum)

    def pin(self, path, data):
        path = Path(path).absolute()
        value = sha(data)
        need(self.pins.setdefault(path, value) == value, 'registered bytes changed: ' + str(path))
        return value

    def write(self, path, data):
        # Claim only files created by this invocation. Parent directories may already contain native files.
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open('xb') as output:
            output.write(data)
        return self.pin(path, data)

    def check_files(self):
        # This is solely an integrity check at publication. These bytes are never interpreted.
        for path, stamp in self._stamps.items():
            need(self._stamp(path) == stamp, 'registered input changed: ' + str(path))
        for path, value in self.pins.items():
            need(sha(read_bytes(path)) == value, 'registered input or result file changed: ' + str(path))

    def costs(self):
        return dict(
            instances=self.instances,
            verification_work=self.work,
            **({'refused_instances': self.refusals} if self.refusals else {}),
        )

    def _native(self, document, base, options, *, verified=None, work=None, cache=None, report=None, twin=None):
        import finite_program as program
        import shift_check as native

        if verified is None:
            verified = native.verify_endpoints(document, base, read=self.read)
        meter = program.Work(options['budget_work']) if work is None else work
        self.instances += 1
        try:
            result = native._interpret_card(
                document,
                base=base,
                **options,
                _verified=verified,
                _work=meter,
                _cache=cache,
                _report=report,
                _twin=twin,
            )
        except (native.CandidateRefusal, native.EndpointRefusal):
            self.refusals += 1
            raise
        finally:
            self.work += meter.used
        receipt = bind(result, digest(document), reporting_limit=report.limit if report is not None else None, **options)
        need(receipt['evidence']['coverage']['work'] == meter.used, 'native receipt differs from measured work')
        return result

    def _finish(self, packet, out=None, *, evidence=False, probes=None):
        files = {}
        if out is not None:
            files['result.json'] = exchange_text(packet)
            if evidence:
                files['evidence.json'] = exchange_text(packet['evidence_card'])
        self.check_files()
        if probes is not None:
            probes.check_files()
        for filename, text in files.items():
            self.write(Path(out) / filename, text.encode())
        return deepcopy(packet)


def whole(raw, base, options):
    ledger = Replay()
    result = ledger._native(loads(raw.decode()), base, options)
    return ledger._finish(result)


@model_work.bounded
def execute(document, expected, base, options):
    need(digest(document) == expected, 'concrete card digest mismatch')
    return whole(canonical(document).encode(), base, options)


@model_work.bounded
def concrete_path(path, options, out=None, *, listed=False, evidence_path=None, cases_path=None):
    """Register all the files for a concrete CLI check or replay in one invocation."""
    import shift_check as native

    out = new_destination(out) if out is not None else None
    ledger = Replay()
    options = deepcopy(options)
    replay = None
    if cases_path is not None:
        options['case_split'] = loads(ledger.read(cases_path).decode())
    if evidence_path is not None:
        replay = loads(ledger.read(evidence_path).decode())
        policy = native._replay_options(
            replay,
            options.get('witness_mode'),
            options.get('witness_seed'),
            options.get('witnesses'),
            options.get('case_split'),
        )
        options = dict(
            policy,
            budget_work=options['budget_work'],
            machine_row_allowance=native._replay_machine_allowance(
                replay, options.get('machine_row_allowance')
            ),
        )
    if listed:
        return _concrete_candidates(ledger, path, **options, out=out, replay=replay)
    path = Path(path)
    document = loads(ledger.read(path).decode())
    result = ledger._native(document, path.parent, options)
    if replay is not None:
        need(canonical(result['evidence_card']) == canonical(replay), 'shift evidence replay mismatch')
    return ledger._finish(result, out, evidence=True)


def checked_scope(parameters, records):
    names = [key for key, _ in parameters]
    values = sorted(tuple(r['bindings'][key] for key in names) for r in records)
    if len(names) == 1:
        return 'finite checked at ' + names[0] + ' in {' + ', '.join(str(t[0]) for t in values) + '}'
    return 'finite checked at (' + ', '.join(names) + ') in {' + ', '.join(map(str, values)) + '}'


def summarize(phases, parameters):
    records = phases['development'] + phases['held_out']
    status = design([r['verdict'] for r in records])
    failures = [r for r in records if r['verdict'] == 'Refuted']
    return dict(
        status=status,
        scope=checked_scope(parameters, records)
        if status == 'Found'
        else 'declared bindings only; no positive family claim; no claim for other values',
        refuted_values=[r['bindings'] for r in failures],
        unknown_values=[r['bindings'] for r in records if r['verdict'] == 'Unknown'],
        refutations=[
            dict(bindings=r['bindings'], witness=w) for r in failures for w in counterexamples({'evidence': r})
        ],
    )


def value_sets(paths, source, ledger):
    import shift_family_card as cards

    values = {}
    for role, path in paths.items():
        raw = ledger.read(path)
        d = loads(raw.decode())
        keys(d, {'schema', 'id', 'reason', 'values'}, where='family value set')
        name(d['id'], 'value-set identity')
        need(
            d['schema'] == 'zal/shift-family-values/1' and type(d['reason']) is str and d['reason'].strip(),
            'unsupported family value set or missing reason',
        )
        bindings = d['values']
        need(type(bindings) is list and bindings, 'nonempty family value set required')
        for b in bindings:
            cards.bound_bindings(source, b)
        need(len(set(map(canonical, bindings))) == len(bindings), 'duplicate parameter binding in value set')
        values[role] = dict(d, path=str(Path(path).absolute()), sha256=sha(raw))
    dev, held = (set(map(canonical, values[k]['values'])) for k in ('development', 'held_out'))
    need(not dev & held, 'development and held-out parameter bindings overlap')
    if 'replay_held_out' in values:
        replay = set(map(canonical, values['replay_held_out']['values']))
        need(
            held <= replay and not dev & replay,
            'kernel replay values must cover every judged value and omit development',
        )
    return values


def _instance(doc, base, binding, out, options, ledger):
    import shift_check as native
    import shift_family_card as cards

    files, card = cards.instance_files(doc, binding, base=base, read=ledger.read)
    for file, text in files.items():
        ledger.write(out / file, text.encode())
    call = dict(options)
    split = call.get('case_split')
    if split is not None:
        call['case_split'] = dict(split, program=cards.bind_program(split['program'], binding))
    work_before = ledger.work
    try:
        result = ledger._native(card, out, call)
    except native.EndpointRefusal as error:
        refusal = dict(status='refused', reason=str(error), authority='none')
        refusal_hash = ledger.write(out / 'refusal.json', cards.exchange_text(refusal).encode())
        return dict(
            refusal_sha256=refusal_hash,
            concrete_sha256=sha(files['card.json'].encode()),
            bindings=binding,
            verdict='Unknown',
            refusal=str(error),
            obligations=dict(
                required=sorted(native.admit_candidate(card)[0]), status='unresolved:judge-refusal'
            ),
            checked_parts=None,
            coverage=None,
            work=ledger.work - work_before,
            witnesses=[],
            unresolved_obligations=['judge-refusal'],
        )
    evidence = result['evidence_card']
    try:
        serialized = [cards.exchange_text(v).encode() for v in (result, evidence)]
    except ValueError as error:
        mode = shift_witness.resolve(options.get('witness_mode'), options.get('witnesses'))[0]
        raise ValueError(
            f'witness-mode {mode}: result at {canonical(binding)} exceeds the exchange limit; '
            f'{error}; use --witness-mode first-k --witnesses 1 for bounded witnesses'
        ) from error
    result_hash = ledger.write(out / 'result.json', serialized[0])
    evidence_hash = ledger.write(out / 'evidence.json', serialized[1])
    return dict(
        phase(evidence, binding, sha(files['card.json'].encode()), evidence_hash), result_sha256=result_hash
    )


def _family(doc, path, raw, source, sets, out, opts, ledger, *, stop_on_witness=False):
    phases = {}
    start_instances, start_work, start_refusals = ledger.instances, ledger.work, ledger.refusals
    for role, directory in [('development', 'development'), ('held_out', 'held-out')]:
        phases[role] = []
        for index, binding in enumerate(sets[role]['values']):
            relative = Path(directory) / str(index)
            row = _instance(doc, path.parent, binding, out / relative, opts, ledger)
            phases[role].append(dict(row, artifacts=str(relative)))
            if stop_on_witness and row['verdict'] == 'Refuted':
                return phases
    if stop_on_witness:
        return phases
    result = dict(
        schema='zal/shift-family-result/1',
        authority='none',
        family=dict(path=str(path.absolute()), sha256=sha(raw)),
        kernel_replay=dict(
            instances=ledger.instances - start_instances,
            verification_work=ledger.work - start_work,
            **(
                {'refused_instances': ledger.refusals - start_refusals}
                if ledger.refusals > start_refusals
                else {}
            ),
        ),
        parameters=[p for p, _ in source.parameters],
        value_sets=sets,
        budget_work_per_instance=opts['budget_work'],
        machine_row_allowance=opts.get('machine_row_allowance'),
        witness_options=dict(
            mode=opts.get('witness_mode'),
            seed=opts.get('witness_seed'),
            witnesses=opts.get('witnesses'),
            **({'case_split': opts['case_split']} if opts.get('case_split') else {}),
        ),
        **phases,
        **summarize(phases, source.parameters),
    )
    return ledger._finish(result, out)


def family_path(
    path,
    *,
    development,
    held_out,
    out,
    budget_work,
    machine_row_allowance,
    witness_mode=None,
    witness_seed=None,
    witnesses=None,
    case_split=None,
    cases_path=None,
):
    ledger = Replay()
    if cases_path is not None:
        need(case_split is None, 'case split supplied twice')
        case_split = loads(ledger.read(cases_path).decode())
    return _family_path(
        ledger,
        path,
        development=development,
        held_out=held_out,
        out=out,
        budget_work=budget_work,
        machine_row_allowance=machine_row_allowance,
        witness_mode=witness_mode,
        witness_seed=witness_seed,
        witnesses=witnesses,
        case_split=case_split,
    )


def _family_path(
    ledger,
    path,
    *,
    development,
    held_out,
    out,
    budget_work,
    machine_row_allowance,
    witness_mode=None,
    witness_seed=None,
    witnesses=None,
    case_split=None,
):
    import shift_family_card as cards
    import shift_check as native

    path = Path(path)
    out = new_destination(out)
    raw = ledger.read(path)
    doc, source = cards.admit(loads(raw.decode()), path.parent, ledger.read)
    sets = value_sets(dict(development=development, held_out=held_out), source, ledger)
    opts = dict(
        budget_work=budget_work,
        machine_row_allowance=machine_row_allowance,
        witness_mode=witness_mode,
        witness_seed=witness_seed,
        witnesses=witnesses,
        case_split=case_split,
    )
    _prepare_family(doc, path, sets, opts, ledger)
    return _family(doc, path, raw, source, sets, out, opts, ledger)


def _prepare_family(doc, path, sets, opts, ledger):
    import shift_check as native
    import shift_family_card as cards
    import shift_cases

    native.admit_machine_row_allowance(opts['machine_row_allowance'])
    need(
        type(opts['budget_work']) is int and opts['budget_work'] > 0,
        'positive caller budget-work per instance required',
    )
    mode, count = shift_witness.resolve(opts.get('witness_mode'), opts.get('witnesses'))
    shift_witness.policy(mode, opts.get('witness_seed'), count, opts.get('case_split'))
    for vs in sets.values():
        for b in vs['values']:
            cards.instance_files(doc, b, base=path.parent, read=ledger.read)
            if opts.get('case_split') is not None:
                split = opts['case_split']
                shift_cases.admit(dict(split, program=cards.bind_program(split['program'], b)))


def family_candidates(path, *, development, held_out, out, cases_path=None, **options):
    import shift_check as native
    import shift_family_card as cards

    path = Path(path)
    out = new_destination(out)
    ledger = Replay()
    if cases_path is not None:
        need(options.get('case_split') is None, 'case split supplied twice')
        options['case_split'] = loads(ledger.read(cases_path).decode())
    raw = ledger.read(path)
    manifest = loads(raw.decode())
    keys(manifest, {'schema', 'candidates'}, where='family candidate manifest')
    entries = manifest['candidates']
    need(
        manifest['schema'] == 'zal/shift-family-candidates/1' and type(entries) is list and entries,
        'nonempty family candidate list required',
    )
    opts = dict(witness_mode=None, witness_seed=None, witnesses=None, case_split=None)
    opts.update(options)
    keys(
        opts,
        {'budget_work', 'machine_row_allowance', 'witness_mode', 'witness_seed', 'witnesses', 'case_split'},
        where='family policy',
    )
    native.admit_machine_row_allowance(opts['machine_row_allowance'])
    need(
        type(opts['budget_work']) is int and opts['budget_work'] > 0,
        'positive caller budget-work per instance required',
    )
    source_key, sets = None, None
    members = []
    ids = set()
    for entry in entries:
        keys(entry, {'id', 'path', 'sha256'}, where='family candidate')
        key = entry['id']
        name(key, 'candidate identity')
        need(key not in ids, 'duplicate family candidate identity')
        ids.add(key)
        member = path.parent / entry['path']
        data = ledger.read(member)
        need(sha(data) == entry['sha256'], 'candidate source digest mismatch')
        doc, source = cards.admit(loads(data.decode()), member.parent, ledger.read)
        ref = canonical({k: v for k, v in doc['source'].items() if k != 'path'})
        if sets is None:
            source_key = ref
            sets = value_sets(dict(development=development, held_out=held_out), source, ledger)
        need(ref == source_key, 'family candidates must pin the same source template and accepting predicate')
        _prepare_family(doc, member, sets, opts, ledger)
        members.append((entry, member, data, doc, source))
    replies = []
    for i, (entry, member, data, doc, source) in enumerate(members):
        child = _family(doc, member, data, source, sets, out / str(i), opts, ledger)
        replies.append(
            dict(
                id=entry['id'],
                sha256=sha(data),
                artifacts=str(i),
                result=child,
                target_grows_with_parameters=doc['target']['kind'] == cards.TEMPLATE_KIND,
                expression_nodes=dict(
                    encoder=cards.expression_nodes(doc['encoder']),
                    decoder=cards.expression_nodes(doc['decoder']['program']) if 'decoder' in doc else None,
                ),
            )
        )
    status = alternatives([r['result']['status'] for r in replies])
    found = next((r for r in replies if r['result']['status'] == 'Found'), None)
    if status == 'Refuted':
        for reply in replies:
            child = reply['result']
            row = next(r for r in child['development'] + child['held_out'] if r['verdict'] == 'Refuted')
            reply['refutation'] = dict(candidate=reply['id'], **failure(row, out / reply['artifacts']))
    return ledger._finish(
        dict(
            schema='zal/shift-family-candidates-result/1',
            authority='none',
            status=status,
            manifest=dict(path=str(path.absolute()), sha256=sha(raw)),
            kernel_replay=ledger.costs(),
            candidates=replies,
            selected_candidate=found['id'] if found else None,
            blocked=[] if status != 'Unknown' else ['member-unresolved'],
            refutation=replies[0]['refutation'] if status == 'Refuted' else None,
            value_sets=sets,
            scope=found['result']['scope']
            if found
            else 'listed candidates and bindings only; no positive claim',
        ),
        out,
    )


def failure(row, directory):
    witness = counterexamples({'evidence': row})[0]
    return dict(
        bindings=row['bindings'],
        obligation=witness['obligation'],
        witness=witness,
        evidence=str(directory / row['artifacts'] / 'evidence.json'),
        evidence_sha256=row['evidence_sha256'],
        concrete_sha256=row['concrete_sha256'],
    )


def _registration(request, key):
    v = request[key]
    keys(v, {'value', 'reason'}, where=key)
    need(
        type(v['value']) is int and v['value'] > 0 and type(v['reason']) is str and v['reason'].strip(),
        'positive ' + key + ' with a reason required',
    )
    return v['value']


class SearchVerifier:
    """The only input from a proposal is a tuple of piece IDs or a decoder ID and encoder tables."""

    def __init__(self, path):
        import shift_check as native
        import shift_family_card as cards

        self.ledger = Replay()
        self._path = Path(path)
        self._raw = self.ledger.read(path)
        r = self._request = loads(self._raw.decode())
        if r.get('schema') == 'zal/shift-search-request/1':
            raise ValueError(
                'request schema /1 has no replay_budget_work; register replay_budget_work under /2'
            )
        joint = r.get('schema') == 'zal/shift-joint-search-request/1'
        need(joint or r.get('schema') == 'zal/shift-search-request/2', 'unsupported search request schema')
        common = {
            'schema',
            'id',
            'base',
            'values',
            'decoder',
            'budget_work',
            'replay_budget_work',
            'machine_row_allowance',
            'replay_allowance',
            'card_allowance',
        }
        extra = {'encoder_axes', 'fold_allowance', 'cost_binding', 'replay_selection'} if joint else {'grammar'}
        keys(
            r,
            common | extra,
            {'enumeration_work'} | ({'probe_packing'} if joint else {'case_constants', 'dead_case_stop'}),
            where='kernel search request',
        )
        name(r['id'], 'search identity')
        for k in (
            'budget_work',
            'replay_budget_work',
            'card_allowance',
            'replay_allowance',
            'machine_row_allowance',
        ):
            _registration(r, k)
        if joint:
            _registration(r, 'fold_allowance')
        native.admit_machine_row_allowance(r['machine_row_allowance']['value'])
        self._allowance = _registration(r, 'enumeration_work') if 'enumeration_work' in r else None
        keys(r['base'], {'path', 'sha256'}, where='base family')
        base = self._path.parent / r['base']['path']
        raw = self.ledger.read(base)
        need(sha(raw) == r['base']['sha256'], 'base family card digest mismatch')
        doc, self._source = cards.admit(loads(raw.decode()), base.parent, self.ledger.read)
        need('decoder' not in doc, 'base family must declare no decoder')
        if doc['target']['kind'] != cards.TEMPLATE_KIND:
            native.verify_statement(doc['target'], base.parent, read=self.ledger.read)
        keys(r['values'], {'development', 'held_out', 'replay_held_out'}, where='search values')
        paths = {k: self._path.parent / v for k, v in r['values'].items()}
        self._values = value_sets(paths, self._source, self.ledger)
        self._sets = dict(development=self._values['development'], held_out=self._values['replay_held_out'])
        self._listed = [b for role in self._sets.values() for b in role['values']]
        self._judged = self._values['development']['values'] + self._values['held_out']['values']
        if joint:
            cards.bound_bindings(self._source, r['cost_binding'])
            need(
                canonical(r['cost_binding']) in set(map(canonical, self._judged)),
                'cost binding outside judged values',
            )
        self._grammar = Grammar(r, doc, base.absolute(), self._source, self._judged, self.ledger.read)
        need(self._grammar.count > 0, 'empty or malformed literal grammar')
        self._opts = dict(
            budget_work=r['replay_budget_work']['value'],
            machine_row_allowance=r['machine_row_allowance']['value'],
            witness_mode='first-k',
            witnesses=1,
        )
        self._rows = []
        self._enum = None
        self._probe_files = Replay()

    @property
    def joint(self):
        return bool(self._grammar.axes)

    def probe(self, path, **options):
        # Only the verifier writes a probe verdict. Retain its file identities, not its child packet.
        child = Replay(self.ledger)
        observed = _family_path(child, path, **options)
        for own, registered in (
            (self._probe_files.pins, child.pins),
            (self._probe_files._stamps, child._stamps),
        ):
            for file, identity in registered.items():
                need(own.setdefault(file, identity) == identity, 'registered probe file changed: ' + str(file))
        return observed

    def plan(self):
        designs = self._grammar.count
        return dict(
            designs=designs,
            listed_bindings=len(self._listed),
            replay_budget_work=self._opts['budget_work'],
            required_work=designs * len(self._listed) * self._opts['budget_work'],
            allowance=self._allowance,
        )

    def _compile(self, choice, label):
        try:
            return self._grammar.compile(choice, label)
        except (TypeError, IndexError, KeyError) as error:
            raise ValueError('selected candidate outside registered grammar') from error

    def _row(self, choice, description, doc, path, raw, phases, directory):
        rows = phases['development'] + phases['held_out']
        summary = summarize(phases, self._source.parameters)
        bindings = {
            canonical(row['bindings']): dict(
                verdict=row['verdict'], work=row['work'], judged_in_search=row['bindings'] in self._judged
            )
            for row in rows
        }
        receipts = [
            dict(
                bindings=r['bindings'],
                verdict=r['verdict'],
                coverage=r['coverage'],
                evidence=str(directory / r['artifacts'] / 'evidence.json'),
                evidence_sha256=r['evidence_sha256'],
                concrete_sha256=r['concrete_sha256'],
                witnesses=counterexamples({'evidence': r}),
            )
            for r in rows
            if 'evidence_sha256' in r
        ]
        identity = (
            {'design': description}
            if self._grammar.axes
            else dict(
                decoder=list(choice), pieces=description, nodes=size(doc['decoder']['program']['expression'])
            )
        )
        return dict(
            **identity,
            card=str(path),
            card_sha256=sha(raw),
            status=summary['status'],
            scope=summary['scope'],
            bindings=bindings,
            receipts=receipts,
        )

    def candidate(self, out, choice):
        import shift_family_card as cards

        need(
            len(self._rows) < self._request['replay_allowance']['value'], 'candidate replay allowance exhausted'
        )
        i = len(self._rows)
        label = (
            'design' + str(i)
            if self._grammar.axes
            else 'replay' + str(i)
            if 'slots' in self._grammar.decoder
            else None
        )
        need(type(choice) in (list, tuple), 'candidate selection must be a finite array')
        if self._grammar.axes:
            need(
                len(choice) == 2
                and type(choice[0]) is str
                and type(choice[1]) in (list, tuple)
                and all(type(t) in (list, tuple) for t in choice[1]),
                'invalid joint candidate selection',
            )
            choice = [choice[0], [list(t) for t in choice[1]]]
        else:
            need(all(type(t) is str for t in choice), 'invalid fixed candidate selection')
            choice = list(choice)
        doc, description = self._compile(choice, label)
        raw = cards.exchange_text(doc).encode()
        path = Path(out) / 'replay-cards' / (str(i) + '.json')
        self.ledger.write(path, raw)
        directory = Path(out) / 'replays' / str(i)
        family = _family(doc, path, raw, self._source, self._sets, directory, self._opts, self.ledger)
        row = self._row(choice, description, doc, path, raw, family, directory)
        self._rows.append(row)
        return deepcopy(row)

    def exhaust(self, out):
        import shift_family_card as cards

        result = dict(self.plan(), status='Unknown', designs_checked=0, witnesses=[])
        if self._allowance is None:
            result['reason'] = 'kernel-enumeration-work-not-registered'
        elif result['required_work'] > self._allowance:
            result['reason'] = 'kernel-enumeration-work-exceeded'
        if 'reason' in result:
            self._enum = result
            return deepcopy(result)
        for i, choice in enumerate(self._grammar.selections()):
            doc, description = self._compile(choice, 'e')
            raw = cards.exchange_text(doc).encode()
            directory = Path(out) / 'enumeration' / str(i)
            path = directory / 'family.json'
            self.ledger.write(path, raw)
            phases = _family(
                doc,
                path,
                raw,
                self._source,
                self._sets,
                directory,
                self._opts,
                self.ledger,
                stop_on_witness=True,
            )
            rows = phases['development'] + phases.get('held_out', [])
            result['designs_checked'] += 1
            status = design([r['verdict'] for r in rows])
            if status == 'Refuted':
                bad = next(r for r in rows if r['verdict'] == 'Refuted')
                result['witnesses'].append(
                    dict(
                        design=i,
                        selection=description,
                        family=str(path),
                        family_sha256=sha(raw),
                        **failure(bad, directory),
                    )
                )
            elif status == 'Found':
                self._rows.append(self._row(choice, description, doc, path, raw, phases, directory))
                result['status'] = 'Found'
                result.pop('reason', None)
                break
            else:
                # A later design can still establish existence.
                result['reason'] = 'literal-design-unresolved'
        else:
            need(result['designs_checked'] == self._grammar.count, 'incomplete literal enumeration')
            if len(result['witnesses']) == self._grammar.count:
                result['status'] = 'Refuted'
        self._enum = result
        return deepcopy(result)

    def publish(self, out):
        if self._enum is None and not any(row['status'] == 'Found' for row in self._rows):
            self.exhaust(out)
        result = self._enum
        success = next((r for r in self._rows if r['status'] == 'Found'), None)
        status = 'Found' if success else result['status'] if result else 'Unknown'
        reason = None if status != 'Unknown' else (result or {}).get('reason', 'no-passing-candidate')
        listed = checked_scope(self._source.parameters, [dict(bindings=b) for b in self._listed])
        scope = (
            listed
            if success
            else 'listed '
            + listed.removeprefix('finite checked at ')
            + '; '
            + ('grammar refuted by native counterexamples' if status == 'Refuted' else 'search unresolved')
        )
        r = self._request
        return self.ledger._finish(
            dict(
                schema='zal/shift-joint-search-result/2' if self._grammar.axes else 'zal/shift-search-result/3',
                authority='none',
                status=status,
                scope=scope,
                reason=reason,
                blocked=[reason] if reason else [],
                answer='found and replayed'
                if success
                else 'none in this grammar'
                if status == 'Refuted'
                else reason,
                request=dict(path=str(self._path.absolute()), sha256=sha(self._raw)),
                parameters=[k for k, _ in self._source.parameters],
                value_sets={k: dict(v, bindings=v['values']) for k, v in self._values.items()},
                J=self._judged,
                R=[b for b in self._listed if b not in self._judged],
                cost_binding=r.get('cost_binding', max(self._judged, key=lambda b: tuple(b.values()))),
                replays=self._rows,
                kernel_replay=self.ledger.costs(),
                enumeration=result,
                refutation=result['witnesses'][0] if status == 'Refuted' else None,
                checked_allowances={
                    k: r[k]
                    for k in ('budget_work', 'replay_budget_work', 'machine_row_allowance', 'enumeration_work')
                    if k in r
                },
            ),
            out,
            probes=self._probe_files,
        )


def prepare_search(path):
    try:
        return SearchVerifier(path)
    except (KeyError, IndexError, TypeError, UnicodeError) as error:
        raise ValueError('invalid registered search input: ' + str(error)) from error


def endpoint_identity(problem):
    statement = dict(problem['statement'])
    if statement.get('kind') == 'zal-model':
        statement.setdefault('syntax', 'symbolic')
    return (
        problem['version_sha256'],
        canonical({k: v for k, v in statement.items() if k not in ('path', 'model_source')}),
    )


@model_work.bounded
def concrete_candidates(
    path,
    *,
    budget_work,
    witness_mode=None,
    witness_seed=None,
    witnesses=None,
    machine_row_allowance=None,
    case_split=None,
    out=None,
):
    return concrete_path(
        path,
        dict(
            budget_work=budget_work,
            witness_mode=witness_mode,
            witness_seed=witness_seed,
            witnesses=witnesses,
            machine_row_allowance=machine_row_allowance,
            case_split=case_split,
        ),
        out,
        listed=True,
    )


def _concrete_candidates(
    ledger,
    path,
    *,
    budget_work,
    witness_mode=None,
    witness_seed=None,
    witnesses=None,
    machine_row_allowance=None,
    case_split=None,
    out=None,
    replay=None,
):
    from finite_evidence import card
    import finite_program as program
    import shift_fibres
    import shift_repair
    import shift_reasons
    import shift_cases
    import shift_check as native

    if machine_row_allowance is not None:
        native.admit_machine_row_allowance(machine_row_allowance)
    # None means not given: shift_witness.resolve applies the default mode and the default repair K.
    witness_mode, witnesses = shift_witness.resolve(witness_mode, witnesses)
    configuration = shift_witness.policy(
        witness_mode, witness_seed, witnesses, **native.cases_option(case_split)
    )
    path = Path(path)
    manifest_bytes = ledger.read(path)
    manifest = loads(manifest_bytes.decode())
    keys(manifest, {'schema', 'candidates'}, {'id'}, where='shift candidate scope')
    if 'id' in manifest:
        name(manifest['id'], 'candidate scope identity')
    need(
        manifest['schema'] == 'zal/shift-candidates/1'
        and type(manifest['candidates']) is list
        and bool(manifest['candidates']),
        'nonempty candidate scope required',
    )
    invocation_work = program.Work(budget_work)
    # One reporting meter for the whole list, of the list's own allowance; only the repair report draws on it.
    invocation_report = program.Work(budget_work) if witness_mode in {'repair', 'reasons'} else None
    # First mode's own reply for each candidate, for the exchange rule at the end.
    twins = [] if witness_mode in shift_witness.FALLBACK else None
    cache = {}
    seen, replies, admitted = set(), [], []
    for entry in manifest['candidates']:
        keys(entry, {'id', 'path', 'budget_work'}, {'sha256'}, where='shift candidate')
        name(entry['id'])
        need(entry['id'] not in seen, 'duplicate candidate identity')
        seen.add(entry['id'])
        program.Work(entry['budget_work'])
        candidate_path = path.parent / entry['path']
        try:
            raw = ledger.read(candidate_path)
            need('sha256' not in entry or sha(raw) == entry['sha256'], 'concrete member digest mismatch')
            document = loads(raw.decode('utf-8'))
            verified = {
                side: native.verify_statement(document[side], candidate_path.parent, read=ledger.read)
                for side in ('source', 'target')
            }
        except (ValueError, OSError, KeyError) as error:
            raise ValueError(str(candidate_path) + ': ' + str(error)) from error
        admitted.append((entry, candidate_path, raw, document, verified))
    versions = {endpoint_identity(v['source'][0]) for _, _, _, _, v in admitted}
    need(len(versions) == 1, 'candidate comparison needs the same source problem kind and version')
    for entry, candidate_path, raw, document, verified in admitted:
        remaining = invocation_work.limit - invocation_work.used
        allowance = min(remaining, entry['budget_work'])
        candidate_work = program.Allowance(invocation_work, allowance, invocation_work.used)
        twin = [] if twins is not None else None
        if remaining == 0:
            evidence = card(
                problem=verified['source'][0],
                candidate=document,
                answer='Unknown',
                unresolved=['shared-verification-budget-exhausted'],
                evidence={'coverage': {'completed': False, 'work': 0, 'budget_work': 0}},
            )
            reply = {
                'status': 'NotEvaluated',
                'candidate_sha256': digest(document),
                'evidence_card': evidence,
                'authority': 'none',
            }
        else:
            report_meter = (
                None
                if invocation_report is None
                else program.Allowance(
                    invocation_report,
                    min(invocation_report.limit - invocation_report.used, entry['budget_work']),
                    invocation_report.used,
                )
            )
            try:
                options = dict(
                    budget_work=allowance,
                    machine_row_allowance=machine_row_allowance,
                    witness_mode=witness_mode,
                    witness_seed=witness_seed,
                    witnesses=witnesses,
                    **native.cases_option(case_split),
                )
                reply = ledger._native(
                    document,
                    candidate_path.parent,
                    options,
                    verified=verified,
                    work=candidate_work,
                    cache=cache,
                    report=report_meter,
                    twin=twin,
                )
            except (native.CandidateRefusal, native.EndpointRefusal) as error:
                # Endpoint/scope admission already succeeded. Candidate refusal
                # retains measured work and cannot erase another's membership.
                refusal = str(error)
                evidence = card(
                    problem=verified['source'][0],
                    candidate=document,
                    answer='Unknown',
                    unresolved=['candidate-refused:' + refusal],
                    evidence={
                        'coverage': {'completed': False, 'work': candidate_work.used, 'budget_work': allowance}
                    },
                )
                reply = {
                    'status': 'Unknown',
                    'refusal': refusal,
                    'candidate_sha256': digest(document),
                    'evidence_card': evidence,
                    'authority': 'none',
                }
        if twins is not None:
            # A candidate that was not evaluated or was refused has the same reply in first mode.
            twins.append({'id': entry['id'], 'result': twin[0] if twin else deepcopy(reply)})
        if witness_mode != 'first':
            detail = reply['evidence_card']['evidence']
            detail.setdefault(
                'witness_policy',
                {**configuration, 'implementation_sha256': native.identity(witness_mode=witness_mode)},
            )
            detail['coverage'].setdefault('witness_work', 0)
            detail['coverage']['total_work'] = detail['coverage']['work'] + detail['coverage']['witness_work']
            if witness_mode == 'reasons':
                detail.setdefault(
                    'reason_report',
                    {
                        'completed': False,
                        'reason': 'candidate-not-evaluated'
                        if reply['status'] == 'NotEvaluated'
                        else 'candidate-refused',
                    },
                )
            if witness_mode == 'fibres':
                detail.setdefault(
                    'fibre_report',
                    shift_fibres.unavailable(
                        'candidate-not-evaluated' if reply['status'] == 'NotEvaluated' else 'candidate-refused'
                    ),
                )
            if witness_mode == 'cases':
                detail.setdefault(
                    'case_report',
                    shift_cases.unavailable(
                        'candidate-not-evaluated' if reply['status'] == 'NotEvaluated' else 'candidate-refused'
                    ),
                )
        replies.append({'id': entry['id'], 'result': reply})

    def assemble(replies, mode):
        found = next((r for r in replies if r['result']['status'] == 'Found'), None)
        unknown = [r['id'] for r in replies if r['result']['status'] in {'Unknown', 'NotEvaluated'}]
        status = alternatives([r['result']['status'] for r in replies])
        witnesses, exclusions = [], []
        for reply in replies:
            result = reply['result']
            tagged = [
                {'candidate': reply['id'], 'candidate_sha256': result['candidate_sha256'], **w}
                for w in counterexamples(result['evidence_card'])
            ]
            witnesses.extend(tagged)
            if result['status'] == 'Refuted':
                exclusions.append(
                    {
                        'candidate': reply['id'],
                        'candidate_sha256': result['candidate_sha256'],
                        'problem_version_sha256': result['evidence_card']['problem']['version_sha256'],
                        'witnesses': tagged,
                    }
                )
        coverage = {
            'candidates': len(replies),
            'completed': all(
                r['result']['evidence_card']['evidence']['coverage']['completed'] for r in replies
            ),
            'work': invocation_work.used,
            'budget_work': budget_work,
        }
        problems = [r['result']['evidence_card']['problem'] for r in replies]
        need(
            {endpoint_identity(problem) for problem in problems} == versions,
            'executed members must name the same source problem',
        )
        targets = []
        for r, (_, _, _, _, v) in zip(replies, admitted, strict=True):
            target = r['result']['evidence_card']['shift_obligations'].get('target_relation', v['target'][0])
            need(
                endpoint_identity(target) == endpoint_identity(v['target'][0]),
                'executed member target differs from registration',
            )
            targets.append(dict(candidate=r['id'], **target))
        evidence = card(
            problem=problems[0],
            candidate=manifest,
            answer=status,
            unresolved=['candidate:' + n for n in unknown],
            optimality='unresolved' if unknown else 'not-claimed',
            semantics={
                'semantic_bound': 'per-candidate; see candidates',
                'timeout_means': 'unknown',
                'fault_means': 'candidate fails at the named input',
                'undefined_means': 'candidate fails',
            },
            obligations={
                'required': 'per-candidate; see candidates',
                'total_transfer': bool(
                    found and found['result']['evidence_card']['shift_obligations']['total_transfer']
                ),
                'target_relation': targets,
                'scope': (
                    'a listed candidate is finite checked on the declared domain'
                    if found
                    else 'declared domain; listed candidates only'
                ),
            },
            evidence={
                'membership': {'found': [r['id'] for r in replies if r['result']['status'] == 'Found']},
                'exclusions': exclusions,
                'coverage': coverage,
                'witnesses': witnesses,
            },
        )
        if machine_row_allowance is not None:
            evidence['execution_semantics']['machine_row_allowance'] = machine_row_allowance
        evidence['candidate_scope']['admission'] = 'the listed candidates only; no cost ranking'
        evidence['candidate_scope']['members'] = [
            {'id': entry['id'], 'sha256': sha(raw)} for entry, _, raw, _, _ in admitted
        ]
        if mode != 'first':
            evidence['evidence']['witness_policy'] = {
                **configuration,
                'implementation_sha256': native.identity(witness_mode=mode),
            }
            coverage.update(
                witness_work=sum(
                    r['result']['evidence_card']['evidence']['coverage'].get('witness_work', 0) for r in replies
                )
            )
            coverage['total_work'] = coverage['work'] + coverage['witness_work']
            evidence['evidence']['coverage'] = coverage
            if mode == 'fibres':
                evidence['evidence']['fibre_reports'] = [
                    {
                        'candidate': r['id'],
                        'report': deepcopy(r['result']['evidence_card']['evidence']['fibre_report']),
                    }
                    for r in replies
                ]
        return {
            'schema': 'zal/shift-candidates-result/1',
            'status': status,
            **({'id': manifest['id']} if 'id' in manifest else {}),
            'selected_candidate': found['id'] if found else None,
            'candidates': replies,
            'evidence_card': evidence,
            'authority': 'none',
        }

    result = assemble(replies, witness_mode)
    # The exchange rule for a list, the same as for one card: the richest result that can be exchanged. Reports
    # that fit one by one can be too large together; then every report is replaced by its named notice. If the
    # list still cannot be exchanged, first mode's own list result of the same run is returned.
    if twins is not None and not shift_repair.fits(result):
        for reply in replies:
            detail = reply['result']['evidence_card']['evidence']
            if detail.get('repair', {}).get('completed'):
                shift_repair.withhold(detail, shift_repair.LIST_OVERSIZE)
            if detail.get('reason_report', {}).get('completed'):
                shift_reasons.withhold(detail, 'list-exceeds-exchange-bound')
        cause = native.rejected_frame(result)
        if cause is not None:
            result = assemble(twins, 'first')
            for child in result['candidates']:
                native.record_overflow(child['result'], configuration, cause)
            native.record_overflow(result, configuration, cause)
    if witness_mode == 'fibres':
        shift_fibres.bounded(result)
    if witness_mode == 'cases':
        shift_cases.bounded(result)
    if replay is not None:
        need(canonical(result['evidence_card']) == canonical(replay), 'shift evidence replay mismatch')
    return ledger._finish(result, out, evidence=True)


@model_work.bounded
def value_path(path, *, budget_work, out=None):
    from shift_value_cost import evaluate

    out = new_destination(out) if out is not None else None
    ledger = Replay()
    raw = ledger.read(path)
    packet = evaluate(loads(raw.decode()), base=Path(path).parent, budget_work=budget_work, ledger=ledger)
    packet['value_sha256'] = sha(raw)
    return ledger._finish(packet, out, evidence=True)


@model_work.bounded
def value_document(document, *, base='.', budget_work):
    from shift_value_cost import evaluate

    ledger = Replay()
    packet = evaluate(loads(canonical(document)), base=base, budget_work=budget_work, ledger=ledger)
    return ledger._finish(packet)


@model_work.bounded
def value_candidates(path, *, budget_work, out=None):
    import finite_program as P
    from shift_value_cost import evaluate, ratio

    out = new_destination(out) if out is not None else None
    ledger = Replay()
    path = Path(path)
    manifest = ledger.read(path)
    document = loads(manifest.decode())
    keys(document, {'schema', 'candidates'}, where='value candidates')
    need(
        document['schema'] == 'zal/value-candidates/1'
        and type(document['candidates']) is list
        and document['candidates'],
        'nonempty value candidate scope required',
    )
    seen, results, members = set(), [], []
    for entry in document['candidates']:
        keys(entry, {'id', 'path', 'budget_work'}, {'sha256'}, where='value candidate')
        name(entry['id'])
        need(entry['id'] not in seen, 'duplicate candidate id')
        seen.add(entry['id'])
        P.Work(entry['budget_work'])
        member = path.parent / entry['path']
        raw = ledger.read(member)
        need('sha256' not in entry or entry['sha256'] == sha(raw), 'value member digest mismatch')
        members.append((entry, member, raw))
    for entry, member, raw in members:
        result = evaluate(
            loads(raw.decode()),
            base=member.parent,
            budget_work=min(budget_work, entry['budget_work']),
            ledger=ledger,
        )
        results.append(dict(id=entry['id'], sha256=sha(raw), result=result))
    versions = {endpoint_identity(r['result']['evidence_card']['problem']) for r in results}
    need(len(versions) == 1, 'value comparison requires the same source problem version')
    found = [r for r in results if r['result']['status'] == 'Found']
    signatures = {
        canonical(
            {
                k: r['result']['evidence_card']['cost'][k]
                for k in ('kind', 'units', 'workload', 'amortisation', 'metric')
            }
        )
        for r in found
    }
    need(len(signatures) <= 1, 'cost comparison requires the same metric, workload and amortisation')
    selected = min(found, key=lambda r: ratio(r['result']['score'])) if found else None
    unresolved = [r for r in results if r['result']['status'] == 'Unknown']
    unknown = [r['id'] for r in unresolved]
    representative = selected or (unresolved or results)[0]
    evidence = deepcopy(representative['result']['evidence_card'])
    status = 'Found' if selected else 'Unknown' if unknown else 'Refuted'
    evidence['candidate_scope'].update(
        scope_sha256=digest(document), admission='only the listed candidates evaluated under this workload'
    )
    evidence['result'].update(
        answer=status,
        validity='valid' if selected else 'unknown' if unknown else 'invalid',
        optimality='unresolved' if unknown else 'not-claimed',
        unresolved_obligations=['candidate:' + x for x in unknown],
    )
    if selected:
        evidence['cost']['comparison'] = (
            'lowest '
            + ('estimated' if evidence['cost']['kind'] == 'estimated' else 'declared-model')
            + ' cost among evaluated candidates only'
        )
    packet = {
        'schema': 'zal/value-candidates-result/1',
        'status': status,
        'selected_candidate': selected['id'] if selected else None,
        'candidates': results,
        'manifest_sha256': sha(manifest),
        'evidence_card': evidence,
        'authority': 'none',
    }
    return ledger._finish(packet, out, evidence=True)
