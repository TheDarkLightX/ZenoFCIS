"""The meta-move admission gate and its run-time transport score checks.

A meta move uses earlier evidence to give a verdict, prune, reuse or transport. A site may do that
only through `require(checker, question)`: the checker must be registered in
`meta_gate_registry.py`, where its declaration is fixed in source. The caller names the question
and supplies any family or comparison inputs the entry needs. The gate derives the scope
relation from the recorded scope and the current scope. A registered scope function computes
the current scope from the current case inputs. For a scored transport, the gate also runs
the registered enumerator on both problem definitions and checks the pinned maps before
admitting an answer.

`kind_verdict` is the decision table of the Lean rulebook (`proofs/meta-kernel`, `Gate.gate`).
`test_meta_gate.py` compares it with the Lean-computed table on every
well-formed moves. `MEANINGS` gives one sentence per word, the same sentences the Lean table tool
prints; each says what the Lean definition says. A declaration is true or false by those sentences,
whatever the word suggests in ordinary speech: `exact-replay` means the retained list is the
original list, not that some computation was replayed.

A declaration is ten words:
  family       the candidates the question is asked over
  question     what the caller reads from the answer
  certificate  what the checker establishes about the original and the retained list
  shape        how the retained list was made from the original list
  evidence     the label of the earlier evidence
  claim        the label claimed for the result
  bridge       whether a separate proof carries a non-exact label across
  scope        how the evidence's scope relates to the scope it is used in
  polarity     what a transport carries back: a witness or an absence
  transport    whether the candidates are changed, and with what proof

The family fixes what the certificate words are about (Lean `Family.admits_iff_sound_in_family`).
The answer is read over the retained family members; a checker whose retained list is the family
itself says so. In the gate an unscored transport serves existence only. Scored transports use
the target's own scores and decode its answer. The count question counts minimizing occurrences
and uses the accepted-witness count theorem only with the score check.
"""
import json
from types import MappingProxyType

from meta_gate_scores import ScoredCase, checked_table, scored_scope

QUESTIONS = ('one-optimum', 'all-ties', 'ordered-minimizers', 'count', 'witness-identity',
             'existence', 'bound')
CERTIFICATES = ('weak', 'strict', 'exact-replay', 'full-enumeration')
SHAPES = ('set-level', 'literal-filter')
LABELS = ('exact', 'bounded', 'estimated', 'unchecked')
BRIDGES = (False, True)
SCOPES = ('same', 'revalidated', 'changed')
POLARITIES = ('positive', 'negative')
TWO_WAY_KEEPS_SCORES = 'two-way-keeps-scores'
ONE_TO_ONE_KEEPS_SCORES = 'one-to-one-keeps-scores'
TRANSPORTS = ('none', 'one-way', 'two-way', 'one-to-one',
              TWO_WAY_KEEPS_SCORES, ONE_TO_ONE_KEEPS_SCORES)
FAMILIES = ('all-candidates', 'optimal-in-every-model', 'within-budget-in-every-world')
FIELDS = {'question': QUESTIONS, 'certificate': CERTIFICATES, 'shape': SHAPES, 'evidence': LABELS,
          'claim': LABELS, 'bridge': BRIDGES, 'scope': SCOPES, 'polarity': POLARITIES,
          'transport': TRANSPORTS}

ADMITTED = 'admitted'
MALFORMED = 'malformed-move'  # not a Lean verdict: Lean's types cannot state a malformed move

