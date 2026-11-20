# Parameterised finite-state-machine shift cards

`integrations/zal/shift_family.py` prepares finite-state-machine template shifts and checks
explicit finite families with the existing [shift judge](FINITE_SHIFTS.md).
For machine endpoints, Found means the card’s required obligations are **finite checked at the listed values**
for one step, over every admissible source state and every declared input there. This includes unreachable
admissible states. Refuted identifies a failing listed binding. Unknown records unresolved obligations.

The command line is the supported interface. Python helpers are internal.
See [shift synthesis](SHIFT_SYNTHESIS.md) for the plan, search and replay workflow.

## Propose a family

A `zal/shift-family-card/1` has the ordinary shift card's `encoder`, optional
`decoder`, `strength`, `required` and positive `semantic_bound` with its reason.
It can have an `id`. Unknown fields are refused. See the complete
[identity card](../../integrations/zal/examples/shift-families/identity.json).

The source reference is:

```json
{
  "kind": "zal-template",
  "path": "../templates/bounded-counter.zal",
  "sha256": "SHA256_OF_THE_EXACT_SOURCE_BYTES",
  "syntax": "symbolic",
  "accepting_output": {
    "program": {"schema": "zal/finite-expression/1", "expression": ["const", true]},
    "semantic_bound": {"steps": 1, "reason": "One Boolean constant term."}
  }
}
```

Parameters and their lower bounds come from the existing
[profile-2 finite-state-machine template](PARAMETER_TEMPLATES.md). Both symbolic and controlled
English sources are supported. A target is another `zal-template` with exactly
the same parameter declarations, or a concrete `problem-card` or `zal-model`
reference using the ordinary shift-card schema. Concrete export directories are
outside this family-card version. A concrete target's statement bytes stay fixed
across the family. Template targets are recorded as growing with the parameters;
that label describes the syntactic kind, without measuring actual growth or cost.

`accepting_output` has exactly the existing judge's meaning: it selects the
outcomes that count as answers. The constant-true predicate above includes every
defined decision, including rejection, for the identity control. An Accept-only
predicate represents a different answer relation; identity with nonvacuity can
then fail on rejected inputs. No predicate filters a decision trap out of an
otherwise inadmissible machine endpoint.

An expression term `["param", "C"]` becomes `["const", 5]` at C = 5. It is a
constant, never a new runtime variable. Parameters work in encoder and decoder
programs and in a template endpoint's accepting-output program. `const` payloads,
record keys, variable names, IDs and reason text are literal data. They are never
searched or replaced as strings. Program syntax, interfaces and obligations are
then admitted by the ordinary shift-card implementation. Semantic bounds remain
positive integer declarations with reasons; they are not verification allowances.

## Instantiate without a verdict

From the repository root:

```sh
python3 -B integrations/zal/shift_family.py instantiate \
  integrations/zal/examples/shift-families/identity.json \
  --param C=5 --out shift-five
python3 -B integrations/zal/run.py shift-check shift-five/card.json \
  --budget-work 391 --out shift-five-checked
```

The example allowance 391 comes from the accounting bound in
[allowance.json](../../integrations/zal/examples/shift-families/allowance.json),
for this corpus and default repair mode. It is not a tool default.

The machine endpoint uses the existing finite-FSM parser so that a template and its concrete rendering admit
the same domain. Profile 2 accepts at most 64 values per variable, 4,096 configurations and 16,384 input
tuples. These bound per-variable enumeration, state enumeration and the decision-row scan respectively.
The registered withdrawal uses 15,840 rows at C=21 and needs 16,560 at C=22. This brackets the existing
row ceiling on a shipped family. At `83b89502`, two 64-value variables, two Boolean context names and one event produced four context assignments and 16,384 tuples. The run used 36,870 verification units (1.87 s, 56,204 KiB process peak). Each over-bound control refused before verification. These parser ceilings preserve interoperability. There is no numerical calibration selecting 64, 4,096 or 16,384 as hardware limits. Callers can choose a smaller row allowance.

