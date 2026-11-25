"""Generate finite tables from interpreted ZAL or source-checked ZAL exports.

Export examples are interpreter reference decisions, not a native Authority
receipt. An export needs its original model so completeness can be regenerated.
No caller-supplied row or answer list is an interpreted source.
"""
from pathlib import Path
import math

import behavior
import behavior2
import model_work
from finite_evidence import card, read_bytes, sha
from finite_resources import parser_policy
from workflow import checker_identity
from zal_notation import reasoning
from zal_notation.core import canonical, digest, keys, need

GENERATOR = 'zal.table-export/1'
# The factory export format has exactly these six artifacts. Admission hashes
# their bytes without running model checks or enumerating decisions.
EXPORT_FILES = ('project.zeno', 'v2/policy.json', 'tests/decision-examples.txt',
                'tests/zal-authority-examples.txt', 'tests/zal_correspondence.rs', 'zal-source-map.json')
# Imported exchange limits: the resulting table must fit the relation API.
MAX_CASES = reasoning.MAX_CASES
MAX_RELATION_ENTRIES = reasoning.MAX_RELATION_ENTRIES
_FILES = (Path(__file__), Path(__file__).with_name('finite_evidence.py'), Path(reasoning.__file__),
          Path(__file__).parent / 'zal_notation/core.py', Path(__file__).with_name('finite_resources.py'),
          Path(__file__).resolve().parents[2] / 'tools/trace_game/resource_policy.py')
_LOADED = {p.name: sha(read_bytes(p)) for p in _FILES}


def identity():
    need({p.name: sha(read_bytes(p)) for p in _FILES} == _LOADED,
         'table generator source changed; restart before checking')
    return digest({'generator': _LOADED, 'interpreter': checker_identity()})


def _table(inputs, answers, origin):
    outputs, indices, rows = [], {}, []
    for answer in answers:
        key = canonical(answer)
        if key not in indices:
            indices[key] = len(outputs)
            outputs.append(answer)
        rows.append([indices[key]])
    result = {'schema': 'zal.finite-table/1', 'id': 'generated', 'version': 1,
              'inputs': inputs, 'outputs': outputs, 'rows': rows,
              'origin': {**origin, 'generator': GENERATOR, 'checker_identity': identity(),
                         'domain_digest': digest(inputs), 'row_count': len(rows)}}
    reasoning.validate_table(result)
    return result


def decision_rows(model, *, maximum=None, work=None):
    """Interpret raw decisions without imposing an exchange table's size cap.

    A supplied row allowance is a positive caller cap. SP2 additionally uses its
    finite relation/exchange format cap; raw machine tools have no size ceiling.
    Each legacy row consumes one unit on work, when supplied. Admission,
    enumeration and interpretation use the separate model-work meter. No truncation.
    """
    need(maximum is None or type(maximum) is int and maximum > 0,
         'positive raw decision row allowance required')
    meter = model_work.meter()
    need(type(model) in (behavior.FiniteStateMachine, behavior2.FiniteStateMachine), 'owned finite state machine required')
    count = len(model.states) * len(model.events) * (2 ** len(model.facts))
    if isinstance(model, behavior2.FiniteStateMachine):
        count *= math.prod(v.high - v.low + 1 for v in (*model.variables, *model.inputs))
    need(maximum is None or count <= maximum, 'declared table exceeds finite relation domain allowance' if
         maximum is not None and
         maximum <= min(MAX_CASES, MAX_RELATION_ENTRIES) else 'machine exceeds raw decision row allowance')
    seen = 0
    if isinstance(model, behavior2.FiniteStateMachine):
        for state, values, event, context in model.inputs_domain(meter):
            if work is not None: work.charge()
            model_work.spend(meter)
            given = {'state': state, 'variables': values, 'event': event, 'context': context}
            with model_work.using(work=meter):
                decision = model.outcome(state, values, event, context)
                need(decision[0] != 'overlap', 'overlapping model has no unique decision table')
                if decision[0] == 'trap':
                    _, rule, variable, value = decision
                    outcome = {'fault': 'range-trap', 'rule': rule.id, 'variable': variable, 'value': value}
                else:
                    outcome = {k: v for k, v in model.decide(state, values, event, context).items() if k != 'rule'}
            seen += 1
            yield given, outcome
    else:
        for state, event, context in model.inputs():
            if work is not None: work.charge()
            model_work.spend(meter)
            seen += 1
            yield ({'state': state, 'event': event, 'context': context},
                   {k: v for k, v in model.decide(state, event, context).items() if k != 'rule'})
    need(seen == count, 'interpreter enumeration did not cover the declared domain')