MEANINGS = {
    'question': {
        'one-optimum': 'Every optimum of the retained family members is an optimum of the original family members, and the retained family is nonempty whenever the original family is.',
        'all-ties': 'The retained family members and the original family members have the same optima.',
        'ordered-minimizers': 'The minimizing occurrences of the retained family members are those of the original family members, in the same order and number.',
        'count': 'The retained family members and the original family members have the same number of minimizing occurrences.',
        'witness-identity': 'The first minimizing occurrence of the retained family members is the first minimizing occurrence of the original family members.',
        'existence': 'The retained family is nonempty exactly when the original family is.',
        'bound': 'Every lower bound on the scores of the retained family members holds for the original family members, and whenever a retained family member scores at most some value, an original family member scores at most that value.'},
    'certificate': {
        'weak': 'Every retained candidate is an original candidate, and every dropped family member has a retained family member that scores no worse.',
        'strict': 'Every retained candidate is an original candidate, and every dropped family member has a retained family member that scores strictly better. When all family members score the same, this says that no family member is dropped.',
        'exact-replay': 'The retained list is the original list: the same candidates in the same order and number, each with the same score. Through a decoder: decoding the retained list gives the original list and keeps every score.',
        'full-enumeration': 'The retained list has exactly the members of the original list. Order and number of occurrences are not asserted.'},
    'shape': {
        'set-level': 'Nothing is asserted about how the retained list was made from the original list.',
        'literal-filter': 'The retained list is the original list filtered by a test on candidates.'},
    'label': {
        'exact': "A checked answer of the question's own exact predicate.",
        'bounded': 'A checked bound has its own predicate or is a checked exact answer with gap zero. A bounded claim serves a bound question.',
        'estimated': 'An estimate with a stated error and failure probability, with a predicate of its own. No rule of the library models it.',
        'unchecked': 'No evidence.'},
    'bridge': {
        'no-bridge': 'No separate proof carries a non-exact label across.',
        'bridge': "A separate proof carries answers of the evidence's label back as answers of the same label."},
    'scope': {
        'same': 'Everything the judge reads on this evidence is unchanged: the recorded scope equals the current scope, field by field.',
        'revalidated': 'The scope changed and the registered checker checked the evidence again in the new scope. Nothing is carried over.',
        'changed': 'The scope changed and nothing was checked again.'},
    'polarity': {
        'positive': 'A witness is carried back.',
        'negative': 'An absence of witnesses is carried back.'},
    'transport': {
        'none': 'The candidates are not changed. An exact transport is also declared this way, by its exact-replay certificate.',
        'one-way': 'A decoder with a proof from the target judge to the source judge. This transport serves existence only, carrying witnesses back.',
        'two-way': 'A one-way transport plus a map of witnesses the other way that the target judge accepts. This transport serves existence only, carrying witnesses and absences back.',
        'one-to-one': 'A two-way transport whose decoder is one-to-one on accepted target witnesses and onto the accepted source witnesses. This transport serves existence only.',
        TWO_WAY_KEEPS_SCORES: 'A two-way transport with equal scores along the decoder on every accepted target witness and along the encoder on every accepted source witness.',
        ONE_TO_ONE_KEEPS_SCORES: 'A one-to-one transport with equal scores along the decoder on every accepted target witness.'},
    'family': {
        'all-candidates': 'Every candidate of the original list.',
        'optimal-in-every-model': 'The candidates that are optimal, among the original list, in every selected model.',
        'within-budget-in-every-world': 'The candidates whose regret is within the budget of every world. A zero budget asks for an optimal completion in every world.'},
}


def certificate_serves(question, certificate, shape):
    """Lean `MetaKernel.admits`; exact by `admits_iff_sound`, and for every family by
    `Family.admits_iff_sound_in_family`."""
    if question in ('one-optimum', 'existence', 'bound'):
        return True
    if certificate == 'weak':
        return False
    if question == 'all-ties' or certificate == 'exact-replay':
        return True
    return shape == 'literal-filter'


def label_carries(evidence, claim, bridge):
    """Lean `Gate.labelAdmits`; exact by `labelAdmits_iff`."""
    if evidence == 'exact' and claim == 'bounded':
        return True
    return evidence == claim and (evidence == 'exact' or bridge)


def scope_carries(scope):
    """Lean `Gate.reuseAdmits`; exact by `reuseAdmits_iff`."""
    return scope != 'changed'


