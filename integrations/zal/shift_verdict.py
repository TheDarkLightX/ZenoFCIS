"""Verdict checks on pinned statements. Route statistics never establish a verdict."""
from copy import deepcopy
from hashlib import file_digest, sha256
from itertools import product
from pathlib import Path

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

    def run(self, member, document, base, options, **scratch):
        expected = self.members[member]
        need(digest(document) == expected, 'concrete manifest member changed')
        budget = min(self.remaining, self.allowances[member])
        requested = dict(self.options, budget_work=budget)
        need(member not in self.decisions and canonical(options) == canonical(requested),
             'concrete manifest call differs from its admitted policy or remaining allowance')
        meter = scratch.get('_work')
        try:
            result = execute(document, expected, base, requested, **scratch)
        finally:
            if meter is not None:
                self.remaining -= meter.used
        if meter is None:
            self.remaining -= result['evidence_card']['evidence']['coverage']['work']
        self.decisions[member] = result['status']
        return result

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
    # These modes can emit the historical first-mode result on exchange overflow.
    if not (mode in shift_witness.FALLBACK and 'witness_policy' not in detail):
        need(canonical({k:v for k,v in recorded.items() if k != 'implementation_sha256'}) == canonical(policy),
             'native case split or witness policy mismatch')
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
    return detail['witnesses'] or ([detail['counterexample']] if 'counterexample' in detail else [])


def whole(raw, base, options, **scratch):
    """Execute the whole submitted program on the endpoints pinned in its bytes."""
    document = loads(raw.decode('utf-8'))
    expected = digest(document)
    return execute(document, expected, base, options, **scratch)


def execute(document, expected, base, options, **scratch):
    import shift_check
    result = shift_check.check(document, base=base, witness_mode=options.get('witness_mode'),
                               **{k:v for k,v in options.items() if k != 'witness_mode'}, **scratch)
    try:
        bind(result, expected, **options)
    except (ValueError, KeyError, TypeError) as error:
        raise DeliveryMismatch(str(error)) from error
    return result


class Unavailable(ValueError):
    """A certificate could not be completed within the admitted scope."""


class Replay:
    """One publication's file pins and measured independent native calls."""

    def __init__(self):
        self.pins = {}
        self.instances = self.work = 0
        self.ledger_pins = {}
        self.bindings = {}

    def pin(self, path, data):
        value = sha(data)
        need(self.pins.setdefault(Path(path), value) == value, 'certificate bytes changed: ' + str(path))

    def check_files(self):
        for path, value in self.pins.items():
            need(sha(read_bytes(path)) == value, 'confirmed input or receipt changed: ' + str(path))

        for path, expected in self.ledger_pins.items():
            with path.open('rb') as stream:
                need(file_digest(stream, 'sha256').hexdigest() == expected, 'cell certificate changed')

    def costs(self):
        return {'instances': self.instances, 'verification_work': self.work}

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
        reply = whole(files['card.json'].encode(), directory, options)
        self.instances += 1
        evidence = reply['evidence_card']
        self.work += evidence['evidence']['coverage']['work']
        if options['budget_work'] != recorded['budget_work']:
            if evidence['evidence'].get('case_report', {}).get('reason') == 'reporting-allowance-exhausted':
                raise Unavailable('reporting-allowance-exhausted')
            recorded['budget_work'] = options['budget_work']
        need(canonical(evidence) == canonical(expected), 'whole-card certificate replay mismatch')
        self.bindings[path] = canonical(binding)
        return evidence

    def headline(self, proof):
        """Reopen only the receipt whose locator, digest and binding this invocation confirmed."""
        if not proof or not proof.get('witness'):
            return False
        path = Path(proof['evidence'])
        if (self.bindings.get(path) != canonical(proof['bindings']) or
                self.pins.get(path) != proof['evidence_sha256'] or
                self.pins.get(path.with_name('card.json')) != proof['concrete_sha256']):
            return False
        raw = read_bytes(path)
        if sha(raw) != self.pins[path]:
            return False
        receipt = loads(raw.decode())
        witness, obligation = proof['witness'], proof['obligation']
        if receipt['result']['answer'] != 'Refuted':
            return False
        if 'case' not in proof:
            return witness.get('obligation') == obligation and witness in counterexamples(receipt)
        cell = next((row for row in receipt['evidence']['case_report']['cases'] if row['case'] == proof['case']), None)
        if cell is None:
            return False
        if cell['failures'].get(obligation, {}).get('first') == witness:
            return True
        fields = cell.get('fields', {})
        return obligation == 'C1' and any(row.get('first') == witness for row in
                                           [fields.get('outside', {}), *fields.get('differs', {}).values()])

    def family(self, raw, base, snapshots, directory, options, phases=None):
        document = loads(raw.decode())
        statuses = []
        for name, snapshot in zip(('development','held-out'), snapshots, strict=True):
            for i, binding in enumerate(snapshot.values()):
                try:
                    receipt = self.instance(document, base, binding, directory/name/str(i), options)
                    verdict = receipt['result']['answer']
                    if phases is not None:
                        record = phases[name.replace('-', '_')][i]
                        need(record['bindings'] == binding and record['verdict'] == verdict
                             and record['work'] == receipt['evidence']['coverage']['work']
                             and record['evidence_sha256'] == self.pins[directory/name/str(i)/'evidence.json']
                             and record['concrete_sha256'] == self.pins[directory/name/str(i)/'card.json']
                             and canonical(counterexamples({'evidence': record})) == canonical(counterexamples(receipt)),
                             'family row differs from the replayed binding, work or witnesses')
                    statuses.append(verdict)
                except Unavailable:
                    if phases is not None:
                        need(phases[name.replace('-', '_')][i]['verdict'] == 'Unknown', 'missing family evidence')
                    statuses.append('Unknown')
        return design(statuses)


