# Per-case shift search and case provenance

This is offline quality assurance of our own open-source tool. Two 2.8 additions let a caller search a declared
space of decoders for a [family of finite state machine shifts](SHIFT_FAMILIES.md) while the existing
[shift judge](FINITE_SHIFTS.md) decides every input:

- **witness mode `cases`** in the judge: per-case provenance over the judge's complete failure set;
- **`shift_family.py search`**: a per-case decoder search that judges one combined card per piece, folds the
  judge's per-case verdicts under four algebras and replays the chosen whole cards before reporting any Found.

A pass is reported as **finite checked at C in {…}** for the replayed decoders and the listed values only. Nothing is
claimed for other values of C, for other grammars, for runtime utility or for optimality outside the grammar.

## User story

A person, or a model proposing on their behalf, has a family card whose decoder needs a different rule on different
kinds of input: for the withdrawal family, one rule when the source pause is 0, one when it is 1 and one when it is
larger. They declare the decoder's skeleton with one hole per case, a small grammar of pieces, the values of C and
the budgets, each with its reason. The tool says whether some decoder in that space passes, how many do, how many
distinct functions they compute, which are smallest, and which are best for size and verification work. It replays
those whole cards through the unchanged family judge, and stores each piece that failed on a case, at a value of C,
as a checker-decided negative.

## Witness mode `cases`

```sh
python3 -B integrations/zal/run.py shift-check CARD --budget-work B --out DIR \
  --witness-mode cases --cases SPLIT.json
python3 -B integrations/zal/shift_family.py check FAMILY --development D --held-out H \
  --budget-work B --machine-row-allowance R --out DIR --witness-mode cases --cases SPLIT.json
```

The case split is a `zal/shift-case-split/1` object:

```json
{"schema": "zal/shift-case-split/1", "cases": ["0", "1", "2"],
 "program": {"schema": "zal/finite-expression/1", "expression": ["let", "p", ["get", ["get", ["var", "x"],
   ["const", "variables"]], ["const", "pause"]], ["if", ["eq", ["var", "p"], ["const", 0]], ["const", "0"],
   ["if", ["eq", ["var", "p"], ["const", 1]], ["const", "1"], ["const", "2"]]]]},
 "semantic_bound": {"steps": 16, "reason": "Loop-free: 16 terms, each visited at most once."}}
```

- `program` is a finite expression over `x` alone. `cases` is a nonempty list of distinct strings or integers.
  In a family, the program may name the family parameters; they are substituted per instance, like the encoder's.
- The judge decides exactly as in every other mode. Verdict, `shift_obligations`, `result`, verification `work`,
  coverage and the first witness of each obligation equal first mode's on the same card (tested on every shipped
  card and on the withdrawal pilot's control cards). `failure_counts` equal first-k's with a complete K.
- `evidence.case_report` (`zal/shift-case-report/1`) gives, for each declared case:
  - `inputs`, the number of source inputs of that case, and `failing_inputs`, the distinct failing ones;
  - `failures[o]` for each applicable obligation `o` (the required ones, `encoder`, and `decoder` when declared):
    the exact `count` of distinct failing inputs and the `first` failing input's witness, in the judge's order;
  - `work`, the verification work the judge's own meter charged for the inputs of that case;
  - `decoded_sha256`, a digest of the decoder's outputs (or faults) on the inputs of that case.
  `shared_work` is the work spent before the first input (endpoint interpretation). `shared_work` plus every case's
  `work` is the run's verification `work`; the judge checks this before it reports.
- **Output bound.** One entry per declared case and applicable obligation, each with one count and at most one
  witness: `case_output.entry_bound` = cases x applicable obligations. `case_output` also records the entries, the
  witnesses listed and the canonical bytes. A result above the 2,000,000-byte exchange bound is refused by name,
  never truncated. In the withdrawal family at C = 21, the all-zero decoder's complete first-k listing is refused
  (`serialized data budget exceeded`), while the same card in mode `cases` returns: 3 cases x 5 obligations.
- The case expression runs after verification on a reporting meter whose allowance is the caller's `--budget-work`;
  its steps and the digest slots are `witness_work`, never verification work. A case expression that faults, or that
  returns a value outside `cases`, withholds the report by name (`case-expression-fault`,
  `case-outside-declared-set`) and leaves the verdict unchanged. An incomplete verification reports the first
  witnesses it established, with no counts or work.