def transport_carries(question, polarity, transport):
    """Lean `Gate.transportAdmits`, supported by `existenceTransportAdmits_iff` and
    `scoredTransport_sound`. Polarity distinguishes witnesses and absences for existence."""
    if transport == 'none':
        return True
    if question == 'existence':
        return not (polarity == 'negative' and transport == 'one-way')
    if transport == TWO_WAY_KEEPS_SCORES:
        return question in ('one-optimum', 'bound')
    if transport == ONE_TO_ONE_KEEPS_SCORES:
        return question in ('one-optimum', 'all-ties', 'count', 'bound')
    return False


def _map_keeps_scores(original, checked, mapping):
    """Look up each witness in the pinned map and compare its accepted image's integer score."""
    return all(original.get(mapping.get(witness)) == score for witness, score in checked)


def check_two_way_scores(source, target, decode, encode):
    """Both maps must land in the opposite accepted family and keep scores."""
    if _map_keeps_scores(dict(source), target, decode) and _map_keeps_scores(dict(target), source, encode):
        return ADMITTED
    return 'score-check-refused'


def check_one_to_one_scores(source, target, decode, _encode):
    """The decoder must be a score-preserving bijection of distinct accepted witnesses."""
    source_scores = dict(source)
    if len(source_scores) != len(source) or len(dict(target)) != len(target):
        return 'duplicate-accepted-witness'
    if (_map_keeps_scores(source_scores, target, decode) and
            len(source) == len(target) == len({decode[witness] for witness, _ in target})):
        return ADMITTED
    return 'score-check-refused'


SCORE_CHECKS = MappingProxyType({
    TWO_WAY_KEEPS_SCORES: check_two_way_scores,
    ONE_TO_ONE_KEEPS_SCORES: check_one_to_one_scores,
})


def kind_verdict(move):
    """The decision table (Lean `Gate.gate`) on nine declared words: 'admitted' or the name of the
    first rule that refuses. This is not an admission; `require` is."""
    if type(move) is not dict or set(move) != set(FIELDS):
        return MALFORMED
    for field, words in FIELDS.items():
        # `type(...) is` keeps True from passing as 1 and 1 from passing as True.
        if not any(type(move[field]) is type(word) and move[field] == word for word in words):
            return MALFORMED
    if move['evidence'] == 'unchecked':
        return 'unchecked-evidence'
    if not label_carries(move['evidence'], move['claim'], move['bridge']):
        return 'label-refused'
    if not scope_carries(move['scope']):
        return 'scope-changed'
    if not transport_carries(move['question'], move['polarity'], move['transport']):
        return 'transport-refused'
    if not (move['claim'] == 'exact' or move['question'] == 'bound') or (
            move['claim'] == 'estimated' and move['transport'] in SCORE_CHECKS):
        return 'claim-is-not-an-answer'
    if not certificate_serves(move['question'], move['certificate'], move['shape']):
        return 'certificate-does-not-serve-question'
    return ADMITTED


def scope_relation(recorded, current):
    """'same' when two scope objects are equal field by field as canonical JSON, else 'changed'
    (Lean `Reuse.reuse_of_footprint`: evidence carries over between versions with one footprint)."""
    if type(recorded) is not dict or type(current) is not dict:
        return 'changed'
    canonical = lambda value: json.dumps(value, sort_keys=True, separators=(',', ':'))
    return 'same' if canonical(recorded) == canonical(current) else 'changed'


class MetaMoveRefused(ValueError):
    """A proposed meta move that the gate refused; `rule` names the refusing rule."""

    def __init__(self, rule, checker, question):
        super().__init__(f'meta-move-refused: {rule} ({checker}, {question})')
        self.rule = rule
        self.checker = checker
        self.question = question


