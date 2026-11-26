"""Shared parser/generator allowances; no semantic or admission oracle."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
import sys

TRACE_TOOLS = Path(__file__).resolve().parents[2] / 'tools/trace_game'
if str(TRACE_TOOLS) not in sys.path:
    sys.path.insert(0, str(TRACE_TOOLS))
from resource_policy import LEGACY, ResourcePolicy, COMPONENT_STEPS_MAX, SCHEMA_ID_STOP


@dataclass(frozen=True)
class ParserPolicy:
    """Enumeration grows with states times events (and context/variable domains).

    These resource allowances are explicit and positive. They do not change
    syntax, identifier allocation, formula semantics or native wire types.
    """
    source_bytes: int
    states: int
    events: int

    def __post_init__(self):
        if any(type(v) is not int or v <= 0 for v in (self.source_bytes, self.states, self.events)):
            raise ValueError('positive parser allowances required')


# The typed and choice v1 formats eagerly enumerate ADT values or alternatives.
# Their 64-entry alphabet is part of those profiles' version-1 compatibility contract.
V1_ENUMERATED_ALPHABET = 64

# Frozen finite-fsm/1 and /2 compatibility allowances; never a v2 policy default.
LEGACY_PARSER = ParserPolicy(source_bytes=LEGACY.max_source_bytes, states=8, events=8)
_PARSER_CAPS = ContextVar("zal_parser_caps", default=None)


def limited_parser_policy(policy):
    """Tighten an owned parser policy by the active CLI limits."""
    cap = _PARSER_CAPS.get()
    if cap is None:
        return policy
    return ParserPolicy(source_bytes=min(policy.source_bytes, cap.source_bytes),
                        states=min(policy.states, cap.states),
                        events=min(policy.events, cap.events))


@contextmanager
def parser_caps(policy):
    """Carry immutable admission limits into synchronous model readers."""
    if type(policy) is not ParserPolicy:
        raise ValueError("owned parser policy required")
    token = _PARSER_CAPS.set(limited_parser_policy(policy))
    try:
        yield
    finally:
        _PARSER_CAPS.reset(token)


def parser_policy(policy):
    if policy is None:
        return limited_parser_policy(LEGACY_PARSER)
    if type(policy) is not ResourcePolicy:
        raise ValueError('explicit observation resource policy required')
    return limited_parser_policy(ParserPolicy(policy.max_source_bytes, policy.max_states, policy.max_states))


def component_allowance(value):
    if type(value) is not int or not 0 < value <= COMPONENT_STEPS_MAX:
        raise ValueError('component steps must fit the nonzero native u64 budget')
    return value