def finite_scope(parameters, snapshots):
    from shift_family import checked_scope
    return checked_scope(parameters, [{'bindings': b} for snapshot in snapshots for b in snapshot.values()])


def family_list(raw_manifest, prepared, snapshots, selected, exclusions, out, options, ledger):
    """Check an existential whole family or one native witness per admitted member."""
    entries = loads(raw_manifest.decode())['candidates']
    need(canonical(entries) == canonical([entry for entry, _, _, _ in prepared]),
         'incomplete family manifest certificate')
    checked = []
    for i, (entry, member, raw, _) in enumerate(prepared):
        need(sha(raw) == entry['sha256'], 'family list member differs from its pin')
        ledger.pin(member, raw)
        if entry['id'] == selected:
            status = ledger.family(raw, member.parent, snapshots, out/str(i), options)
            checked.append('Found' if status == 'Found' else 'Unknown')
        elif exclusions:
            proof = exclusions.get(entry['id'])
            if proof is None:
                checked.append('Unknown')
                continue
            binding = proof.get('bindings')
            match = next(((folder, n) for snapshot, folder in zip(snapshots, ('development', 'held-out'))
                          for n, b in enumerate(snapshot.values()) if canonical(b) == canonical(binding)), None)
            need(match is not None, 'list certificate names unlisted binding')
            directory = out/str(i)/match[0]/str(match[1])
            need(Path(proof['evidence']) == directory/'evidence.json', 'list certificate names another receipt')
            try:
                evidence = ledger.instance(loads(raw.decode()), member.parent, binding, directory, options)
            except Unavailable:
                checked.append('Unknown')
                continue
            need(ledger.headline(proof), 'list counterexample witness mismatch')
            checked.append(evidence['result']['answer'])
        else:
            checked.append('Unknown')
    ledger.check_files()
    return alternatives(checked)