The machine syntax also inherits the existing replay profiles. Legacy inputs allow 65,536 source bytes, eight states and eight events. Profile 2 admits 96 statements, integer literals with magnitude up to 32,767, four facts, four state variables and two integer input fields. Profile 3 admits three integer input fields. Names and rules are limited to 32, invariants, requirements and unresolved obligations to eight each, fairness and games to four each, combined temporal and game properties to eight and traces to 64 steps. Formula input permits 4,096 characters, 1,024 tokens and depth 64. Internal expressions also have a depth guard of 24 and, where applicable, 128-node, 16-depth and 4,096-character guards. Game syntax supports two players and two through four objectives. These are compatibility limits. The parser documentation gives no comparative measurements selecting the cutoffs.

Instantiation calls `Template.instantiate` on every template endpoint. Its
ordinary parser enforces all the existing literal, range, configuration and
input-tuple limits. Output is a new directory with `source.zal`, `target.zal`
(or a concrete target copied byte for byte), and `card.json`. Machine statements
are canonical symbolic renderings of the existing instantiated models. The card
is ordinary `zal/shift-card/1`, canonical JSON plus one newline. Its relative
paths name those statements, its pins bind their exact emitted bytes, and its
expression positions contain the integer substitutions. This output is byte
identical to the same explicit substitutions and ordinary parsing/rendering.
Instantiation reports `verification: not run`.

Bindings must give every parameter exactly once. Missing and extra names,
non-integers (including Booleans), values outside the declared/literal range,
and inadmissible concrete instances are refused by name. Existing destinations
and paths containing symbolic links refuse. Source files must be ordinary,
digest-pinned files. The emitted card can be checked through the ordinary concrete CLI.

## Check development, then held-out values

Each value file is a `zal/shift-family-values/1` object with `id`, a nonempty
`reason`, and a nonempty `values` list of complete binding objects. For example:

```json
{
  "schema": "zal/shift-family-values/1",
  "id": "development",
  "reason": "Lower endpoint and the original two-slot instance.",
  "values": [{"C": 1}, {"C": 2}]
}
```

Duplicate bindings, overlapping development and held-out sets, and malformed
bindings refuse. The checker prepares pinned instance files for every binding before native checking. A native endpoint refusal leaves an Unknown row with its reason. Each value source is compared again before publication. Freeze both value files before the run. Held-out means a caller-declared set; the tool cannot authenticate whether a
person or model previously inspected it. A pilot must freeze larger held-out
values before choosing or tuning proposals.

```sh
python3 -B integrations/zal/shift_family.py check \
  integrations/zal/examples/shift-families/identity.json \
  --development integrations/zal/examples/shift-families/development.json \
  --held-out integrations/zal/examples/shift-families/held-out.json \
  --budget-work 391 --machine-row-allowance 7 --out checked-counter-family
```

