# Shift witness feedback

`run.py shift-check CARD --budget-work B --out DIR` retains the first failing
input per obligation and the legacy diagnostic rows. `--witness-mode first`
is identical, including evidence bytes and the historical semantics identity.

`--witness-mode random --witness-seed S` selects one distinct failing source
input uniformly per failed obligation. `S` is an integer, including zero or
negative integers. The keyword interface is `shift_check.check(document,
base=..., budget_work=B, witness_mode='random', witness_seed=S)`. `check_path`
and candidate manifests support the same options. Irrelevant options refuse.

Random selection uses `sha256-counter-be256-rejection/1`: for obligation `o`,
block `c` is SHA256 of UTF-8 canonical JSON `[S,o]`, a NUL byte, then the ASCII
decimal counter `c` (starting at zero). Interpret the full block big-endian.
For `F` distinct failing inputs, reject blocks at or above
`floor(2**256/F)*F`, then use `block mod F` as the rank in enumeration order.
Each rank has the same number of accepted blocks; there is no modulo bias.
Uniformity uses the usual pseudorandom-stream model, not a claim that a finite
empirical seed sweep proves randomness. At an input with several failing target
answers, retain its first failing answer as the representative.

Opt-in modes omit diagnostic `rows` (the field is an empty list), since those
rows disclose all failures. Random evidence discloses no failure counts or
prefix certificate. `evidence.witness_policy` stores the mode, seed, PRNG name
and current implementation identity. Missing policy means the historical
`first` mode. Its absent field preserves old evidence bytes. Source-drift
checks still cover actual loaded bytes; the first-mode identity is explicitly
a compatibility identity pinned to the original `3f856596` semantics. Opt-in
evidence additionally binds actual source bytes.

The verification loop already visits all inputs and all target answers, even
in `first` mode. There is no additional predicate, encoder or decoder execution.
`--budget-work` continues to bound that verification work, preserving verdicts
at every allowance. Feedback has a separate mandatory reporting meter:
`witness_work = 5 * (visited_inputs + 1)`, one visited-input/possible-obligation
slot plus one final-selection slot for each of encoder, decoder, C1, C2 and
nonvacuity. Slots include deduplication, bookkeeping and rank selection; they
are logical work units, not CPU instructions. Their fixed shape does not leak
the number of failing inputs. Coverage reports `work`, `witness_work` and
`total_work = work + witness_work`. The reporting charge does not consume the
verification allowance; otherwise tight-budget verdict equivalence would be
impossible. Candidate lists sum both meters, including refused and unreached
members' zero reporting charge.

When verification stops early, its verdict is retained, including a refutation
already established by the judge. Random witnesses are withheld because a
sample of a prefix would not be uniform over the entire failure set. Coverage
explicitly says `completed: false`. No partial sample is labeled uniform.

`--witness-mode first-k --witnesses K` retains the K smallest failing source
inputs for each obligation, in source-domain enumeration order (numeric order
for integer domains, declared order for structured domains). The keyword is
`witnesses=K`. K must be a positive integer; there is no selection cap. Values
larger than the domain simply request every failing input. Multiple failing
answers at one input count once, with the first failing answer retained.

`evidence.failure_counts` gives the exact number of distinct failing inputs
for every applicable obligation, including zeros: the requested obligations,
encoder, and decoder when declared. For an interrupted run the field is null;
partial counts are never presented as exact. Its retained witnesses are the
smallest established failures, because verification traverses a domain prefix.

The named `witness_output.entry_bound` is
`applicable_obligations * min(K, source_inputs)`. There is no independent K
cap. `entries` and `canonical_bytes` measure the selected witness list.
`exchange_byte_bound` names the existing shared JSON transport allowance,
`zal_notation.core.MAX_BYTES` (2,000,000 bytes per serialized JSON document).
The full result and evidence each obey that existing allowance; oversized
transport refuses rather than silently truncating K or its count. The bound
does not restrict how many witnesses the selection algorithm requests. Random
scratch retains one representative for each failing input; first-k scratch
retains at most K representatives per obligation and separately counts all
distinct failing inputs. Both are invocation-owned and discarded after return.

Add `--replay PREVIOUS/evidence.json` to recompute a card or candidate list and
compare its entire canonical evidence card. Repeat the original mode and seed
or K options and the verification allowance. Replays return the judge's own
result and emit identical result/evidence files. There is no replay-supplied
verdict. For example:

```
python3 -B integrations/zal/run.py shift-check CARD --budget-work B --out NEW \
  --witness-mode random --witness-seed S --replay OLD/evidence.json
```

