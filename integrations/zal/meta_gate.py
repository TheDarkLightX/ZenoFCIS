"""The meta-move admission gate and its run-time transport score checks.

A meta move uses earlier evidence to give a verdict, prune, reuse or transport. A site may do that
only through `require(checker, question)`: the checker must be registered in
`meta_gate_registry.py`, where its declaration is fixed in source. The caller names the question
and supplies any family or comparison inputs the entry needs. The gate derives the scope
relation from the recorded scope and the current scope. A registered scope function computes
the current scope from the current case inputs. For unscored use, the registered verifier
replays a receipt and supplies a successful verdict for the requested answer, question,
family and scope. A zero-gap bound uses the checked score of an attained Exact optimum.
The trusted verifier derives its verdict from what it checked. The caller supplies the
authoritative current scope where no scope function is registered. Production unscored
admission requires a wired receipt verifier. For a scored transport, the gate filters the
target rows, checks each decoded witness and score with the Exact source reader, and checks
distinct decoded witnesses and equal counts. The source reader and count are trusted for the
presented definition. The target's Exact admission and reflected definition bytes are
consistency checks. An Exact claim answers the presented source definition under the reader and count contract.
A nonempty zero-gap request returns the exact minimum under a Bounded claim. An empty zero-gap request
refuses with `score-answer-missing`. An ordinary bound on an empty family returns None. Before using an
answer, consumers compare the producer, SHA-256 and family in `score_scope` against their own
expected producer, canonical definition and family. For stored admissions they also compare the
admitted question and claim with the request.

`kind_verdict` is the decision table of the Lean rulebook (`proofs/meta-kernel`, `Gate.gate`).
`test_meta_gate.py` compares it with the Lean-computed table on every
well-formed move. `MEANINGS` describes the Lean rules and their intended interpretations using the
same wording as the Lean table tool. A declaration is true or false by those meanings,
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
  polarity     the declaration's witness or absence field (scored existence can answer either)
  transport    whether the candidates are changed, and with what proof

The family fixes what the certificate words are about (Lean `Family.admits_iff_sound_in_family`).
The answer is read over the retained family members; a checker whose retained list is the family
itself says so. In the gate an unscored transport serves existence only. Scored transports use
the target's own scores and decode its answer. The count question counts minimizing occurrences.
The scored reflection license uses `reflected_coverage` and score-preserving permutation to keep
that count. The accepted-witness count table is a separate result.
"""
import json
from collections.abc import Mapping
from types import MappingProxyType

import json_numbers
from meta_gate_registry import (HARD_RECORD, CheckerVerdict, _FROZEN_SCORE_PRODUCERS, _FROZEN_UNSCORED_VERIFIERS,
                                _score_producer, _unscored_verifier)
from meta_gate_scores import (ENCODINGS, ONE_TO_ONE_KEEPS_SCORES, SCORED_TRANSPORTS,
                              TWO_WAY_KEEPS_SCORES, ScoreAdmission, ScoreEndpoint, ScoreRefused,
                              ScoredCase, definition_sha256, scored_scope, target_scores)

# RFC 8259 section 6 gives this magnitude for integers interoperable across binary64 implementations.
MAX_SCOPE_INTEGER = (1 << 53) - 1

QUESTIONS = ('one-optimum', 'all-ties', 'ordered-minimizers', 'count', 'witness-identity',
             'existence', 'bound')