There are no default value sets, work budget or machine row allowance. The
example row allowance 7 is exactly the largest counter domain, C+1 at C=6.
The family tool requires `--machine-row-allowance` and passes it explicitly to
every development and held-out instance. See the [machine endpoint allowance](FINITE_SHIFTS.md#machine-endpoint-row-allowance-28). The caller supplies a positive
verification allowance for **each instance**; a list of N values can consume
up to N times that verification allowance in one pass. A standalone family certificate replay has a separate per-instance cap equal to the original allowance. Reporting draws on its own meter. Parsing, substitution and file preparation are outside that
verification meter. Transport uses the existing JSON byte allowance, including
the final newline; oversized family results refuse without truncation.

For each value, the tool runs the shift judge and keeps the native
`result.json` and `evidence.json` for each completed call in an indexed phase directory.
For the four-binding counter identity at `83b89502`, the independent pass used four calls and 188 verification units. The family packet separates `development` and `held_out` and records verdicts,
obligations, checked parts, coverage/work, unresolved obligations and witnesses.
Each completed phase row includes the SHA-256 of its framed concrete card and receipt. The judge's witnesses retain their original form. Family `refutations` pair each
one with `bindings`; `refuted_values` lists every Refuted binding even if the
selected witness mode withholds witnesses on incomplete verification.

All Found gives Found and the explicit finite scope. A concrete counterexample
at one binding refutes the card's family claim, even when other bindings are
Unknown. Otherwise any Unknown gives Unknown, with its
bindings listed. An endpoint refusal can leave `refusal.json` in its instance directory. An endpoint refused by the judge is an unresolved instance,
recorded as Unknown with its named refusal and unresolved obligations. Its
verification work is `null`: the existing exception interface supplies no
metered result. This is neither zero work nor a semantic refutation. Refusal
artifacts are retained, and the remaining values are still attempted.

`--witness-mode`, `--witness-seed` and `--witnesses` pass through unchanged.
An omitted mode remains `None`, letting the judge select its own default
(repair, K = 4, registered and measured in H1d and the held-out H1e run, as recorded in `shift_witness.py`). `--cases SPLIT` passes a case split to the judge's
witness mode `cases` (2.8); its program may name the family parameters, which are
substituted per instance, and each instance record then carries the judge's
`case_report`. To search a declared grammar of per-case decoder pieces, use
`shift_family.py search` ([per-case shift search](SHIFT_SEARCH.md)). See
[the witness contract](../../integrations/zal/SHIFT_WITNESSES.md), including
incomplete enumeration and exchange fallback. A fallback records the requested policy, implementation and cause. Exit codes are 0 Found, 1 Refuted and 2 Unknown or input/output refusal.

## The proposer slot

`check --candidates FILE` accepts `zal/shift-family-candidates/1` with a nonempty
`candidates` list. Each entry has a unique `id`, a `path` relative to the manifest,
and the family card's raw `sha256`. There is no proposer field. All entries must
pin the same source template and accepting predicate. Each candidate gets every
development value followed by every held-out value, with the command's allowance
for each instance. Input digests are checked again after the run.

```sh
python3 -B integrations/zal/shift_family.py check \
  --candidates integrations/zal/examples/shift-families/candidates.json \
  --development integrations/zal/examples/shift-families/development.json \
  --held-out integrations/zal/examples/shift-families/held-out.json \
  --budget-work 391 --machine-row-allowance 7 --out checked-counter-proposals
```

The list admits one development and held-out snapshot and shares them across
all members and confirmations. The parent compares each child’s family digest
with the manifest member and checks the ordered bindings against `value_sets`.
A disagreement or an edit to the source bytes during checking gives a refusal.
Each candidate retains its family result and adds target-kind growth and encoder
and decoder expression-node counts. A parameter counts as one term, like its
substituted constant; constant payload data are not expression nodes. An absent
decoder has size `null`. List Found means at least one listed family is Found at
every declared binding. The packet names the first such member as
`selected_candidate` and displays its listed binding scope. List Refuted
requires an independent replay of a whole concrete card for every member,
confirming a counterexample at a listed binding. Each excluded member's
`refutation` holds the binding, obligation, witness and receipt. The refutation object pins the concrete card and receipt by SHA-256. Kernel replay checks each reported member and the parent compares the pins again before writing the list packet. Read `judge_calls` for proposer work and `kernel_replay` for the independent whole-card work. At `83b89502` an empty 16-member list used 32 original instances, 16 confirmations and 16 kernel replays. A positive list then used 32 initial instances and two kernel replays.

The shipped counter controls use development C in {1, 2}, held-out C in {5, 6}.
The identity is a degenerate plumbing control. The two proposed decoder controls
are wrong only at 5 and only at 6. The judge must find each control at every other
listed value and refute it at its planted value, including the largest held-out
value. With only 5 held out the list selects wrong-only-at-6. With only 6 held out it selects wrong-only-at-5. Replacing 5 with 6 between members refuses the list. These finite cases establish no general extrapolation guarantee.

## Withdrawal admission and admissible-state first use

The [original withdrawal template](../../integrations/zal/examples/templates/withdrawal-pause.zal)
is a ZAL model in the form of a finite state machine. It has 60(C+1) declared
configurations and 720(C+1) declared input tuples. The parser's maximum admitted
C is 21: min(4096/60 rounded down minus one, 16384/720 rounded down minus one,
64 minus one) = min(67,21,63). The row allowance bounds that declared scan even
though the shift domain contains only admissible configurations. Each declared input tuple consumes one possible decision row.

The four invariants leave 5(C+1) idle configurations and 7(C+1)+7 waiting
configurations, a total of 12C+19. At C=2 this is 43. Each has 12 inputs.
All of them are judged, including any that are unreachable. The original
unguarded `pay` can underflow only in an invariant-invalid configuration;
that fault no longer blocks the model endpoint. The old all-declared-state
rule refused that source. The separate guarded template is retained as a
comparison fixture; no guard has been added to the original.

[Registered first uses](../../integrations/zal/examples/shift-families/admissible/registration.json)
freeze development {1,2}, held-out {3,4,21}, each caller budget, row allowance
and witness allowance, with their reasons before invocation. The registration was frozen on 2026-11-17. Values 3 and 4 distinguish named controls. Value 21 is the last admitted by the declared-row bound. The
[original-source controls](../../integrations/zal/examples/shift-families/admissible/original-controls.json)
find identity at every value and refute the decoder controls exactly at 4 and 21.
The [pause-class proposal](../../integrations/zal/examples/shift-families/admissible/pause-class.json)
uses the previous round-two decoder and concrete target with pause values
{0,1,2}. It is finite checked at C in {1,2,3,4,21} on the original source.
The decoder retains the original counter; this is a one-step shift, without a
claim that a running machine can discard that counter or that traces refine.

The [free-balance proposal](../../integrations/zal/examples/shift-families/admissible/free-balance.json)
uses a target template storing `free = balance - reserved`. The encoder changes
the stored representation, the target computes the step, and the decoder
restores balance as free plus reserved. It is finite checked at C in
{1,2,3,4,21}. For an old/new build comparison, legacy-header snapshots of the
same proposal avoid the old parser's syntax refusal. The old build refuses the
original source's range fault before it reaches encoding. Using the existing
guarded source isolates the domain rule: the same guarded free-balance family
card is Refuted under the old rule at reserved > balance and Found under the
admissible-state rule. No economic or execution-cost claim follows.

The [domain controls](../../integrations/zal/examples/shift-families/admissible/domain-controls.json)
use a small finite state machine with invariant count <= 1, declared counts
{0,1,2}, and only count zero reachable. A decoder wrong only at count two is
Found under the admissible rule and Refuted under the old rule. A decoder wrong
only at count one is Refuted under the admissible rule. This distinguishes the
owner's invariant-defined choice from a reachable-only domain.

## A concrete finite state machine target

[concrete-target.json](../../integrations/zal/examples/shift-families/concrete-target.json)
shows a ZAL model in the form of a finite state machine as a fixed target.
The source is the bounded-counter template; the target is a concrete counter
with capacity six. Its bytes stay fixed across development {1,2} and held-out
{5,6}. The encoder passes the input through. The decoder keeps target answers
below the source capacity and reconstructs the source's full rejection at that
capacity, using the original input. This is a finite one-step shift, without a
claim that the concrete target runs a whole source execution by itself.

```sh
python3 -B integrations/zal/shift_family.py check \
  integrations/zal/examples/shift-families/concrete-target.json \
  --development integrations/zal/examples/shift-families/development.json \
  --held-out integrations/zal/examples/shift-families/held-out.json \
  --budget-work 261 --machine-row-allowance 7 --out checked-concrete-counter
```

The budget and row allowance are derived in
[concrete-target-allowance.json](../../integrations/zal/examples/shift-families/concrete-target-allowance.json).
A completed Found card in default repair mode now reports
`completed: true, reason: nothing-to-repair`, with zero reporting work.
Its already checked target attains zero exceptions. The tool does not enumerate
alternative answers or compute a single-fibre comparison for that notice.
Incomplete verification still cannot receive this notice.