The API is `shift_check.replay(document, evidence, base=..., budget_work=B,
witness_mode=..., witness_seed=..., witnesses=...)` or `replay_path(card_path,
evidence_path, ..., candidate_scope=True)` for a candidate manifest. An absent
policy in historical evidence means `first`. Replay refuses `witness-mode
mismatch` before recomputation when the caller asks for a different mode;
seed and K disagreements are named `witness-seed mismatch` and `witnesses
mismatch`. Changed evidence, allowances or implementation identities refuse
`shift evidence replay mismatch`. Existing evidence files are never changed.

## Repair report

**For whom:** a proposer (a person, a model or a search algorithm) whose shift was refuted and who has to decide what
to change next.

`--witness-mode repair --witnesses K` keeps the verdict, the witnesses and every checked part of `first` mode, and
adds a report that answers one question: *holding this encoder and decoder fixed, how close is the shift to one that
passes, and what exactly would have to change?* The keyword interface is
`shift_check.check(document, base=..., budget_work=B, witness_mode='repair', witnesses=K)`.

A **fibre** is the set of source inputs that the encoder sends to one target instance. For each fibre the report
considers every answer set the target could give there that can matter: each single target answer, and the empty
set. (A larger set never passes an input that one of its members fails.) An input passes an option when it would
meet every required obligation under it, by the judge's own rules:

- a single answer `z`: the decoder, if declared, returns a source answer without fault, and with C1 required that
  answer is acceptable for the input;
- the empty set: nonvacuity is not required, and C2 is not required or the input has no source answer.

The **best** option of a fibre passes the most of its inputs. On a tie the current target answer is kept, then the
earliest answer in the target's answer order, then the empty set. Inputs that fail the best option of their fibre
are **exceptions**. The exception count is a joint minimum: no assignment of target answers leaves fewer failing
inputs with this encoder and decoder. It does not say that each exception is beyond repair on its own. Another
answer may pass an exception while failing more of its fibre, and `passes_with` lists those answers. Inputs the
encoder cannot place in the target domain are counted as exceptions as well.

`evidence.repair` contains:

- `fibres`: `total`; `failing` (some input fails under the current target); `conflicting` (some input fails under
  the best option too); `changed` (the best option differs from the current target answers).
- `inputs`: `failing` (distinct inputs the judge failed); `exceptions` (the fewest inputs that fail under any target
  with this encoder and decoder); `unencodable`; `single_fibre_exceptions` (the same minimum if every placed input
  shared one target instance, with the unplaced inputs still counted, which shows how much this encoder
  contributes).
- `target_changes`: `count`, and the first K changed fibres in source order: `encoded`, `first_input`, `size`,
  `failing`, `exceptions`, `current` and `best` (answer sets, written as lists; `[]` is the empty set).
- `exceptions`: `count`, and the first K exceptions in source order: `input`, `encoded`, the fibre's `best` option
  and `passes_with` (every option the input would pass). An unencodable input has `encoder_fault` in place of
  `encoded` and `best`. `complete` says whether all are listed. Otherwise `listed_through` names the last listed
  input: every exception at or before it in source order is listed. `last` names the last exception at every K:
  no input after it in source order is an exception, so with a short list the unlisted exceptions all lie between
  `listed_through` and `last`.
- `work`: the reporting charges (below).

How to read it:

- `exceptions.count` 0 and `target_changes.count` above 0: with the listed changes no input fails. Whether the judge
  then finds the shift is the next paragraph's question.
- A few exceptions: under the best target, only these inputs fail. That best target is the current one only where
  no change is listed. An exception with a non-empty `passes_with` would pass if the encoder sent it to a target
  instance with one of those answers. An exception with an empty `passes_with` passes with no target answer at all:
  the obstacle is the decoder or the answer universe, and no change of the encoder alone removes it.
- `exceptions` close to `single_fibre_exceptions`: this encoder says little about the answer.
- `exceptions` is never larger than `failing`. It is smaller whenever the target is also wrong on some fibre.

**When an applied report is a shift the judge finds.** The count is about failing inputs. The judge asks for more:
every required obligation must also have at least one case. Applying a report gives a shift the judge finds when
all of these hold:

- both lists are complete (`target_changes.complete` and `exceptions.complete`); a truncated list is a partial repair
  and the shift stays refuted;
- every exception has a non-empty `passes_with`, and the proposer gives each one a target instance of its own with
  one of those answers (new target instances and program bounds must themselves be admissible);
- C1 and nonvacuity are both required. Then no best option is the empty set, and every obligation keeps its cases.

