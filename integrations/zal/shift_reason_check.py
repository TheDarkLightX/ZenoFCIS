"""Independent admission checker for shift reason certificates.

Never imports the reason producer. It re-evaluates the frozen card and the
candidate, checking the claimed finite facts directly, without classifying
fibres, minimising a core or growing a region.
"""
from copy import deepcopy
import itertools

import finite_program as program
import shift_reason_spec as spec
from shift_reason_spec import value as loads
from zal_notation.core import canonical, digest, keys, need


def witnesses_at(ctx, x, meter, execute):
    """Replay one input under the original judge's obligation rules."""
    text = canonical(x)
    need(text in ctx.source_rows, 'reason-input-outside-source-domain')
    p = ctx.source_rows[text]
    meter.charge()
    try:
        encoded, _ = program.evaluate(ctx.encoder, {'x': x}, ctx.steps, meter)
        if canonical(encoded) not in ctx.target_rows:
            raise program.Fault('encoder-output-outside-target-domain')
    except program.Fault as error:
        return {'encoder': {'obligation': 'encoder', 'input': deepcopy(x), 'reason': str(error)}}
    q = ctx.target_rows[canonical(encoded)]
    failures = {}
    if 'nonvacuity' in ctx.required and not q:
        failures['nonvacuity'] = {'obligation': 'nonvacuity', 'input': deepcopy(x), 'encoded': encoded,
                                  'reason': 'empty-target-answer-set'}
    if 'C2' in ctx.required and p and not q:
        failures['C2'] = {'obligation': 'C2', 'input': deepcopy(x), 'encoded': encoded,
                          'reason': 'source-answer-exists-but-target-empty'}
    if ctx.decoder is not None:
        for z_text in q:
            z = loads(z_text)
            try:
                value = execute(ctx, x, z, meter)
                decoded = loads(value)
                if value not in ctx.source_universe:
                    raise program.Fault('decoder-output-outside-source-universe')
                if 'C1' in ctx.required and canonical(decoded) not in p:
                    failures.setdefault('C1', {'obligation': 'C1', 'input': deepcopy(x), 'target_answer': z,
                                               'decoded': decoded, 'reason': 'decoded-answer-not-in-source'})
            except program.Fault as error:
                failures.setdefault('decoder', {'obligation': 'decoder', 'input': deepcopy(x),
                                                  'target_answer': z, 'reason': str(error)})
    return failures


def permits(ctx, x, option, meter, execute):
    """Independent check of a single allowed answer set, including empty."""
    meter.charge()
    key = canonical(x)
    need(key in ctx.source_rows, 'reason-input-outside-source-domain')
    p = ctx.source_rows[key]
    if not option:
        return 'nonvacuity' not in ctx.required and ('C2' not in ctx.required or not p)
    need(len(option) == 1 and canonical(option[0]) in ctx.target_universe, 'reason-invalid-target-option')
    if ctx.decoder is None:
        return True
    try:
        value = execute(ctx, x, option[0], meter)
        return value in ctx.source_universe and ('C1' not in ctx.required or value in p)
    except program.Fault:
        return False


def flags(ctx, x, options, meter, execute, fixed_table):
    """Own option check; no producer dependency analysis or bitmask is used."""
    key = canonical(x)
    need(key in ctx.source_rows, 'reason-input-outside-source-domain')
    p = ctx.source_rows[key]
    count = len(ctx.target.universe)
    if ctx.decoder is None:
        for _ in range(count):
            meter.charge()
        singles = [True] * count
    elif ctx.decoder[0] == 'var' and ctx.decoder[1] == 'x':
        # The language semantics of a root input variable is exactly x.
        good = permits(ctx, x, options[0], meter, execute) if count else False
        for _ in range(max(0, count - 1)):
            meter.charge()
        singles = [good] * count
    elif ctx.decoder[0] == 'const' or ctx.decoder[0] == 'var' and ctx.decoder[1] == 'z':
        # These root forms have no x argument. The independent evaluator
        # computes their outputs once; each A(x) is still recomputed here.
        outputs = fixed_table(ctx, meter)
        singles = []
        for value in outputs:
            meter.charge()
            singles.append(value is not None and value in ctx.source_universe
                           and ('C1' not in ctx.required or value in p))
    else:
        singles = [permits(ctx, x, option, meter, execute) for option in options[:-1]]
    return [*singles, permits(ctx, x, [], meter, execute)]