@model_work.bounded
def generate(source, *, syntax='symbolic', model_source=None, _work=None):
    """Read once, interpret every declared input, and preserve explicit traps."""
    source = Path(source)
    need(not any(p.is_symlink() for p in (source, *source.parents)),
         'ordinary source file required: ' + str(source))
    source = source.absolute()
    if source.is_dir():
        need(model_source is not None,
             'exported authority examples require --model-source to regenerate their completeness; arbitrary contracts need the native Authority')
        return _export(source, Path(model_source), syntax, _work)
    need(model_source is None, '--model-source is only for an exported contract directory')
    source_limit = parser_policy(None).source_bytes
    overflow = (f'source exceeds exchange byte allowance ({source_limit} source bytes): {source}'
                if source_limit < behavior.MAX_SOURCE else None)
    raw = read_bytes(source, source_limit, overflow=overflow)
    source = source.absolute()
    model = behavior2.parse_any(raw.decode('ascii'), syntax)
    origin = {'source': {'kind': 'zal-model', 'path': str(source), 'syntax': syntax},
              'source_sha256': sha(raw), 'profile': model.data()['profile'],
              'scope': 'every declared input, including unreachable configurations; claims are not checked'}
    inputs, answers = [], []
    for given, outcome in decision_rows(model, maximum=min(MAX_CASES, MAX_RELATION_ENTRIES), work=_work):
        inputs.append(given); answers.append(outcome)
    result = _table(inputs, answers, origin)
    need(read_bytes(source, source_limit) == raw, 'source changed during table generation')
    return result


def _export(directory, source, syntax, work=None, *, read=read_bytes):
    from factory import lower
    source_limit = parser_policy(None).source_bytes
    raw = read(source, source_limit)
    source = source.absolute()
    model = behavior2.parse_any(raw.decode('ascii'), syntax)
    regenerated = lower(model)
    need(set(regenerated) == set(EXPORT_FILES), 'export format changed; update admission schema')
    # A sparse or edited table cannot claim to be the export of this model.
    sources = {'model': sha(raw)}
    for name, expected in regenerated.items():
        actual = read(directory / name)
        need(actual == expected.encode('ascii'), 'export differs from model regeneration: ' + name)
        sources[name] = sha(actual)
    inputs, answers = [], []
    for line in regenerated['tests/zal-authority-examples.txt'].splitlines():
        if work is not None: work.charge()
        given, outcome, deliveries = (part.strip() for part in line.split('|'))
        fields = outcome.split()
        need(deliveries == '-', 'exported deliveries unsupported in this profile')
        inputs.append([int(n) for n in given.split()])
        answers.append({'class': fields[0], 'reason': None if fields[1] == '-' else int(fields[1]),
                        'successor': [int(n) for n in fields[2:]], 'deliveries': []})
    need(len(inputs) <= min(MAX_CASES, MAX_RELATION_ENTRIES), 'export exceeds finite relation domain allowance')
    need(read(source, source_limit) == raw, 'source changed during table generation')
    return _table(inputs, answers, {'source': {'kind': 'zal-export', 'path': str(directory),
                   'model_source': str(source), 'syntax': syntax}, 'source_sha256': digest(sources),
                   'profile': model.data()['profile'],
                   'scope': 'every admitted ZAL export reference row; native Authority qualification not claimed'})


def require_provenance(table):
    reasoning.validate_table(table)
    origin = table.get('origin')
    if type(origin) is dict and origin.get('generator') == 'zal.problem-table/1':
        from problem_card import generate as problem_table
        from finite_program import BudgetStop
        source = origin.get('source')
        keys(source, {'kind', 'path'}, where='problem table source')
        need(source['kind'] == 'problem-card', 'unsupported problem table source')
        try:
            fresh = problem_table(source['path'], budget_work=origin.get('verification_work'))
        except model_work.Exhausted:
            raise
        except BudgetStop as error:
            raise ValueError('problem provenance replay budget exhausted') from error
        need(canonical(fresh) == canonical(table), 'problem table provenance mismatch')
        return
    need(type(origin) is dict and origin.get('generator') == GENERATOR, 'tool-made table provenance required')
    source = origin.get('source')
    keys(source, {'kind', 'path', 'syntax'}, {'model_source'}, 'table source')
    need(source['kind'] in {'zal-model', 'zal-export'}, 'unsupported table source kind')
    fresh = generate(source['path'], syntax=source['syntax'], model_source=source.get('model_source'))
    need(canonical(fresh) == canonical(table), 'table provenance mismatch: source, domain, generator or rows changed')


def evidence(table):
    origin = table['origin']
    problem = {'id': origin['source']['path'], 'version_sha256': origin['source_sha256'],
               'statement': {**origin['source'], 'sha256': origin['source_sha256']},
               'domains': {'inputs': len(table['inputs']), 'outputs': len(table['outputs'])},
               'assumptions': [origin['scope']], 'semantics_version': origin['checker_identity']}
    return card(problem=problem, candidate=table,
                evidence={'coverage': {'rows': len(table['rows']), 'domain_digest': origin['domain_digest']}})


def add_command(sub):
    command = sub.add_parser('table', help='Generate a finite relation table from interpreted ZAL')
    command.add_argument('source', type=Path)
    command.add_argument('--syntax', choices=['symbolic', 'english'], default='symbolic')
    command.add_argument('--model-source', type=Path)
    command.add_argument('--out', type=Path, required=True)
    model_work.add_argument(command, dest="command_model_budget_work")


def main(options):
    import json
    import sys
    from finite_evidence import write_json
    try:
        table = generate(options.source, syntax=options.syntax, model_source=options.model_source)
        write_json(options.out, table)
        print(json.dumps({'status': 'generated', 'table': str(options.out), 'evidence_card': evidence(table)}))
        return 0
    except (ValueError, OSError, UnicodeError) as error:
        print(json.dumps({'status': 'refused', 'authority': 'none', 'reason': str(error)}), file=sys.stderr)
        return 2