- The case split is part of `witness_policy`, so `--replay` recomputes the same report and refuses a different split
  (`case split mismatch`).

## `shift_family.py search`

```sh
python3 -B integrations/zal/shift_family.py search REQUEST.json --out DIR
```

The request is a `zal/shift-search-request/1` object; every number in it carries its reason
(`examples/shift-search/withdrawal-pause/request.json` is the withdrawal first use, `examples/shift-search/counter/`
a small QA fixture):

| Field | Meaning |
|---|---|
| `base` | A family card (path and SHA-256) with source, target, encoder, strength, required obligations and one semantic bound for every card of the search. It declares no decoder. |
| `decoder` | The interface (`g: D x Y' -> Y`), the skeleton (a finite expression with one `["hole", CASE]` per case) and the list of cases. |
| `grammar` | Leaves and guards (text and finite expression each), form rules (`distinct-branches`, `no-repeated-enclosing-guard`) and `size_bound` with `nodes` and its `reason`. |
| `values` | Development, held-out and replay-held-out value files (`zal/shift-family-values/1`). |
| `budget_work`, `machine_row_allowance` | The per-instance verification allowance and row allowance, each `{value, reason}`. |
| `card_allowance`, `replay_allowance` | The most combined cards and replays the caller allows, each `{value, reason}`. |

The command, in order:

1. **Checks factorisation syntactically, before any judge call.** Each case has exactly one hole and there is no
   other. The smallest subterm holding every hole is a tree of conditionals whose branches are holes or further
   conditionals. Every guard reads only `x` and let-names bound, on the way to that tree, to loop-free expressions
   over `x`. So at any input every evaluation of the dispatch selects the hole of that input's case, and a piece can
   change the decoder's output only on its own case. The case expression for mode `cases` is derived from that same
   dispatch, not supplied separately. Every required obligation must be in the judge's per-input set (C1, C2,
   nonvacuity); an obligation that relates two inputs would make factorisation unsound and is refused.
2. **Enumerates the grammar**: every `leaf | if guard then piece else piece` within the size bound under the declared
   form rules, ordered by (size, text). It refuses, while enumerating, once the count passes `card_allowance`.
3. **Judges max(a_k) combined cards**: card i puts piece i in every hole. Each card is judged by
   `shift_family.check_path` in mode `cases` at every development and held-out value.
4. **Decides each piece on each case from the judge's report**: wrong if the judge found a failing input of that case
   at some value; correct if every instance completed with a completed case report and no failing input of that
   case; otherwise unresolved.
5. **Blocks** (status Unknown, no folds) on any unresolved piece, on shared work that differs between cards, and on a
   **budget that could bind**: for each value, the shared work plus the largest work of any piece on each case must
   not exceed `budget_work`. This is measured from the judge's per-case work, so it covers every card of the whole
   product, not only the combined cards.
6. **Folds**, when nothing blocks:
   - exists (Boolean): every case has a correct piece; a case with none gives status Refuted, "none in this
     grammar", with no smallest decoder and no per-case argmin combined across it;
   - syntactic count (counting): the product of the per-case correct counts;
   - distinct-function count: the product of the per-case numbers of distinct `decoded_sha256` vectors over all
     judged values, so syntactic variants that compute the same outputs count once;
   - smallest (tropical): skeleton nodes plus each case's least piece size, with every decoder attaining it;
   - Pareto over (decoder nodes, verification work at the largest judged value): per-case fronts, their Minkowski
     sum and one more filter. This is exact because both coordinates are sums over the cases.
7. **Replays** every chosen decoder (smallest and Pareto, at most `replay_allowance`, else blocked) as a whole card
   through the unchanged `shift_family.check_path` (first-k, K = 1) at the development and replay-held-out values.
   Found is reported only when every replay is Found and its work equals the factorised prediction at every judged
   value; otherwise the result is blocked (`replay-disagrees`).
8. **Writes** `result.json` (`zal/shift-search-result/1`), `pieces.json`, `case-split.json`, every card and judge
   artifact, and `refutations.jsonl`: one `zal/shift-search-refutation/1` record (kind `counterexample`) per wrong
   piece, case and value, scoped to that case, binding, request, base, skeleton and case split, with the failing
   counts, the first witnesses and the path of the judge's evidence card. Each is decided by the judge and can be
   rechecked by replaying that evidence card.

