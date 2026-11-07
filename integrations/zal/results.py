"""Shared v7.9 section 6 results. Immutable records; no execution authority.

Receipts are retained as bytes. Normalization does not rewrite a legacy format.
Callers supply checked evidence and closed premises through a trusted route;
neither a saved status nor generated text is verification.
"""
from dataclasses import dataclass
import hashlib
import json
import math
import sys

# Outside definition: largest finite IEEE-754 binary64 value for real metadata.
# Exact integer counts have no binary64 ceiling. The old retention encoding and
# invocation schema keep their frozen format for byte/receipt compatibility.
MAX_FINITE_REAL = sys.float_info.max
LEGACY_COUNT_MAX = int(MAX_FINITE_REAL)
EXACT_INTEGER_SCHEMAS = frozenset(('zal/refund-invocation/2', 'zal/count-budget/2',
                                  'zal/observation-resource-policy/2'))

SCHEMA = "zal/result/1"
RESULTS = ("holds", "holds-vacuously", "refuted", "unknown", "unsupported")
ATTEMPTS = ("candidate-rejected", "process or checker failure",
            "invalid or stale evidence", "missing obligation",
            "unresolved dependency", "budget", "search incomplete")
UNSUPPORTED = ("not implemented", "outside every admitted cell",
               "trap-bearing model for a new temporal or game query",
               "owner-dependent fairness", "unrealizable fairness")
BINDINGS = ("source", "elaborated_model", "claim", "semantics", "observers",
            "domains", "arena", "fairness_event_mapping", "reductions",
            "obligations", "certificates", "checkers", "python_dependencies",
            "interpreter")
EVIDENCE = ("exhaustive", "CarcaraChecked", "certificate-checked", "kernel-checked",
            "solver-attested", "observed")
PAYLOADS = ("counterexample", "fair lasso", "counterstrategy", "strategy")
REFUND_ROUTE = "refund-observation-recovery/1"
FAIR_GAME_WARNING = "A player may satisfy this legacy fair-game result by falsifying a recurrence assumption."


def json_text(value, **formatting):
    """One numeric retention boundary for canonical bytes and formatted views.

    Projection is not admission: rejected numbers become inert objects and must
    still fail the route's numeric or exact-source checks. Finite admitted data
    and strings (including original receipt JSON) keep their exact values.
    """
    return json.dumps(rejected_numbers(value), allow_nan=False, **formatting)


def encode(value):
    return (json_text(value, sort_keys=True, ensure_ascii=True,
                      separators=(",", ":")) + "\n").encode()


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else encode(value)).hexdigest()


class Refusal(ValueError):
    def __init__(self, obligation, message):
        self.obligation = obligation
        self.message = message
        super().__init__(f"{obligation}: {message}")


def require(ok, obligation, message):
    if not ok:
        raise Refusal(obligation, message)


def number(value, *, minimum=0, maximum=None, integer=False):
    """Admit exact JSON numbers, checking integer bounds without coercion.

    Booleans are not numbers here. Only floats reach isfinite; arbitrary-sized
    integers can never overflow a hidden conversion in math.isfinite.
    """
    if type(value) not in ((int,) if integer else (int, float)):
        return False
    if minimum is not None and value < minimum:
        return False
    upper = maximum if maximum is not None else (None if integer else MAX_FINITE_REAL)
    if upper is not None and value > upper:
        return False
    if not integer and value < -MAX_FINITE_REAL:
        return False
    return type(value) is int or math.isfinite(value)


