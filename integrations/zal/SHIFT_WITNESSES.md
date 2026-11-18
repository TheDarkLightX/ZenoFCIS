# Shift witness feedback

The supported interfaces are the `run.py shift-check` and
`shift_family.py check` command lines. Python helpers are internal.

## Default mode (behaviour change of the 2.8 line, 2026-11-17)

`run.py shift-check CARD --budget-work B --out DIR` with no `--witness-mode` runs **repair mode with K = 4**
(`shift_witness.DEFAULT_MODE`, `shift_witness.DEFAULT_REPAIR_WITNESSES`). The owner decided this on 2026-11-17,
after the held-out live test H1e: "Repair mode shouldbe the default. It seems to work well." K = 4 is the K
registered and measured in the live test H1d and in H1e. The same default applies to `--candidates` and to the
Python entry points `shift_check.check`, `check_path` and `candidates` (a mode or K that is not given is `None`,
resolved in one place, `shift_witness.resolve`).

- `--witness-mode repair` without `--witnesses` takes K = 4; a given K wins. `--witnesses K` with no mode is repair
  mode with that K.
- `--witness-mode first` is unchanged: the first failing input per obligation and the legacy diagnostic rows, the
  same bytes as before (the first golden), evidence without a `witness_policy` field, and the same historical
  semantics identity. Before 2.8 this was the default.
- `first-k` and `first-k-last` still require `--witnesses`. `--witnesses` with `first`, `random` or `fibres` is
  still refused, and so is `--witness-seed` without `random`.
- `first-k-last` stays opt-in. [Fibre mode](SHIFT_FIBRES.md) stays opt-in until it has a compactness measure or a
  cap on what one refuted round can reveal: in H1e one refuted fibre-mode round on a rule card revealed the whole
  hidden table (median 943 of 943 hidden rows).
- `--replay` with no `--witness-mode` replays the policy recorded in the evidence card, so evidence recorded under
  the old default (no `witness_policy`, which means first) still replays. A given mode that differs from the
  recorded one is refused (`witness-mode mismatch`); a given seed or K must agree with the record.
- Callers whose behaviour must not change name first mode: review (`extended_review.py`), value checking
  (`shift_value.py`) and the reason differential driver. The MCP tool `zal_shift_check` has no mode parameter and
  follows the default. (Naming first there would change the first-mode identity, which hashes the MCP source.)
  The review and value checker identities change with this edit; a review workspace saved under the earlier review
  build is refused on load (`review workspace snapshot mismatch`), because its stored freshness `current` is
  recomputed as `stale`.
- The evidence-card format is unchanged: `witness_policy` records the mode and K that produced the card. When
  repair mode's own result cannot be exchanged and first mode's own result of the same run comes back (case 3 of
  the exchange rule below), that card is first-mode evidence and replays as first; it does not record that repair
  mode was asked for.
- Every non-first mode's `implementation_sha256` binds the actual source bytes, so this edit changed it, as every
  edit of the judge's sources does. Non-first evidence recorded before the edit no longer replays, and reasons
  recorded under the earlier reasons-mode build are out of scope (`judge_build`).

## Cases mode (2.8, opt-in)

`--witness-mode cases --cases SPLIT.json` takes a case split (`zal/shift-case-split/1`: a finite expression over `x`
and a finite list of cases). For each case and applicable obligation it reports the exact count of distinct failing
inputs, the first witness and the case's verification work, read from the verification meter and never charged to
it, plus a digest of the decoder's outputs on that case. Output is bounded by cases x applicable obligations with one
witness each, and refused by name above the exchange bound. `witnesses` lists first mode's witnesses and
`failure_counts` the exact counts. The case split is recorded in `witness_policy`. A split may also declare output
`fields` (round 2): each case then reports, per field, the failing inputs whose decoded answer differs from the
source answer there, plus differences outside every field, decoder faults that hide the fields, and inputs without
exactly one source answer, which are never attributed. Without `fields` the report is unchanged. Details and the
search that uses it are in [per-case shift search](../../docs/zal/SHIFT_SEARCH.md).

In `shift_family.py check --witness-mode first`, a result that exceeds the exchange limit is refused with the mode
named and the alternative given: `--witness-mode first-k --witnesses 1` returns the same verdict, obligations and
verification work with one witness per obligation. First mode's bytes are unchanged for every result that fits.

## First mode

`--witness-mode first` retains the first failing
input per obligation and the legacy diagnostic rows, with the same evidence bytes and the historical semantics
identity as before 2.8, when it was the default.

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