CERTIFICATES = ('weak', 'strict', 'exact-replay', 'full-enumeration')
SHAPES = ('set-level', 'literal-filter')
LABELS = ('exact', 'bounded', 'estimated', 'unchecked')
BRIDGES = (False, True)
SCOPES = ('same', 'revalidated', 'changed')
POLARITIES = ('positive', 'negative')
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
        'witness-identity': 'The optional first minimizing value returned by head? is equal for the retained and original family members.',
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
        'estimated': 'The intended estimate contract states an error and a failure probability. The library leaves the Estimated score predicate abstract. Outside scored transports, the abstract rules allow an Estimated bound to carry to an Estimated bound with a bridge.',
        'unchecked': 'No evidence.'},
    'bridge': {
        'no-bridge': 'No separate proof carries a non-exact label across.',
        'bridge': "A separate proof carries answers of the evidence's label back as answers of the same label."},
    'scope': {
        'same': 'Everything the judge reads on this evidence is unchanged: the recorded scope equals the current scope, field by field.',
        'revalidated': 'The scope changed and the registered checker checked the evidence again in the new scope. Nothing is carried over.',
        'changed': 'The scope changed and nothing was checked again.'},
    'polarity': {
        'positive': 'For unscored existence transport, a witness is carried back. In scored transport this is declaration metadata, and an existence answer may be a witness or absence.',
        'negative': 'For unscored existence transport, absence is carried back. In scored transport this is declaration metadata, and an existence answer may be a witness or absence.'},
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
        'within-budget-in-every-world': 'The candidates whose regret is within the budget of every world. A zero budget selects optimal completions when regret is measured from the least eligible cost in each world.'},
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
            move['claim'] == 'estimated' and move['transport'] in SCORED_TRANSPORTS):
        return 'claim-is-not-an-answer'
    if not certificate_serves(move['question'], move['certificate'], move['shape']):
        return 'certificate-does-not-serve-question'
    return ADMITTED


def _scope_string(value):
    # Strict UTF-8 encoding rejects surrogate code points, including paired ones.
    value.encode('utf-8')
    return value


def _scope_json_value(value):
    if isinstance(value, Mapping):
        result = {}
        for key, field in value.items():
            if type(key) is not str:
                raise TypeError('scope keys must be strings')
            result[_scope_string(key)] = _scope_json_value(field)
        return result
    if isinstance(value, (list, tuple)):
        return [_scope_json_value(item) for item in value]
    if type(value) is int:
        if -MAX_SCOPE_INTEGER <= value <= MAX_SCOPE_INTEGER:
            return value
        raise ValueError('scope integer is outside the interoperable range')
    if type(value) is str:
        return _scope_string(value)
    if type(value) in (bool, type(None)):
        return value
    raise TypeError('scope values must be JSON data')


_ADAPTER_ERRORS = (AttributeError, KeyError, OSError, TypeError, ValueError)


def _canonical_scope(scope):
    if not isinstance(scope, Mapping):
        return None
    try:
        return json.dumps(_scope_json_value(scope), sort_keys=True, separators=(',', ':'),
                          ensure_ascii=True, allow_nan=False).encode('utf-8')
    except (*_ADAPTER_ERRORS, RecursionError):
        return None


def _scope_relation(recorded, current):
    return 'same' if current is not None and recorded == current else 'changed'


def scope_relation(recorded, current):
    """'same' when two scope objects are equal field by field as canonical JSON, else 'changed'
    (Lean `Reuse.reuse_of_footprint`: evidence carries over between versions with one footprint)."""
    return _scope_relation(_canonical_scope(recorded), _canonical_scope(current))


class MetaMoveRefused(ValueError):
    """A proposed meta move that the gate refused; `rule` names the refusing rule."""

    def __init__(self, rule, checker, question):
        super().__init__(f'meta-move-refused: {rule} ({checker}, {question})')
        self.rule = rule
        self.checker = checker
        self.question = question


def _valid_endpoint(endpoint):
    return (type(endpoint) is ScoreEndpoint and type(endpoint.producer) is str and
            type(endpoint.definition) is bytes and type(endpoint.receipt) is bytes)


_PRODUCER_REFUSALS = frozenset(('score-definition-incomplete', 'duplicate-accepted-witness'))


def _producer_refusal(error):
    rule = str(error)
    return ScoreRefused(rule if rule in _PRODUCER_REFUSALS else 'score-source-not-exact')


def _score_admission(endpoint, family, encoding, side, lookup):
    producer = lookup(endpoint.producer)
    if producer is None:
        raise ScoreRefused('score-source-not-exact')
    try:
        admission = producer(endpoint.definition, endpoint.receipt, family, encoding, side)
    except ScoreRefused as error:
        raise _producer_refusal(error) from error
    except _ADAPTER_ERRORS as error:
        raise ScoreRefused('score-source-not-exact') from error
    if (type(admission) is not ScoreAdmission or admission.evidence != 'exact' or
            admission.certificate not in ('full-enumeration', 'exact-replay') or
            admission.family != family or admission.recorded_scope != definition_sha256(endpoint.definition) or
            not callable(admission.read)):
        raise ScoreRefused('score-source-not-exact')
    return admission


