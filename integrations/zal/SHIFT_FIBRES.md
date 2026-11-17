# Fibre feedback

`run.py shift-check CARD --budget-work B --out DIR --witness-mode fibres`
adds `evidence.fibre_report` and `evidence.fibre_output`. The Python APIs and
`--candidates` accept the same mode. No seed or K applies. This is a witness
mode because it selects feedback under the existing reporting meter and replay
policy. It retains the legacy first witness per failed obligation, omits the
legacy diagnostic rows, and includes the same exact `failure_counts` as
`first-k` with K=1. Verdicts, obligations, verification coverage and verification
work retain their existing meaning. `first` retains its historical bytes.

Fibre mode is opt-in. Since 2.8 the judge's default is repair mode with K = 4
([SHIFT_WITNESSES.md](SHIFT_WITNESSES.md), "Default mode"). Fibre mode stays
opt-in until it has a compactness measure or a cap on what one refuted round
can reveal: in the held-out live test H1e a median refuted fibre-mode round on
a rule card revealed the whole hidden table, 943 of 943 hidden rows.

For encoded target input y, let F(y) = {x : encode(x) = y}. Let
A(x) = {z in the entire target answer universe : decode(x,z) belongs to the
source's acceptable answers at x}. The x argument is supplied only for a
decoder declaring it. Bounded decoder faults and values outside the source
universe are unusable answers. Alternative-answer evaluation has no verdict
authority, including when an alternative faults but the current answer works.

A fibre is **fixable** exactly when the intersection of A(x) over F(y) is
nonempty. Its `acceptable_target_answers` lists that intersection in target
universe order. A **conflicting** fibre has an empty intersection. Its
`minimal_conflicting_subset` contains source inputs and their complete A(x)
sets. Ordered deletion removes a member whenever the remaining intersection
is still empty. When deletion cannot remove a member, later deletions cannot
make that member redundant: removing constraints only grows intersections.
The resulting certificate is inclusion minimal; minimum cardinality is not
claimed. Tests check the empty intersection and each one-member deletion,
including a size-three conflict with nonempty pairwise intersections.

Classification holds for the fixed declared decoder and answer universe.
A fixable fibre can be repaired by making the target return one listed answer.
A conflicting fibre cannot be repaired by a target-rule change alone. When
each member has at least one usable answer, its merged encoding must change
while retaining that decoder. A singleton with no usable answer also exposes
an obstruction in the fixed decoder/answer universe; splitting cannot cure it.
Changing the decoder or the statement changes the problem and requires another
judge invocation. This is diagnostic feedback,
not an automatically applied repair or an owner acceptance.

There is an entry for every target input, including empty fibres. An empty
fibre has size zero, zero failing inputs and the full target answer universe
as its intersection. Each entry gives `size`, `known_inputs`, `empty`, the
current target answer set and `failing_inputs`. For witness-search forms,
multiple current answers fail an input once if any answer is unusable; an empty
current answer set also fails it. These diagnostic counts describe producing
an acceptable answer, irrespective of which obligations the card requested.
`failure_counts` separately retains the judge's per-obligation counts.
Totals count fibres and failing inputs in each class, including zeros.

Decision forms (including false answers), witness-search forms and the judge's
finite model/export answer relations are supported. Missing decoders refuse
`fibres witness-mode requires a decoder`. An unsupported problem form is refused
with the endpoint and form name. An encoder fault is outside every valid fibre;
`totals.unencoded_inputs` counts those inputs separately.

No partial encoder partition supplies a classification or exact size: unseen
inputs might join any fibre. Entries then have classification `unknown`, null
size/failure count and a named reason; `known_inputs` is only the observed
prefix count. Once all encodings have completed or faulted, a fibre can be
classified only if all its verification rows finished. Completed fibres survive
an interruption in another fibre. Before endpoint tables finish, the report
names `endpoint-tables-incomplete`, with no entries and an unknown fibre count.
Full-domain unknown totals are null, never partial numbers presented as exact.

The stage-1 reporting meter charges

```
witness_work = 5 * (visited_inputs + 1)
             + partition + answers + intersection + deletion + output
```

The first term is the existing five-obligation selection charge. The additional
terms, recorded in `fibre_report.work`, are logical units:

- `partition`: one target-input slot plus one visited source-row slot, when
  both endpoint tables exist;
- `answers`: one answer-set membership slot and every actual decoder term
  visit for each evaluated source-input/target-universe pair;
- `intersection`: one finite answer-set bitmask intersection per member in
  each full or deletion-trial intersection;
- `deletion`: one trial per member of a conflicting fibre;
- `output`: one emitted fibre slot, including unknown and empty entries.

Only completed fibres trigger alternative decoder execution. Each such call
uses at most semantic_bound.steps + 1 term visits (the extra visit detects
semantic exhaustion). For N source inputs, T target inputs, M target answers,
the added work is bounded by 2*T + 3*N + N*N + N*M*(steps+2).
Partition and output contribute 2*T + N, decoder pairs contribute
N*M*(steps+2), full intersections and deletion trials contribute 2*N,
and deletion-trial intersections contribute at most N*N.
Reporting never consumes `--budget-work`. `coverage.work` is still verification
work, `witness_work` is reporting, and `total_work` sums them. Lists sum their
children's meters; unreached or admission-refused children have zero reporting
work and an explicitly unavailable report.

`fibre_output` measures canonical report bytes, fibre entries, certificate inputs,
fixable answers and certificate answer entries. Its named bounds are T, N,
T*M and N*M respectively. The shared `zal_notation.core.MAX_BYTES` bounds each
report and complete result/evidence JSON document. Oversize output refuses by
name (`fibres ... MAX_BYTES`) rather than truncating any fibre or certificate.
JSON structure allowances still apply. CLI files add one newline framing byte.

`--replay OLD/evidence.json --witness-mode fibres` recomputes the entire report
and evidence with the same verification allowance; without `--witness-mode` the
recorded fibre policy is replayed. A mode disagreement refuses
`witness-mode mismatch`; any changed report refuses `shift evidence replay
mismatch`. Candidate evidence includes tagged reports for every child, so replay
checks those reports as well. No verdict is accepted from replay input.

Relations and compiled programs are immutable. Rows, completion counters,
feedback and report dictionaries belong exclusively to one invocation. The
reporting evaluator borrows only that invocation's reporting meter; it receives
owned JSON environment snapshots. Returned report values are freshly decoded,
and no cache, caller input or later invocation shares a mutable result alias.
