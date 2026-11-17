"""Opt-in repair report for the shift judge; only shift_check decides obligations.

Question answered: holding this encoder and decoder fixed, how close is the shift to one that passes, and what
exactly would have to change?

A fibre is the set of source inputs the encoder sends to one target instance. For each fibre the report considers
every answer set the target could give there that can matter: each single target answer, and the empty set. A larger
set never passes an input that one of its members fails, so these options decide the minimum. An input passes an
option when it would meet every required obligation and decode without fault under it, by the judge's own rules:

- a single answer z: the decoder (if declared) returns a source answer without fault, and with C1 required that
  answer is acceptable for the input;
- the empty set: nonvacuity is not required, and C2 is not required or the input has no source answer.

The best option of a fibre passes the most of its inputs; on a tie the current target answer is kept, then the
earliest answer in the target's answer order, then the empty set. Inputs that fail the best option of their fibre
are exceptions. Their number is a joint minimum: no assignment of target answers leaves fewer failing inputs. A
single exception may well pass under another answer (its `passes_with`), at the price of other inputs of its fibre.
Inputs the encoder cannot place are counted as exceptions too; the decoder is run for one of them only when it is
among the listed exceptions.

The report is built after the judge has finished, from the judge's own per-input record and from further decoder
runs. Every reporting charge goes to a reporting meter whose allowance is the caller's own --budget-work figure;
the verification meter is never touched. When verification is incomplete, the reporting allowance runs out, or
the report is too large to exchange, the report is replaced by a named notice. Before anything is reported, the
module's reading of the current target must reproduce exactly the set of inputs the judge failed; otherwise the
report is withheld by name.

What the caller receives is settled by one rule, `exchangeable` below: the richest result that can be exchanged
(the report; else its notice; else first mode's own result of the same run). So the caller gets first mode's
status whenever first mode's result can be exchanged at all.
"""
import json

import finite_program as program
from shift_witness import FAILURE_OBLIGATIONS
from zal_notation.core import MAX_BYTES, canonical

SCOPE = ('encoder and decoder held fixed; each target instance may answer with one answer or with none; '
         'finite checked on the declared domain')


