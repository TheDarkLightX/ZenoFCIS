"""Opt-in per-case provenance for the shift judge (witness mode `cases`); only shift_check decides obligations.

Question answered: when the caller splits the source inputs into a finite set of cases by an expression over x,
how many inputs of each case fail each obligation, which input fails first, and how much verification work did
each case cost?

The judge enumerates every input in every mode. This mode keeps, for one run:
- the exact count of distinct failing inputs per case and obligation, and the first failing input of each (in the
  judge's input order), from the failures the judge itself established (record());
- the verification work of each case: the work the judge's own meter charged while it checked the inputs of that
  case, read from the meter at each visited input (visit()), never charged by this module; the work spent before
  the first input (endpoint interpretation) is reported as `shared_work`, so `shared_work` plus every case's work
  is the verification `work` of the run;
- a digest of the decoder's outputs on the inputs of each case, so that two decoders that agree on a case can be
  recognised without listing their outputs.

Optional output fields (2.8, round 2). A split may declare `fields`: output paths of the decoded answer, none a
prefix of another. Then each case also reports, from the judge's own rows:
- for each declared field, the distinct failing inputs at which the decoded answer differs from the source answer at
  or below that field, with the first witness, and a digest of the decoded values at that field;
- `outside`: the inputs at which the decoded answer differs from the source answer at no declared field;
- `unattributed`: the inputs at which the decoder faulted without a decoded value, so no field can be named;
- `source_answers_not_one`: the inputs of the case whose source answer set does not have exactly one answer.
A difference is located only against a single source answer, so inputs with no or several source answers are counted
and never attributed. With C1 required, the inputs with a difference or an unattributed fault are exactly the
judge's C1 and decoder failures of the case; the report checks this before it is returned.

Output bound: one entry per declared case and applicable obligation, each with one count and at most one witness,
plus, with fields, one entry per declared field and two more (outside, unattributed) per case; plus one notice. The
report is refused by name (ReportRefusal) rather than truncated when the whole result exceeds the 2,000,000-byte
exchange bound (zal_notation.core.MAX_BYTES).

The case expression is evaluated after verification, on a reporting meter whose allowance is the caller's own
--budget-work figure; the verification meter is never charged. A case expression that faults, or returns a value
outside the declared case set, withholds the report by name; the verdict is unchanged.
"""
import hashlib
import json

import finite_program as program
from shift_fibres import ReportRefusal
from shift_witness import FAILURE_OBLIGATIONS
from zal_notation.core import MAX_BYTES, canonical, digest, keys, loads, name, need

PROFILE = 'zal/shift-case-split/1'
REPORT = 'zal/shift-case-report/1'


def admit(split):
    """Admit a case split: a finite expression over x, a nonempty finite set of distinct case values, a bound."""
    need(type(split) is dict, 'case split must be an object')
    split = loads(canonical(split))
    keys(split, {'schema', 'cases', 'program', 'semantic_bound'}, {'id', 'fields'}, where='case split')
    need(split['schema'] == PROFILE, 'unsupported case split schema')
    if 'id' in split:
        name(split['id'], 'case split identity')
    cases = split['cases']
    need(type(cases) is list and bool(cases), 'case split needs a nonempty list of cases')
    for value in cases:
        need((type(value) is str and bool(value)) or type(value) is int,
             'each case is a nonempty string or an integer')
    need(len({canonical(c) for c in cases}) == len(cases), 'duplicate case value')
    if 'fields' in split:
        admit_fields(split['fields'])
    compiled = program.compile_program(split['program'], {'x'})
    steps = program.bound(split['semantic_bound'])
    return split, compiled, steps


def admit_fields(fields):
    """Declared output fields: nonempty paths of nonempty strings, distinct, none a prefix of another."""
    need(type(fields) is list and bool(fields), 'case split fields must be a nonempty list of paths')
    for path in fields:
        need(type(path) is list and bool(path) and all(type(p) is str and bool(p) for p in path),
             'each case split field is a nonempty list of nonempty strings')
    for i, a in enumerate(fields):
        for j, b in enumerate(fields):
            need(i == j or a[:len(b)] != b, 'case split fields must not contain one another: ' + canonical(b) +
                 ' is a prefix of ' + canonical(a))
    return fields


# The decoded answer has no value at a path the source answer has: it is reported with this marker.
ABSENT = {'absent': True}


def at(value, path):
    for key in path:
        if type(value) is not dict or key not in value:
            return ABSENT
        value = value[key]
    return value


def differing_paths(source, decoded, meter, path=()):
    """The paths of the source answer at which the decoded answer differs, one meter slot per visited value.

    Empty exactly when both have the same canonical form: records are compared key by key (an extra or missing key
    is a difference at that record or at that key) and every other value by its canonical form."""
    meter.charge()
    if type(source) is dict:
        if type(decoded) is not dict:
            return [path]
        out = [path] if set(decoded) - set(source) else []
        for key in sorted(source):
            if key not in decoded:
                out.append(path + (key,))
            else:
                out.extend(differing_paths(source[key], decoded[key], meter, path + (key,)))
        return out
    return [] if canonical(source) == canonical(decoded) else [path]


