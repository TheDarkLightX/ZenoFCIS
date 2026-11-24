"""The exact endpoint protocol and source-registered scored encodings."""

from hashlib import sha256
from types import MappingProxyType
from typing import NamedTuple


class ScoreEndpoint(NamedTuple):
    """A canonical definition and a receipt for its named producer to replay."""

    producer: str
    definition: bytes
    receipt: bytes


class ScoredCase(NamedTuple):
    source: ScoreEndpoint
    target: ScoreEndpoint


class ScoreAdmission(NamedTuple):
    """A registered producer's replay verdict and Exact reader for an endpoint.

    For the source, read(witness) returns its accepted score or None. For the target,
    read() returns (budgets, rows), with one (witness, objective-or-None, costs) row per
    domain witness. The replay checks the complete definition for the requested family
    and encoding side. The source certificate binds the count of distinct accepted
    witnesses, and the source reader supplies point access. The target certificate
    binds the complete target enumeration.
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
    theorem: str
    statement_sha256: str


def _reflect(witness):
    return -witness


def _reflected_definition(source):
    # This tag is part of the canonical definition format. The target producer must
    # interpret the body as the source frame and the tag as the reflected view of it.
    return b'meta-gate/reflected-integer/1\0' + source


REFLECTED_INTEGER = 'reflected-integer/1'
ENCODINGS = MappingProxyType({
    REFLECTED_INTEGER: Encoding(
        SCORED_TRANSPORTS, _reflect, _reflected_definition,
        ('all-candidates', 'optimal-in-every-model', 'within-budget-in-every-world'),
        'MetaKernel.RegisteredEncoding.reflection_keeps_scores',
        '445b6f5b1c3469a4c2a13437f90c1c57bf0def43797188b7ca9768a764ff00cb',
    ),
})


def definition_sha256(definition):
    return sha256(definition).hexdigest()


def scored_scope(case, family, encoding):
    """A consistency pin for the presented definitions, family, and registered encoding."""
    # Version 3 binds the elaborated theorem statement instead of the axiom inventory.
    return {'format': 'meta-gate/scored-case/3', 'family': family, 'encoding': encoding,
            'statement_sha256': ENCODINGS[encoding].statement_sha256,
            'source_sha256': definition_sha256(case.source.definition),
            'target_sha256': definition_sha256(case.target.definition),
            'source_producer': case.source.producer, 'target_producer': case.target.producer}


def target_scores(budgets, rows, family):
    """Apply the family test to an Exact target's full enumeration.

    Eligibility and regret comparisons use only scores, costs and budgets.
    Relabeling distinct integer IDs by negation therefore reflects the accepted
    predicate and keeps its scores. IDs are checked for shape and distinctness.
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
