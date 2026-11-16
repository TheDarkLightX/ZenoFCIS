"""Finite fibre feedback, with no authority over a shift verdict.

All mutable data here is exclusive invocation scratch. Relations and compiled
programs are immutable; returned JSON owns every list and value. In particular,
no partial encoder partition or unfinished verification row supplies a class.
"""
import json

import finite_program as program
from zal_notation.core import MAX_BYTES, canonical, loads

PROFILE = 'zal/shift-fibres/1'


class ReportRefusal(ValueError):
    """A named reporting refusal must not turn into a candidate verdict."""


def admit(document, verified):
    if 'decoder' not in document:
        raise ReportRefusal('fibres witness-mode requires a decoder')
    for side in ('source', 'target'):
        if document[side]['kind'] == 'problem-card':
            endpoint = loads(verified[side][1][0][1].decode('utf-8'))
            form = endpoint.get('form', 'witness-search')
            if type(form) is not str or form not in {'decision', 'witness-search'}:
                raise ReportRefusal('fibres witness-mode unsupported ' + side + ' form: ' + str(form))


def bounded(value):
    """Use the shared exchange allowance, refusing instead of truncating."""
    try:
        encoded = canonical(value)
    except ValueError as error:
        raise ReportRefusal('fibres report exceeds MAX_BYTES or JSON structure allowance: ' + str(error)) from error
    if len(encoded.encode('utf-8')) > MAX_BYTES:
        raise ReportRefusal('fibres report exceeds MAX_BYTES')
    return encoded


def unavailable(reason):
    return {'schema': PROFILE, 'completed': False, 'membership_complete': False,
            'unknown_reason': reason, 'target_answer_universe': None, 'fibres': [],
            'totals': {'fixable_fibres': 0, 'conflicting_fibres': 0, 'unknown_fibres': None,
                       'failing_inputs_fixable': 0, 'failing_inputs_conflicting': 0,
                       'failing_inputs_unknown': None, 'unencoded_inputs': None},
            'work': {'partition': 0, 'answers': 0, 'intersection': 0, 'deletion': 0, 'output': 0}}


def report(source, target, rows, completed_rows, decoder, interface, steps, feedback):
    """Use complete endpoint tables, a complete partition and completed rows.

    The partition is known only once every source encoding succeeded or faulted.
    A fault is outside every valid fibre. Before that, even an observed fibre
    could gain another member, so every class and full size remains unknown.
    Once membership is complete, fibres whose rows all finished can be reported
    independently of a verification interruption elsewhere.
    """
    result = unavailable('endpoint-tables-incomplete')
    if source is None or target is None:
        return result
    charges = result['work']

    def charge(kind, units=1):
        charges[kind] += units
        feedback.work += units

    result['target_answer_universe'] = [json.loads(z) for z in target.universe]
    groups = {}
    current = {}
    for y, answers in zip(target.inputs, target.answers):
        charge('partition')
        groups[y] = []
        current[y] = answers
    unencoded = 0
    for index, row in enumerate(rows):
        charge('partition')
        if 'encoder_fault' in row:
            unencoded += 1
        elif 'encoded' in row:
            groups[canonical(row['encoded'])].append(index)
    membership_complete = len(rows) == len(source.inputs) and all(
        'encoded' in row or 'encoder_fault' in row for row in rows)
    result['membership_complete'] = membership_complete
    totals = result['totals']
    totals.update(unknown_fibres=0, unencoded_inputs=unencoded if membership_complete else None)
    universe_mask = (1 << len(target.universe)) - 1

    def values(mask):
        return [json.loads(z) for bit, z in enumerate(target.universe) if mask & (1 << bit)]

    for y, members in groups.items():
        charge('output')
        fibre = {'encoded': json.loads(y), 'size': len(members) if membership_complete else None,
                 'known_inputs': len(members), 'empty': not members if membership_complete else None,
                 'current_target_answers': [json.loads(z) for z in current[y]],
                 'failing_inputs': None, 'classification': 'unknown'}
        result['fibres'].append(fibre)
        if not membership_complete or any(i >= completed_rows for i in members):
            fibre['unknown_reason'] = ('encoder-table-incomplete' if not membership_complete
                                       else 'fibre-rows-incomplete')
            totals['unknown_fibres'] += 1
            continue
        accepted = {}
        failing = 0
        for index in members:
            x = json.loads(source.inputs[index])
            p = frozenset(source.answers[index])
            mask = 0
            for bit, z in enumerate(target.universe):
                charge('answers')  # one decoded-membership/answer-set slot
                before = feedback.work
                try:
                    environment = {'z': json.loads(z), **({'x': x} if interface == "g: D x Y' -> Y" else {})}
                    decoded, _ = program.evaluate(decoder, environment, steps, feedback)
                    if canonical(decoded) in p:
                        mask |= 1 << bit
                except program.Fault:
                    # A bounded decoder fault makes this alternative unusable;
                    # it cannot add a failure to the verification judgment.
                    pass
                finally:
                    charges['answers'] += feedback.work - before
            accepted[index] = mask
            if not current[y] or any(not mask & (1 << bit) for bit, z in enumerate(target.universe) if z in current[y]):
                failing += 1

        def intersect(indices):
            mask = universe_mask
            for index in indices:
                charge('intersection')  # one finite answer-set bitmask AND
                mask &= accepted[index]
            return mask

        common = intersect(members)
        fibre['failing_inputs'] = failing
        if common:
            fibre.update(classification='fixable', acceptable_target_answers=values(common))
        else:
            subset = list(members)
            for index in members:
                charge('deletion')
                trial = [i for i in subset if i != index]
                if not intersect(trial):
                    subset = trial
            # A failed deletion stays necessary after further deletions:
            # intersections only grow as constraints are removed. Thus one
            # ordered pass gives inclusion minimality, not minimum cardinality.
            fibre.update(classification='conflicting', minimal_conflicting_subset=[
                {'input': json.loads(source.inputs[i]), 'acceptable_target_answers': values(accepted[i])}
                for i in subset])
        classification = fibre['classification']
        totals[classification + '_fibres'] += 1
        totals['failing_inputs_' + classification] += failing
    result['completed'] = membership_complete and not totals['unknown_fibres']
    totals['failing_inputs_unknown'] = 0 if result['completed'] else None
    if result['completed']:
        result.pop('unknown_reason')
    else:
        result['unknown_reason'] = 'encoder-table-incomplete' if not membership_complete else 'fibre-rows-incomplete'
    return result


def output(report, source, target):
    """Named cardinality bounds follow directly from the finite domains."""
    fibres = report['fibres']
    certificates = [row for f in fibres for row in f.get('minimal_conflicting_subset', [])]
    return {'canonical_bytes': len(bounded(report).encode('utf-8')),
            'fibre_bound': len(target.inputs) if target else None,
            'fibres': len(fibres),
            'subset_input_bound': len(source.inputs) if source else None,
            'subset_inputs': len(certificates),
            'acceptable_answer_bound': len(target.inputs) * len(target.universe) if target else None,
            'acceptable_answers': sum(len(f.get('acceptable_target_answers', [])) for f in fibres),
            'subset_answer_bound': len(source.inputs) * len(target.universe) if source and target else None,
            'subset_answers': sum(len(row['acceptable_target_answers']) for row in certificates),
            'exchange_byte_bound': MAX_BYTES}
