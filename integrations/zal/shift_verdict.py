"""Verdict checks on pinned statements. Route statistics never establish a verdict."""
from copy import deepcopy
from hashlib import file_digest, sha256
import json

from shift_literal import DEFAULT_ENUMERATION_DESIGNS, Grammar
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
            need(delivered['status'] in ('Unknown','NotEvaluated'), 'missing native manifest member')
            return delivered
        need(json.dumps(checked,sort_keys=True)==json.dumps(delivered,sort_keys=True),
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
    need(canonical({k:v for k,v in recorded.items() if k != 'implementation_sha256'}) == canonical(policy),
         'native case split or witness policy mismatch')
    if mode != 'first':
        from shift_check import identity
        need(recorded.get('implementation_sha256') == identity(witness_mode=mode),
             'native witness policy implementation mismatch')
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
                                     **{k:v for k,v in options.items() if k!='witness_mode'}, **initial)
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
        self.ledger_pins = {}


    def pin(self, path, data):
        value = sha(data)
        need(self.pins.setdefault(Path(path), value) == value, 'certificate bytes changed: ' + str(path))

    def check_files(self):
        for path, value in self.pins.items():
            need(sha(read_bytes(path)) == value, 'confirmed input or receipt changed: ' + str(path))

        for path, expected in self.ledger_pins.items():
            with path.open('rb') as stream:
                need(file_digest(stream, 'sha256').hexdigest() == expected, 'cell certificate changed')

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
                **({'unmeasured_instances':self.unmeasured} if self.unmeasured else {})}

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
        need(receipt == (canonical(loads(receipt.decode()))+'\n').encode(), 'noncanonical replay receipt')
        return evidence

    def family(self, raw, base, snapshots, directory, options, phases=None, rows=None):
        document = loads(raw.decode())
        statuses = []
        for name, snapshot in zip(('development','held-out'), snapshots, strict=True):
            role = name.replace('-','_')
            bindings = snapshot.values()
            if phases is not None:
                need(len(phases[role]) == len(bindings), 'family phase length mismatch')
            for i, binding in enumerate(bindings):
                relative = Path(name)/str(i)
                dest = directory/relative
                try:
                    receipt = self.instance(document, base, binding, dest, options)
                except Unavailable:
                    if phases is not None:
                        need(phases[role][i]['verdict'] == 'Unknown', 'missing family evidence')
                    statuses.append('Unknown')
                    continue
                record = phase(receipt, binding, self.pins[dest/'card.json'], self.pins[dest/'evidence.json'])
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
    return {'evidence_sha256':evidence_hash, 'concrete_sha256':card_hash, 'bindings':deepcopy(binding),
            'verdict':receipt['result']['answer'], 'obligations':deepcopy(obligations),
            'checked_parts':deepcopy(obligations['checked_parts']), 'coverage':deepcopy(detail['coverage']),
            'work':detail['coverage']['work'], 'witnesses':deepcopy(detail['witnesses']),
            'unresolved_obligations':deepcopy(receipt['result']['unresolved_obligations']),
            **{k:deepcopy(detail[k]) for k in ('counterexample','case_report') if k in detail}}


def finite_scope(parameters, snapshots):
    from shift_family import checked_scope
    return checked_scope(parameters, [{'bindings': b} for snapshot in snapshots for b in snapshot.values()])