def _check(row, meter, prepare):
    need(type(row) is dict, 'reason-record-required')
    need(set(row) <= spec.RECORD_FIELDS, 'reason-free-text-or-fields')
    keys(row, spec.RECORD_FIELDS, where='hard reason')
    need(row['schema'] == spec.PROFILE and row['kind'] in spec.HARD, 'reason-kind')
    need(digest(row['certificate']) == row['certificate_sha256'], 'reason-certificate-digest')
    need(digest({k: v for k, v in row.items() if k != 'id'}) == row['id'], 'reason-record-digest')
    need(digest(row['candidate']) == row['candidate_sha256'], 'reason-candidate-digest')
    ctx, expected_scope, execute, fixed_table = prepare(row, meter)
    field = spec.mismatch(expected_scope, row['scope'])
    need(field is None, 'reason-scope mismatch: ' + str(field))
    cert, kind = row['certificate'], row['kind']
    options = [[loads(z)] for z in ctx.target.universe] + [[]]
    if kind == 'K1':
        keys(cert, {'witness'}, where='K1 certificate')
        witness = cert['witness']
        need(type(witness) is dict and 'input' in witness and 'obligation' in witness, 'K1-witness')
        actual = witnesses_at(ctx, witness['input'], meter, execute).get(witness['obligation'])
        need(actual is not None and canonical(actual) == canonical(witness), 'K1-witness-not-replayed')
    elif kind == 'K2':
        keys(cert, {'encoded', 'members', 'intersection', 'without_each'}, where='K2 certificate')
        members = cert['members']
        need(type(members) is list and bool(members), 'K2-members-required')
        inputs = [m['input'] for m in members]
        need(len({canonical(x) for x in inputs}) == len(inputs), 'K2-duplicate-member')
        tables = []
        for x in inputs:
            tables.append(flags(ctx, x, options, meter, execute, fixed_table))
        common = [options[i] for i in range(len(options)) if all(t[i] for t in tables)]
        need(not common, 'K2-nonempty-intersection')
        need(cert['intersection'] == [], 'K2-intersection-certificate')
        for member, table in zip(members, tables):
            expected = {'input': member['input'],
                        'acceptable_target_answers': [loads(z) for z, ok in zip(ctx.target.universe, table) if ok],
                        'empty_allowed': table[-1]}
            need(canonical(member) == canonical(expected), 'K2-acceptable-answer-set')
            encoded, _ = program.evaluate(ctx.encoder, {'x': member['input']}, ctx.steps, meter)
            need(canonical(encoded) in ctx.target_rows and canonical(encoded) == canonical(cert['encoded']),
                 'K2-origin-encoder-does-not-merge-core')
        without = []
        for omit, x in enumerate(inputs):
            remaining = [t for i, t in enumerate(tables) if i != omit]
            accepted = []
            for i, option in enumerate(options):
                meter.charge()
                if all(t[i] for t in remaining):
                    accepted.append(option)
            need(bool(accepted), 'K2-not-inclusion-minimal')
            without.append({'input': x, 'options': accepted})
        need(canonical(cert['without_each']) == canonical(without), 'K2-deletion-intersections')
    elif kind == 'K3':
        keys(cert, {'input', 'options'}, where='K3 certificate')
        need(not any(flags(ctx, cert['input'], options, meter, execute, fixed_table)), 'K3-option-passes')
        need(cert['options'] == [], 'K3-options-certificate')
    else:
        keys(cert, {'obligation', 'witness', 'coordinates', 'coordinate_values', 'box', 'size', 'faces'}, where='K4 certificate')
        names, points, axes = spec.coordinates(ctx.source)
        need(canonical(cert['coordinates']) == canonical(names), 'K4-coordinates')
        need(canonical(cert['coordinate_values']) == canonical(axes), 'K4-coordinate-values')
        wire_box = cert['box']
        need(type(wire_box) is list and len(wire_box) == len(names), 'K4-box-bounds')
        box = []
        for interval, axis in zip(wire_box, axes):
            need(type(interval) is list and len(interval) == 2, 'K4-box-bounds')
            ordered = [canonical(v) for v in axis]
            need(all(canonical(v) in ordered for v in interval), 'K4-box-bounds')
            low, high = (ordered.index(canonical(v)) for v in interval)
            need(low <= high, 'K4-box-bounds')
            box.append([low, high])
        inside = [i for i, point in enumerate(points)
                  if all(low <= v <= high for v, (low, high) in zip(point, box))]
        need(type(cert['size']) is int and cert['size'] == len(inside), 'K4-box-size')
        witness = cert['witness']
        need(witness['obligation'] == cert['obligation']
             and canonical(witness) == canonical(witnesses_at(ctx, witness['input'], meter, execute).get(cert['obligation'])),
             'K4-witness')
        need(canonical(witness['input']) in {ctx.source.inputs[i] for i in inside}, 'K4-witness-outside-box')
        for i in inside:
            need(cert['obligation'] in witnesses_at(ctx, loads(ctx.source.inputs[i]), meter, execute), 'K4-passing-input')
        need(type(cert['faces']) is list and all(type(f) is dict
             and type(f.get('coordinate')) is int and type(f.get('direction')) is int for f in cert['faces']),
             'K4-face-field-types')
        expected_faces = []
        for coordinate, (interval, axis) in enumerate(zip(box, axes)):
            for direction, boundary in ((-1, 0), (1, len(axis) - 1)):
                edge = interval[0 if direction < 0 else 1]
                if edge == boundary:
                    continue
                matching = [face for face in cert['faces']
                            if face.get('coordinate') == coordinate and face.get('direction') == direction]
                need(len(matching) == 1, 'K4-face-blocker-missing')
                face = matching[0]
                keys(face, {'coordinate', 'direction', 'input'}, where='K4 face')
                need(canonical(face['input']) in ctx.source.inputs, 'K4-face-blocker-outside-face')
                point = tuple([canonical(v) for v in axis].index(canonical(face['input'][k]))
                              for k, axis in zip(names, axes))
                need(point[coordinate] == edge + direction
                     and all(j == coordinate or lo <= point[j] <= hi for j, (lo, hi) in enumerate(box))
                     and point in points, 'K4-face-blocker-outside-face')
                need(cert['obligation'] not in witnesses_at(ctx, face['input'], meter, execute), 'K4-face-not-blocked')
                expected_faces.append(face)
        need(canonical(cert['faces']) == canonical(expected_faces), 'K4-extra-or-unordered-face')
    return deepcopy(row)