Without nonvacuity the best option can be the empty answer set (`"best": []`). No input then fails, but an obligation
can be left with no case, and the judge answers Unknown (`vacuous:C1`), not Found. The tests pin each of these
cases. A found shift says nothing about description length or the cost of the added instances.

Every statement is finite checked on the declared domain, for this encoder and decoder only. The report is not a
claim about other encoders, and it grants no authority.

**The judge's status stands whatever happens to the report.** The report is built after the judge has fixed its
status, from the judge's own per-input record and from further decoder runs. Reporting is charged to a reporting
meter and never to the verification meter. Its charges are:

- five bookkeeping slots per visited input and five at the end (`5 * (visited_inputs + 1)`);
- one slot per tabulated input and option (`option_slots`);
- one slot per fibre and one for the single-fibre figure (`fibre_slots`);
- the decoder's own steps for each decoding the report needs (`decoder_work`; `decodings` counts them: every target
  answer once when the decoder does not read the input, otherwise every tabulated input and answer pair).

The tabulated inputs are those the encoder places, and any unplaced input among the listed exceptions. An unplaced
input is otherwise never decoded: on real search candidates that place nothing, an input-reading decoder was
measured to cost hundreds of times the verification. For a completed report
`coverage.witness_work = 5 * (visited_inputs + 1) + option_slots + fibre_slots + decoder_work`, and
`total_work = work + witness_work`.

**The reporting allowance.** Every reporting charge above, bookkeeping included, is made against one meter whose
limit is the caller's own `--budget-work` figure B (`work.limit`):

- one card: `witness_work <= B`, so `total_work <= 2 * B`;
- a candidate list with allowance B: the list has one reporting meter of limit B. Each candidate may draw at most
  the smaller of what is left and its own `budget_work`, so the list's `witness_work <= B` and its
  `total_work <= 2 * B`. A candidate reached after the allowance is spent gets no report and is told so by name.

This choice is open. Today's rule needs no new option and bounds the total at twice the figure the caller already
chose, but the caller cannot buy a large report without also raising the verification allowance, or forbid
reporting work while keeping the mode. A separate reporting option would let the two be set apart, at the price of
one more number every caller must choose and every replay must repeat. The other opt-in modes are outside this
rule: `random` and `first-k` charge a fixed `5 * (visited_inputs + 1)` per evaluated candidate, bounded by the
domain size and the number of candidates, not by B.

**When the report is withheld.** In each case below the report is `{"completed": false, "reason": NAME}`; the
status, the witnesses, the verification figures and the reporting work already spent stand:

- `verification-incomplete`: verification stopped early, so no fibre is classified, and `failure_counts` is null;
- `reporting-allowance-exhausted`: the reporting meter reached its limit;
- `report-exceeds-exchange-bound`: the report, or the result that carries it, is larger than the shared exchange
  bound (`exchange_byte_bound`). Ask again with a smaller K;
- `list-exceeds-exchange-bound`: in a candidate list, the reports fit one by one but not together. Every report of
  the list is withheld; ask with a smaller K or fewer candidates;
- `tabulation-disagrees-with-judge`: the report's reading of the current target did not reproduce exactly the
  inputs the judge failed. No case is known; the check is there so that a wrong report cannot be emitted.

`evidence.failure_counts` is the same exact count per obligation that `first-k` gives. `evidence.repair_output`
names the output bound: `entry_bound = 2 * min(K, source_inputs)` (at most K target changes and K exceptions),
`entries`, `canonical_bytes` of the report and the shared `exchange_byte_bound`. K has no cap; each exception entry
lists at most one option per target answer plus the empty set. Diagnostic `rows` are omitted, as in the other
opt-in modes. Replay works as for the other modes and refuses `witness-mode mismatch` and `witnesses mismatch` by
name.

**How it fits the other feedback.** `first-k` lists failing inputs under the current target, and its count is
`inputs.failing`. A fibre report says for each fibre whether some single target answer is acceptable to every
input of it and, if none is, shows a set of inputs with no common acceptable answer from which no input can be
dropped (inclusion-minimal, which need not be the smallest such set). The two reports ask different questions
in general: the fibre report always asks for a common decoded answer that the source accepts, while the repair
report follows the obligations the card requires and allows the empty answer set. They agree when C1 and
nonvacuity are both required (or the strength is exact and every source input has an answer), with the same
decoder and answer universe. Then:

- a fibre is fixable exactly when the repair report has no exception in it;
- every conflicting subset contains at least one exception of the complete exception list.

Outside those premises either statement can fail; for example, without nonvacuity the repair report may answer a
fibre with the empty set and count no exception where the fibre report shows a conflict. The fibre report also
lists target instances that no input reaches; `fibres.total` here counts only instances some input reaches.
