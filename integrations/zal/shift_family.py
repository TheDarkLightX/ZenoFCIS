"""Offline family checks on machine templates; the existing shift judge decides.

Value sets and per-instance work allowance are mandatory caller inputs. No
unlisted binding, optimality, deployment or acceptance authority is claimed.
"""
import argparse
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

import param_templates
import shift_check as judge
import shift_family_card as cards
import shift_witness
import shift_verdict as kernel
import shift_cases
from finite_evidence import read_bytes, sha
from zal_notation.core import canonical, digest, keys, loads, name, need

VALUES = 'zal/shift-family-values/1'
RESULT = 'zal/shift-family-result/1'
CANDIDATES = 'zal/shift-family-candidates/1'
EXIT = {'Found': 0, 'Refuted': 1, 'Unknown': 2}
REFUTATION_REPLAY_DISAGREES = 'refutation-replay-disagrees'
REFUTATION_REPLAY_BUDGET = 'refutation-replay-budget-exhausted'
VALUE_ROLES = ('development', 'held_out')


def new_destination(path):
    path = Path(path).absolute()
    need(not any(p.is_symlink() for p in (path, *path.parents)), 'family output path contains symbolic link')
    need(not path.exists(), 'family output directory must be new: ' + str(path))
    return path


@dataclass(frozen=True)
class ValueSnapshot:
    raw: bytes
    sha256: str
    id: str
    reason: str
    bindings: tuple[str, ...]

    def values(self):
        return [loads(binding) for binding in self.bindings]

    def packet(self, path):
        return {'schema': VALUES, 'id': self.id, 'reason': self.reason, 'values': self.values(),
                'path': str(Path(path).absolute()), 'sha256': self.sha256}


def value_set(path, source):
    raw = read_bytes(path)
    value = loads(raw.decode('utf-8'))
    keys(value, {'schema', 'id', 'reason', 'values'}, where='family value set')
    need(value['schema'] == VALUES, 'unsupported family value-set schema')
    name(value['id'], 'value-set identity')
    need(type(value['reason']) is str and bool(value['reason'].strip()), 'value set needs a reason')
    need(type(value['values']) is list and bool(value['values']), 'nonempty family value set required')
    seen = set()
    for bindings in value['values']:
        cards.bound_bindings(source, bindings)
        key = canonical(bindings)
        need(key not in seen, 'duplicate parameter binding in value set: ' + key)
        seen.add(key)
    return ValueSnapshot(raw, sha(raw), value['id'], value['reason'], tuple(map(canonical, value['values'])))


def read_value_snapshots(files, source):
    snapshots, by_path = {}, {}
    for role, path in files.items():
        resolved = Path(path).resolve()
        if resolved not in by_path:
            by_path[resolved] = value_set(path, source)
        snapshots[role] = by_path[resolved]
    return snapshots


def check_value_sources(files, snapshots):
    # This second read is a publication guard. The bytes never feed a judgment.
    seen = set()
    for role, path in files.items():
        source = Path(path).absolute()
        if source not in seen:
            need(read_bytes(source) == snapshots[role].raw, 'frozen value set changed during checking: ' + str(path))
            seen.add(source)


def stage_values(out, snapshots):
    (out / 'values').mkdir()
    files = {}
    for role, snapshot in snapshots.items():
        files[role] = out / 'values' / (role + '.json')
        files[role].write_bytes(snapshot.raw)
    return files


