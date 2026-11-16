"""Judge-owned certificate production, charged only to the reporting meter."""
from copy import deepcopy

import finite_program as program
import shift_reason_spec as spec
from shift_reason_spec import value as loads
from shift_witness import FAILURE_OBLIGATIONS
from shift_repair import fits
from zal_notation.core import MAX_BYTES, canonical


# Existing JSON profile refusals; no new output allowance or truncation.
SERIALIZATION_REFUSALS = frozenset({'JSON structure budget exceeded', 'JSON string budget exceeded',
                                   'serialized data budget exceeded'})


class Feedback:
    def __init__(self, configuration):
        self.counts = {}
        self.last_input = {}
        self.failed = {}
        self.slots = 0
        self.work = 0

    def visit(self):
        self.slots += len(FAILURE_OBLIGATIONS)

    def record(self, obligation, position, witness):
        self.failed.setdefault(obligation, set()).add(position - 1)
        if self.last_input.get(obligation) != position:
            self.counts[obligation] = self.counts.get(obligation, 0) + 1
            self.last_input[obligation] = position

    def report(self, *, meter, completed, status, **arguments):
        start = meter.used
        try:
            for _ in range(self.slots + len(FAILURE_OBLIGATIONS)):
                meter.charge()
            if not completed:
                return {'completed': False, 'reason': 'verification-incomplete'}
            if status != 'Refuted':
                return {'completed': True, 'records': [], 'k4': {'available': False, 'reason': 'candidate-not-refuted'}}
            return build(meter=meter, failed=self.failed, **arguments)
        except program.BudgetStop:
            return {'completed': False, 'reason': 'reporting-allowance-exhausted'}
        except ValueError as error:
            if str(error) not in SERIALIZATION_REFUSALS:
                raise
            return {'completed': False, 'reason': 'report-exceeds-exchange-bound'}
        finally:
            self.work = meter.used - start


def intersection(members, vectors, full, meter):
    answer = full
    for member in members:
        meter.charge()
        answer &= vectors[member]
    return answer


def minimal_core(members, vectors, full, meter):
    remaining = list(members)
    for member in members:
        meter.charge()
        trial = [i for i in remaining if i != member]
        if not intersection(trial, vectors, full, meter):
            remaining = trial
    return remaining


def grow_box(source, names, points, axes, failed, witness, meter):
    position = source.inputs.index(canonical(witness['input']))
    box = [[v, v] for v in points[position]]

    def contained(candidate):
        for i, point in enumerate(points):
            meter.charge()
            if all(low <= v <= high for v, (low, high) in zip(point, candidate)):
                if i not in failed:
                    return False
        return True

    changed = True
    while changed:
        changed = False
        for coordinate, axis in enumerate(axes):
            for direction, end in ((-1, 0), (1, len(axis) - 1)):
                side = 0 if direction < 0 else 1
                if box[coordinate][side] == end:
                    continue
                trial = deepcopy(box)
                trial[coordinate][side] += direction
                if contained(trial):
                    box = trial
                    changed = True
    faces = []
    for coordinate, axis in enumerate(axes):
        for direction, end in ((-1, 0), (1, len(axis) - 1)):
            edge = box[coordinate][0 if direction < 0 else 1]
            if edge == end:
                continue
            for i, point in enumerate(points):
                meter.charge()
                if (point[coordinate] == edge + direction
                    and all(j == coordinate or lo <= point[j] <= hi for j, (lo, hi) in enumerate(box))):
                    if i not in failed:
                        faces.append({'coordinate': coordinate, 'direction': direction, 'input': loads(source.inputs[i])})
                        break
    size = 0
    for point in points:
        meter.charge()
        size += all(lo <= v <= hi for v, (lo, hi) in zip(point, box))
    return {'obligation': witness['obligation'], 'witness': deepcopy(witness),
            'coordinates': names, 'coordinate_values': deepcopy(axes),
            'box': [[deepcopy(axis[lo]), deepcopy(axis[hi])] for axis, (lo, hi) in zip(axes, box)],
            'size': size, 'faces': faces}


def input_names(compiled):
    """Producer-only syntactic input dependencies of the compiled expression.

    Input names cannot be shadowed by the compiler. Constants are serialized
    strings, so literal data cannot be mistaken for an expression variable.
    Over-approximating a dead branch only costs additional evaluation.
    """
    names = set()
    def visit(node):
        if type(node) is not tuple:
            return
        if len(node) == 2 and node[0] == 'var' and type(node[1]) is str and node[1] in {'x', 'z'}:
            names.add(node[1])
        for child in node:
            visit(child)
    visit(compiled)
    return frozenset(names)