def rejected_numbers(value, *, reject_nonfinite=False):
    """Retain rejected numeric metadata as inert, canonical JSON data.

    Retention can precede validation, including hashing an incoming envelope.
    The tagged object remains inadmissible as a number; it cannot repair evidence.
    Receipt strings are retained verbatim, including their original JSON tokens.
    Out-of-range integers use exact hexadecimal text, which does not depend on
    Python's decimal integer-string conversion limit.

    The validator can reject nonfinite decoded provenance before comparison,
    preserving its registered malformed-candidate classification. The iterative
    walk adds no Python recursion-depth limit to the existing JSON encoder.
    Its frames, active-container set and projected containers are invocation-owned.
    """
    root = [None]
    frames = [(iter(((0, value),)), root, None, False)]
    active = set()
    while frames:
        items, target, owner, exact_integers = frames[-1]
        try:
            key, item = next(items)
        except StopIteration:
            frames.pop()
            if owner is not None:
                active.remove(owner)
            continue
        if type(item) is int and not exact_integers and not number(item, minimum=None):
            target[key] = dict(schema='zal/rejected-number/1', value=hex(item))
        elif type(item) is float and not math.isfinite(item):
            if reject_nonfinite:
                raise ValueError('nonfinite numeric provenance')
            target[key] = dict(schema='zal/rejected-number/1',
                value='nan' if math.isnan(item) else '+infinity' if item > 0 else '-infinity')
        elif type(item) in (dict, list, tuple):
            identity = id(item)
            if identity in active:
                raise ValueError('Circular reference detected')
            projected = {} if type(item) is dict else [None] * len(item)
            target[key] = projected
            active.add(identity)
            children = iter(item.items()) if type(item) is dict else enumerate(item)
            frames.append((children, projected, identity, exact_integers or
                           type(item) is dict and type(item.get('schema')) is str and
                           item['schema'] in EXACT_INTEGER_SCHEMAS))
        else:
            target[key] = item
    return root[0]


@dataclass(frozen=True)
class Record:
    """Owned canonical bytes prevent input and output aliases from changing meaning."""
    raw: bytes

    def __post_init__(self):
        require(type(self.raw) is bytes, "results.binding", "immutable owned bytes required")

    @classmethod
    def of(cls, value):
        return cls(encode(value))

    def wire(self):
        return json.loads(self.raw)

    @property
    def sha256(self):
        return digest(self.raw)


def bind(values):
    require(set(values) == set(BINDINGS), "results.binding", "mandatory binding coverage")
    return {key: {"schema": "zal/result-binding/1", "sha256": digest(values[key])}
            for key in BINDINGS}


def reason_for(attempt):
    require(attempt in ATTEMPTS, "results.attempt", "unregistered attempt status")
    return {"candidate-rejected": "certificate rejected", "budget": "budget"}.get(
        attempt, "search incomplete")


def budget_record(*, limit_name, allowance, observed, unit, coverage, measurement, exact_counts=False):
    """Search work, checker work and whole-run times are distinct measurements."""
    require(number(allowance, integer=exact_counts and unit != 'seconds'),
            "results.budget_record", "invalid allowance")
    require(number(observed, integer=exact_counts and unit != 'seconds'),
            "results.budget_record", "observed usage required")
    require(all(type(s) is str and s for s in (limit_name, unit, coverage, measurement)),
            "results.budget_record", "name, unit, incomplete coverage and measurement required")
    return dict(**({'schema': 'zal/count-budget/2'} if exact_counts else {}),
                limit_name=limit_name, allowance=allowance, observed=observed,
                unit=unit, complete=False, incomplete_coverage=coverage, measurement=measurement)