def _scored_answer(question, decoded, zero_gap_bound):
    if question == 'existence':
        return decoded[0][0] if decoded else None
    if not decoded:
        if zero_gap_bound:
            raise ScoreRefused('score-answer-missing')
        return {'all-ties': (), 'count': 0}.get(question)
    best = min(score for _, score in decoded)
    if question == 'bound':
        return best
    ties = tuple(witness for witness, score in decoded if score == best)
    if question == 'all-ties':
        return ties
    if question == 'count':
        return len(ties)
    return ties[0]


def _require_scored(entry, question, family, case, recorded_scope, zero_gap_bound, lookup):
    encoding_name = entry.get('encoding')
    encoding = ENCODINGS.get(encoding_name)
    if encoding is None or entry['transport'] not in encoding.transports:
        raise ScoreRefused('score-encoding-not-registered')
    if case is None:
        raise ScoreRefused('score-context-required')
    if type(case) is not ScoredCase or not all(_valid_endpoint(endpoint) for endpoint in case):
        raise ScoreRefused('score-case-invalid')
    if recorded_scope is None:
        raise ScoreRefused('score-scope-required')
    binding = scored_scope(case, family, encoding_name)
    if scope_relation(recorded_scope, binding) != 'same':
        raise ScoreRefused('scope-changed')
    if case.target.definition != encoding.target_definition(case.source.definition):
        raise ScoreRefused('score-encoding-mismatch')
    source = _score_admission(case.source, family, encoding_name, 'source', lookup)
    target = _score_admission(case.target, family, encoding_name, 'target', lookup)
    try:
        budgets, rows = target.read()
        rows = tuple(rows)
    except ScoreRefused as error:
        raise _producer_refusal(error) from error
    except _ADAPTER_ERRORS as error:
        raise ScoreRefused('score-definition-incomplete') from error
    decoded = []
    for witness, score in target_scores(budgets, rows, family):
        original = encoding.decode(witness)
        try:
            source_score = source.read(original)
        except ScoreRefused as error:
            raise _producer_refusal(error) from error
        except _ADAPTER_ERRORS as error:
            raise ScoreRefused('score-source-not-exact') from error
        if source_score is None:
            raise ScoreRefused('score-map-outside-family')
        if type(source_score) is not int or source_score != score:
            raise ScoreRefused('score-mismatch')
        decoded.append((original, score))
    if (type(source.accepted_count) is not int or len(decoded) != source.accepted_count or
            len({w for w, _ in decoded}) != len(decoded)):
        raise ScoreRefused('score-coverage-mismatch')
    return MappingProxyType(binding), _scored_answer(question, decoded, zero_gap_bound)


def _require_unscored(lookup, admission, scope, answer, receipt, zero_gap_bound, candidate_sha256):
    checker, question = admission['checker'], admission['question']
    if type(answer) is not bytes or type(receipt) is not bytes:
        raise MetaMoveRefused('checker-verdict-required', checker, question)
    if scope is None:
        raise MetaMoveRefused('scope-objects-required', checker, question)
    replay = lookup(checker)
    if replay is None:
        raise MetaMoveRefused('checker-not-wired', checker, question)
    try:
        verdict = replay(receipt)
    except _ADAPTER_ERRORS as error:
        raise MetaMoveRefused('checker-verdict-refused', checker, question) from error
    if type(verdict) is not CheckerVerdict or type(verdict.status) is not str or verdict.status != 'accepted':
        raise MetaMoveRefused('checker-verdict-refused', checker, question)
    expected = {'checker': checker, 'question': 'one-optimum' if zero_gap_bound else question,
                'family': admission['family'], 'scope': scope, 'answer': answer}
    if checker == HARD_RECORD:
        expected['candidate_sha256'] = candidate_sha256
    for field, want in expected.items():
        got = getattr(verdict, field)
        if type(got) is not type(want) or got != want:
            raise MetaMoveRefused(f'checker-verdict-mismatch:{field}', checker, question)
    if zero_gap_bound:
        if type(verdict.optimum_score) is not int:
            raise MetaMoveRefused('checker-optimum-required', checker, question)
        return {'answer': verdict.optimum_score, 'optimum': verdict.answer, 'bound_scope': verdict.scope}
    return {'answer': verdict.answer, 'bound_scope': verdict.scope}