def owner(path, fields):
    """The declared field at or above `path`, or None: the difference lies outside every declared field."""
    return next((i for i, field in enumerate(fields) if tuple(field) == tuple(path[:len(field)])), None)


def streamed_digest(items):
    """SHA-256 of canonical(items), hashed one element at a time.

    canonical(list) is '[' + ','.join(canonical(element)) + ']' (sorted keys, compact separators), so this is the
    same digest wherever canonical(items) exists. The exchange bound applies to the exchanged result (bounded()),
    never to this private digest input, whose size grows with the number of inputs."""
    state = hashlib.sha256(b'[')
    for index, item in enumerate(items):
        if index:
            state.update(b',')
        state.update(canonical(item).encode('utf-8'))
    state.update(b']')
    return state.hexdigest()


def unavailable(reason):
    return {'schema': REPORT, 'completed': False, 'reason': reason}


class Cases:
    """Exclusive invocation scratch. record() receives only failures the judge established."""
    def __init__(self, configuration):
        self.configuration = configuration
        self.split, self.program, self.steps = admit(configuration['case_split'])
        self.counts = {}                           # obligation -> distinct failing inputs (as first-k counts)
        self.last_input = {}
        self.failures = []                         # (position, obligation, witness): one per input and obligation
        self.marks = []                            # verification meter reading after each input's row charge
        self.meter = None
        self.work = 0

    def bind(self, meter):
        """The judge's verification meter. It is read here, never charged."""
        self.meter = meter

    def visit(self):
        self.marks.append(self.meter.used)
        self.work += len(FAILURE_OBLIGATIONS)

    def record(self, obligation, position, witness):
        if self.last_input.get(obligation) == position:
            return
        self.last_input[obligation] = position
        self.counts[obligation] = self.counts.get(obligation, 0) + 1
        self.failures.append((position, obligation, witness))

    def finish(self, completed):
        """First mode's witnesses: the first failing input of each obligation, in the order they first failed."""
        self.work += len(FAILURE_OBLIGATIONS)
        first = {}
        for _, obligation, witness in self.failures:
            first.setdefault(obligation, witness)
        return list(first.values())

    def report(self, *, rows, completed, applicable, decoder_declared, total_work, budget_work):
        """Per-case counts, first witnesses, work and decoded digest. Reporting charges go to their own meter."""
        meter = program.Work(budget_work)
        start = meter.used
        labels = [canonical(c) for c in self.split['cases']]
        cache = {}

        def case_of(position):
            if position not in cache:
                x = rows[position - 1]['input']
                try:
                    value, _ = program.evaluate(self.program, {'x': x}, self.steps, meter)
                except program.Fault as error:
                    raise _Withheld({'reason': 'case-expression-fault', 'input': x, 'fault': str(error)})
                if canonical(value) not in labels:
                    raise _Withheld({'reason': 'case-outside-declared-set', 'input': x, 'value': value})
                cache[position] = labels.index(canonical(value))
            return cache[position]

        obligations = sorted(applicable)
        try:
            entries = [{o: {'count': 0, 'first': None} for o in obligations} for _ in labels]
            failing = [set() for _ in labels]
            for position, obligation, witness in self.failures:
                k = case_of(position)
                entry = entries[k][obligation]
                entry['count'] += 1
                if entry['first'] is None:
                    entry['first'] = witness
                failing[k].add(position)
            if not completed:
                # A partial run establishes failures, never their full count or a case's whole work.
                cases = [{'case': self.split['cases'][k], 'inputs': None, 'failing_inputs': None, 'work': None,
                          'decoded_sha256': None,
                          'failures': {o: {'count': None, 'first': entries[k][o]['first']} for o in obligations}}
                         for k in range(len(labels))]
                return {'schema': REPORT, 'completed': False, 'reason': 'verification-incomplete',
                        'cases': cases, 'shared_work': None}
            inputs = [0] * len(labels)
            work = [0] * len(labels)
            decoded = [[] for _ in labels]
            ends = self.marks[1:] + [total_work + 1]
            for position in range(1, len(rows) + 1):
                k = case_of(position)
                inputs[k] += 1
                work[k] += ends[position - 1] - self.marks[position - 1]
                meter.charge()                         # one slot per input: its decoded outputs enter the digest
                row = rows[position - 1]
                outputs = []
                for decoding in row['decodings']:
                    meter.charge()                     # one slot per decoding
                    outputs.append([decoding['target_answer'],
                                    {'fault': decoding['fault']} if 'fault' in decoding else decoding['decoded']])
                decoded[k].append([row['input'], row.get('encoder_fault'), outputs])
            shared = (self.marks[0] - 1) if self.marks else total_work
            need(shared + sum(work) == total_work, 'case work does not add up to the verification work')
            cases = [{'case': self.split['cases'][k], 'inputs': inputs[k], 'failing_inputs': len(failing[k]),
                      'work': work[k], 'decoded_sha256': streamed_digest(decoded[k]) if decoder_declared else None,
                      'failures': entries[k]} for k in range(len(labels))]
            if 'fields' in self.split:
                for k, entry in enumerate(self.fields(rows, case_of, meter, applicable)):
                    cases[k]['fields'] = entry
            return {'schema': REPORT, 'completed': True, 'cases': cases, 'shared_work': shared}
        except _Withheld as notice:
            return {'schema': REPORT, 'completed': False, **notice.args[0]}
        except program.BudgetStop:
            return unavailable('reporting-allowance-exhausted')
        finally:
            self.work += meter.used - start


