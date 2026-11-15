# Finite sums and ordered collections in a ladder theory

**PROPOSED; NOT IMPLEMENTED.** This note adds no constructor, parser production,
evaluator, theory registration or verification claim. The spellings below are a
reviewable proposal. Current tools must refuse them. A future implementation
must use a new theory/profile version; changing the meaning of an existing
ladder is not an acceptable migration.

## The two statements we need to express

A weighted count needs to say which finite members contribute, what integer
weight each contributes and what total is claimed. Existing Boolean `count`
cannot stand in for a weighted sum. A comparator network needs a finite ordered
list of comparisons, an input list of fixed length and a claim about the final
list. A set of comparisons loses execution order. A list of snapshots without a
fold relation does not say how one snapshot follows another.

The proposed mathematical denotation uses integers, finite domains and pure
functions. It grants no production execution authority. A finite evaluator is
finite checked on the declared domain. An assertion over every integer input
list remains a proof obligation until discharged by a supported checker.

## Proposed typed objects and exact meanings

| Object | Proposed owned AST shape | Type and meaning |
| --- | --- | --- |
| Filtered sum | `sum(variable, domain, predicate, term)` | Int. Sum `term` once for every member of the declared finite domain for which the predicate is true. The variable binds both predicate and term. |
| List literal | `list(element_type, elements)` | `List(T,n)`. Immutable ordered elements, including duplicates. An empty literal needs an explicit element type. |
| List access | `index(list,index)` | T, only with an integer index inside the list's bounds. No wraparound or default element. |
| List map | `map(variable,list,term)` | `List(U,n)`. Pure, length preserving; the variable binds the term. No hidden filtering or effects. |
| Ordered fold | `fold(item,accumulator,list,initial,body)` | A. Start at `initial`; traverse the list in its declared order; bind item and previous accumulator in body to produce the next accumulator of the same type. |
| Comparator step | `compare_exchange(list,pair)` | `List(Int,n)`. For distinct valid indices i<j, place min at i and max at j; retain every other element. Equal values stay equal. |

A finite domain declares unique members, cardinality and a stable enumeration.
A list declares length and order; repeated entries are retained. Domain members
are not silently interpreted as integer indices. Mapping or folding over a set
requires its explicit canonical enumeration. No constructor means arbitrary
iteration until convergence, recursive list generation or an unbounded loop.
A fold is an expression over an already finite value. Fixed network length and
input length are semantic parameters, recorded with the statement.

For a filtered sum, the empty contributing set has sum zero. Negative weights
are allowed. A malformed weight outside its declared type is a fault, not zero.
For a fold, the empty list returns the initial accumulator. Mapping an empty
list returns an empty list of the declared result type. Invalid indices and
ill-typed accumulator updates have no successful value. No failure is converted
into an empty answer, false predicate or successful identity operation.

Mathematical integer sums do not overflow. A native interpretation with checked
integers must record its width and fault semantics, and either prove all relevant
intermediates fit or report the arithmetic obligation as open. It cannot silently
replace the mathematical denotation. Checked intermediate sums follow the declared
canonical domain order; changing order can change an overflow fault even when
the mathematical total is unchanged. An equality to the final mathematical total
does not itself justify that bridge.

No new numeric safety ceiling is proposed here. Source/template/node allowances
come from the selected versioned profile, and input lengths and semantic bounds
come from declarations with reasons. A caller work allowance caps verification,
not the mathematical list length. Exceeding verification work yields Unknown;
a declared semantic execution-bound failure is an explicit fault/refutation for
that candidate/input. Neither can be presented as a pass.

## Weighted count: seven proposed readings

Assume `Cells` is a declared finite domain, `Active` a Boolean predicate,
`weight` an integer function, and `budget` a zero-argument integer function.
All seven lines denote the same filtered sum equality under those declarations.
They are proposed template readings, not newly supported English idioms.

| Rung | Proposed reading |
| --- | --- |
| formula | `Σ_{x∈Cells, Active(x)} weight(x) = budget()` |
| typed | `sum{x in Cells where Active(x): weight(x)} = budget()` |
| formal | The sum of weight of x over x in Cells such that Active of x is true equals budget of no arguments. |
| precise | Add the weight of each active cell in the declared finite Cells domain once; the total equals the declared budget. |
| intuitive | The weights of all active cells add up to the budget. |
| plain | The total weight of active cells equals the budget. |
| question | Does the total weight of active cells equal the budget? Counterexample search: find an interpretation within the declared finite scope whose sum differs from its budget. |

Braces close the sum before the outer equality. The body cannot absorb that
comparison. The question retains the equality's polarity; its engine task asks
for inequality. A counterexample must report the finite members, selected
members, each contributing weight, total and budget. A witness at one
interpretation does not prove the equality on all interpretations. If fixtures
alone are available, the result is labeled fixture evidence only.