def checked_family(check, path, family_sha, *, development, held_out, snapshots, published=None, **options):
    """Admit the native child's family and ordered binding identity before using any of its result."""
    if check is None:
        result = _check_path(path, development=development, held_out=held_out, _values=snapshots, **options)
    else:
        result = check(path, development=development, held_out=held_out, **options)
    # A later delivery may retain and change its earlier response.
    result = deepcopy(result)
    try:
        need(result['family']['sha256'] == family_sha, 'a judge packet checked another family: ' + str(path))
        for role, snapshot in zip(VALUE_ROLES, snapshots):
            value_set = result['value_sets'][role]
            need(value_set['sha256'] == snapshot.sha256 and
                 tuple(map(canonical, value_set['values'])) == snapshot.bindings,
                 'a judge packet used a value set other than the snapshot (' + role + ')')
            need(tuple(canonical(row['bindings']) for row in result[role]) == snapshot.bindings,
                 'a judge packet judged bindings other than the value set snapshot (' + role + ')')
    except (KeyError, TypeError) as error:
        raise ValueError('incomplete family judge packet identity: ' + str(path)) from error
    if published is not None:
        published[path] = family_sha
    return result


def check_family_sources(published):
    for path, expected in published.items():
        need(sha(read_bytes(path)) == expected, 'family changed during checking: ' + str(path))


def preflight(path, development, held_out, budget_work, out, witness_mode, witness_seed, witnesses, machine_row_allowance,
              *, case_split=None, snapshots=None, family_bytes=None):
    judge.admit_machine_row_allowance(machine_row_allowance)
    need(type(budget_work) is int and budget_work > 0, 'positive caller budget-work per instance required')
    mode, count = shift_witness.resolve(witness_mode, witnesses)
    shift_witness.policy(mode, witness_seed, count, **judge.cases_option(case_split))
    path = Path(path)
    raw = read_bytes(path) if family_bytes is None else family_bytes
    document, source = cards.admit(loads(raw.decode('utf-8')), path.parent)
    if snapshots is None:
        files = dict(zip(VALUE_ROLES, (development, held_out)))
        snapshots = tuple(read_value_snapshots(files, source).values())
    dev, held = snapshots
    need(not set(dev.bindings).intersection(held.bindings), 'development and held-out parameter bindings overlap')
    # Admission before output: unknown parameters/grammar never leave a partial
    # family claiming to have checked an ill-formed proposal.
    for snapshot in snapshots:
        for bindings in snapshot.values():
            cards.instance_files(document, bindings, base=path.parent)
            if case_split is not None:
                shift_cases.admit(bind_case_split(case_split, bindings))
    return document, source, snapshots, raw, new_destination(out)


def bind_case_split(case_split, bindings):
    """A family case split may name the family parameters; they are substituted like the encoder's."""
    need(type(case_split) is dict and type(case_split.get('program')) is dict, 'case split needs a program')
    return {**deepcopy(case_split), 'program': cards.bind_program(case_split['program'], bindings)}