Every mode other than first omits diagnostic `rows` (the field is an empty list), since those
rows disclose all failures. Random evidence discloses no failure counts or
prefix certificate. `evidence.witness_policy` stores the mode, seed, PRNG name
and current implementation identity. Missing policy means the historical
`first` mode. Its absent field preserves old evidence bytes. Source-drift
checks still cover actual loaded bytes; the first-mode identity is explicitly
a compatibility identity pinned to the original `3f856596` semantics. Evidence of
every other mode additionally binds actual source bytes.

The verification loop already visits all inputs and all current target answers,
even in `first` mode. Random and first-k selection add no predicate, encoder or
decoder execution. The [fibre mode](SHIFT_FIBRES.md) also evaluates alternative
answers from the finite target universe, charged to the reporting meter.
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
`zal_notation.core.MAX_BYTES` (2,000,000 bytes).

**Size and framing contract (output and input alike).** Each file the CLI
emits (`result.json`, `evidence.json`) is the canonical JSON body followed by
one newline, `shift_repair.FRAMING`. The allowance bounds the whole emitted
file, framing included: at most 2,000,000 bytes, so a body of at most 1,999,999
bytes. That is exactly what the bounded reader accepts
(`finite_evidence.read_bytes` and `read_json`, and so `--replay`). The CLI
checks each file framed before writing it (`shift_repair.exchange_text`);
a result whose file would be larger is refused by name, never emitted and
never shortened by silently truncating K or its count. `canonical_bytes`
fields measure bodies, without the framing. Until fix round 3 the check was on
the body alone, so a body of exactly 2,000,000 bytes was emitted as a
2,000,001-byte file that the reader refused; such a result is now refused
instead. That one boundary is the only change in what first mode emits. The bound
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

`--witness-mode repair --witnesses K` (since 2.8 the default, with K = 4; see "Default mode" above) keeps the verdict, the witnesses and every checked part of `first` mode, and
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

**What the report promises, and what it does not.**

1. **Counts are exact.** Every count (`fibres`, `inputs`, `target_changes.count`, `exceptions.count`) is for the
   whole domain and does not depend on K. `inputs.exceptions` is a joint minimum: no assignment of target answers
   leaves fewer failing inputs with this encoder and decoder. It is never larger than `inputs.failing`, and smaller
   whenever the target is also wrong on some fibre.
2. **Lists can be cut.** `target_changes.listed` and `exceptions.listed` hold at most K entries each, and `complete`
   says whether a list is whole. A cut list says nothing about the entries it leaves out.
3. **An exception is not beyond repair on its own.** It fails the best option of its fibre. Another answer may pass
   it while failing other inputs of the fibre; `passes_with` lists every such option. An exception with an empty
   `passes_with` passes with no target answer at all: the obstacle is the decoder or the answer universe, and no
   change of the encoder alone removes it.
4. **A sufficient recipe for a shift the judge finds.** Apply every target change and send every exception to a
   target instance of its own that answers one of its `passes_with` sets. The judge finds the result when all of
   these hold: both lists are complete; every exception has a non-empty `passes_with`; the new target instances and
   program bounds are themselves admissible; and C1 and nonvacuity are both required.
5. **The recipe is sufficient, not necessary.** When one of its conditions fails, nothing is promised either way,
   and the judge decides when the changed card is checked. With a cut change list the applied shift can stay
   refuted (a needed change is missing) or be found (the missing change was not needed once the exceptions had
   instances of their own). Without nonvacuity the best option can be the empty answer set (`"best": []`); no
   input then fails, but an obligation can be left with no case, and the judge answers Unknown (`vacuous:C1`).

Reading the counts:

- `exceptions.count` 0: with every target change applied, no input fails. All the changes are known only when
  `target_changes.complete` is true.
- A few exceptions: under the best target, only these inputs fail. That best target is the current one only where
  no change is listed.
- `exceptions` close to `single_fibre_exceptions`: this encoder says little about the answer.

A found shift says nothing about description length or the cost of the added instances. Every statement is finite
checked on the declared domain, for this encoder and decoder only. The report is not a claim about other encoders,
and it grants no authority. The tests pin each case named above.

**What the caller receives.** One rule decides, for one card and for a candidate list alike: the caller receives the
richest result that can be exchanged, in this order. A result can be exchanged when its emitted file, body and
framing, is within the allowance (the size and framing contract above).