## Comparator network: seven proposed readings

Declare input length n and an immutable ordered list S of index pairs. Define
`Run(S,xs)` as the proposed ordered fold with initial accumulator xs and body
`compare_exchange(acc,c)`. `Sorted` means adjacent elements are nondecreasing;
`Bag` retains each integer's multiplicity. Those are explicit typed definitions,
not trust in their names. The final statement requires sortedness and preservation.
An input list of length zero or one is already sorted; a nonempty schedule on
such a list still needs valid indices and must not pass an invalid access.

| Rung | Proposed reading |
| --- | --- |
| formula | `∀xs∈IntList(n): Sorted(Run(S,xs)) ∧ Bag(Run(S,xs)) = Bag(xs)` |
| typed | `forall xs in IntList(n): Sorted(Run(S,xs)) and Bag(Run(S,xs)) = Bag(xs)` with `Run(S,xs) := fold c in S with acc = xs: compare_exchange(acc,c)` |
| formal | For every xs in the declared integer lists of length n, running the ordered comparison list S on xs gives a sorted list, and its multiset equals the multiset of xs. |
| precise | For each declared input list, apply every index pair of S in order, putting the smaller value at the lower index. The final list is nondecreasing and preserves every input value with its multiplicity. |
| intuitive | The comparison sequence sorts every input list in scope without losing or duplicating values. |
| plain | This network sorts every input in scope and preserves its values. |
| question | Does this network sort every input in scope and preserve its values? Counterexample search: find an input whose final list is unsorted or has a different multiset, or a comparison with invalid indices. |

For a concrete illustrative n=4, S may be
`[(0,1),(2,3),(0,2),(1,3),(1,2)]`. These numbers are example data, not limits.
No result for that example is asserted or calculated by this note. A sequential
fold defines its order. A later parallel-stage syntax would need a separate rule
that comparators in one stage use disjoint wires, plus a checked equivalence
between that stage and the chosen sequential fold.

Quantifying `IntList(n)` over all integers is not finite verification. A finite
input alphabet must be named for a finite check, for example the two Boolean
values interpreted as integers. A theorem that checking Boolean inputs suffices
for all integer inputs would be a separate zero-one-principle obligation; it is
not supplied by listing a network or rendering a rung. A failing witness includes
all intermediate lists, the first faulty comparator if any, the final inversion
or differing multiplicities, and the exact source/schedule digests.

## Parse-back and checker plan

1. Register a new explicit theory/profile and typed immutable constructors.
   Keep old-profile syntax and normal forms unchanged. Give sum, map and fold
   separate syntactic categories; parse list terms and Boolean formulas by type.
   Require full input consumption, paired delimiters and an explicit end to each
   binder. The typed fold's item and accumulator bind only its body; neither binds
   its input list or initial accumulator. They must be distinct.
2. Extend free-variable, children/rebuild, substitution, normalization, type
   validation and explanation together. Generated names avoid every declared
   symbol and both binders, including unused declarations. Alpha conversion must
   preserve both fold binders and cannot capture a sum's filter variable.
3. Generate all seven renderings from the same owned AST and declared definitions.
   Parse every rendering back independently to exactly one typed, expanded,
   alpha-normalized meaning. Compare the context, domain order, schedule order,
   width interpretation and source versions as well as the tree. Multiple
   distinct meanings are a named ambiguity refusal. Exact repeated derivations
   of one meaning may be deduplicated.
4. Add only shape-specific short readings whose parse-back proves their expansion.
   A phrase such as “weighted count” must carry its predicate and weight function.
   “Sorts” must expand to sortedness and value preservation under the actual Run
   definition. A question parses its target separately from its engine task and
   checks the task's negation or witness polarity. It cannot become an assertion.
5. Check independently stipulated finite interpretations, including empty domains,
   empty and singleton lists, duplicates, negative/equal values, nonzero weights,
   nested binders, parameter/name collisions and boundary indices. Use independent
   scalar enumeration for sums and a separate small-list comparator oracle for
   folds. Require complete coverage counts and source-bound witness replay.
6. Plant omitted-filter, ignored-weight, duplicate-member, reversed-order,
   dropped-final-comparator, aliased-accumulator, lost-multiplicity, bound-overflow,
   capture and question-polarity defects. Each must fail a named test. Exercise
   Unknown at every work boundary and preserve an earlier Found when another
   candidate stops. A claim that cannot fail on the chosen input is vacuous or
   refused, including empty interpretation classes and schedules claimed to
   improve a domain on which every result is already fixed.
7. Keep finite measurement, semantics, general proof and runtime authority separate
   in the evidence. No automatic source acceptance, native evaluator bridge,
   theorem proving or promotion follows from a successful rung parse-back.

Implementation should begin only in a separately authorized task with those
obligations and independent controls. This lane builds none of the constructs.
