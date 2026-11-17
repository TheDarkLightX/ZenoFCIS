"""Offline family checks on machine templates; the existing shift judge decides.

Value sets and per-instance work allowance are mandatory caller inputs. No
unlisted binding, optimality, deployment or acceptance authority is claimed.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import sys

import param_templates
import shift_check as judge
import shift_family_card as cards
import shift_witness
from finite_evidence import read_bytes, sha
from zal_notation.core import canonical, keys, loads, name, need

VALUES = 'zal/shift-family-values/1'
RESULT = 'zal/shift-family-result/1'
EXIT = {'Found': 0, 'Refuted': 1, 'Unknown': 2}


def new_destination(path):
    path = Path(path).absolute()
    need(not any(p.is_symlink() for p in (path, *path.parents)), 'family output path contains symbolic link')
    need(not path.exists(), 'family output directory must be new: ' + str(path))
    return path


def value_set(path, source):
    raw = read_bytes(path); value = loads(raw.decode('utf-8'))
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
    return value, raw


def preflight(path, development, held_out, budget_work, out, witness_mode, witness_seed, witnesses):
    need(type(budget_work) is int and budget_work > 0, 'positive caller budget-work per instance required')
    # Validate the existing witness policy without choosing a new family default.
    mode, count = shift_witness.resolve(witness_mode, witnesses)
    shift_witness.policy(mode, witness_seed, count)
    path = Path(path)
    raw = read_bytes(path)
    document, source = cards.admit(loads(raw.decode('utf-8')), path.parent)
    sets = {}; snapshots = [(path, raw)]
    for role, file in (('development', development), ('held_out', held_out)):
        value, data = value_set(file, source)
        sets[role] = {**value, 'path': str(Path(file).absolute()), 'sha256': sha(data)}
        snapshots.append((Path(file), data))
    dev = {canonical(b) for b in sets['development']['values']}
    held = {canonical(b) for b in sets['held_out']['values']}
    need(not dev & held, 'development and held-out parameter bindings overlap')
    # Admission before output: unknown parameters/grammar never leave a partial
    # family claiming to have checked an ill-formed proposal.
    cards.instance_files(document, dict(source.parameters), base=path.parent)
    return document, source, sets, snapshots, new_destination(out)


def checked_scope(parameters, records):
    names = [key for key, _ in parameters]
    tuples = sorted(tuple(record['bindings'][key] for key in names) for record in records)
    if len(names) == 1:
        return 'finite checked at ' + names[0] + ' in {' + ', '.join(str(t[0]) for t in tuples) + '}'
    return 'finite checked at (' + ', '.join(names) + ') in {' + ', '.join(str(t) for t in tuples) + '}'


def run_instance(document, bindings, *, base, out, budget_work, witness_mode, witness_seed, witnesses):
    cards.instantiate(document, bindings, base=base, out=out)
    try:
        result = judge.check_path(out/'card.json', budget_work=budget_work,
                                  witness_mode=witness_mode, witness_seed=witness_seed, witnesses=witnesses)
    except ValueError as error:
        # A refused endpoint supplies neither a semantic counterexample nor a
        # work count. Never fabricate either or silently replace its statement.
        refusal = {'status': 'refused', 'reason': str(error), 'authority': 'none'}
        (out/'refusal.json').write_text(cards.exchange_text(refusal), encoding='utf-8')
        return {'bindings': deepcopy(bindings), 'verdict': 'Unknown', 'refusal': str(error),
                'obligations': None, 'checked_parts': None, 'coverage': None, 'work': None,
                'witnesses': [], 'unresolved_obligations': ['judge-refusal']}
    evidence = result['evidence_card']
    # Keep the judge's complete ordinary result/evidence as separate artifacts,
    # unchanged. The family packet summarizes only what that judge reported.
    for file, value in (('result.json', result), ('evidence.json', evidence)):
        (out/file).write_text(cards.exchange_text(value), encoding='utf-8')
    return {'bindings': deepcopy(bindings), 'verdict': result['status'],
            'obligations': deepcopy(evidence['shift_obligations']),
            'checked_parts': deepcopy(result['checked_parts']),
            'coverage': deepcopy(evidence['evidence']['coverage']),
            'work': evidence['evidence']['coverage']['work'],
            'witnesses': deepcopy(evidence['evidence']['witnesses']),
            'unresolved_obligations': deepcopy(evidence['result']['unresolved_obligations'])}


def check_path(path, *, development, held_out, budget_work, out,
               witness_mode=None, witness_seed=None, witnesses=None):
    document, source, sets, snapshots, out = preflight(path, development, held_out, budget_work, out,
                                                     witness_mode, witness_seed, witnesses)
    out.mkdir(parents=True)
    phases = {'development': [], 'held_out': []}
    for role, directory in (('development', 'development'), ('held_out', 'held-out')):
        for index, bindings in enumerate(sets[role]['values']):
            relative = Path(directory)/str(index)
            record = run_instance(document, bindings, base=Path(path).parent, out=out/relative,
                                  budget_work=budget_work, witness_mode=witness_mode,
                                  witness_seed=witness_seed, witnesses=witnesses)
            record['artifacts'] = str(relative)
            phases[role].append(record)
    records = phases['development'] + phases['held_out']
    refuted = [r for r in records if r['verdict'] == 'Refuted']
    unknown = [r['bindings'] for r in records if r['verdict'] == 'Unknown']
    status = 'Refuted' if refuted else 'Unknown' if unknown else 'Found'
    result = {'schema': RESULT, 'status': status, 'authority': 'none',
              'family': {'path': str(Path(path).absolute()), 'sha256': sha(snapshots[0][1])},
              'parameters': [key for key, _ in source.parameters], 'value_sets': sets,
              'budget_work_per_instance': budget_work,
              'witness_options': {'mode': witness_mode, 'seed': witness_seed, 'witnesses': witnesses},
              **phases, 'unknown_values': unknown,
              'refutations': [{'bindings': deepcopy(record['bindings']), 'witness': deepcopy(witness)}
                              for record in refuted for witness in record['witnesses']],
              'scope': checked_scope(source.parameters, records) if status == 'Found' else
                       'declared bindings only; no positive family claim; no claim for other values'}
    need(all(read_bytes(file) == raw for file, raw in snapshots), 'family or frozen value set changed during checking')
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
    check.add_argument('card', type=Path)
    check.add_argument('--development', type=Path, required=True)
    check.add_argument('--held-out', type=Path, required=True)
    check.add_argument('--budget-work', type=int, required=True, help='Positive verification allowance for EACH instance')
    check.add_argument('--out', type=Path, required=True)
    check.add_argument('--witness-mode', choices=shift_witness.MODES)
    check.add_argument('--witness-seed', type=int)
    check.add_argument('--witnesses', type=int)
    return command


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
        else:
            result = check_path(options.card, development=options.development, held_out=options.held_out,
                                budget_work=options.budget_work, out=options.out, witness_mode=options.witness_mode,
                                witness_seed=options.witness_seed, witnesses=options.witnesses)
            code = EXIT[result['status']]
        print(json.dumps(result)); return code
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2


if __name__ == '__main__': sys.exit(main())