1. The result with its report (for a list, every candidate's report).
2. The same result with the report replaced by a named notice: `report-exceeds-exchange-bound` for one card;
   `list-exceeds-exchange-bound` for every report of a list whose reports fit one by one but not together.
3. First mode's own result of the same run, byte for byte.

So whenever first mode's result can be exchanged, the caller of this mode receives a result with first mode's
status, witnesses and verification figures. In cases 1 and 2 the reporting work spent is recorded
(`coverage.witness_work`). In case 3 the result carries no feedback field, so the reporting work spent is not
recorded, and what comes back is first-mode evidence: it replays as first mode. Case 3 arises only on a result
already at the exchange bound whose added fields outweigh the diagnostic rows this mode drops.

The guarantee is one-way. A first-mode refusal does not imply a refusal in this mode: the result with its report,
or with its notice, omits first mode's diagnostic rows, so with many inputs it can be the smaller one and is then
exchanged while first mode's own result cannot be. Only when none of the three can be exchanged is the invocation
refused.

A report is also replaced by a notice, in an otherwise complete result, when it cannot be produced:

- `verification-incomplete`: verification stopped early, so no fibre is classified, and `failure_counts` is null;
- `reporting-allowance-exhausted`: the reporting meter reached its limit;
- `tabulation-disagrees-with-judge`: the report's reading of the current target did not reproduce exactly the
  inputs the judge failed. No case is known; the check is there so that a wrong report cannot be emitted.

**Reporting work.** The report is built after the judge has fixed its status, from the judge's own per-input record
and from further decoder runs. Reporting is charged to a reporting meter and never to the verification meter. Its
charges are:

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
one more number every caller must choose and every replay must repeat. The other modes are outside this
rule: `random` and `first-k` charge a fixed `5 * (visited_inputs + 1)` per evaluated candidate, and `first-k-last`
`5 * (visited_inputs + 2)`, bounded by the domain size and the number of candidates, not by B.

`evidence.failure_counts` is the same exact count per obligation that `first-k` gives. `evidence.repair_output`
names the output bound: `entry_bound = 2 * min(K, source_inputs)` (at most K target changes and K exceptions),
`entries`, `canonical_bytes` of the report and the shared `exchange_byte_bound`. K has no cap; each exception entry
lists at most one option per target answer plus the empty set. Diagnostic `rows` are omitted, as in every mode
other than first. Replay works as for the other modes and refuses `witness-mode mismatch` and `witnesses mismatch` by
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


## First-k with the last witness

**For whom:** a proposer who wants the most from a short packet.

`--witness-mode first-k-last --witnesses K` (opt-in) is `first-k` with one more witness per failed obligation: the last
failing input in source order. The keyword interface is
`shift_check.check(document, base=..., budget_work=B, witness_mode='first-k-last', witnesses=K)`.

- `failures`, `evidence.witnesses` and `evidence.failure_counts` are exactly those of `first-k` at the same K.
- `evidence.last_witnesses` has one entry per failed obligation, in the order the obligations first failed, in the
  same shape as every other witness. At an input with several failing answers the first is kept.
- No input before the first listed witness of an obligation fails it, and none after its last witness. With a
  short list, the unlisted failures all lie between the last listed witness and the last witness.
- `evidence.witness_output`: `entry_bound = applicable_obligations * (min(K, source_inputs) + 1)`, `entries`, the
  `canonical_bytes` of the two lists together, and the shared `exchange_byte_bound`.
- `coverage.witness_work = 5 * (visited_inputs + 2)`: the `first-k` charge and one more final slot per possible
  obligation for the last witness. Like `first-k`, it does not depend on K or on how many inputs fail.
- When verification stops early, `last_witnesses` and `failure_counts` are null: the last failure of a prefix is not
  the last failure of the domain.
- The caller receives the richest result that can be exchanged: this result, or else first mode's own result of
  the same run, byte for byte (the rule of the repair report, without a notice step). Unlike `first-k`, an
  oversized list is therefore never a refusal while first mode's result can be exchanged.
- Replay works as for the other modes and refuses `witness-mode mismatch` and `witnesses mismatch` by name.

**Which form to ask for.** Decide by how many bytes of feedback the proposer can use.

- A short packet: `first-k-last` with a small K. The repair report spends a fixed part on its counts before it
  lists anything, and `first-k-last` spends the same bytes on more witnesses.
- A longer packet, a large failing set, or a target that may itself be wrong: `repair`. Its list is never longer
  than the failure list, it names the target answers to change, and its counts say how far the encoder is from
  one that could work.


### Completed Found cards (2.8 reporting revision)

A completed Found card reports `completed: true` and `reason: nothing-to-repair`
in repair mode. It needs zero reporting work: the checked current target already
attains zero exceptions. The notice includes empty target changes and exceptions;
it omits uncomputed fibre totals and the single-fibre comparison. Refuted cards
still use the complete repair procedure and its caller reporting allowance.