class RefutationReplays:
    """Invocation-local accounting for whole concrete replays within the caller's per-instance cap."""

    def __init__(self, listed, budget_work, reason, machine_row_allowance):
        self.publication = kernel.Replay()
        self.listed = frozenset(listed)
        self.budget_work = budget_work
        self.reason = reason
        self.machine_row_allowance = machine_row_allowance
        self.attempts = 0
        self.instances = 0
        self.work = 0
        self.unmeasured = 0
        self.blocked = REFUTATION_REPLAY_DISAGREES

    def receipt_pins(self, receipt):
        path = Path(receipt)
        return {'evidence_sha256': self.publication.pins[path], 'concrete_sha256': self.publication.pins[path.with_name('card.json')]}

    def check_files(self):
        self.publication.check_files()

    def calls(self):
        return {'confirmation_attempts': self.attempts, 'confirmation_instances': self.instances,
                'confirmation_work': self.work, 'unmeasured_confirmation_instances': self.unmeasured}

    def allowance(self):
        return {'budget_work_per_instance': self.budget_work, 'reason': self.reason}

    def replay(self, family_path, family_sha, bindings, evidence_path, *, case_split=None):
        self.attempts += 1
        need(canonical(bindings) in self.listed, 'confirmation names an unlisted binding')
        family_path, evidence_path = Path(family_path), Path(evidence_path)
        concrete_path = evidence_path.with_name('card.json')
        if not evidence_path.is_file():
            return None
        raw = read_bytes(family_path)
        need(sha(raw) == family_sha, 'confirmation names another family')
        files, card = cards.instance_files(loads(raw.decode('utf-8')), bindings, base=family_path.parent)
        concrete = files['card.json'].encode('utf-8')
        need(read_bytes(concrete_path) == concrete, 'confirmation differs from the instantiated card')
        receipt = read_bytes(evidence_path)
        expected = loads(receipt.decode('utf-8'))
        card_digest = digest(card)
        need(expected['evidence']['membership']['candidate_sha256'] == card_digest,
             'confirmation receipt names another concrete card')
        coverage = expected['evidence']['coverage']
        recorded = coverage['budget_work']
        cap = min(self.budget_work, recorded)
        if coverage['work'] > cap:
            self.blocked = REFUTATION_REPLAY_BUDGET
            return None
        split = None if case_split is None else bind_case_split(case_split, bindings)
        options = {'budget_work': cap, 'machine_row_allowance': self.machine_row_allowance}
        self.instances += 1
        try:
            if cap == recorded:
                replay = judge.replay_path(concrete_path, evidence_path, witness_mode=None, **options,
                                           **judge.cases_option(split))
            else:
                policy = judge._replay_options(expected, None, None, None, split)
                judge._replay_machine_allowance(expected, self.machine_row_allowance)
                mode = policy.pop('witness_mode')
                replay = judge.check_path(concrete_path, witness_mode=mode, **options, **policy)
        except OSError:
            self.unmeasured += 1
            return None
        evidence = kernel.concrete_evidence(replay, card_digest)
        measured = evidence['evidence']['coverage']['work']
        self.work += measured
        if (cap != recorded and evidence['evidence'].get('case_report', {}).get('reason') ==
                'reporting-allowance-exhausted'):
            self.blocked = 'reporting-allowance-exhausted'
            return None
        coverage['budget_work'] = cap
        need(measured <= cap and replay['status'] == 'Refuted' and canonical(evidence) == canonical(expected),
             'confirmation replay mismatch')
        need(read_bytes(evidence_path) == receipt and read_bytes(concrete_path) == concrete
             and read_bytes(family_path) == raw, 'confirmation inputs changed during replay')
        self.publication.pin(evidence_path, receipt)
        self.publication.pin(family_path, raw)
        for file, content in files.items():
            self.publication.pin(concrete_path.parent / file, content.encode())
        return evidence


def checked_scope(parameters, records):
    names = [key for key, _ in parameters]
    tuples = sorted(tuple(record['bindings'][key] for key in names) for record in records)
    if len(names) == 1:
        return 'finite checked at ' + names[0] + ' in {' + ', '.join(str(t[0]) for t in tuples) + '}'
    return 'finite checked at (' + ', '.join(names) + ') in {' + ', '.join(str(t) for t in tuples) + '}'


