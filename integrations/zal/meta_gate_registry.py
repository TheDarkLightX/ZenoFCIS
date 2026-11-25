"""The registered checkers and their fixed declarations. This is source, never a caller field.

An entry says what one checker establishes, in the gate's words. The sentences of
`meta_gate.MEANINGS` decide whether an entry is true; `checks` says which act of the checker makes
it true, so a reviewer can compare the two. `family` lists the families the checker is registered
for. The answer is read over the retained family members; a checker whose retained list is the
family itself says so. A certificate between the actual lists (exact-replay, full-enumeration)
holds for every family. `scope` is 'same' when the evidence is made and used in one run on one input,
'revalidated' when the checker checks again where the evidence is used, and 'compare' when the
gate must compare a recorded scope object with the current one. A registered `scope_function`
derives the current scope from the current case inputs. For negative memory,
`shift_reason_spec.scope` uses the reasons-mode identity returned by F5's `nm.py judge-build`.

A scored entry names a registered encoding with a Lean license and digests of its elaborated
statement and its transitive declaration records from the audited proof modules. The gate checks
decoded target membership and score equality against the source reader, then checks distinct
decoded witnesses and equal counts.
The target's Exact admission and the reflected definition byte relation are consistency checks.
The admission carries the answer and a consistency pin.

Entries for Zeno-ADP name the checkers of its branch meta-0.8 as reviewed at 3e44915 by lane M (Fable
5.2). The entries for StateChart::solve-within-check, Common::verify_for, WithinBudget::verify_for,
WinnerMasks::count_common, Optima::count_common and FeatureSets::verify were reviewed at 4b6f5c9 by
lane M (Opus 5.5 successor); the panel checkers are lane A's scripts under its work/panels/.
An entry's `revision` records a review at a different revision.

An unscored declaration needs a registered receipt verifier to establish a verdict for its
answer and scope. The verifier and its declaration are trusted, including that the verdict
scope covers everything the verifier reads. The caller supplies the authoritative current
scope or the current case inputs for the registered scope function.
For scored entries, the data trust base is the stable Exact source `read(witness)` and its
`accepted_count` snapshot of the same family for the presented definition. Each accepted occurrence
must have its own integer ID. The producer refuses repeated accepted IDs before issuing Exact.
For an Exact claim, the admitted answer is exact for the presented definition under that contract.
A nonempty zero-gap request returns the exact minimum under a Bounded claim.
An empty zero-gap request refuses with `score-answer-missing`.
An ordinary bound on an empty family returns None.
A target frame is admitted only if its filtered rows decode to exactly the source's accepted
witnesses with equal scores, and its consistency checks pass.
The caller chooses the authoritative source definition and its expected versioned producer identity.
Before using an answer, the caller checks both against `score_scope` with
`meta_gate_scores.matches_source_definition`. The producer identity binds the interpretation of
the bytes, and the SHA-256 binds the bytes under that interpretation.
The production score producer registry is empty until the Rust producers are wired.
"""
import json
from types import MappingProxyType
from typing import NamedTuple

from meta_gate_scores import (ENCODINGS, ONE_TO_ONE_KEEPS_SCORES, REFLECTED_INTEGER,
                              SCORED_TRANSPORTS, TWO_WAY_KEEPS_SCORES, definition_sha256)
from shift_reason_spec import scope as reason_scope
from zal_notation.core import digest

ALL = ('all-candidates', 'optimal-in-every-model', 'within-budget-in-every-world')
EVERYONE = ('all-candidates',)
MODELS = ('optimal-in-every-model',)
WORLDS = ('within-budget-in-every-world',)
HARD_RECORD = 'nm:hard-record'


