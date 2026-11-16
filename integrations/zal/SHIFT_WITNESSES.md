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
