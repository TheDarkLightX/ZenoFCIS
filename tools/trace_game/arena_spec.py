"""Immutable explicit finite arenas; input preparation has no runtime authority."""
from dataclasses import dataclass
import io
from game_spec import need
from resource_policy import (LEGACY, ResourcePolicy, LEGACY_ARENA_LABEL_CHARS,
                             LEGACY_ARENA_BYTES, PARITY_PRIORITY_MAX, READ_ALLOWANCE_MAX)


@dataclass(frozen=True)
class Arena:
    owners: tuple
    observations: tuple
    edges: tuple
    roots: tuple
    kind: str
    marks: tuple
    partial: bool
    schema: str = 'zeno-fcis/arena/1'

    def wire(self):
        objective = {'kind': self.kind, 'priorities' if self.kind == 'parity' else 'states': list(self.marks)}
        return dict(schema=self.schema, observation='partial' if self.partial else 'perfect',
                    roots=list(self.roots), objective=objective,
                    nodes=[dict(owner=o, observation=b, edges=[list(e) for e in row])
                           for o, b, row in zip(self.owners, self.observations, self.edges)])


def indices(values, n, *, budget=None):
    return (type(values) is list and all(type(i) is int and 0 <= i < n for i in (values if budget is None else budget.each(values)))
            and len(set(values)) == len(values))


def parse(value, *, policy=None, budget=None):
    def visits(values):
        return values if budget is None else budget.each(values)
    need(type(value) is dict and set(visits(value)) == {'schema', 'observation', 'roots', 'nodes', 'objective'}, 'arena fields')
    need(value['schema'] in ('zeno-fcis/arena/1', 'zeno-fcis/arena/2'), 'arena schema')
    modern = value['schema'].endswith('/2')
    need(not modern or type(policy) is ResourcePolicy, 'explicit arena resource policy required')
    limits = policy if modern else LEGACY
    label_chars = limits.max_label_chars if modern else LEGACY_ARENA_LABEL_CHARS
    need(value['observation'] in ('perfect', 'partial'), 'observation mode')
    nodes = value['nodes']
    need(type(nodes) is list and 0 < len(nodes) <= limits.max_states, 'arena state bound')
    n = len(nodes)
    need(indices(value['roots'], n, budget=budget) and value['roots'], 'arena roots')
    owners, observations, edges = [], [], []
    size = 0; classes = {}
    for node in visits(nodes):
        need(type(node) is dict and set(visits(node)) == {'owner', 'observation', 'edges'}, 'node fields')
        o, b, row = node['owner'], node['observation'], node['edges']
        need(type(o) is int and o in (0, 1), 'owner 0=controller, 1=environment')
        need(type(b) is str and 0 < len(b) <= label_chars, 'observation label')
        need(type(row) is list and row, 'total arena required; use explicit absorbing loops')
        size += len(row); need(size <= limits.max_edges, 'arena edge bound')
        for e in visits(row):
            need(type(e) is list and len(e) == 2 and type(e[0]) is str and 0 < len(e[0]) <= label_chars
                 and type(e[1]) is int and 0 <= e[1] < n, 'arena edge')
        need(len(set(a for a, _ in visits(row))) == len(row), 'unique action per node')
        if value['observation'] == 'partial':
            signature = (o, tuple(sorted(a for a, _ in visits(row))) if o == 0 else ())
            need(classes.setdefault(b, signature) == signature, 'observation reveals owner and enabled actions')
        owners.append(o); observations.append(b); edges.append(tuple((a, t) for a, t in visits(row)))
    objective = value['objective']
    need(type(objective) is dict, 'objective object')
    kind = objective.get('kind')
    need(kind in ('safety', 'reachability', 'buchi', 'co-buchi', 'parity'), 'unsupported objective; quantitative objectives deferred')
    field = 'priorities' if kind == 'parity' else 'states'
    need(set(visits(objective)) == {'kind', field}, 'objective fields')
    marks = objective[field]
    if kind == 'parity':
        need(type(marks) is list and len(marks) == n and all(type(p) is int and 0 <= p <= PARITY_PRIORITY_MAX for p in visits(marks)), 'parity priorities 0..255')
    else:
        need(indices(marks, n, budget=budget), 'objective state set')
    need(value['observation'] == 'perfect' or kind == 'safety', 'partial observation supports sure safety only')
    if budget is not None: budget.charge(0)
    return Arena(tuple(owners), tuple(observations), tuple(edges), tuple(value['roots']), kind,
                 tuple(marks), value['observation'] == 'partial', value['schema'])


def read_bounded(stream, maximum, message):
    """Count actual bytes, stopping at allowance + 1, with a standard IO buffer.

    The fixed buffer is an IO batching choice, never an input-size ceiling.
    Neither the buffer allocation nor readinto's request grows with the allowance.
    """
    buffer = bytearray(io.DEFAULT_BUFFER_SIZE)
    view = memoryview(buffer)
    raw = bytearray()
    total = 0
    while True:
        count = stream.readinto(view[:min(len(buffer), maximum + 1 - total)])
        if not count:
            return bytes(raw)
        total += count
        if total > maximum:
            raise ValueError(message)
        raw.extend(view[:count])


def load(path, *, max_bytes=None, policy=None):
    # Explicit arenas may be larger than the contract game/1 input.
    need(policy is None or max_bytes is not None, 'explicit version-2 arena byte allowance required')
    max_bytes = LEGACY_ARENA_BYTES if max_bytes is None else max_bytes
    need(type(max_bytes) is int and 0 < max_bytes <= READ_ALLOWANCE_MAX,
         'positive caller arena byte allowance must fit buffered-read type')
    with path.open('rb') as stream: raw = read_bounded(stream, max_bytes, 'arena byte bound')
    import json
    from game_spec import unique, reject_number
    return parse(json.loads(raw, object_pairs_hook=unique, parse_float=reject_number, parse_constant=reject_number), policy=policy)