def family_list(raw_manifest, prepared, snapshots, selected, exclusions, out, options, ledger, replies=None):
    """A list explicitly names each whole design. Replay its complete reported phases."""
    entries = loads(raw_manifest.decode())['candidates']
    need(canonical(entries) == canonical([entry for entry, _, _, _ in prepared]),
         'incomplete family manifest certificate')
    checked = []
    for i, (entry, member, raw, _) in enumerate(prepared):
        need(sha(raw) == entry['sha256'], 'family list member differs from its pin')
        ledger.pin(member, raw)
        result = replies[i]['result']
        child = out/str(i)/'result.json'
        staged = read_bytes(child)
        need(staged==(canonical(result)+'\n').encode(), 'delivered family member differs from its staged packet')
        ledger.pin(child,staged)
        status = ledger.family(raw, member.parent, snapshots, out/str(i), options, result)
        need(status == result['status'], 'family list member status differs from replay')
        checked.append(status)
        if status == 'Refuted' and entry['id'] in exclusions:
            proof = exclusions[entry['id']]
            matched = [r for role in ('development','held_out') for r in result[role]
                       if canonical(r['bindings']) == canonical(proof['bindings']) and r['verdict']=='Refuted']
            need(len(matched)==1,'list witness needs a replayed binding')
            row = matched[0]
            path = out/str(i)/row['artifacts']/'evidence.json'
            need(str(path)==proof['evidence'] and ledger.pins[path]==proof['evidence_sha256']
                 and ledger.pins[path.with_name('card.json')]==proof['concrete_sha256']
                 and any(canonical(w)==canonical(proof['witness']) for w in counterexamples({'evidence':row})),
                 'list counterexample witness mismatch')
    ledger.check_files()
    return alternatives(checked)


def enumerate_grammar(admitted, out, ledger):
    """Run the whole native card until each literal design has a listed counterexample."""
    import shift_family_card as cards
    from factory import write_new
    grammar = Grammar(admitted)
    request = grammar.request
    limit = request.get('enumeration_allowance',{}).get('value',DEFAULT_ENUMERATION_DESIGNS)
    need(type(limit) is int and limit>0, 'positive enumeration allowance required')
    result = dict(status='Unknown', designs=grammar.count, allowance=limit, designs_checked=0, witnesses=[])
    if grammar.count > limit:
        return dict(result, reason='kernel-enumeration-allowance-exceeded')
    bindings = [b for r in ('development','replay_held_out') for b in admitted['snapshots'][r].values()]
    options = dict(budget_work=request['replay_budget_work']['value'],
                   machine_row_allowance=request['machine_row_allowance']['value'],witness_mode='first-k',witnesses=1)
    for i, selection in enumerate(grammar.selections()):
        # Use the family's already admitted ID. The private directory identifies the enumeration ordinal.
        document, _ = grammar.compile(selection, 'e')
        statuses = []
        for j, binding in enumerate(bindings):
            dest = out/'enumeration'/str(i)/str(j)
            files,_ = cards.instance_files(document,binding,base=grammar.base.parent)
            write_new(files,dest,exact_utf8=True)
            for file,content in files.items():
                ledger.pin(dest/file,content.encode())
            receipt = ledger.run(files['card.json'].encode(),dest,options)
            status = receipt['result']['answer']
            statuses.append(status)
            if status=='Refuted':
                data = cards.exchange_text(receipt).encode()
                path = dest/'evidence.json'
                path.write_bytes(data)
                ledger.pin(path,data)
                witness = counterexamples(receipt)[0]
                result['witnesses'].append(dict(design=i,bindings=binding,obligation=witness['obligation'],
                    witness=witness,evidence=str(path),evidence_sha256=sha(data),concrete_sha256=ledger.pins[dest/'card.json']))
                break
        result['designs_checked'] += 1
        if design(statuses) != 'Refuted':
            return dict(result,reason='literal-design-'+design(statuses).lower())
    need(result['designs_checked'] == grammar.count == len(result['witnesses']), 'incomplete literal enumeration')
    ledger.check_files()
    return dict(result,status='Refuted')


class SearchVerifier:
    def __init__(self, admitted):
        self.admitted = admitted
        self.selection = []
        self.status = 'Unknown'
        self.ledger = Replay()
        self.enumeration = None

    def decide(self, out, rows, enumerate_all=False):
        try:
            if enumerate_all:
                self.enumeration = enumerate_grammar(self.admitted,out,self.ledger)
                self.status = self.enumeration['status']
                return self.status,self.ledger.costs(),self.enumeration.get('reason')
            replayed = deepcopy(rows)
            status,cost,reason = selected(self.admitted,out,replayed,self.ledger)
            self.status, self.selection = status,replayed
            return status,cost,reason
        except (Unavailable,OSError) as error:
            return 'Unknown',self.ledger.costs(),str(error)


    def publish(self, out, packet):
        from shift_family_card import exchange_text
        # The writer installs the verifier-owned decisions after proposer diagnostics are assembled.
        # A blocked search may still show individually replayed designs.
        packet['status'] = self.status if not packet['blocked'] else 'Unknown'
        packet['kernel_replay'] = self.ledger.costs()
        packet['enumeration'] = self.enumeration
        packet['refutation'] = (self.enumeration['witnesses'][0] if packet['status']=='Refuted' else None)
        packet['replays'] = self.selection
        if 'designs' in packet:
            packet['designs']['selected'] = [row['design'] for row in self.selection]
        self.ledger.check_files()
        (out/'result.json').write_text(exchange_text(packet), encoding='utf-8')
        return packet