def new_validator(*, budget_work):
    """Owned immutable semantic preparation, never cached reason decisions.

    A batch pins the loaded build before and after checking all certificates.
    Each certificate has its own work allowance and is checked independently.
    The batch releases no result if any certificate or the final pin fails.
    """
    program.Work(budget_work)  # reject a negative allowance even for an empty batch
    semantic_cache, contexts = {}, {}

    def many(rows, *, _meter=None):
        import shift_check
        need(type(rows) in {list, tuple}, 'reason-record-sequence-required')
        try:
            rows = deepcopy(rows)  # exclusive input snapshot before any semantic callback
        except (RuntimeError, RecursionError) as error:
            raise ValueError('reason-input-snapshot-refused') from error
        pinned = shift_check.identity(witness_mode='reasons')
        executions, tables = {}, {}  # exclusive batch scratch, never retained

        def execute(ctx, x, z, meter):
            # Independent memoisation of the card program's exact semantics.
            # No producer data, acceptable set or reason verdict enters here.
            if ctx.decoder[0] == 'var':
                argument = canonical(x if ctx.decoder[1] == 'x' else z)
            elif ctx.decoder[0] == 'const':
                argument = None
            else:
                argument = (canonical(x) if ctx.interface == "g: D x Y' -> Y" else None, canonical(z))
            key = (ctx.decoder, ctx.steps, argument, pinned)
            if key in executions:
                meter.charge()
                status, value = executions[key]
            else:
                try:
                    environment = {'z': z}
                    if ctx.interface == "g: D x Y' -> Y":
                        environment['x'] = x
                    decoded, _ = program.evaluate(ctx.decoder, environment, ctx.steps, meter)
                    status, value = 'value', canonical(decoded)
                except program.Fault as error:
                    status, value = 'fault', str(error)
                executions[key] = (status, value)
            if status == 'fault':
                raise program.Fault(value)
            return value

        def fixed_table(ctx, meter):
            need(ctx.decoder[0] == 'const' or ctx.decoder[0] == 'var' and ctx.decoder[1] == 'z',
                 'reason-fixed-table-root')
            key = (ctx.decoder, ctx.steps, ctx.target.universe, pinned)
            if key not in tables:
                values = []
                x = loads(ctx.source.inputs[0])
                for z in ctx.target.universe:
                    try:
                        values.append(execute(ctx, x, loads(z), meter))
                    except program.Fault:
                        values.append(None)
                tables[key] = tuple(values)
            else:
                meter.charge()
            return tables[key]

        def prepare(row, meter):
            key = (digest(row['candidate']), digest(row['frozen']), pinned)
            if key not in contexts:
                ctx = spec.context(row['candidate'], row['frozen'], meter, semantic_cache)
                expected = spec.scope(row['candidate'], row['frozen'], ctx.target)
                need(expected['judge_build'] == pinned, 'reason-build-changed-during-preparation')
                contexts[key] = ctx, canonical(expected)
            else:
                meter.charge()  # immutable admitted semantic-context lookup
            ctx, expected = contexts[key]
            from zal_notation.core import loads as load_document
            return ctx, load_document(expected), execute, fixed_table

        checked = []
        try:
            for row in rows:
                checked.append(_check(row, program.Work(budget_work) if _meter is None else _meter, prepare))
            need(shift_check.identity(witness_mode='reasons') == pinned, 'reason-build-changed-during-validation')
            return checked
        except program.BudgetStop as error:
            raise ValueError('reason-validation-allowance-exhausted') from error
        except program.Fault as error:
            raise ValueError('reason-validation-fault: ' + str(error)) from error
        except (KeyError, TypeError, IndexError) as error:
            raise ValueError('reason-malformed-certificate: ' + str(error)) from error

    def check(row):
        return many([row])[0]
    check.many = many
    return check


