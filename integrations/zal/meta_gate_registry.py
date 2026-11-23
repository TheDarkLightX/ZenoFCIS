"""The registered checkers and their fixed declarations. This is source, never a caller field.

An entry says what one checker establishes, in the gate's words. The sentences of
`meta_gate.MEANINGS` decide whether an entry is true; `checks` says which act of the checker makes
it true, so a reviewer can compare the two. `family` lists the families the checker is registered
for; a certificate between the actual lists (exact-replay, full-enumeration) holds for every
family. `scope` is 'same' when the evidence is made and used in one run on one input,
'revalidated' when the checker checks again where the evidence is used, and 'compare' when the
gate must compare a recorded scope object with the current one.

Entries for Zeno-ADP name the checkers of its branch meta-0.8 as reviewed at 3e44915 by lane M (Fable
5.2). The entries for StateChart::solve-within-check, Common::verify_for, WithinBudget::verify_for,
WinnerMasks::count_common, Optima::count_common and FeatureSets::verify were reviewed at 4b6f5c9 by
lane M (Opus 5.5 successor); the panel checkers are lane A's scripts under its work/panels/.

What stays trusted, because the gate never sees evidence: that each entry is true of its checker,
and that the caller ran the checker it names on the evidence it uses.
"""

ALL = ('all-candidates', 'optimal-in-every-model', 'within-budget-in-every-world')
EVERYONE = ('all-candidates',)
MODELS = ('optimal-in-every-model',)
WORLDS = ('within-budget-in-every-world',)


def entry(checks, family, certificate, shape, *, evidence='exact', scope='same', polarity='positive',
          transport='none'):
    return {'checks': checks, 'family': family, 'certificate': certificate, 'shape': shape,
            'evidence': evidence, 'claim': evidence, 'bridge': False, 'scope': scope,
            'polarity': polarity, 'transport': transport}


REGISTRY = {
    # Negative memory: one re-checked counterexample or certificate, used in a later run.
    'nm:hard-record': entry(
        'nm.py re-checked the record with its registered checker when it was added. One witness is '
        'retained, so every other witness has a retained one that is no worse.',
        EVERYONE, 'weak', 'set-level', scope='compare'),
    # Contract-judge slicing (audit gap G1).
    'zenofcis:contract-judge-replayed-witness': entry(
        'slicing.rs replay: the witness found on the sliced table is evaluated again on the full frame.',
        EVERYONE, 'weak', 'set-level', scope='revalidated', transport='one-way'),
    'zenofcis:contract-judge-sliced-table': entry(
        'Nothing at run time: the rows of the classes come from one member each, by a projection that '
        'is trusted code. Counts, tallies, digests and absences read from the table are Unchecked.',
        EVERYONE, 'weak', 'set-level', evidence='unchecked', transport='one-way'),
    # Zeno-ADP 0.8: chart-state discovery.
    'zeno-adp:Quotient::verify': entry(
        'Closure on every reachable state and symbol and separation of every class pair, against the '
        'raw table. The chart over classes then lists the words of the chart over raw states in the '
        'same order with the same scores (ExactTransport.state_merge_serves_every_question_on).',
        EVERYONE, 'exact-replay', 'literal-filter'),
    'zeno-adp:RawModel::check': entry(
        'Every word up to the checked length is compared with the scorer; none violates the observer.',
        EVERYONE, 'full-enumeration', 'set-level', polarity='negative'),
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
        'derivation that is optimal in every selected model (MetaCommon.restrict_unfold_optimal; '
        'Family.restriction_is_strict).',
        MODELS, 'strict', 'literal-filter'),
    'zeno-adp:count_common_rescan': entry(
        'A second pass over the chart: each selected model is optimised again cell by cell, and the '
        'derivations whose every rule wins in every selected model are counted. The kept derivations '
        'are a filter of the chart that drops no common optimum; nothing is compared with an enumeration.',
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
        'with zero slack in every world. No prefix with an optimal completion in every world is '
        'dropped (MetaRobust.zero_regret_iff_tight; Family.budget_restriction_serves_every_question).',
        WORLDS, 'strict', 'literal-filter'),
    'zeno-adp:WithinBudget::verify_for': entry(
        'verify_for refuses a certificate for another budget than the one asked about, then checks '
        'every cell value of every world; the budget program is replayed over every prefix within '
        'budget for the greatest credit, the count and the first prefix; the greatest credit is also '
        're-derived by a forward search.',
        WORLDS, 'strict', 'literal-filter'),
    # Zeno-ADP 0.8: the lane's brute-force panels (enumeration in the library's order).
    'zeno-adp:panel-dp': entry(
        'work/panels/check_co.py, R2: the optima of every model at every cell by the direct '
        'recurrence, the winning rules of each cell, and the count of the derivations whose every '
        'rule wins in every selected model, read from the chart file.',
        MODELS, 'strict', 'literal-filter'),
    'zeno-adp:enumeration': entry(
        'Every candidate of the declared finite domain is enumerated in the order of the library and '
        'none is dropped.',
        ALL, 'full-enumeration', 'literal-filter'),
}