def prepare_search(admit, path):
    from shift_family import VALUE_ROLES
    raw = read_bytes(path)
    a = admit(path)
    request = loads(raw.decode())
    need(a['raw']==raw and a['path']==Path(path), 'search admission changed the request')
    verifier = SearchVerifier(a)
    verifier.ledger.pin(path,raw)
    base = Path(path).parent/request['base']['path']
    need(base==a['base_path'] and sha(a['base_raw'])==request['base']['sha256'], 'search base pin mismatch')
    verifier.ledger.pin(base,a['base_raw'])
    for role in (*VALUE_ROLES, 'replay_held_out'):
        snapshot = a['snapshots'][role]
        value_path = Path(path).parent/request['values'][role]
        need(canonical(loads(snapshot.raw.decode())['values'])==canonical(snapshot.values()), 'value snapshot mismatch')
        verifier.ledger.pin(value_path,snapshot.raw)
    verifier.ledger.check_files()
    return deepcopy(a), verifier


def selected(admitted, out, replays, ledger):
    grammar = Grammar(admitted)
    snapshots = tuple(admitted['snapshots'][role] for role in ('development','replay_held_out'))
    judged = {b for role in ('development','held_out') for b in admitted['snapshots'][role].bindings}
    options = dict(budget_work=grammar.request['replay_budget_work']['value'],
                   machine_row_allowance=grammar.request['machine_row_allowance']['value'],witness_mode='first-k',witnesses=1)
    found = False
    for i,row in enumerate(replays):
        document = grammar.selected(row,i)
        data = (canonical(document)+'\n').encode()
        path = out/'replay-cards'/(document['id']+'.json')
        need(str(path)==row['card'] and sha(data)==row['card_sha256'] and read_bytes(path)==data,
             'selected family changed or differs from the admitted grammar')
        ledger.pin(path,data)
        records = {}
        status = ledger.family(data, grammar.base.parent, snapshots, out/'replays'/str(i),options,rows=records)
        need(status==row['status'] and set(records)==set(row['bindings']), 'selected bindings or status differ from replay')
        for b,record in records.items():
            entry = row['bindings'][b]
            expected = dict(verdict=record['verdict'],work=record['work'],judged_in_search=b in judged,
                            predicted=entry['predicted'])
            need(canonical(entry)==canonical(expected), 'selected binding details differ from replay')
            if status=='Found' and b in judged and 'slots' not in grammar.decoder:
                need(type(entry['predicted']) is int and entry['predicted']==record['work'],
                     'selected design work prediction differs from native replay')
            row['bindings'][b] = expected
        if status == 'Found':
            scope = finite_scope(admitted['source'].parameters,snapshots)
            need(row['scope']==scope, 'selected design claims a scope different from its checked bindings')
            need(row['agrees'] is True, 'unchecked selected success')
            row['scope'] = scope
            found = True
        else:
            need(row['agrees'] is False, 'unsuccessful design marked as agreeing')
        row['status'] = status
    ledger.check_files()
    return ('Found' if found else 'Unknown', ledger.costs(), None if replays else 'kernel-certificate-incomplete')


def search(admitted,out,replays,*,negative=None,headline=None):
    # Historical API: exclusion certificates have no acceptance path.
    if negative is not None or headline is not None:
        return 'Unknown',Replay().costs(),'exclusion-certificates-unsupported'
    return SearchVerifier(admitted).decide(out,deepcopy(replays))


class DeliveryMismatch(ValueError):
    """A returned native packet belongs to a different admitted call."""