def run_instance(document, bindings, *, base, out, budget_work, witness_mode, witness_seed, witnesses, machine_row_allowance,
                 case_split=None):
    concrete = cards.instantiate(document, bindings, base=base, out=out)
    try:
        result = judge.check_path(out/'card.json', budget_work=budget_work,
                                  witness_mode=witness_mode, witness_seed=witness_seed, witnesses=witnesses,
                                  machine_row_allowance=machine_row_allowance,
                                  **({'case_split': bind_case_split(case_split, bindings)}
                                     if case_split is not None else {}))
    except kernel.DeliveryMismatch:
        raise
    except ValueError as error:
        # A refused endpoint supplies neither a semantic counterexample nor a
        # work count. Never fabricate either or silently replace its statement.
        refusal = {'status': 'refused', 'reason': str(error), 'authority': 'none'}
        (out/'refusal.json').write_text(cards.exchange_text(refusal), encoding='utf-8')
        return {'bindings': deepcopy(bindings), 'verdict': 'Unknown', 'refusal': str(error),
                'obligations': {'required': sorted(judge.admit_candidate(concrete)[0]),
                                'status': 'unresolved:judge-refusal'},
                'checked_parts': None, 'coverage': None, 'work': None,
                'witnesses': [], 'unresolved_obligations': ['judge-refusal']}
    evidence = kernel.bind(result, digest(concrete), budget_work=budget_work, machine_row_allowance=machine_row_allowance,
                witness_mode=witness_mode, witness_seed=witness_seed, witnesses=witnesses,
                case_split=bind_case_split(case_split, bindings) if case_split is not None else None)
    # Keep the judge's complete ordinary result/evidence as separate artifacts,
    # unchanged. The family packet summarizes only what that judge reported.
    pins = {}
    for file, value in (('result.json', result), ('evidence.json', evidence)):
        try:
            text = cards.exchange_text(value)
        except ValueError as error:
            if shift_witness.resolve(witness_mode, witnesses)[0] != 'first':
                raise
            # First mode keeps its bytes for every result that fits; only this refusal names the mode and the
            # mode that returns the same verdict and work without first mode's per-input rows.
            raise ValueError('witness-mode first: the result at ' + canonical(bindings) + ' exceeds the exchange '
                             'limit (' + str(error) + '); first mode keeps every per-input diagnostic row. Use '
                             '--witness-mode first-k --witnesses 1 for the same verdict, obligations and '
                             'verification work with one witness per obligation') from error
        (out/file).write_text(text, encoding='utf-8')
        pins[file] = sha(text.encode('utf-8'))
    return {'evidence_sha256': pins['evidence.json'],
            'concrete_sha256': sha((canonical(concrete) + '\n').encode('utf-8')),
            'bindings': deepcopy(bindings), 'verdict': result['status'],
            'obligations': deepcopy(evidence['shift_obligations']),
            'checked_parts': deepcopy(result['checked_parts']),
            'coverage': deepcopy(evidence['evidence']['coverage']),
            'work': evidence['evidence']['coverage']['work'],
            'witnesses': deepcopy(evidence['evidence']['witnesses']),
            **({'counterexample': deepcopy(evidence['evidence']['counterexample'])}
               if 'counterexample' in evidence['evidence'] else {}),
            'unresolved_obligations': deepcopy(evidence['result']['unresolved_obligations']),
            **({'case_report': deepcopy(evidence['evidence']['case_report'])}
               if 'case_report' in evidence['evidence'] else {})}


def check_path(path, *, development, held_out, budget_work, machine_row_allowance, out,
               witness_mode=None, witness_seed=None, witnesses=None, case_split=None):
    return _check_path(path, development=development, held_out=held_out, budget_work=budget_work,
                       machine_row_allowance=machine_row_allowance, out=out, witness_mode=witness_mode,
                       witness_seed=witness_seed, witnesses=witnesses, case_split=case_split)


