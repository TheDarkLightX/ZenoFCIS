"""The exact finite problem definitions supported by the scored meta-gate."""

from hashlib import sha256
import json
from typing import NamedTuple


class FiniteScoreProblem(NamedTuple):
    """A full candidate domain and a total integer objective table (None rejects a candidate).

    Each condition is a pair (budget, cost table over the full domain). Regret is measured
    against the best eligible candidate in the original domain, independently in each frame.
    An optimal-in-every-model condition has budget zero.
    """

    domain: tuple
    objective: tuple
    conditions: tuple = ()


class ScoredCase(NamedTuple):
    """The current case. Maps are tables keyed by witness ID."""

    scope: str
    source: FiniteScoreProblem
    target: FiniteScoreProblem
    decode: tuple
    encode: tuple | None = None


def checked_table(rows, value_types):
    if type(rows) is not tuple or any(
        type(row) is not tuple or len(row) != 2 or
        type(row[0]) is not int or type(row[1]) not in value_types
        for row in rows
    ):
        raise ValueError('expected a witness table')
    table = dict(rows)
    if len(table) != len(rows):
        raise ValueError('witness table repeats a key')
    return table


def finite_score_enumeration(problem, family):
    """Judge every candidate using the registered finite definition and return its scored family."""
    if type(problem) is not FiniteScoreProblem:
        raise ValueError('expected an Exact finite problem definition')
    domain, objective, conditions = problem
    if type(domain) is not tuple or any(type(witness) is not int for witness in domain):
        raise ValueError('expected the finite candidate domain')
    universe = set(domain)
    scores = checked_table(objective, (int, type(None)))
    if scores.keys() != universe:
        raise ValueError('objective must cover the full domain')
    if type(conditions) is not tuple or (family == 'all-candidates' and conditions):
        raise ValueError('conditions do not match the family')
    eligible = tuple(witness for witness in domain if scores[witness] is not None)
    accepted = eligible
    for condition in conditions:
        if type(condition) is not tuple or len(condition) != 2:
            raise ValueError('expected a regret budget and a cost table')
        budget, rows = condition
        if (type(budget) is not int or budget < 0 or
                (family == 'optimal-in-every-model' and budget != 0)):
            raise ValueError('regret budget does not match the family')
        costs = checked_table(rows, (int,))
        if costs.keys() != universe:
            raise ValueError('condition must cover the full domain')
        if eligible:
            best = min(costs[witness] for witness in eligible)
            accepted = tuple(witness for witness in accepted if costs[witness] - best <= budget)
    return tuple((witness, scores[witness]) for witness in accepted)


def scored_scope(case, family):
    """Derive the pin to compare with the expected scope of an Exact finite case."""
    def digest(value):
        return sha256(json.dumps(value, separators=(',', ':')).encode('ascii')).hexdigest()

    return {'format': 'meta-gate/finite-score-problem/1', 'family': family, 'scope': case.scope,
            'source_sha256': digest(case.source), 'target_sha256': digest(case.target),
            'decoder_sha256': digest(case.decode),
            'encoder_sha256': digest(case.encode) if case.encode is not None else None}