class Repair:
    """Exclusive invocation scratch. record() receives only failures the judge established."""
    def __init__(self, configuration):
        self.configuration = configuration
        self.counts = {}
        self.last_input = {}
        self.failing = set()
        self.slots = 0                             # bookkeeping: one slot per visited input and obligation
        self.work = 0                              # every reporting charge of this call, set by report()

    def visit(self):
        self.slots += len(FAILURE_OBLIGATIONS)

    def record(self, obligation, position, witness):
        # The judge calls this after appending the input's row, so the row index is position - 1.
        self.failing.add(position - 1)
        if self.last_input.get(obligation) == position:
            return
        self.last_input[obligation] = position
        self.counts[obligation] = self.counts.get(obligation, 0) + 1

    def report(self, *, rows, source, target, decoder, interface, steps, required, completed, meter, status):
        """meter carries every reporting charge of this call and is never the verification meter.

        Its limit is the caller's own allowance: the whole of it for one card, what the list's shared reporting
        allowance still holds for a listed candidate. The bookkeeping slots are charged to it first, so the
        reporting work of a call can never exceed that limit.
        """
        if completed and status == 'Found':
            # The completed judge already established zero failing inputs. No
            # alternative target answers need evaluation to attain minimum zero.
            # This notice makes no uncomputed single-fibre comparison.
            return {'completed': True, 'reason': 'nothing-to-repair', 'scope': SCOPE,
                    'inputs': {'failing': 0, 'exceptions': 0, 'unencodable': 0},
                    'target_changes': {'count': 0, 'complete': True, 'listed': []},
                    'exceptions': {'count': 0, 'complete': True, 'listed_through': None,
                                   'last': None, 'listed': []},
                    'work': {'option_slots': 0, 'fibre_slots': 0, 'decodings': 0,
                             'decoder_work': 0, 'limit': meter.limit}}
        self.slots += len(FAILURE_OBLIGATIONS)
        start = meter.used
        try:
            for _ in range(self.slots):
                meter.charge()
            if not completed:
                # A table that stops early cannot say which inputs share a fibre.
                return {'completed': False, 'reason': 'verification-incomplete'}
            return self._tabulate(rows, source, target, decoder, interface, steps, required, meter)
        except program.BudgetStop:
            return {'completed': False,
                    'reason': 'reporting-allowance-exhausted' if completed else 'verification-incomplete'}
        finally:
            self.work = meter.used - start

    def _tabulate(self, rows, source, target, decoder, interface, steps, required, meter):
        universe = target.universe
        empty = len(universe)                      # option index of the empty answer set
        options = empty + 1
        index = {z: i for i, z in enumerate(universe)}
        targets = dict(zip(target.inputs, target.answers))
        reads_input = interface == "g: D x Y' -> Y"
        cache, decodings = {}, 0

        def decode(x, z_text):
            nonlocal decodings
            if not reads_input and z_text in cache:
                return cache[z_text]
            decodings += 1
            try:
                decoded, _ = program.evaluate(decoder, {'z': json.loads(z_text), **({'x': x} if reads_input else {})},
                                              steps, meter)
                value = canonical(decoded)
                if value not in source.universe:
                    value = None                   # the judge fails 'decoder' on an answer outside the source universe
            except program.Fault:
                value = None
            if not reads_input:
                cache[z_text] = value
            return value

        def single(x, p, z_text):
            if decoder is None:
                return True
            value = decode(x, z_text)
            return value is not None and ('C1' not in required or value in p)

        fibres, vectors, whole, unencodable = {}, [], [0] * options, []
        option_slots, before = 0, meter.used

        def tabulate(x, p):
            nonlocal option_slots
            for _ in range(options):
                meter.charge()
            option_slots += options
            vector = [single(x, p, z) for z in universe]
            vector.append('nonvacuity' not in required and not ('C2' in required and p))
            return vector

        for position, (row, p) in enumerate(zip(rows, source.answers)):
            placed = 'encoder_fault' not in row and 'encoded' in row
            # An input the encoder cannot place fails under every target. Nothing is decoded for it here; if it
            # is among the listed exceptions, its options are tabulated then.
            vector = tabulate(row['input'], p) if placed else None
            vectors.append(vector)
            if not placed:
                fails_now = True
                unencodable.append(position)
            else:
                for option, passed in enumerate(vector):
                    whole[option] += passed
                key = canonical(row['encoded'])
                q = targets[key]
                fails_now = (not q and ('nonvacuity' in required or ('C2' in required and bool(p)))) \
                    or (decoder is not None and any(not vector[index[z]] for z in q))
                fibre = fibres.setdefault(key, {'encoded': row['encoded'], 'q': q, 'members': [], 'cover': [0] * options})
                fibre['members'].append(position)
                for option, passed in enumerate(vector):
                    fibre['cover'][option] += passed
            if fails_now != (position in self.failing):
                return {'completed': False, 'reason': 'tabulation-disagrees-with-judge'}

        def answers(option):
            return [] if option == empty else [json.loads(universe[option])]

        changes, exceptions, best_of, conflicting, failing_fibres = [], list(unencodable), {}, 0, 0
        for key, fibre in fibres.items():
            meter.charge()
            members, cover, q = fibre['members'], fibre['cover'], fibre['q']
            failing = sum(position in self.failing for position in members)
            current = empty if not q else index[q[0]] if len(q) == 1 else None
            if not failing:
                continue                           # the current target answers pass every input of this fibre
            failing_fibres += 1
            most = max(cover)
            best = current if current is not None and cover[current] == most else cover.index(most)
            left = [position for position in members if not vectors[position][best]]
            for position in left:
                best_of[position] = best
            exceptions.extend(left)
            conflicting += bool(left)
            if best != current:
                changes.append({'encoded': fibre['encoded'], 'first_input': rows[members[0]]['input'],
                                'size': len(members), 'failing': failing, 'exceptions': len(left),
                                'current': [json.loads(z) for z in q], 'best': answers(best)})
        meter.charge()                             # the single-fibre baseline below
        fibre_slots = len(fibres) + 1
        exceptions.sort()
        limit = self.configuration['witnesses']
        listed = []
        for position in exceptions[:limit]:
            row = rows[position]
            vector = vectors[position] or tabulate(row['input'], source.answers[position])
            passes_with = [answers(option) for option in range(options) if vector[option]]
            if position not in best_of:
                listed.append({'input': row['input'], 'encoder_fault': row.get('encoder_fault'), 'passes_with': passes_with})
            else:
                listed.append({'input': row['input'], 'encoded': row['encoded'], 'best': answers(best_of[position]),
                               'passes_with': passes_with})
        complete = len(exceptions) <= limit
        return {
            'completed': True, 'scope': SCOPE,
            'fibres': {'total': len(fibres), 'failing': failing_fibres, 'conflicting': conflicting,
                       'changed': len(changes)},
            'inputs': {'failing': len(self.failing), 'exceptions': len(exceptions), 'unencodable': len(unencodable),
                       # What a constant encoder would leave: the fewest failing inputs if every placed input shared
                       # one fibre, with the unplaced inputs counted as exceptions, as `exceptions` counts them.
                       'single_fibre_exceptions': len(rows) - max(whole)},
            'target_changes': {'count': len(changes), 'complete': len(changes) <= limit, 'listed': changes[:limit]},
            'exceptions': {'count': len(exceptions), 'complete': complete,
                           # Every exception at or before this input in source order is listed.
                           'listed_through': None if complete else listed[-1]['input'],
                           # No input after this one in source order is an exception.
                           'last': rows[exceptions[-1]]['input'] if exceptions else None, 'listed': listed},
            'work': {'option_slots': option_slots, 'fibre_slots': fibre_slots, 'decodings': decodings,
                     'decoder_work': meter.used - before - option_slots - fibre_slots, 'limit': meter.limit}}