def _check_path(path, *, development, held_out, budget_work, machine_row_allowance, out,
                witness_mode=None, witness_seed=None, witnesses=None, case_split=None, _values=None):
    document, source, snapshots, raw, out = preflight(path, development, held_out, budget_work, out,
                                                      witness_mode, witness_seed, witnesses, machine_row_allowance,
                                                      case_split=case_split, snapshots=_values)
    files = dict(zip(VALUE_ROLES, (development, held_out)))
    sets = {role: snapshot.packet(files[role]) for role, snapshot in zip(VALUE_ROLES, snapshots)}
    out.mkdir(parents=True)
    phases = {'development': [], 'held_out': []}
    for role, directory in (('development', 'development'), ('held_out', 'held-out')):
        for index, bindings in enumerate(sets[role]['values']):
            relative = Path(directory)/str(index)
            record = run_instance(document, bindings, base=Path(path).parent, out=out/relative,
                                  budget_work=budget_work, witness_mode=witness_mode,
                                  witness_seed=witness_seed, witnesses=witnesses, machine_row_allowance=machine_row_allowance,
                                  case_split=case_split)
            record['artifacts'] = str(relative)
            phases[role].append(record)
    records = phases['development'] + phases['held_out']
    refuted = [r for r in records if r['verdict'] == 'Refuted']
    unknown = [r['bindings'] for r in records if r['verdict'] == 'Unknown']
    status = kernel.design([r['verdict'] for r in records])
    ledger = kernel.Replay()
    if _values is None and status != 'Unknown':
        options = dict(budget_work=budget_work, machine_row_allowance=machine_row_allowance, witness_mode=witness_mode,
                       witness_seed=witness_seed, witnesses=witnesses, case_split=case_split)
        checked = ledger.family(raw, Path(path).parent, snapshots, out, options, phases)
        need(checked == status, 'whole-family certificate mismatch')
        status = checked
        ledger.check_files()
    result = {'schema': RESULT, 'status': status, 'authority': 'none',
              'family': {'path': str(Path(path).absolute()), 'sha256': sha(raw)},
              'kernel_replay': ledger.costs(),
              'parameters': [key for key, _ in source.parameters], 'value_sets': sets,
              'budget_work_per_instance': budget_work, 'machine_row_allowance': machine_row_allowance,
              'witness_options': {'mode': witness_mode, 'seed': witness_seed, 'witnesses': witnesses,
                                  **({'case_split': deepcopy(case_split)} if case_split is not None else {})},
              **phases, 'unknown_values': unknown, 'refuted_values': [deepcopy(r['bindings']) for r in refuted],
              'refutations': [{'bindings': deepcopy(record['bindings']), 'witness': deepcopy(witness)}
                              for record in refuted for witness in (record['witnesses'] or [record['counterexample']])],
              'scope': checked_scope(source.parameters, records) if status == 'Found' else
                       'declared bindings only; no positive family claim; no claim for other values'}
    need(read_bytes(path) == raw, 'family changed during checking')
    if _values is None:
        check_value_sources(files, dict(zip(VALUE_ROLES, snapshots)))
    (out/'result.json').write_text(cards.exchange_text(result), encoding='utf-8')
    return result


