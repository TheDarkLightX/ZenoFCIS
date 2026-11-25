"""Full-table oracle and isolated Exact producer fixtures for the scored tests."""
import json
from types import MappingProxyType
from typing import NamedTuple

import meta_gate
import meta_gate_registry
from meta_gate_scores import (ENCODINGS, REFLECTED_INTEGER, ScoreAdmission, ScoreEndpoint,
                              ScoreRefused, ScoredCase, definition_sha256, scored_scope)


class FiniteScoreProblem(NamedTuple):
    """A full candidate domain and a total integer objective table (None rejects a candidate).

    Each condition is a pair (budget, cost table over the full domain). Regret is measured
    against the best eligible candidate in the original domain, independently in each frame.
    An optimal-in-every-model condition has budget zero.
    """

    domain: tuple
    objective: tuple
    conditions: tuple = ()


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



def fixture_definition(problem):
    """Canonical source bytes for the finite fixture."""
    return json.dumps(problem, separators=(',', ':')).encode()


def _reflected_frame(source_definition):
    domain, objective, conditions = json.loads(source_definition)
    return FiniteScoreProblem(
        tuple(-w for w in domain),
        tuple((-w, score) for w, score in objective),
        tuple((budget, tuple((-w, cost) for w, cost in costs))
              for budget, costs in conditions),
    )


class Fixture:
    PRODUCER = 'test:score-producer'

    def __init__(self):
        self.reads = []
        self.producers = MappingProxyType({self.PRODUCER: self.producer})
        self.require = meta_gate._make_gate(self.producers.get)
        self.registry = meta_gate_registry
        self.receipts = MappingProxyType({})

    def prepare(self, source, target, family, *, variant=None, side='source', target_variant=None):
        self.reads.clear()
        source_definition = fixture_definition(source)
        target_definition = ENCODINGS[REFLECTED_INTEGER].target_definition(source_definition)
        if target_variant is None:
            reflected = _reflected_frame(source_definition)
            if target != reflected:
                raise ValueError('independent replay requires the independent-frame variant')
            target = reflected
        elif target_variant != 'independent-frame':
            raise ValueError('unknown target variant')
        if variant == 'other-definition':
            if side == 'source':
                source_definition += b'different frame'
            else:
                target_definition += b'different frame'
        endpoints, receipts = {}, {}
        for role, problem, definition in (
            ('source', source, source_definition), ('target', target, target_definition),
        ):
            producer = self.PRODUCER
            flag = variant if side == role else None
            receipt = role.encode()
            accepted_count = None
            try:
                if role == 'source':
                    certificate_rows = finite_score_enumeration(problem, family)
                    read = self._point_reader(certificate_rows)
                    accepted_count = len(certificate_rows)
                else:
                    read = self._target_reader(problem)
            except (TypeError, ValueError) as error:
                result = ScoreRefused(str(error) if isinstance(error, ScoreRefused)
                                      else 'score-definition-incomplete')
            else:
                result = ScoreAdmission('exact', 'full-enumeration', family,
                                        definition_sha256(definition), read, accepted_count)
                if flag == 'unregistered':
                    producer = 'test:unknown'
                if flag in ('unchecked', 'bounded'):
                    result = result._replace(evidence=flag)
                if flag == 'weak-certificate':
                    result = result._replace(certificate='weak')
                if flag == 'exact-replay':
                    result = result._replace(certificate='exact-replay')
                if flag == 'wrong-family':
                    result = result._replace(family='some-other-family')
                if flag == 'wrong-scope':
                    result = result._replace(recorded_scope='another definition')
                if flag == 'producer-refusal':
                    result = ScoreRefused('producer-private-rule')
                if flag == 'reader-refusal':
                    def refuse(*_):
                        raise ScoreRefused('producer-private-rule')
                    result = result._replace(read=refuse)
            if flag != 'unissued-receipt':
                receipts[(definition, receipt, family, REFLECTED_INTEGER, role)] = result
            endpoints[role] = ScoreEndpoint(producer, definition, receipt)
        self.receipts = MappingProxyType(receipts)
        return ScoredCase(endpoints['source'], endpoints['target'])

    def producer(self, definition, receipt, family, encoding, side):
        result = self.receipts.get((definition, receipt, family, encoding, side))
        if isinstance(result, ScoreRefused):
            raise result
        return result

    def _point_reader(self, accepted):
        table = MappingProxyType(dict(accepted))
        if len(accepted) != len(table):
            raise ScoreRefused('duplicate-accepted-witness')

        def score(witness):
            self.reads.append(('source', witness))
            return table.get(witness)

        return score

    def _target_reader(self, problem):
        if type(problem) is not FiniteScoreProblem:
            raise ValueError('expected finite definition')
        domain, objectives, conditions = problem
        if type(domain) is not tuple or any(type(w) is not int for w in domain):
            raise ValueError('expected finite domain')
        scores = checked_table(objectives, (int, type(None)))
        universe = set(domain)
        if scores.keys() != universe:
            raise ValueError('incomplete objective table')
        budgets, rows = [], []
        for budget, costs in conditions:
            table = checked_table(costs, (int,))
            if table.keys() != universe:
                raise ValueError('incomplete condition table')
            budgets.append(budget)
            rows.append(table)
        raw = tuple((w, scores[w], tuple(table[w] for table in rows)) for w in domain)

        def enumerate_target():
            self.reads.append(('target', None))
            return tuple(budgets), raw

        return enumerate_target

    def pin(self, checker, case, family):
        return scored_scope(case, family, self.registry.REGISTRY[checker]['encoding'])

    def ask(self, checker, question, case, family, *, pin='compute', zero=False):
        if pin == 'compute':
            pin = self.pin(checker, case, family) if type(case) is ScoredCase else None
        try:
            return self.require(checker, question, family=family,
                                score_context=case, recorded_scope=pin, zero_gap_bound=zero)
        except meta_gate.MetaMoveRefused as refused:
            return refused.rule


def reflected_problem(source):
    """Reference transform, independent of the production encoding registry."""
    return FiniteScoreProblem(
        tuple(-w for w in source.domain),
        tuple((-w, score) for w, score in source.objective),
        tuple((budget, tuple((-w, cost) for w, cost in costs))
              for budget, costs in source.conditions),
    )


def answer_agrees(question, answer, accepted):
    """Check the scored answer's wire type and meaning against a full source enumeration."""
    if question == 'existence':
        return type(answer) is int and answer in accepted if accepted else answer is None
    best = min(accepted.values(), default=None)
    ties = {w for w, score in accepted.items() if score == best}
    if question == 'one-optimum':
        return type(answer) is int and answer in ties if ties else answer is None
    if question == 'all-ties':
        return (type(answer) is tuple and len(answer) == len(ties) and
                all(type(witness) is int for witness in answer) and set(answer) == ties)
    if question == 'count':
        return type(answer) is int and answer == len(ties)
    if question == 'bound':
        return type(answer) is type(best) and answer == best
    raise ValueError(question)


def scored_admission_agrees(question, admission, accepted, *, zero):
    """Check the fixture admission's answer, evidence, claim and gap."""
    return (answer_agrees(question, admission['answer'], accepted) and
            admission['evidence'] == 'exact' and
            admission['claim'] == ('bounded' if zero else 'exact') and
            (type(admission.get('gap')) is int and admission['gap'] == 0 if zero
             else 'gap' not in admission))