OVERSIZE = 'report-exceeds-exchange-bound'
LIST_OVERSIZE = 'list-exceeds-exchange-bound'
# The framing of each file the shift-check CLI emits: the canonical body, then one newline, so that the file is a text
# file whose last line is terminated (POSIX), as finite_evidence.write_json frames its files too. The exchange
# allowance MAX_BYTES bounds the whole emitted file, this framing included, because the bounded reader
# (finite_evidence.read_bytes and read_json, and so replay) bounds whole files. It is named here and not in
# finite_evidence.py because that file's bytes are part of the table generator's identity, which every first-mode
# evidence card carries: changing them would change every default output byte.
FRAMING = '\n'


def exchange_text(value):
    """The text of the file that exchanges `value`: its canonical body and FRAMING, or a named refusal.

    One size contract for output and input: the emitted file is at most MAX_BYTES bytes, which is exactly what the
    bounded reader accepts. A canonical body of MAX_BYTES bytes is refused, since its file would be one byte over.
    """
    data = canonical(value) + FRAMING
    if len(data.encode('utf-8')) > MAX_BYTES:
        raise ValueError('framed JSON exceeds exchange byte allowance')
    return data


def fits(value):
    """Whether a value can be exchanged: its emitted file, the canonical body and the framing, is within the exchange
    allowance (exchange_text, the check the CLI makes before writing). The shared canonical form also refuses what is
    too deep."""
    try:
        exchange_text(value)
    except ValueError:
        return False
    return True


def attach(detail, report, configuration, source_inputs):
    """Put the report and its size record into the evidence detail.

    Named output bound: at most K target changes and K exceptions; nothing is truncated silently. A report that
    cannot be exchanged is withheld by name here. It is never raised: the judge's status and the reporting work
    already spent must stand whatever happens to the report.
    """
    listed = fits(report) and report['completed']
    detail['repair'] = report if fits(report) else {'completed': False, 'reason': OVERSIZE}
    detail['repair_output'] = {
        'entry_bound': 2 * min(configuration['witnesses'], source_inputs),
        'entries': len(report['target_changes']['listed']) + len(report['exceptions']['listed']) if listed else 0,
        'canonical_bytes': len(canonical(detail['repair']).encode('utf-8')), 'exchange_byte_bound': MAX_BYTES}


def exchangeable(result, first_result, detail):
    """The exchange rule of the opt-in modes that promise first mode's verdict to the caller.

    Return the richest result that can be exchanged: the result as it is; else, when it carries a repair report,
    the same result with the report replaced by its named notice; else first mode's own result of the same run.
    Postcondition: whenever first mode's result can be exchanged, so can the one returned here, and it has first
    mode's status. In the last case no feedback field is present, so the reporting work spent is not recorded.
    """
    if fits(result):
        return result
    if detail.get('repair', {}).get('completed'):
        withhold(detail, OVERSIZE)
        if fits(result):
            return result
    return first_result


def withhold(detail, reason):
    """Replace a report that was attached by a named reason, in place; its size record keeps the entry bound."""
    detail['repair'] = {'completed': False, 'reason': reason}
    detail['repair_output'].update(entries=0, canonical_bytes=len(canonical(detail['repair']).encode('utf-8')))