def candidates(path, *, development, held_out, budget_work, machine_row_allowance, out,
               witness_mode=None, witness_seed=None, witnesses=None, case_split=None):
    path = Path(path); raw = read_bytes(path); manifest = loads(raw.decode('utf-8'))
    keys(manifest, {'schema', 'candidates'}, where='family candidate manifest')
    need(manifest['schema'] == CANDIDATES, 'unsupported family candidate schema')
    entries = manifest['candidates']
    need(type(entries) is list and bool(entries), 'nonempty family candidate list required')
    seen = set(); prepared = []; source_key = None
    snapshots = None
    out = new_destination(out)
    for index, entry in enumerate(entries):
        keys(entry, {'id', 'path', 'sha256'}, where='family candidate')
        name(entry['id'], 'candidate identity')
        need(entry['id'] not in seen, 'duplicate family candidate identity: ' + entry['id'])
        seen.add(entry['id'])
        need(type(entry['path']) is str, 'candidate path required')
        candidate_path = path.parent/entry['path']; candidate_raw = read_bytes(candidate_path)
        need(sha(candidate_raw) == entry['sha256'], 'candidate source digest mismatch: ' + entry['id'])
        document, source, snapshots, _, _ = preflight(
            candidate_path, development, held_out, budget_work, out / str(index),
            witness_mode, witness_seed, witnesses, machine_row_allowance,
            case_split=case_split, snapshots=snapshots, family_bytes=candidate_raw)
        # Compare only outputs for the same source statement and interpretation.
        reference = {k: v for k, v in document['source'].items() if k != 'path'}
        key = canonical(reference)
        source_key = key if source_key is None else source_key
        need(key == source_key, 'family candidates must pin the same source template and accepting predicate')
        prepared.append((entry, candidate_path, candidate_raw, document))
    out.mkdir(parents=True)
    replies = []
    for index, (entry, candidate_path, candidate_raw, document) in enumerate(prepared):
        need(read_bytes(candidate_path) == candidate_raw, 'candidate changed before checking: ' + entry['id'])
        result = checked_family(None, candidate_path, entry['sha256'], development=development,
                                held_out=held_out, snapshots=snapshots, budget_work=budget_work, out=out / str(index),
                                witness_mode=witness_mode, witness_seed=witness_seed, witnesses=witnesses,
                                machine_row_allowance=machine_row_allowance, case_split=case_split)
        replies.append({'id': entry['id'], 'sha256': entry['sha256'], 'artifacts': str(index), 'result': result,
                        'target_grows_with_parameters': document['target']['kind'] == cards.TEMPLATE_KIND,
                        'expression_nodes': {'encoder': cards.expression_nodes(document['encoder']),
                                             'decoder': cards.expression_nodes(document['decoder']['program'])
                                             if 'decoder' in document else None}})
    found = next((r for r in replies if r['result']['status'] == 'Found'), None)
    blocked, refutation = [], None
    listed = (binding for snapshot in snapshots for binding in snapshot.bindings)
    replay = RefutationReplays(listed, budget_work, 'The caller’s per-instance --budget-work also caps confirmations.',
                               machine_row_allowance)
    confirmed = []
    if not found and all(r['result']['status'] == 'Refuted' for r in replies):
        for reply, (_, candidate_path, candidate_raw, _) in zip(replies, prepared):
            result = reply['result']
            for record in result['development'] + result['held_out']:
                if record['verdict'] != 'Refuted':
                    continue
                bindings = record['bindings']
                witness = (record['witnesses'] or [record['counterexample']])[0]
                receipt = out / reply['artifacts'] / record['artifacts'] / 'evidence.json'
                evidence = replay.replay(candidate_path, sha(candidate_raw), bindings, receipt, case_split=case_split)
                if evidence is not None and witness in kernel.counterexamples(evidence):
                    confirmation = {'candidate': reply['id'], 'bindings': bindings,
                                    'obligation': witness['obligation'], 'witness': witness, 'evidence': str(receipt),
                                    **replay.receipt_pins(receipt)}
                    reply['refutation'] = confirmation
                    confirmed.append(confirmation)
                    break
            else:
                blocked.append(replay.blocked)
                break
        if len(confirmed) == len(replies):
            refutation = confirmed[0]
    replay.check_files()
    ledger = kernel.Replay()
    options = dict(budget_work=budget_work, machine_row_allowance=machine_row_allowance, witness_mode=witness_mode,
                   witness_seed=witness_seed, witnesses=witnesses, case_split=case_split)
    exclusions = {item['candidate']: item for item in confirmed} if refutation else {}
    status = kernel.family_list(raw, prepared, snapshots, found['id'] if found else None, exclusions, out, options, ledger)
    if status == 'Unknown':
        found = refutation = None
    replay.check_files()
    result = {'schema': 'zal/shift-family-candidates-result/1', 'status': status, 'authority': 'none',
              'kernel_replay': ledger.costs(),
              'manifest': {'path': str(path.absolute()), 'sha256': sha(raw)}, 'candidates': replies,
              'selected_candidate': found['id'] if found else None, 'blocked': blocked, 'refutation': refutation,
              'value_sets': {role: snapshot.packet(file) for role, file, snapshot in
                             zip(VALUE_ROLES, (development, held_out), snapshots)},
              'judge_calls': {'replay_instances': 0, **replay.calls(), 'confirmed_witnesses': len(confirmed)},
              'budget': {'confirmation': replay.allowance()},
              'scope': kernel.finite_scope(source.parameters, snapshots) if found else 'listed candidates and bindings only; no positive claim'}
    need(read_bytes(path) == raw, 'candidate manifest changed during checking')
    need(all(read_bytes(p) == data for _, p, data, _ in prepared), 'candidate changed during checking')
    check_value_sources(dict(zip(VALUE_ROLES, (development, held_out))), dict(zip(VALUE_ROLES, snapshots)))
    (out/'result.json').write_text(cards.exchange_text(result), encoding='utf-8')
    return result


