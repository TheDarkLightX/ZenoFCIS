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

Output bound: one entry per declared case and applicable obligation, each with one count and at most one witness;
plus one notice. The report is refused by name (ReportRefusal) rather than truncated when the whole result exceeds
the 2,000,000-byte exchange bound (zal_notation.core.MAX_BYTES).

The case expression is evaluated after verification, on a reporting meter whose allowance is the caller's own
--budget-work figure; the verification meter is never charged. A case expression that faults, or returns a value
outside the declared case set, withholds the report by name; the verdict is unchanged.
"""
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
    keys(split, {'schema', 'cases', 'program', 'semantic_bound'}, {'id'}, where='case split')
    need(split['schema'] == PROFILE, 'unsupported case split schema')
    if 'id' in split:
        name(split['id'], 'case split identity')
    cases = split['cases']
    need(type(cases) is list and bool(cases), 'case split needs a nonempty list of cases')
    for value in cases:
        need((type(value) is str and bool(value)) or type(value) is int,
             'each case is a nonempty string or an integer')
    need(len({canonical(c) for c in cases}) == len(cases), 'duplicate case value')
    compiled = program.compile_program(split['program'], {'x'})
    steps = program.bound(split['semantic_bound'])
    return split, compiled, steps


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
                      'work': work[k], 'decoded_sha256': digest(decoded[k]) if decoder_declared else None,
                      'failures': entries[k]} for k in range(len(labels))]
            return {'schema': REPORT, 'completed': True, 'cases': cases, 'shared_work': shared}
        except _Withheld as notice:
            return {'schema': REPORT, 'completed': False, **notice.args[0]}
        except program.BudgetStop:
            return unavailable('reporting-allowance-exhausted')
        finally:
            self.work += meter.used - start


class _Withheld(Exception):
    """A named notice that replaces the report; never a verdict."""


def output(report, cases, applicable):
    """The stated output bound (declared cases x applicable obligations, one count and at most one witness each)
    and the measured size of this report."""
    listed = report.get('cases') or []
    return {'entry_bound': cases * len(applicable),
            'entries': sum(len(entry['failures']) for entry in listed),
            'witnesses': sum(1 for entry in listed for o in entry['failures'].values() if o['first'] is not None),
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