def make(result, *, bindings, scope, nodes=(), obligations=(), attempt=None,
         reason=None, payload=None, budget=None, legacy=(), vacuity=None,
         human_agreement="pending", realization="not qualified", legacy_fair_game=False):
    require(result in RESULTS, "results.result", "unregistered result")
    require(set(bindings) == set(BINDINGS), "results.binding", "mandatory binding coverage")
    require(all(type(v) is dict and v.get("schema") == "zal/result-binding/1" and
                type(v.get("sha256")) is str and
                len(v["sha256"]) == hashlib.sha256().digest_size * 2 and
                all(c in "0123456789abcdef" for c in v["sha256"])
                for v in bindings.values()), "results.binding", "versioned hashes required")
    require(attempt is None or attempt in ATTEMPTS, "results.attempt", "unregistered attempt")
    if result == "unknown":
        require(attempt in ATTEMPTS, "results.attempt", "unknown requires an attempt status")
        require(reason is None or reason == reason_for(attempt), "results.reason", "reason mismatch")
        reason = reason_for(attempt)
    elif result == "unsupported":
        require(reason in UNSUPPORTED and attempt is None, "results.route", "unsupported reason")
    else:
        require(attempt is None and reason is None, "results.attempt", "settled result has no failed attempt")
    if result in ("holds", "holds-vacuously", "refuted"):
        require(not any(node.get("open_premises") for node in nodes) and
                not any(obligation.get("status") == "open" for obligation in obligations),
                "results.premise_closure", "an open premise prevents a settled result")
    require(result != "holds-vacuously" or bool(vacuity), "results.vacuity", "query-specific emptiness evidence required")
    require(attempt != "budget" or budget is not None, "results.budget_record", "budget stop needs measured usage")
    require(payload is None or set(payload) == {"kind", "value"} and payload["kind"] in PAYLOADS,
            "results.payload", "payload kind")
    for node in nodes:
        require(node.get("evidence") in EVIDENCE and "assumptions" in node and "obligation" in node,
                "results.evidence", "evidence strength and trusted assumptions required")
        if node["evidence"] == "certificate-checked":
            require(bool(node.get("checker")) and bool(node.get("trusted_encoding")),
                    "results.evidence", "certificate checker and encoding required")
        if node["evidence"] == "observed":
            require("horizon" in node, "results.evidence", "observation horizon required")
    require(all(type(raw) is bytes for raw in legacy), "results.legacy_bytes", "original receipt bytes required")
    return Record.of(dict(schema=SCHEMA, result=result, attempt_status=attempt, reason=reason,
                          bindings=bindings, scope=scope, evidence=list(nodes),
                          obligations=list(obligations), payload=payload, budget=budget,
                          vacuity=vacuity, legacy_receipts=[dict(sha256=digest(raw), bytes=len(raw)) for raw in legacy],
                          human_agreement=human_agreement, realization=realization,
                          execution_authority="none", freshness="current" if attempt is None else "unestablished",
                          warnings=[FAIR_GAME_WARNING] if legacy_fair_game else []))


def unknown(attempt, obligation, *, bindings, scope, detail, **kwargs):
    return make("unknown", bindings=bindings, scope=scope, attempt=attempt,
                obligations=[dict(name=obligation, status="open", detail=detail)], **kwargs)


def normalize_legacy(raw, *, route, replayed, premise_closed, bindings, scope,
                     nodes=(), budget=None, failure=None, legacy_fair_game=False):
    """Pure route mapping, called only after the route's independent replay.

The replay outcome is an input of this core, never extracted from the status.
The host/adapter owns replay and premise closure. A failed policy has a different
claim binding and cannot enter the existence route as a losing certificate.
"""
    require(type(raw) is bytes, "results.legacy_bytes", "original bytes required")
    if failure:
        attempt, obligation, detail = failure
        return unknown(attempt, obligation, bindings=bindings, scope=scope, detail=detail,
                       legacy=[raw], budget=budget)
    require(route == REFUND_ROUTE, "results.route", "no implicit mapping for other legacy routes")
    receipt = json.loads(raw)
    status = receipt.get("status")
    if status == "UNKNOWN":
        return unknown("budget" if budget else "search incomplete", "results.budget_record" if budget else "results.search",
                       bindings=bindings, scope=scope, detail=receipt.get("stop", "search incomplete"),
                       legacy=[raw], budget=budget)
    require(status in ("CHECKED", "UNREALIZABLE"), "results.route", "no registered legacy mapping")
    if not replayed:
        return unknown("unresolved dependency", "results.replay", bindings=bindings, scope=scope,
                       detail="independent replay open", legacy=[raw])
    if not premise_closed:
        return unknown("unresolved dependency", "results.premise_closure", bindings=bindings, scope=scope,
                       detail="adapter.validate open", legacy=[raw])
    kind = "strategy" if status == "CHECKED" else "counterstrategy"
    return make("holds" if status == "CHECKED" else "refuted", bindings=bindings, scope=scope,
                nodes=nodes, payload=dict(kind=kind, value=receipt["packet"]), legacy=[raw],
                legacy_fair_game=legacy_fair_game)


def check_binding(expected, actual, *, bindings, scope):
    if encode(expected) != encode(actual):
        return unknown("invalid or stale evidence", "results.binding", bindings=bindings,
                       scope=scope, detail="expected meaning or artifact bytes changed")
    return None