def parser():
    command = argparse.ArgumentParser(description=__doc__)
    sub = command.add_subparsers(dest='command', required=True)
    instantiate = sub.add_parser('instantiate', help='Prepare ordinary statements and a shift card; no verdict')
    instantiate.add_argument('card', type=Path)
    instantiate.add_argument('--param', action='append', required=True)
    instantiate.add_argument('--out', type=Path, required=True)
    check = sub.add_parser('check', help='Check development values, then held-out values with the existing judge')
    check.add_argument('card', type=Path, nargs='?')
    check.add_argument('--candidates', type=Path)
    check.add_argument('--development', type=Path, required=True)
    check.add_argument('--held-out', type=Path, required=True)
    check.add_argument('--budget-work', type=int, required=True, help='Positive verification allowance for EACH instance')
    check.add_argument('--machine-row-allowance', type=int, required=True,
                       help='Explicit positive machine row allowance, at most parser MAX_TUPLES; no family default')
    check.add_argument('--out', type=Path, required=True)
    check.add_argument('--witness-mode', choices=shift_witness.MODES)
    check.add_argument('--witness-seed', type=int)
    check.add_argument('--witnesses', type=int)
    check.add_argument('--cases', type=Path, help='Case split (zal/shift-case-split/1) for witness-mode cases')
    add_search_parser(sub, help='Per-case decoder search over a fixed encoder and declared piece grammars',
                      schema='zal/shift-search-request/2')
    return command


def add_search_parser(sub, *, help, schema):
    search = sub.add_parser('search', help=help)
    search.add_argument('request', type=Path, help=schema)
    search.add_argument('--out', type=Path, help='New output directory (required unless --plan)')
    search.add_argument('--plan', action='store_true',
                        help='Admit the request, enumerate the grammars and derive the case split; judge nothing')


def search_command(options, *, plan_path, search_path):
    if options.plan:
        need(options.out is None, 'search --plan judges nothing and writes nothing; give no --out')
        return plan_path(options.request), 0
    need(options.out is not None, 'search needs --out (or --plan)')
    result = search_path(options.request, out=options.out)
    return result, EXIT[result['status']]


def main(argv=None):
    options = parser().parse_args(argv)
    try:
        if options.command == 'instantiate':
            bindings = {}
            for raw in options.param:
                match = re.fullmatch(rf'({param_templates.PARAM})=({param_templates.B.INTEGER})', raw)
                need(match is not None, 'binding reads NAME=INTEGER: ' + raw)
                need(match[1] not in bindings, 'duplicate parameter binding: ' + match[1])
                bindings[match[1]] = int(match[2])
            card = cards.instantiate(loads(read_bytes(options.card).decode('utf-8')), bindings,
                                     base=options.card.parent, out=new_destination(options.out))
            result = {'status': 'instantiated', 'bindings': bindings, 'card': card,
                      'verification': 'not run', 'authority': 'none'}
            code = 0
        elif options.command == 'search':
            import shift_search
            result, code = search_command(options, plan_path=shift_search.plan_path,
                                          search_path=shift_search.search_path)
        else:
            need((options.card is None) != (options.candidates is None), 'give one family card or --candidates')
            result = (check_path if options.card else candidates)(options.card or options.candidates,
                                development=options.development, held_out=options.held_out,
                                budget_work=options.budget_work, machine_row_allowance=options.machine_row_allowance, out=options.out, witness_mode=options.witness_mode,
                                witness_seed=options.witness_seed, witnesses=options.witnesses,
                                **({'case_split': loads(read_bytes(options.cases).decode('utf-8'))}
                                   if options.cases is not None else {}))
            code = EXIT[result['status']]
        print(json.dumps(result)); return code
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2


if __name__ == '__main__': sys.exit(main())
