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
import shift_family_card as cards
import shift_witness
import shift_verdict as kernel
from finite_evidence import read_bytes, sha
from zal_notation.core import canonical, keys, loads, name, need

VALUES = 'zal/shift-family-values/1'
RESULT = 'zal/shift-family-result/1'
CANDIDATES = 'zal/shift-family-candidates/1'
EXIT = {'Found': 0, 'Refuted': 1, 'Unknown': 2}
VALUE_ROLES = ('development', 'held_out')


new_destination = kernel.new_destination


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


def value_set(path, source, read=read_bytes):
    raw = read(path)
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


def read_value_snapshots(files, source, read=read_bytes):
    snapshots, by_path = {}, {}
    for role, path in files.items():
        resolved = Path(path).resolve()
        if resolved not in by_path:
            by_path[resolved] = value_set(path, source, read)
        snapshots[role] = by_path[resolved]
    return snapshots


def stage_values(out, snapshots):
    (out / 'values').mkdir()
    files = {}
    for role, snapshot in snapshots.items():
        files[role] = out / 'values' / (role + '.json')
        files[role].write_bytes(snapshot.raw)
    return files


def check_probe_identity(result, path, family_sha, snapshots):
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


def checked_family(probe, observe, path, family_sha, *, development, held_out, snapshots, disagreements, **options):
    options = dict(options, development=development, held_out=held_out)
    native = probe(path, **options)
    check_probe_identity(native, path, family_sha, snapshots)
    if observe is None:
        return native
    try:
        observed = observe(path, observed=deepcopy(native), **options)
    except (ValueError, OSError, TypeError, KeyError, IndexError, RuntimeError) as error:
        disagreements.append(dict(card=str(path), reason='probe observation failed: ' + str(error)))
        return native
    if observed != native:
        try:
            check_probe_identity(observed, path, family_sha, snapshots)
        except ValueError as error:
            disagreements.append(dict(card=str(path), reason=str(error)))
            return native
        disagreements.append(dict(card=str(path), reason='probe observation differs from native result'))
    return deepcopy(observed)


def write_proposal(out, diagnostics):
    try:
        text = cards.exchange_text(diagnostics)
    except ValueError as error:
        text = cards.exchange_text(dict(schema=diagnostics['schema'], status='diagnostics-withheld', reason=str(error)))
    (out / 'proposal.json').write_text(text, encoding='utf-8')


def bind_case_split(case_split, bindings):
    """A family case split may name the family parameters; they are substituted like the encoder's."""
    need(type(case_split) is dict and type(case_split.get('program')) is dict, 'case split needs a program')
    return {**deepcopy(case_split), 'program': cards.bind_program(case_split['program'], bindings)}


checked_scope = kernel.checked_scope
check_path = kernel.family_path
candidates = kernel.family_candidates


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
                                cases_path=options.cases)
            code = EXIT[result['status']]
        print(json.dumps(result)); return code
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'refused', 'reason': str(error), 'authority': 'none'}), file=sys.stderr)
        return 2


if __name__ == '__main__': sys.exit(main())