def joint_empty(admitted, replay, out):
    """For each decoder, exclude every compatible table assignment using native failures."""
    import shift_joint as joint
    packing = admitted['packing']
    split = packing['split'] if packing else admitted['split']
    probes = packing['probes'] if packing else admitted['decoders']
    axes = admitted['axes']
    options = {'budget_work':admitted['budget_work'], 'machine_row_allowance':admitted['machine_row_allowance'],
               'witness_mode':'cases', 'case_split':split}
    local = {}
    for probe in probes:
        for images in admitted['images']:
            tables = [[image] * len(axis['keys']) for image, axis in zip(images, axes)]
            label = 'probe-' + probe['id'] + '-' + '-'.join(map(str, images))
            document = joint.card_document(admitted, probe, tables, label)
            family_path = out/'probes'/(document['id'] + '.json')
            data = (canonical(document) + '\n').encode()
            need(read_bytes(family_path) == data, 'uniform probe differs from the admitted family')
            replay.pin(family_path, data)
            for role, folder in (('development','development'), ('held_out','held-out')):
                for index, binding in enumerate(admitted['snapshots'][role].values()):
                    directory = out/'runs'/label/folder/str(index)
                    evidence = replay.instance(document, admitted['base_path'].parent, binding, directory, options,
                                               admitted['replay_budget_work'])
                    report = evidence['evidence']['case_report']
                    if not report.get('completed'):
                        raise Unavailable(report.get('reason') or 'incomplete case report')
                    for entry in report['cases']:
                        failed = any(f['first'] is not None for f in entry['failures'].values())
                        local[canonical(binding), probe['id'], images, entry['case']] = failed, entry['work']

    failures = set()
    path = out / 'whole-cells.jsonl'
    pin = sha256()
    with path.open('rb') as stream:
        for binding in admitted['judged']:
            for decoder in admitted['decoders']:
                g = decoder['id']
                for images in admitted['images']:
                    for label, cell in admitted['cells_of'].items():
                        if packing:
                            parts = [local[canonical(binding), packing['probe_of'][branch, choice], images,
                                           packing['case_of'][label, branch]]
                                     for branch, choice in enumerate(packing['choice_of'][g])]
                        else:
                            parts = [local[canonical(binding), g, images, label]]
                        failed = any(f for f, _ in parts)
                        if failed:
                            failures.add((g, images, label))
                        row = {'bindings': binding, 'decoder': g, 'cell': list(cell), 'images': list(images),
                               'verdict': 'fail' if failed else 'pass', 'work': sum(w for _, w in parts)}
                        expected = (canonical(row) + '\n').encode()
                        received = stream.read(len(expected))
                        if received != expected:
                            raise Unavailable('kernel-cell-certificate-disagrees')
                        pin.update(received)
        if stream.read(1):
            raise Unavailable('kernel-cell-certificate-has-extra-rows')
    replay.ledger_pins[path] = pin.hexdigest()

    cells = {coords:label for label,coords in admitted['cells_of'].items()}
    for g in admitted['decoders']:
        if len(axes) == 1:
            if all(any((g['id'], (q,), cells[key,]) not in failures for q in axes[0]['image'])
                   for key in axes[0]['keys']):
                return False
        else:
            a, b = axes
            for row in product(a['image'], repeat=len(a['keys'])):
                if all(any(all((g['id'], (image, q), cells[x, y]) not in failures for x,image in zip(a['keys'],row))
                           for q in b['image']) for y in b['keys']):
                    return False
    return True


def fixed_empty(admitted, replay, out, rows):
    """A decoder-independent witness or one checked witness for every piece of one factor."""
    import shift_search as search
    if not rows:
        return False
    case, slot = rows[0]['scope']['case'], rows[0]['scope']['slot']
    if (case, slot) not in search.factors(admitted):
        return False
    pieces = admitted['pieces']
    ids = [p['id'] for p in pieces[slot]]
    covered = set()
    independent = False
    locations = {canonical(b):(folder,i) for role,folder in (('development','development'),('held_out','held-out'))
                 for i,b in enumerate(admitted['snapshots'][role].values())}
    options = {'budget_work':admitted['budget_work'], 'machine_row_allowance':admitted['machine_row_allowance'],
               'witness_mode':'cases', 'case_split':admitted['split']}
    for row in rows:
        scope, piece = row['scope'], row['piece']['id']
        if (scope['case'], scope['slot']) != (case, slot) or piece not in ids:
            return False
        index = ids.index(piece)
        chosen = {f:pieces[f[1]][index if index < len(pieces[f[1]]) else 0] for f in search.factors(admitted)}
        attributed = admitted['slots'] != (None,)
        label = ('card' + str(index).zfill(len(str(max(map(len,pieces.values())) - 1)))) if attributed else None
        document = search.card_document(admitted, chosen, label)
        raw = (canonical(document) + '\n').encode()
        family_path = out/'cards'/(document['id'] + '.json')
        need(Path(row['card']['path']) == family_path and sha(raw) == row['card']['sha256']
             and read_bytes(family_path) == raw, 'empty factor cites another family')
        replay.pin(family_path, raw)
        binding = scope['bindings']
        folder, i = locations[canonical(binding)]
        directory = out/'runs'/str(index)/folder/str(i)
        need(Path(row['evidence']) == directory/'evidence.json', 'certificate names another piece receipt')
        receipt = replay.instance(document, admitted['base_path'].parent, binding, directory, options,
                                  admitted['replay_budget_work'])
        report = receipt['evidence']['case_report']
        cell = next((e for e in report.get('cases', []) if e['case'] == case), None)
        if cell is None or receipt['result']['answer'] != 'Refuted':
            return False
        witness = row['cause']['witness']
        obligation = row['cause']['obligation']
        first = cell['failures'].get(obligation, {}).get('first')
        fields = cell.get('fields', {})
        single = fields.get('source_answers_not_one') == 0
        outside = (single and obligation == 'C1' and fields['outside']['first'] == witness)
        shared_failure = outside or (obligation in search.DECODER_INDEPENDENT and first == witness)
        if attributed:
            field = canonical(admitted['field_of'][slot])
            local_failure = single and obligation == 'C1' and fields['differs'][field]['first'] == witness
        else:
            local_failure = first == witness
        if witness is None or not (shared_failure or local_failure):
            return False
        independent |= shared_failure
        covered.add(piece)
    return independent or covered == set(ids)