def _require_scored(entry, checker, question, family, case, recorded_scope):
    score_check = entry.get('score_check')
    if score_check is not SCORE_CHECKS[entry['transport']]:
        raise MetaMoveRefused('score-check-not-registered', checker, question)
    provider = entry.get('score_provider')
    if provider is None:
        raise MetaMoveRefused('score-provider-not-registered', checker, question)
    if case is None:
        raise MetaMoveRefused('score-context-required', checker, question)
    if type(case) is not ScoredCase or type(case.scope) is not str or not case.scope:
        raise MetaMoveRefused('score-check-refused', checker, question)
    if recorded_scope is None:
        raise MetaMoveRefused('score-scope-required', checker, question)
    try:
        source = provider(case.source, family)
        target = provider(case.target, family)
        decode = checked_table(case.decode, (int,))
        if (entry['transport'] == TWO_WAY_KEEPS_SCORES) != (case.encode is not None):
            raise ValueError('encoder does not match the transport kind')
        encode = checked_table(case.encode, (int,)) if case.encode is not None else None
        binding = scored_scope(case, family)
        scope = scope_relation(recorded_scope, binding)
    except (TypeError, ValueError) as error:
        raise MetaMoveRefused('score-check-refused', checker, question) from error
    if scope != 'same':
        raise MetaMoveRefused('scope-changed', checker, question)
    score_verdict = score_check(source, target, decode, encode)
    if score_verdict != ADMITTED:
        raise MetaMoveRefused(score_verdict, checker, question)
    return MappingProxyType(binding)


def require(checker, question, *, family=None, recorded_scope=None, current_scope=None,
            scope_context=None, score_context=None, zero_gap_bound=False):
    """Admit the use of a registered checker's evidence for `question`, or raise `MetaMoveRefused`.

    The declaration comes from the registry. The caller names the question, and the family only
    when the checker is registered for several. A comparison takes the recorded scope and
    the positional inputs (`scope_context`) for the registered scope function. Entries without
    a scope function take the caller's current scope object for an ordinary scope comparison.
    A scored transport takes a `ScoredCase` and the expected `recorded_scope`. The registered
    provider computes the complete families and the gate evaluates the maps in the pinned case.
    Returns the admitted declaration. `zero_gap_bound` requests the Bounded claim with gap
    zero from a registered Exact result for the bound question.
    """
    from meta_gate_registry import REGISTRY
    entry = REGISTRY.get(checker) if type(checker) is str else None
    if entry is None:
        raise MetaMoveRefused('unregistered-checker', checker, question)
    if type(zero_gap_bound) is not bool:
        raise MetaMoveRefused(MALFORMED, checker, question)
    families = entry['family']
    if family is None and len(families) == 1:
        family = families[0]
    if type(family) is not str or family not in families:
        raise MetaMoveRefused('family-not-declared-by-checker', checker, question)
    if entry['scope'] == 'compare':
        scope_function = entry['scope_function']
        if scope_function is not None:
            current_scope = None
            if scope_context is not None:
                try:
                    current_scope = scope_function(*scope_context)
                except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
                    raise MetaMoveRefused('scope-computation-failed', checker, question) from error
        if recorded_scope is None or current_scope is None:
            raise MetaMoveRefused('scope-objects-required', checker, question)
        scope = scope_relation(recorded_scope, current_scope)
    else:
        scope = entry['scope']
    move = {'question': question, 'certificate': entry['certificate'], 'shape': entry['shape'],
            'evidence': entry['evidence'], 'claim': 'bounded' if zero_gap_bound else entry['claim'],
            'bridge': entry['bridge'],
            'scope': scope, 'polarity': entry['polarity'], 'transport': entry['transport']}
    verdict = kind_verdict(move)
    if verdict != ADMITTED:
        raise MetaMoveRefused(verdict, checker, question)
    if zero_gap_bound and move['evidence'] != 'exact':
        raise MetaMoveRefused('label-refused', checker, question)
    admission = {'checker': checker, 'family': family, **move}
    if move['transport'] in SCORE_CHECKS:
        admission['score_scope'] = _require_scored(entry, checker, question, family,
                                                   score_context, recorded_scope)
    if zero_gap_bound:
        admission['gap'] = 0
    return admission


def gate(move):
    """A free-form declaration is refused. Before fix round 1 this function decided nine words
    chosen by the caller; an admission now needs a registered checker (`require`)."""
    return MALFORMED if kind_verdict(move) == MALFORMED else 'unregistered-declaration'
