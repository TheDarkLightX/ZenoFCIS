"""Owned caller allowances for version-2 observation games and certificates.

Subset construction can have exponentially many beliefs. Response and cost
monitors multiply the concrete graph. Budgets are necessary; their magnitudes
are caller policy, not mathematical constants. Zero work/time is the explicit
registered incomplete-search control; storage/format allowances are positive.
"""
from dataclasses import asdict, dataclass, fields
import io
import math
import sys

# Native BudgetDecl.limit (crates/zeno-fcis-spec/src/ast.rs) is a nonzero u64.
COMPONENT_STEPS_MAX = (1 << 64) - 1
# Native contract runtime IDs narrow authoring StableId(u32) to u16:
# crates/zeno-fcis-contract/src/internals/declarations.rs::small_id.
SCHEMA_ID_STOP = 1 << 16
# Registered version-2 byte-count format: a Py_ssize_t length plus one
# sentinel byte. This is not an allocation request; readers stream actual bytes.
READ_ALLOWANCE_MAX = sys.maxsize - 1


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


def finite_seconds(value):
    # monotonic() and deadline addition use binary64 seconds; counts do not.
    return (type(value) in (int, float) and 0 <= value <= sys.float_info.max and math.isfinite(value))


@dataclass(frozen=True)
class ResourcePolicy:
    max_states: int
    max_edges: int
    max_work: int
    solver_seconds: float
    checker_seconds: float
    max_response: int
    max_cost: int
    max_label_chars: int
    max_source_bytes: int
    max_artifact_bytes: int
    component_steps: int

    def __post_init__(self):
        for name in ('max_states', 'max_edges', 'max_response', 'max_cost',
                     'max_label_chars', 'max_source_bytes', 'max_artifact_bytes', 'component_steps'):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError('positive caller allowance required: ' + name)
        if type(self.max_work) is not int or self.max_work < 0:
            raise ValueError('nonnegative caller work allowance required')
        if self.component_steps > COMPONENT_STEPS_MAX:
            raise ValueError('component step allowance exceeds native u64 format')
        if self.max_source_bytes > READ_ALLOWANCE_MAX or self.max_artifact_bytes > READ_ALLOWANCE_MAX:
            raise ValueError('byte allowance exceeds the buffered-read integer type')
        for value in (self.solver_seconds, self.checker_seconds):
            if not finite_seconds(value):
                raise ValueError('finite nonnegative caller deadline required')

    def wire(self):
        return dict(schema='zal/observation-resource-policy/2', **asdict(self))

    @classmethod
    def parse(cls, value):
        if (type(value) is not dict or value.get('schema') != 'zal/observation-resource-policy/2' or
            set(value) != {'schema'} | {field.name for field in fields(cls)}):
            raise ValueError('versioned observation resource policy required')
        return cls(**{k: v for k, v in value.items() if k != 'schema'})

    def search_limits(self):
        return {name: getattr(self, name) for name in ('max_states', 'max_edges', 'max_work')}


# Frozen version-1 wire/profile definitions retained for replay compatibility.
# They are not maxima for ResourcePolicy or defaults for a version-2 profile.
LEGACY = ResourcePolicy(max_states=10_000, max_edges=100_000, max_work=1_000_000,
    solver_seconds=30, checker_seconds=30, max_response=64, max_cost=255,
    max_label_chars=128, max_source_bytes=64 * 1024, max_artifact_bytes=64 * 1024 * 1024, component_steps=64)
# Version-1 explicit-arena format's label and file allowances (arena_spec/1).
LEGACY_ARENA_LABEL_CHARS = 8192
LEGACY_ARENA_BYTES = 16 * 1024 * 1024
# The parity/1 wire format uses unsigned eight-bit priorities.
PARITY_PRIORITY_MAX = (1 << 8) - 1