def _fields(self, rows, case_of, meter, applicable):
    """Per case and declared field: failing inputs whose decoded answer differs there, from the judge's rows."""
    fields = self.split['fields']
    texts = [canonical(f) for f in fields]
    entries = [{'source_answers_not_one': 0,
                'differs': {t: {'count': 0, 'first': None} for t in texts},
                'outside': {'count': 0, 'first': None}, 'unattributed': {'count': 0, 'first': None},
                'decoded_sha256': {}} for _ in self.split['cases']]
    values = [{t: [] for t in texts} for _ in self.split['cases']]
    located = [set() for _ in self.split['cases']]
    single = set()
    for position in range(1, len(rows) + 1):
        k = case_of(position)
        row = rows[position - 1]
        answers = row['source_answers']
        if len(answers) == 1:
            single.add(position)
        else:
            entries[k]['source_answers_not_one'] += 1
        hits = {}
        previous = None
        outputs = {t: [] for t in texts}
        for decoding in row['decodings']:
            meter.charge()                             # one slot per decoding and field digest
            z = decoding['target_answer']
            if 'decoded' in decoding:
                for t, field in zip(texts, fields):
                    outputs[t].append([z, at(decoding['decoded'], field)])
                if len(answers) == 1:
                    for path in differing_paths(answers[0], decoding['decoded'], meter):
                        index = owner(path, fields)
                        hits.setdefault(texts[index] if index is not None else None, {
                            'input': row['input'], 'target_answer': z, 'path': list(path),
                            'source': at(answers[0], path), 'decoded': at(decoding['decoded'], path)})
            elif not (previous is not None and 'decoded' in previous and previous['target_answer'] == z):
                # A fault with no decoded value hides every field; one after a decoded value of the same target
                # answer is the source-universe fault of that value, already located above.
                for t in texts:
                    outputs[t].append([z, {'fault': decoding['fault']}])
                if len(answers) == 1:
                    hits.setdefault('unattributed', {'input': row['input'], 'target_answer': z,
                                                     'fault': decoding['fault']})
            previous = decoding
        for t in texts:
            values[k][t].append([row['input'], row.get('encoder_fault'), outputs[t]])
        for key, witness in hits.items():
            target = (entries[k]['differs'][key] if key in entries[k]['differs'] else
                      entries[k]['unattributed'] if key == 'unattributed' else entries[k]['outside'])
            target['count'] += 1
            if target['first'] is None:
                target['first'] = witness
        if hits:
            located[k].add(position)
    if 'C1' in applicable:
        judged = [set() for _ in self.split['cases']]
        for position, obligation, _ in self.failures:
            if obligation in {'C1', 'decoder'} and position in single:
                judged[case_of(position)].add(position)
        need(judged == located, "field report disagrees with the judge's C1 and decoder failures")
    for k in range(len(entries)):
        entries[k]['decoded_sha256'] = {t: streamed_digest(values[k][t]) for t in texts}
    return entries


Cases.fields = _fields


class _Withheld(Exception):
    """A named notice that replaces the report; never a verdict."""


def output(report, cases, applicable):
    """The stated output bound (declared cases x applicable obligations, one count and at most one witness each;
    with declared fields, one more entry per field plus outside and unattributed, per case) and the measured size of
    this report."""
    listed = report.get('cases') or []
    declared = next((entry['fields'] for entry in listed if 'fields' in entry), None)
    extra = len(declared['differs']) + 2 if declared else 0

    def field_entries(entry):
        f = entry.get('fields')
        return [] if f is None else [*f['differs'].values(), f['outside'], f['unattributed']]
    return {'entry_bound': cases * (len(applicable) + extra),
            'entries': sum(len(entry['failures']) + len(field_entries(entry)) for entry in listed),
            'witnesses': sum(1 for entry in listed for o in [*entry['failures'].values(), *field_entries(entry)]
                             if o['first'] is not None),
            'canonical_bytes': len(json.dumps(report, ensure_ascii=False, sort_keys=True,
                                              separators=(',', ':')).encode('utf-8')),
            'exchange_byte_bound': MAX_BYTES}


def bounded(result):
    """Refuse instead of truncating when the whole result cannot be exchanged."""
    try:
        encoded = canonical(result)
    except ValueError as error:
        raise ReportRefusal('cases report exceeds MAX_BYTES or JSON structure allowance: ' + str(error)) from error
    if len(encoded.encode('utf-8')) > MAX_BYTES:
        raise ReportRefusal('cases report exceeds MAX_BYTES')
    return result
