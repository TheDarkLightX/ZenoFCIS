"""The exact endpoint protocol and source-registered scored encodings."""

from hashlib import sha256
from types import MappingProxyType
from typing import NamedTuple


class ScoreEndpoint(NamedTuple):
    """A canonical definition and a receipt for its versioned producer identity to replay."""

    producer: str
    definition: bytes
    receipt: bytes


class ScoredCase(NamedTuple):
    source: ScoreEndpoint
    target: ScoreEndpoint


class ScoreAdmission(NamedTuple):
    """A registered producer's replay verdict and reader for an endpoint.

    The stable source read(witness) returns its accepted integer score or None.
    The accepted_count snapshot counts the accepted occurrences of that same definition
    and family, with every accepted occurrence assigned its own integer ID. A source
    producer must verify this property or refuse repeated accepted IDs before issuing Exact.
    The target read() returns (budgets, rows), with one (witness, objective-or-None,
    costs) row per domain witness by protocol. The target's Exact admission is a
    consistency check. Incorrect target rows can only cause refusal or leave the
    accepted scored family intact.
    """

    evidence: str
    certificate: str
    family: str
    recorded_scope: str
    read: object
    accepted_count: int | None = None


class ScoreRefused(ValueError):
    """A producer or the target row check reports a specific definition failure."""


TWO_WAY_KEEPS_SCORES = 'two-way-keeps-scores'
ONE_TO_ONE_KEEPS_SCORES = 'one-to-one-keeps-scores'
SCORED_TRANSPORTS = frozenset((TWO_WAY_KEEPS_SCORES, ONE_TO_ONE_KEEPS_SCORES))


class Encoding(NamedTuple):
    transports: frozenset
    decode: object
    target_definition: object
    families: tuple
    licensing_theorem: str
    licensing_statement_sha256: str
    licensing_declaration_sha256: str


def _reflect(witness):
    return -witness


def _reflected_definition(source):
    # This tag is part of the canonical definition format. The target producer must
    # interpret the body as the source frame and the tag as the reflected view of it.
    return b'meta-gate/reflected-integer/1\0' + source


REFLECTED_INTEGER = 'reflected-integer/1'
# Version 9 structurally encodes Lean names throughout the compiled license pins.
SCORED_SCOPE_FORMAT = 'meta-gate/scored-case/9'
ENCODINGS = MappingProxyType({
    REFLECTED_INTEGER: Encoding(
        SCORED_TRANSPORTS, _reflect, _reflected_definition,
        ('all-candidates', 'optimal-in-every-model', 'within-budget-in-every-world'),
        'MetaKernel.RegisteredEncoding.checked_reflection_keeps_scores',
        'fda2a48f9325bb42a654f2eef4562adbc0cf6c84d1dab0986fd1062ca11e2809',
        'd8b75eb0d185660a68e6ddb731a45cf8abb03c540ba8f830f3aae04bb3eaf936',
    ),
})


def definition_sha256(definition):
    return sha256(definition).hexdigest()


def matches_source_definition(score_scope, *, producer, definition, family):
    """Bind an admitted scope to the consumer's producer, canonical bytes and family."""
    return (type(producer) is str and type(definition) is bytes and type(family) is str and
            score_scope.get('family') == family and
            score_scope.get('source_producer') == producer and
            score_scope.get('source_sha256') == definition_sha256(definition))


def scored_scope(case, family, encoding):
    """A consistency pin for the presented definitions, family, and registered encoding."""
    return {'format': SCORED_SCOPE_FORMAT, 'family': family, 'encoding': encoding,
            'licensing_statement_sha256': ENCODINGS[encoding].licensing_statement_sha256,
            'licensing_declaration_sha256': ENCODINGS[encoding].licensing_declaration_sha256,
            'source_sha256': definition_sha256(case.source.definition),
            'target_sha256': definition_sha256(case.target.definition),
            'source_producer': case.source.producer, 'target_producer': case.target.producer}


def target_scores(budgets, rows, family):
    """Apply the family test to the supplied target rows.

    Eligibility and regret comparisons use only scores, costs and budgets.
    All row IDs must be integers. The gate checks distinctness on the accepted rows.
    """
    if (type(budgets) is not tuple or (family == 'all-candidates' and budgets) or
            any(type(budget) is not int or budget < 0 or
                (family == 'optimal-in-every-model' and budget != 0) for budget in budgets)):
        raise ScoreRefused('score-definition-incomplete')
    if any(type(row) is not tuple or len(row) != 3 or type(row[0]) is not int or
           type(row[1]) not in (int, type(None)) or type(row[2]) is not tuple or
           len(row[2]) != len(budgets) or any(type(cost) is not int for cost in row[2])
           for row in rows):
        raise ScoreRefused('score-definition-incomplete')
    eligible = tuple(row for row in rows if row[1] is not None)
    if not eligible:
        return ()
    minima = tuple(min(costs[i] for _, _, costs in eligible) for i in range(len(budgets)))
    accepted = tuple((witness, score) for witness, score, costs in eligible
                     if all(cost - best <= budget for cost, best, budget in zip(costs, minima, budgets)))
    if len({witness for witness, _ in accepted}) != len(accepted):
        raise ScoreRefused('duplicate-accepted-witness')
    return accepted