def _require(lookup, unscored_lookup, checker, question, *, family=None, recorded_scope=None,
             current_scope=None, scope_context=None, score_context=None, answer=None,
             checker_receipt=None, zero_gap_bound=False):
    r"""Admit the use of a registered checker's evidence for `question`, or raise `MetaMoveRefused`.

    The declaration comes from the registry. The caller names a question the checker can answer
    from its receipt, and supplies the family when the checker is registered for several.
    A comparison takes the recorded scope and
    the positional inputs (`scope_context`) for the registered scope function. For an unscored
    admission, supply canonical answer bytes and a `checker_receipt`. The fixed registry must
    supply a verifier that replays the receipt and returns an accepted verdict for the same
    checker, question, family, answer and canonical JSON scope. An unscored admission returns those
    scope bytes as `bound_scope`. A hard-record verifier must also return the digest of the candidate
    from the replayed receipt for comparison with the current candidate. When there is no scope function,
    the caller supplies the authoritative `current_scope` object. The verifier must derive its
    verdict fields from the checked receipt and cover everything the checker reads. Encode the
    scope as a JSON object with string keys at every level, lists and tuples as arrays in order,
    and string, integer, boolean and null scalars. All string keys and values must consist of
    Unicode scalar values. Any surrogate code point (U+D800 through U+DFFF) is refused.
    Numbers must be integers with magnitude at most `MAX_SCOPE_INTEGER` (RFC 8259 section 6).
    Use bare base-ten digits with a minus sign for negative integers and no leading zeros,
    with zero spelled `0`. Floats are refused. Sort object keys lexicographically by Unicode
    code point before escaping. Use commas and colons without whitespace and the literals
    `true`, `false` and `null`. In strings, escape double quote and
    backslash as `\"` and `\\`, and use `\b`, `\t`, `\n`, `\f` and `\r` for those controls.
    Emit other characters outside U+0020 through U+007E as lowercase four-digit `\u` escapes
    of their UTF-16 code units, using a pair of escapes for a supplementary scalar.
    Encode the resulting ASCII as UTF-8 without a newline or BOM.
    The verifier enforces its field types, including excluding booleans from integer fields.
    Expected replay, reader and scope errors (AttributeError, KeyError, OSError, TypeError and
    ValueError) at their adapter boundaries become typed refusals.
    A ZeroRegret scope must give a nonempty world_budgets array of canonical decimal zero strings.
    The verifier binds the full requested chart and its world vector to the checked receipt.
    Production currently has no unscored verifier adapters.
    A scored transport takes a `ScoredCase` and a consistency pin in `recorded_scope`.
    Its admission includes `answer`, computed from the checked target scores and the
    registered decoder, and `score_scope`, the pin for this request. For scored admissions,
    polarity is a declaration field. Scored existence returns an integer witness for presence
    and None for absence. A scored one-optimum answer is a witness ID only. Ask a bound question
    to obtain the minimum value. The ties tuple represents a set of optimal witnesses in unspecified order.
    An empty family gives None for a witness, an empty tuple for ties, and zero for count.
    An ordinary bound returns the minimum under an Exact
    claim for a nonempty family and None for an empty family. A scored zero-gap request
    requires an attained minimum and otherwise refuses with `score-answer-missing`.
    `zero_gap_bound` requests a Bounded claim with gap zero. For unscored evidence the supplied
    answer must name an attained Exact optimum and the verdict must certify its integer score.
    The move returns that score as `answer` and the checked witness bytes as `optimum`.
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
                except _ADAPTER_ERRORS as error:
                    raise MetaMoveRefused('scope-computation-failed', checker, question) from error
        if recorded_scope is None or current_scope is None:
            raise MetaMoveRefused('scope-objects-required', checker, question)
    canonical_scope = _canonical_scope(current_scope)
    scope = (_scope_relation(_canonical_scope(recorded_scope), canonical_scope)
             if entry['scope'] == 'compare' else entry['scope'])
    move = {'question': question, 'certificate': entry['certificate'], 'shape': entry['shape'],
            'evidence': entry['evidence'], 'claim': 'bounded' if zero_gap_bound else entry['claim'],
            'bridge': entry['bridge'],
            'scope': scope, 'polarity': entry['polarity'], 'transport': entry['transport']}
    verdict = kind_verdict(move)
    if verdict != ADMITTED:
        raise MetaMoveRefused(verdict, checker, question)
    receipt_question = 'one-optimum' if zero_gap_bound else question
    if receipt_question not in entry['questions']:
        raise MetaMoveRefused('certificate-does-not-serve-question', checker, question)
    if zero_gap_bound and move['evidence'] != 'exact':
        raise MetaMoveRefused('label-refused', checker, question)
    if entry['zero_budget_only']:
        decoded_scope = json.loads(
            canonical_scope,
            **json_numbers.integer_only(json_numbers.raising(ValueError),
                                        (-MAX_SCOPE_INTEGER, MAX_SCOPE_INTEGER)),
        ) if canonical_scope else {}
        budgets = decoded_scope.get('world_budgets')
        if type(budgets) is not list or not budgets or any(budget != '0' for budget in budgets):
            raise MetaMoveRefused('zero-world-budgets-required', checker, question)
    admission = {'checker': checker, 'family': family, **move}
    if move['transport'] in SCORED_TRANSPORTS:
        try:
            admission['score_scope'], admission['answer'] = _require_scored(
                entry, question, family, score_context, recorded_scope, zero_gap_bound, lookup)
        except ScoreRefused as error:
            raise MetaMoveRefused(str(error), checker, question) from error
    else:
        candidate_sha256 = current_scope['candidate_sha256'] if checker == HARD_RECORD else None
        admission.update(_require_unscored(unscored_lookup, admission, canonical_scope, answer,
                                           checker_receipt, zero_gap_bound, candidate_sha256))
    if zero_gap_bound:
        admission['gap'] = 0
    return admission


def _make_gate(lookup, unscored_lookup=_unscored_verifier):
    """Bind a gate to evidence lookups for production or an isolated fixture."""
    def require(checker, question, *, family=None, recorded_scope=None, current_scope=None,
                scope_context=None, score_context=None, answer=None, checker_receipt=None,
                zero_gap_bound=False):
        return _require(lookup, unscored_lookup, checker, question, family=family,
                        recorded_scope=recorded_scope, current_scope=current_scope,
                        scope_context=scope_context, score_context=score_context, answer=answer,
                        checker_receipt=checker_receipt, zero_gap_bound=zero_gap_bound)

    require.__doc__ = _require.__doc__
    return require


def _is_frozen_empty_lookup(registry, lookup):
    return (type(registry) is MappingProxyType and not registry and
            type(lookup) is type(registry.get) and
            lookup.__self__ is registry and lookup.__name__ == 'get')


# The score producer and unscored verifier lookups are captured at import, with no public
# registration route. The trusted runtime excludes same-process access through gc, rebinding
# the registry names (including REGISTRY and ENCODINGS), and access through require's closure.
if not _is_frozen_empty_lookup(_FROZEN_SCORE_PRODUCERS, _score_producer):
    raise RuntimeError('invalid frozen score producer lookup')
if not _is_frozen_empty_lookup(_FROZEN_UNSCORED_VERIFIERS, _unscored_verifier):
    raise RuntimeError('invalid frozen unscored verifier lookup')
require = _make_gate(_score_producer, _unscored_verifier)


def gate(move):
    """A free-form declaration is refused. Before fix round 1 this function decided nine words
    chosen by the caller; an admission now needs a registered checker (`require`)."""
    return MALFORMED if kind_verdict(move) == MALFORMED else 'unregistered-declaration'