def build(*, document, verified, source, target, rows, decoder, interface, steps,
          required, failures, failed, meter):
    start = meter.used
    frozen = spec.freeze(verified)
    reason_scope = spec.scope(document, frozen, target)
    result = []
    common_context = {'candidate': deepcopy(document), 'candidate_sha256': spec.digest(document),
              'frozen': deepcopy(frozen), 'scope': deepcopy(reason_scope)}

    def add(kind, certificate):
        meter.charge()  # one emitted certificate slot
        row = spec.record(kind, certificate, document, frozen, reason_scope)
        result.append({k: v for k, v in row.items() if k not in spec.CONTEXT_FIELDS})

    for witness in failures:
        add('K1', {'witness': witness})
    point_work = meter.used - start
    stage_start = meter.used
    universe = target.universe
    options = [[loads(z)] for z in universe] + [[]]
    full = (1 << len(options)) - 1
    vectors = []
    # This is producer scratch only. The admission checker has its own option
    # evaluator, which never calls this tabulation or these bitmask operations.
    decoded_cache = {}
    dependencies = input_names(decoder) if decoder is not None else frozenset()
    source_universe = frozenset(source.universe)
    singles = (1 << len(universe)) - 1

    def single(x_text, x, acceptable, z_text):
        if decoder is None:
            return True
        key = (x_text if 'x' in dependencies else None, z_text if 'z' in dependencies else None)
        if key not in decoded_cache:
            try:
                environment = {'z': loads(z_text)}
                if interface == "g: D x Y' -> Y":
                    environment['x'] = x
                decoded, _ = program.evaluate(decoder, environment, steps, meter)
                value = canonical(decoded)
                decoded_cache[key] = value if value in source_universe else None
            except program.Fault:
                decoded_cache[key] = None
        value = decoded_cache[key]
        return value is not None and ('C1' not in required or value in acceptable)

    for x_text, acceptable in zip(source.inputs, source.answers):
        x = loads(x_text)
        bits = 0
        if decoder is None or 'z' not in dependencies:
            for _ in universe:
                meter.charge()  # all option slots remain billed
            if universe and single(x_text, x, acceptable, universe[0]):
                bits = singles
        else:
            for i, z_text in enumerate(universe):
                meter.charge()
                if single(x_text, x, acceptable, z_text):
                    bits |= 1 << i
        meter.charge()
        if 'nonvacuity' not in required and ('C2' not in required or not acceptable):
            bits |= 1 << len(universe)
        vectors.append(bits)
    for i, bits in enumerate(vectors):
        meter.charge()
        if not bits:
            add('K3', {'input': loads(source.inputs[i]), 'options': []})
            break  # One obstruction excludes every encoder in this exact scope.
    option_work = meter.used - stage_start
    stage_start = meter.used
    fibres = {}
    for i, row in enumerate(rows):
        meter.charge()
        if 'encoder_fault' not in row and 'encoded' in row:
            fibres.setdefault(canonical(row['encoded']), []).append(i)
    for encoded, members in fibres.items():
        if any(not vectors[i] for i in members):
            continue  # A one-member obstruction is already represented by K3.
        if intersection(members, vectors, full, meter):
            continue
        core = minimal_core(members, vectors, full, meter)
        certificate = {'encoded': loads(encoded), 'intersection': [], 'members': [],
                       'without_each': []}
        for i in core:
            certificate['members'].append({
                'input': loads(source.inputs[i]),
                'acceptable_target_answers': [loads(z) for j, z in enumerate(universe) if vectors[i] & (1 << j)],
                'empty_allowed': bool(vectors[i] & (1 << len(universe)))})
            common = intersection([j for j in core if j != i], vectors, full, meter)
            certificate['without_each'].append({'input': loads(source.inputs[i]),
                                               'options': [option for j, option in enumerate(options) if common & (1 << j)]})
        add('K2', certificate)
    core_work = meter.used - stage_start
    stage_start = meter.used
    # One domain-coordinate slot per source input even when it is refused as
    # a non-coordinate domain; no geometry scan is uncharged.
    for _ in source.inputs:
        meter.charge()
    try:
        names, points, axes = spec.coordinates(source)
    except ValueError as error:
        k4 = {'available': False, 'reason': str(error)}
    else:
        k4 = {'available': True}
        for point in points:
            for _ in point:
                meter.charge()
        for witness in failures:
            add('K4', grow_box(source, names, points, axes, failed[witness['obligation']], witness, meter))
    return {'completed': True, 'context': common_context, 'records': result, 'k4': k4,
            'work': {'points': point_work, 'options_and_obstructions': option_work,
                     'partition_and_cores': core_work, 'regions': meter.used - stage_start}}


def withhold(detail, reason):
    detail['reason_report'] = {'completed': False, 'reason': reason}
    detail['reason_output']['entries'] = 0
    detail['reason_output']['canonical_bytes'] = len(canonical(detail['reason_report']).encode())


def attach(detail, report, source_inputs):
    detail['reason_report'] = report
    # One K1 and K4 per possible obligation, at most one K3 per source input,
    # and at most one nonempty conflicting fibre per source input.
    detail['reason_output'] = {'entry_bound': 2 * (len(FAILURE_OBLIGATIONS) + source_inputs),
                               'entries': len(report.get('records', [])),
                               'canonical_bytes': 0, 'exchange_byte_bound': MAX_BYTES}
    if not fits(report):
        withhold(detail, 'report-exceeds-exchange-bound')
    detail['reason_output']['canonical_bytes'] = len(canonical(detail['reason_report']).encode())


def exchange(result, first):
    if fits(result):
        return result
    detail = result['evidence_card']['evidence']
    if detail.get('reason_report', {}).get('completed'):
        withhold(detail, 'report-exceeds-exchange-bound')
        if fits(result):
            return result
    return first