def hard_record_scope(document, frozen, target):
    """Bind the entire candidate and the interpreted relation used by hard replay."""
    target_relation = json.dumps((target.inputs, target.universe, target.answers),
                                 ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return {**reason_scope(document, frozen, target),
            'encoder_id': digest(document['encoder']),
            'target_relation_sha256': definition_sha256(target_relation),
            'candidate_sha256': digest(document)}


# Each eventual Rust adapter replays the receipt under its source-registered, versioned
# producer identity, which binds the checker build and its definition format. It verifies
# the family, model content hash and encoding side before returning a scoped ScoreAdmission.
_FROZEN_SCORE_PRODUCERS = MappingProxyType({})
SCORE_PRODUCERS = _FROZEN_SCORE_PRODUCERS
_score_producer = _FROZEN_SCORE_PRODUCERS.get


class CheckerVerdict(NamedTuple):
    """A registered receipt replay's result for one scoped, canonical answer.

    An integer optimum_score asserts an attained optimum at that score, with
    answer naming its witness. The gate uses this only for an Exact one-optimum verdict.
    A hard-record verdict includes the digest of the candidate from the checked receipt.
    Scope is encoded as specified by meta_gate.require.
    """

    checker: str
    status: str
    question: str
    family: str
    scope: bytes
    answer: bytes
    optimum_score: int | None = None
    candidate_sha256: str | None = None


# Each eventual verifier replays with its registered checker build and derives all verdict
# fields from that replay. Hard records replay with the reasons-mode judge_build pinned in
# scope. The verifier derives hard_record_scope from the replayed candidate, frozen inputs
# and interpreted target relation. The contract-judge adapter replays the original-frame
# receipt with the pinned ZenoFCIS judge executable hash and receipt ABI. Each Zeno-ADP
# adapter pins the build for its operation and the reviewed revision above or in the
# declaration, including the StateChart same-model check at 9d54d72 or later. Panel adapters
# pin the reviewed script and its runtime inputs. The revision notes give provenance.
# Wiring an adapter also requires updating the corresponding import guard.
_FROZEN_UNSCORED_VERIFIERS = MappingProxyType({})
_unscored_verifier = _FROZEN_UNSCORED_VERIFIERS.get


SCORED_CHECKS = (
    'The certificate and shape are on the target side. The original list is the full accepted '
    'target list after the family test, and the retained list is that list kept as-is by the '
    'identity filter. The gate checks each decoded target witness and score against the Exact '
    'source reader and checks distinct decoded witnesses and equal counts. '
    'reflected_coverage and score equality give the score-preserving bijection. '
    'checked_reflection_keeps_scores gives PreservedAlong for the supported order-free questions. '
    'Target Exact admission and reflected definition bytes are consistency checks.'
)


def entry(checks, family, certificate, shape, *, evidence='exact', scope='same', polarity='positive',
          transport='none', scope_function=None, revision=None, encoding=None):
    scored = transport in SCORED_TRANSPORTS
    if scored != (encoding is not None):
        raise ValueError('keeps-scores requires a registered encoding')
    registered = ENCODINGS.get(encoding) if type(encoding) is str else None
    if scored and (registered is None or transport not in registered.transports or not family or
                   not set(family).issubset(registered.families) or evidence != 'exact' or
                   certificate not in ('full-enumeration', 'exact-replay') or scope != 'same'):
        raise ValueError('encoding does not license this declaration')
    return MappingProxyType({
        'checks': checks, 'family': family, 'certificate': certificate, 'shape': shape,
        'evidence': evidence, 'claim': evidence, 'bridge': False, 'scope': scope,
        'polarity': polarity, 'transport': transport, 'scope_function': scope_function,
        'revision': revision,
        **({'encoding': encoding} if scored else {}),
    })


REGISTRY = MappingProxyType({
    'meta-gate:two-way-keeps-scores': entry(
        SCORED_CHECKS,
        ALL, 'full-enumeration', 'literal-filter', transport=TWO_WAY_KEEPS_SCORES,
        encoding=REFLECTED_INTEGER),
    'meta-gate:one-to-one-keeps-scores': entry(
        SCORED_CHECKS,
        ALL, 'full-enumeration', 'literal-filter', transport=ONE_TO_ONE_KEEPS_SCORES,
        encoding=REFLECTED_INTEGER),
    # Negative memory: one re-checked counterexample or certificate, used in a later run.
    HARD_RECORD: entry(
        'Replay a checked hard-record certificate as a positive existence witness for the bound '
        'candidate under the reasons-mode judge build. Cross-candidate K2 and K3 prefiltering '
        'belongs to the reason store and uses its kind-specific checks.',
        EVERYONE, 'weak', 'set-level', scope='compare', scope_function=hard_record_scope),
    # Contract-judge slicing (audit gap G1).
    'zenofcis:contract-judge-replayed-witness': entry(
        'The judge checks the sliced witness again on its original full frame and accepts the '
        'sliced result only when the replay agrees.',
        EVERYONE, 'weak', 'set-level', scope='revalidated', transport='one-way'),
    'zenofcis:contract-judge-sliced-table': entry(
        'Nothing at run time: the rows of the classes come from one member each, by a projection that '
        'is trusted code. Counts, tallies, digests and absences read from the table are Unchecked.',
        EVERYONE, 'weak', 'set-level', evidence='unchecked', transport='one-way'),
    'zenofcis:contract-judge-sliced-count': entry(
        'The count uses projected classes without a check that their answers and multiplicities '
        'reproduce the full-frame count.',
        EVERYONE, 'weak', 'set-level', evidence='unchecked', transport='one-way'),
    'zenofcis:contract-judge-sliced-tally': entry(
        'The tally uses projected class results without a check that each class contributes the '
        'same tally as its original full-frame members.',
        EVERYONE, 'weak', 'set-level', evidence='unchecked', transport='one-way'),
    'zenofcis:contract-judge-sliced-digest': entry(
        'The digest uses the table produced by slicing without a check of the full-frame rows and '
        'their canonical order and encoding.',
        EVERYONE, 'weak', 'set-level', evidence='unchecked', transport='one-way'),
    'zenofcis:contract-judge-sliced-absence': entry(
        'The slice has no witness, with no check that every original full-frame witness would '
        'have been found through the slice.',
        EVERYONE, 'weak', 'set-level', evidence='unchecked', polarity='negative', transport='one-way'),
    # Zeno-ADP 0.8: chart-state discovery.
    'zeno-adp:Quotient::verify': entry(
        'Closure on every reachable state and symbol and separation of every class pair, against the '
        'raw table. The chart over classes then lists the words of the chart over raw states in the '
        'same order with the same scores (ExactTransport.state_merge_serves_every_question_on).',
        EVERYONE, 'exact-replay', 'literal-filter'),
    'zeno-adp:RawModel::check': entry(
        'A successful check asks the supplied scorer exactly once for every word up to the checked '
        'length, including the empty word, and establishes agreement with the observer and with every '
        'cached read answer within that length.',
        EVERYONE, 'full-enumeration', 'set-level', polarity='negative', revision='1f4dab0'),
    'zeno-adp:Violation::replay': entry(
        'The scorer is asked again for the four words of the violation.',
        EVERYONE, 'weak', 'set-level', scope='revalidated'),
    'zeno-adp:Refusal::replay': entry(
        'The probe of a refused merge is replayed on the raw table.',
        EVERYONE, 'weak', 'set-level', scope='revalidated'),
    'zeno-adp:FeatureSets::verify': entry(
        'Every collision is replayed (two reachable states, equal values of a smaller set, different '
        'rows), every smaller set has one, and the listed sets are exactly the sufficient sets of the '
        'stated size, compared as sets: their order is not checked.',
        EVERYONE, 'strict', 'set-level'),
    'zeno-adp:minimum_feature_sets': entry(
        'Every feature set up to the smallest sufficient size is tested; a larger set is dropped '
        'because it is strictly larger than a retained one.',
        EVERYONE, 'strict', 'literal-filter'),
    'zeno-adp:StateChart::solve-within-check': entry(
        'Every candidate word of the instance is within the length checked by RawModel::check for the '
        'same raw model, and the quotient is verified against that raw model. The label rests on the '
        'same raw model from Zeno-ADP 9d54d72 on, where solve takes Option<&Exact<ObserverCheck>> and '
        'compares the check\'s table with its own by pointer; at 3e44915 it did not.',
        EVERYONE, 'exact-replay', 'literal-filter'),
    'zeno-adp:StateChart::solve-beyond-check': entry(
        'Nothing against the scorer: some candidate word is longer than the checked length.',
        EVERYONE, 'exact-replay', 'literal-filter', evidence='unchecked'),
    # Zeno-ADP 0.8: common optima across cost models.
    # Common::verify and WithinBudget::verify alone check the selection or budget recorded in the
    # certificate, not the one asked about, so they are not registered; verify_for compares the two.
    'zeno-adp:Common::verify_for': entry(
        'verify_for refuses a certificate for another selection than the one asked about, then checks '
        'every cell optimum of every selected model and every count equation, against the chart; '
        'verify_witness re-parses, rescores and re-ranks a witness. The restricted chart drops no '
        'derivation that is optimal in every selected model and keeps no other derivation '
        '(MetaCommon.restrict_unfold_optimal).',
        MODELS, 'strict', 'literal-filter'),
    'zeno-adp:count_common_rescan': entry(
        'A second pass over the chart: each selected model is optimised again cell by cell, and the '
        'derivations whose every rule wins in every selected model are counted. The kept derivations '
        'are a filter of the chart that drops no common optimum and keeps no other derivation '
        '(MetaCommon.restrict_unfold_optimal). No comparison with an enumeration is made.',
        MODELS, 'strict', 'literal-filter'),
    'zeno-adp:WinnerMasks::count_common': entry(
        'The count from winner masks kept by WinnerMasks::of, which checked the optima against the '
        'chart it was given, and from the child lists of the chart it is asked about; costs are not '
        'read. The kept derivations are a filter of the chart that drops no common optimum. The gate '
        'compares the chart recorded with the masks with the chart asked about.',
        MODELS, 'strict', 'literal-filter', scope='compare'),
    'zeno-adp:Optima::count_common': entry(
        'The count from kept per-model optima and the costs of the chart it is asked about: a rule is '
        'kept when it attains the kept optimum in every selected model. The kept optima are not checked '
        'against that chart, so the gate compares the chart recorded with them with the chart asked '
        'about.',
        MODELS, 'strict', 'literal-filter', scope='compare'),
    'zeno-adp:AnswerTable::get': entry(
        'The count kept for a selection, built from the winner masks of the same chart. The gate '
        'compares the chart and selection recorded with the table with the ones asked about.',
        MODELS, 'strict', 'literal-filter', scope='compare'),
    'zeno-adp:Collision::verify': entry(
        'Both charts of the collision are solved again: equal retained answers, different new answer.',
        EVERYONE, 'weak', 'set-level', scope='revalidated'),
    # Zeno-ADP 0.8: robust prefixes across worlds.
    'zeno-adp:ZeroRegret::verify': entry(
        'Every cell value of every world, and the credit, count and reach equations over the rules '
        'with zero slack in every world. The restriction drops no prefix with an optimal completion '
        'in every world and keeps no other derivation (MetaRobust.zero_regret_iff_tight).',
        WORLDS, 'strict', 'literal-filter'),
    'zeno-adp:WithinBudget::verify_for': entry(
        'verify_for refuses a certificate for another budget than the one asked about, then checks '
        'every cell value of every world; the budget program is replayed over every prefix within '
        'budget for the greatest credit, the count and the first prefix; the greatest credit is also '
        're-derived by a forward search. The budget restriction drops no prefix within budget in '
        'every world and keeps no other derivation (MetaRobust.within_budget_iff).',
        WORLDS, 'strict', 'literal-filter'),
    # Zeno-ADP 0.8: the lane's brute-force panels (enumeration in the library's order).
    'zeno-adp:panel-dp': entry(
        'work/panels/check_co.py, R2: the optima of every model at every cell by the direct '
        'recurrence, the winning rules of each cell, and the count of the derivations whose every '
        'rule wins in every selected model, read from the chart file. The restriction drops no '
        'common optimum and keeps no other derivation (MetaCommon.restrict_unfold_optimal).',
        MODELS, 'strict', 'literal-filter'),
    'zeno-adp:enumeration': entry(
        'Every candidate of the declared finite domain is enumerated in the order of the library and '
        'none is dropped.',
        ALL, 'full-enumeration', 'literal-filter'),
})