Exit codes: 0 Found, 1 Refuted (none in this grammar), 2 Unknown (blocked) or refusal.

## First use: the withdrawal pause decoder

The request reproduces the ADP pilot's grammar (leaves `p`, `q`, `C`, `0`, `1`, `p-1`; guards `x.event == tick`
and `q == k` for k in {0, 1, 2}; S = 10, 126 pieces, the same table as the pilot's), on the admissible-domain judge
of this revision. Development {1, 2}, held-out {3, 4}, replay {1, 2, 3, 4, 21}.

Run on 2026-11-17 at commit `e68c836e` (CPU 15, nice 19), output 48 MB. The later judge edit only stops passing an absent case split as a keyword, so callers keep their earlier call shape; it changes no verdict, count or work, and these results are reused with that recorded difference (the evidence files carry the `e68c836e` identities):

| | Pilot (declared-domain judge, `a2e2eb1c`, in-process route) | This command (admissible-domain judge) |
|---|---|---|
| Correct pieces per case (0, 1, 2) | 6, 30, 3 | 6, 30, 3 (case 2: 30 correct on development alone) |
| Syntactic count | 540 | 540 |
| Distinct functions | 1 | 1 (1 per case) |
| Smallest | 61 nodes, 12 decoders | 61 nodes, the same 12 decoders |
| Pareto set (nodes, work at C = 4) | {(61, 331,922)} | {(61, 82,468)}, the same 12 decoders |
| Replays at C in {1, 2, 3, 4, 21} | 12 of 12 Found | 12 of 12 Found; work equals the prediction at C = 1 to 4 |
| Judge calls | 126 cards (504 instances) + 1 calibration, 12 replays | 126 cards (504 instances), 12 replays (60 instances) |
| Wall time | 1,926.7 s + 352.8 s replays | 697.2 s judging + 121.9 s replays = 820.5 s |

- The work figures differ because this revision's judge covers the admissible states only (804 source inputs at
  C = 4 rather than 3,600); the verdicts, counts and chosen decoders are the same.
- No piece was unresolved. The largest work of any product card was 85,436 at C = 4, under the budget of 1,907,282,
  so the budget could not bind.
- 1,179 per-case refutations were written.
- Scope: the 12 replayed decoders are finite checked at C in {1, 2, 3, 4, 21}; the folds are over this grammar at
  C in {1, 2, 3, 4}.

## What this does not claim

- No claim for any C outside the listed values; there is no cutoff theorem for these families.
- No claim outside the declared grammar and skeleton; "none in this grammar" is not "none".
- The count of distinct functions is over the judged domain only.
- Work is the judge's verification work, a cost measure, not runtime.

## Prior art

The method is published; what is new here is the setting (an exact finite shift judge's complete per-input failure
set, used as provenance, with mandatory whole-card replay).
- Per-case search with a given case split: EUSolver (Alur, Radhakrishna and Udupa, TACAS 2017) with its predicates
  given, and STUN (Alur, Černý and Radhakrishna, CAV 2015), which require point-wise (separable) specifications.
- The exactness condition, an independent join of version spaces: Lau, Wolfman, Domingos and Weld, Machine Learning
  53, 2003, Theorem 2.
- One search space under several evaluation algebras: algebraic dynamic programming (Giegerich, Meyer and Steffen,
  Science of Computer Programming 51, 2004) and Bellman's GAP (Sauthoff, Möhl, Janssen and Giegerich,
  Bioinformatics 29, 2013); the Pareto product (Saule and Giegerich, Algorithms for Molecular Biology 10, 2015).
- Smallest and Pareto over syntactic objectives on a grammar: QSyGuS (Hu and D'Antoni, CAV 2018).
- The failure set as provenance, and exists, count and smallest as its homomorphic images: provenance semirings and
  why-provenance (Green, Karvounarakis and Tannen, PODS 2007).
- The empty-class rule: Baril, Couceiro and Lagerkvist, Discrete Applied Mathematics 2026, Example 7. Counting
  distinct outputs rather than syntax: observational equivalence as in TRANSIT (Udupa et al., PLDI 2013).