def prepare_search(admit, path):
    # Admission is trusted. Keep its version private while the proposer works on a separate copy.
    admitted = admit(path)
    def decide(out, replays, *, negative=None, headline=None):
        return search(admitted, out, replays, negative=negative, headline=headline)
    return deepcopy(admitted), decide


def search(admitted, out, replays, *, negative=None, headline=None):
    """Check a selected whole design or a grammar exclusion certificate."""
    import shift_joint as joint
    import shift_search as fixed
    ledger = Replay()
    is_joint = 'axes' in admitted
    try:
        if negative is not None:
            empty = joint_empty(admitted, ledger, out) if is_joint else fixed_empty(admitted, ledger, out, negative)
            if empty and not is_joint:
                first = negative[0]
                expected = dict(case=first['scope']['case'], slot=first['scope']['slot'], bindings=first['scope']['bindings'],
                                obligation=first['cause']['obligation'], witness=first['cause']['witness'],
                                evidence=first['evidence'], confirmed_witnesses=len(negative))
                empty = bool(headline) and all(headline.get(k) == v for k, v in expected.items())
            status = 'Refuted' if empty and ledger.headline(headline) else 'Unknown'
        else:
            statuses = []
            snapshots = tuple(admitted['snapshots'][role] for role in ('development','replay_held_out'))
            options = {'budget_work':admitted['replay_budget_work'], 'machine_row_allowance':admitted['machine_row_allowance'],
                       'witness_mode':'first-k', 'witnesses':fixed.REPLAY_WITNESSES}
            for i, row in enumerate(replays):
                if not row['agrees']:
                    continue
                if is_joint:
                    selection = row['design']
                    decoder = next((g for g in admitted['decoders'] if g['id'] == selection['decoder']), None)
                    need(decoder is not None, 'selected decoder outside grammar')
                    tables = [[selection['tables'][axis['from']][str(k)] for k in axis['keys']]
                              for axis in admitted['axes']]
                    need(all(type(v) is int and v in axis['image'] for axis,t in zip(admitted['axes'],tables)
                             for v in t), 'selected encoder outside grammar')
                    document = joint.card_document(admitted, decoder, tables, 'design' + str(i))
                else:
                    order = fixed.factors(admitted)
                    choices = {f:next((p for p in admitted['pieces'][f[1]] if p['id'] == pid), None)
                               for f,pid in zip(order, row['decoder'], strict=True)}
                    need(all(choices.values()), 'selected piece outside grammar')
                    label = 'replay' + str(i) if admitted['slots'] != (None,) else None
                    document = fixed.card_document(admitted, choices, label)
                raw = (canonical(document) + '\n').encode()
                need(sha(raw) == row['card_sha256'] and read_bytes(row['card']) == raw,
                     'selected family changed or differs from the admitted grammar')
                ledger.pin(row['card'], raw)
                checked = ledger.family(raw, admitted['base_path'].parent, snapshots, out/'replays'/str(i), options)
                if checked == 'Found':
                    need(row['status'] == checked and row['scope'] == finite_scope(admitted['source'].parameters, snapshots),
                         'selected design claims a scope different from its checked bindings')
                statuses.append(checked)
            status = 'Found' if statuses and all(s == 'Found' for s in statuses) else 'Unknown'
        ledger.check_files()
        return status, ledger.costs(), None if status != 'Unknown' else 'kernel-certificate-incomplete'
    except (Unavailable, OSError) as error:
        return 'Unknown', ledger.costs(), str(error)
    except (KeyError, TypeError, ValueError) as error:
        if negative is None:
            raise
        return 'Unknown', ledger.costs(), 'kernel-certificate-invalid: ' + str(error)


class DeliveryMismatch(ValueError):
    """A returned native packet belongs to a different admitted call."""