def validate(row, *, budget_work):
    return new_validator(budget_work=budget_work)(row)


def validate_many(rows, *, budget_work):
    return new_validator(budget_work=budget_work).many(rows)


def admit_feedback(report, meter):
    """Release only independently admitted reasons; bill the reporting meter."""
    if not report.get('completed') or not report.get('records'):
        return report
    result = deepcopy(report)
    validator = new_validator(budget_work=meter.limit)
    admitted, withheld = [], []
    start = meter.used
    for row in spec.expand_report(report):
        try:
            checked = validator.many([row], _meter=meter)[0]
        except ValueError as error:
            if str(error) == 'reason-validation-allowance-exhausted':
                return {'completed': False, 'reason': 'reporting-allowance-exhausted'}
            withheld.append({'id': row['id'], 'kind': row['kind'], 'reason': str(error)})
        else:
            admitted.append(spec.split_record(checked)[1])
    result['records'] = admitted
    result['withheld'] = withheld
    result['work']['admission'] = meter.used - start
    return result


def cli(argv=None):
    """Check one original or negative-memory-exported record without a store."""
    import argparse
    from pathlib import Path
    import sys
    from finite_evidence import read_bytes
    from shift_repair import exchange_text
    from zal_notation.core import MAX_BYTES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record', required=True)
    parser.add_argument('--budget-work', type=int, required=True)
    parser.add_argument('--negative-memory', action='store_true', help='Require and normalize a complete negative-memory object')
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1) if args.record == '-' else read_bytes(Path(args.record))
        need(len(raw) <= MAX_BYTES, 'reason-record-exceeds-exchange-bound')
        from zal_notation.core import loads as load_document
        row = load_document(raw.decode())
        need(not args.negative_memory or 'zal_record' in row, 'negative-memory-zal-record-required')
        if 'zal_record' in row:
            from shift_reason_store import negative_memory
            checked = validate(row['zal_record'], budget_work=args.budget_work)
            normalized = negative_memory(checked, budget_work=args.budget_work)
            need(set(row) == set(normalized), 'negative-memory-fields-mismatch')
            for field in normalized:
                need(canonical(row[field]) == canonical(normalized[field]),
                     'negative-memory-' + field.replace('_', '-') + '-mismatch')
            print(exchange_text(normalized), end='')
        else:
            checked = validate(row, budget_work=args.budget_work)
            print(exchange_text({'status': 'finite-checked', 'record_id': checked['id'],
                                 'kind': checked['kind'], 'scope': checked['scope']}), end='')
        return 0
    except (ValueError, OSError, TypeError, KeyError) as error:
        print('refused: ' + str(error), file=sys.stderr)
        return 2
    except Exception as error:
        print('internal-error: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)
        return 3


if __name__ == '__main__':
    raise SystemExit(cli())
