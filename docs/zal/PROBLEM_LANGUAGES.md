# Generate and revise a problem language

How can an addition-only learner express `3x + y` on four input pairs? Neither
one-node term nor any of the four three-node terms fits the confirmed labels.
That exhausts the issued four-node cut. With the supplied word `triple`, the
learner finds `y + triple(x)` at rank 13, with four surface nodes and seven
expanded nodes. The expanded program replays against the executable original
on all four pairs. ZAL renders the word on the two issued argument values.

Problem-language generation is one use of ZAL. An issue fixes the question and
test before the first attempt. A language adds typed definitions to the search.
Each original test, disclosed development label, derived reading and native
result has its own scope. The issuer can inspect the result and decide whether
the vocabulary captures the intended concepts.

This guide describes the **2.8 problem-language development branch**. Its native crate and the optimized fixture identify themselves as `zeno-fcis 2.7.0`. The issuer can opt into typed admission, scalar original-test replay and whole-card replay. Scalar credit and automatic completion require separate experimental switches. The issuer retains adoption authority.

On two earlier development originals, witnesses using the generated translation `x+2` and scale `5x` each qualified at rank 2. The translation labels were available in the first packet. The archived five-arm trial returned `transfer-not-demonstrated`.

## Open a development session

Run the commands from the repository root with Python 3. The Linux finite-data
worker inherits its 64 MiB address-space cap from the versioned containment
contract. The separate group-resources profile caps group memory at the same
value. In an earlier build, the 81,579,461-text-byte debug executable stopped
before parsing and the 41,216,969-text-byte optimized fixture ran. These
measurements qualify that fixture at the contract cap. On the round-8 host,
the pinned optimized CLI printed `zeno-fcis 2.7.0` with 64 MiB of address space and
exited on signal 11 before printing a version with 32 MiB. Its text section alone exceeds 32 MiB. [Containment contracts](../../crates/zeno-fcis-cli/src/containment_policy.rs) · [Worker](../../crates/zeno-fcis-cli/src/checker_process.rs)

```sh
python3 -B integrations/zal/language_revise.py plan --issue issue.json
python3 -B integrations/zal/language_revise.py open \
  --issue issue.json --plan-sha256 PLAN_SHA --session session
python3 -B integrations/zal/language_revise.py packet --session session --revision 0
```

Copy `plan_sha256` from the first result. `open` recomputes the plan and runs
the base search on the development tasks. Keep the issuer's inputs and native
evidence in its workspace. Give an external proposer the exported packet in a
workspace with access to that packet alone. The workflow takes an
issuer-supplied `issue.json`. To run the four-row scalar example and the
nested-call reading check from a checkout, give these fixtures a
native CLI that fits the worker's address space and is on the same filesystem
mount as `TMPDIR`. The fixtures prepare
the pinned issue in scratch and leave credit at its default.
[Executable fixtures](../../integrations/zal/test_language_revise.py)

```sh
export PLG_NATIVE=/absolute/path/to/zeno-fcis
export TMPDIR=/absolute/path/to/writable/scratch
(
  cd integrations/zal
  python3 -B -m unittest -v \
    test_language_revise.Production.test_credit_is_off_by_default_without_disabling_replay \
    test_language_revise.Production.test_reading_covers_replayed_nested_call_arguments
)
```

The `zal/language-issue/1` file includes `class_id`, `question`, `adapter`,
`sealed_commitment` and `tools`. It pins `test`, `dev`, `base`, `profile`,
`credit`, `limits` and `arms`. Each pin is an owner-relative `path` and the
`sha256` of the file bytes. Plan requires a positive integer value and nonempty unit, basis,
reason and evidence fields for every PLG limits entry. Plan checks the
fields for presence and type. On a joint issue it also checks the positive
values and reasons on the six native joint allowances. For example, a missing
fold value on the second task refuses planning before either base task runs. Four surface nodes admit the displayed unary
call, the other input and their sum, while addition alone cannot fit the four
labels at that cut. The pinned limits document records the
setting, reason and evidence under `surface_nodes`. Plan returns that entry
in `allocations.surface_nodes`. The issuer supplies the numerical justification. A taskless learn issue may omit the executable.
[Issue planner](../../integrations/zal/language_revise.py) The learn adapter uses a pinned native executable and a pinned
scalar original with its finite ABI. A learn task declares input domains,
output domain, the original test pin, and the first and last label ordinals.
The joint adapter uses a pinned native request template, each referenced
dependency and the exact port projection for each generated menu.

## Submit a definition

Save an inert `zal/problem-language/1` payload. Here is the scalar proposal for
the running example. The issue fixes the declarations shared with the base.
The definition's indexed body contains only the allowed core operations and
its positional formals.

```json
{
  "schema": "zal/problem-language/1",
  "profile": "scalar-strict/1",
  "types": ["Int", "Bool"],
  "literals": [],
  "operators": ["add"],
  "definitions": [
    {
      "id": "triple",
      "args": ["Int"],
      "result": "Int",
      "body": ["add", ["add", ["arg", 0], ["arg", 0]], ["arg", 0]]
    }
  ],
  "grammar": {"start": "Int", "surface_nodes": 4, "order": "size-production-children/1"}
}
```

```sh
python3 -B integrations/zal/language_revise.py candidate \
  --session session --revision 0 --id try_a --file language.json
python3 -B integrations/zal/language_revise.py render \
  --session session --language LANGUAGE_SHA --rung precise
```

Committing an attempt increments the session revision. During development the next packet projects that attempt. A trusted adapter disagreement leaves the session incomplete. Its test key identifies
the issued test descriptor. A qualified scalar task row identifies its
executable original by digest. Read qualification from the row for that attempt.
Each completed base or submission binds `runs/ATTEMPT/results.json`,
with one ordered row per issued task, including zero rows on a taskless issue.
Packet, exact retry and issuer render check the bound results and recheck decisive rows against the issuer inputs. The issuer checker re-admits the submitted blob against its frozen grammar, profile and limits. It reads the pinned task, original, hole-port list, template and binding roles. The native fold must identify the checked request and each issued value-set digest. For a scalar win it verifies the current candidate, equivalence receipt, syntax rank and reported surface and expanded sizes. For a joint win it checks the complete ranked menu, the selected syntax and encoder in the whole card, then runs the family judge at the original binding files. Missing witness evidence leaves the verdict open. Changed row bytes or a feedback digest give `different-problem / 2`. A semantic or candidate identity mismatch gives `trusted-disagreement / 3`. Earlier events can contain inline rows, a masked frontier or a partial prefix. The issuer needs the witness to recheck a historical qualification. Exact retry projects the visible status from the checked rows under the issue’s feedback mask. A skipped task reads `not-run`. Legacy masked frontiers without a surface witness give `open / 2`. [Issuer checker](../../integrations/zal/language_verdict/__init__.py)

On three archived refusals the reader recovered `not-run` and retained both
Boolean labels in full mode. The historical files still held the previous
`found`. Two archived masked successes lacked a surface witness and left the
issuer reading open. Reissuing one old base opening from its pinned plan in
a fresh directory recovered four wins and the second-task refusal.

A different submission uses a fresh ID and the
current revision. Native expression keywords such as `plus` are reserved
in definition names and refused during admission. The attempt ID `base`
is reserved for the issuer's base run. A refusal of that ID leaves the
revision and proposal allowance available for a fresh attempt. The learn
adapter checks input names at plan time. The native learner reserves
`min`, `max`, and `abs`. Its vocabulary constructor also reserves
expression keywords, including `plus` and `if`, and output names such as
`out0`. The names `out00` and `outlet` are valid.

For a learn issue with development tasks, plan probes the printed base declaration
using the first task. After typed admission, submissions with definitions go through the same native reader
before task evaluation. Both probes use zero work and zero cells. Reaching
the first enumeration debit confirms parsing. A base parser refusal prevents
opening. A refused submitted declaration spends one attempt. A fresh ID can
run if allowance remains.

The probe inherits the pinned parser's limit of 192 active descents. The
guard runs before the parser builds its tree. The native parser depth probe accepted
47 printed negations and refused 48. The counts 191 and 195 are derived
from three descents to the atom and four for each printed `(!child)`. On
x86-64 Linux with unoptimized rustc 1.97.1, the native test returned named
refusals for six deep forms on both a 2 MiB thread and a 1 MiB thread.
These runs recorded refusal outcomes on those inputs. Peak stack use was unmeasured.
[Native depth test](../../crates/zeno-fcis-loop-doors/src/tests.rs) · [Parser guard](../../crates/zeno-fcis-loop-doors/src/expr.rs)

The expansion-depth ceiling is the native expression profile’s `expr::MAX_DEPTH = 128`. An issuer can set a smaller positive depth. On `x` in `{0,1}`,
`inc(inc(x))` replayed the `x + 2` original at rank 3, 245 expanded nodes
and depth 123. Full-feedback retry reproduced the reply. Status, packet,
render and a fresh ID worked. The writer rereads the serialized event chain
before publication. The legacy state reader allows 132 JSON levels, the
serde_json default of 128 plus the four legacy wrapper levels to `events[i].result.tasks`.
Inline witnesses and numeric shell keys resumed with their original hashes.
Round 7 exercised depths 123 and 128. Depth 123 qualified, depth 128 stopped
with `contained-result-json`, and a smaller submission then qualified. The round-8 builder did not run depths 124–127. The round-7 adoption review of delivery `1f44f878` reissued every depth from 123 through 128. Depth 123 qualified and 124–128 stopped at the contained JSON boundary. [JSON reader](../../integrations/zal/language_io.py) · [Native depth](../../crates/zeno-fcis-loop-doors/src/expr.rs)

After evaluation, full feedback includes the ordered task statuses and
confirmed labels. Verdict mode gives the ordered statuses and blind mode
gives an empty list. Both masked modes acknowledge completed evaluation with
`recorded`. Admission and adapter refusals retain their status and reason.
After a committed admission or declaration-preflight refusal, the packet marks every issued task `not-run`
and full mode preserves its confirmed labels. Keep the issuer's session and
native artifacts in the issuer workspace.

During development, a completed issuer `render` shows `typed_admission`,
`adapter_outcomes` in attempt order, and `reading_status`, including in
masked sessions. Supply the `language_key`, or the submitted byte digest
for a typed refusal. Missing witness evidence or a trusted reading
disagreement can return only a status and reason. If a task refuses during
evaluation, the saved run retains its completed
prefix, identifies the refusing task and marks the remainder `not-run`.
Base opening uses the same rows. A refused base leaves an `incomplete`
session whose status identifies the base outcome. In full mode open returns public task rows and projected base feedback. Development status returns the base feedback. After a handled base refusal, incomplete status includes the visible outcome when its evidence is available. Masked base replies follow the issue’s feedback setting. A typed refusal has
`reading_status: not-run`. A taskless admitted language can render an
empty, finite-checked list of definitions.

### Reading scope and definedness

For a completed reading, all seven rungs parse to the same normal form.
The table reports the value or fault on each checked argument tuple.
The starting carrier is the product of the issued values for each argument
sort. Scalar render adds the actual tuples from qualified calls, identifying
the original, candidate and call site in `carrier.qualified_calls`. A fault
before the call is recorded by input ordinal. Joint render uses the issued
port product. Plan checks projected ranges across search and replay bindings.
A projected let local must resolve to the same binder at each occurrence.
Its initializer may be a scalar constant or a direct permitted variable
projection. An earlier projection fixture accepted a direct `c` over 0..3 and refused `c+0`.

During development, render follows the combined reading unless the latest
attempt for that language had an adapter refusal. In an earlier scalar fixture identity returned 1 at
input 1 where the original required 0, while its definition was checked on
0, 1 and 2. Nested double replayed both original inputs. Its three argument
tuples, including 2 at the outer call, exceeded the two-row reading
allowance. One open definition makes a mixed reading `open / 2`.
A two-card allowance that fits the base and refuses a four-card proposal
gives `outside-profile / 2` alongside `reading_status: finite-checked`.
A trusted reading disagreement exits 3. A trusted adapter disagreement also
exits 3 and leaves the session `incomplete`. Subsequent issuer render
reports `incomplete / 2` with the responsible run and its recorded reason.
After a handled base refusal, status, render, packet, fresh candidate, search
and seal all report the same incomplete phase and base reason at revision zero.
If the issue becomes unavailable, those six commands keep the committed phase, revision and reason and report the context error separately. Permitted feedback requires the issuer context. An exact retry uses its committed ID.

The reading retains a signed-i128 guard wherever an intermediate interval
can cross that bound. For example, `(x + 1) - 1` can fault on its first
addition. On each listed tuple every parsed rung checks both definedness
values. Boolean results cover both outputs. For integer success, the checker
accepts the evaluated result and checks a different integer. It also requires
the sole output occurrence to be the left side of a required equality when
definedness is true. At fixed arguments the right side is independent of
the output, so accepting the evaluated value fixes the only possible result.
On an integer fault, the checker tests −1, 0 and 1 and requires every output
use to be guarded by definedness. At D=false the guarded implications accept
all integers. At D=true the sole required output equality has an
output-independent right side. Replacing that equality by `rhs = rhs` asks
whether *any* integer can satisfy the graph. Each rung must reject that
output-free formula at the fault tuple. This includes fault-only carriers.
At each successful integer tuple, the same output-free formula must reject D=false. On all seven rungs these residual checks quantify over every integer output for the listed singleton calls. The signed-boundary controls covered two words and four tuples, with 28 unsatisfiable unrestricted-output disagreement queries and 14 reproduced guard-deletion witnesses. An empty or oversized carrier leaves the reading open. [Reading checker](../../integrations/zal/language_verdict/reading.py) · [ZAL ladder](ladder/README.md)

## Read the checked results

- `admitted` records typed admission. A scalar task marked `found` has a
  candidate replayed against its pinned executable original. A joint task
  marked `found` has a whole card replayed at every issued replay binding.
  Read the attempt ID with its task row. In the four-row scalar example,
  the witness at rank 13 qualified with 13 roots and stopped at 12.
  Rank counts ordered typed syntax. Native search reports its own work and
  capture evidence. In earlier direct native transform checks, the saved
  triple and nested-double candidates both replayed with their receipts and
  issuer originals. Nested double also replayed when its reading was open.
- In full feedback, `refuted` and `certified-empty` exit 1. The former has a
  checked counterexample and the latter a scoped exclusion. `unknown` and
  `stopped` exit 2. A `mixed` submission retains its rows and exits 2 if any
  row is `unknown` or `stopped`. Every other `mixed` submission exits 1.
  When the regression withheld delivery after positive native work, the
  receiver recorded unknown actual usage and charged the full fixture
  reservation of 2,000,000 work and 1,000,000 cells.
- Joint search stages issuer files under `runs/ATTEMPT/TASK/inputs/`. The
  emitted request, lowering map, plan and judge directory sit beside that
  directory. Before judging, each rank identifies a surface term whose
  ordered actuals and declared body must match the indexed core. Its native
  expression must match that core through the issued paths for that hole.
  Every replayed card’s decoder must instantiate the issued skeleton with
  those selected terms. The checker compares the number of entries at each hole with the sum of the issued typed grammar shells. In the binary fixture, reversing the actuals at expansion produced a disagreement at hole d, rank 4. Reusing a’s ports for b produced a disagreement at hole b, rank 1.

- The independent flat check covered six binary surface choices times four encoder tables at C=1,2. Ranks 3 and 5 each had four wins. Each winner passed C=3. Six legal input names, including `judge` and `inputs`, each allowed all four base wins. The one-port fixture required the supplied flip, and the two-counter grid fixture required the supplied predecessor within their issued menus. [Executable fixtures](../../integrations/zal/test_language_revise.py) · [Joint shift search](SHIFT_JOINT_SEARCH.md)

## Experimental completion and credit

For the issued two-slot Boolean profile, flagged symbolic search generates
12 typed word bodies. All 66 unordered pairs pass typed admission. Selection
retains the 60 whose two words have different truth tables.
The selected library goes to the development checks. Run
`search --experimental --session session --revision REVISION --proposer symbolic`.
Trial develop and run require `--experimental`. Trial freeze can record the plan without that flag. When the issue allowed one
submission per arm, generated, random, greedy, blind and verdict each
submitted exactly one language.

To enable scalar credit the issuer pins `"enabled": true` under
`contextual-single-call/1`. For each used word of the protected output sort,
the audit enumerates ordered, type-compatible wirings of public ports and
all profile-issued literals. A profile literal remains a wiring leaf even
when it appears only in a definition body and the surface literal list is
empty. Agreement with the protected answer over the full finite input
domain withholds task credit. One different row rejects that wiring.
Exhausting the audit allowance leaves credit unknown.

Each actual call also needs equal call values on two rows with different
answers. Neutralizing each used word must affect the witness, and the
stripped comparison must show a gain. Individually insufficient calls can
collectively encode an answer. The policy can also refuse useful injective
words. With and without an interrupted audit, the same rank-13 witness
replayed against the original. The interrupted audit attempted one extra
label, completed zero, and returned `credit-unknown`. The replay counts in
the raw score and, on an eligible task, the eligible score. On all four binary
input pairs, direct, negated and zero-padded calls on the full sum lost
credit for `call-value-can-encode-answer`. In the separate body-only literal fixture,
`combine(x,y,0)` reproduced the protected answer with an empty surface
literal list. The row remained `found` and credit was `credit-refused` for
`direct-restatement`. The general policy for invertible
unary transformations remains an issuer decision. Joint menus carry
whole-card replay evidence.

## Comparison replay

`seal --session session --revision REVISION` ends revision. Experimental
comparison uses an issuer-frozen set of libraries and a private commitment
opening. Confirmation runs the same original tests across the arms. The
receipt records the libraries, task rows, native evidence ledger, effective credit policy and scoring source digest. A private arm that refuses still records its ordered completed prefix, refusing task and skipped suffix. A comparison score requires every arm. The score reports separate `qualified_raw` and
`qualified_eligible` counts.

```sh
python3 -B integrations/zal/language_revise.py replay \
  --receipt comparison/receipt.json --private sealed.json \
  --issue relocated/issue.json --out fresh-replay
```

`--issue` is optional. A relocated issue and its relative pins must match
the recorded digests. `--out` names a fresh directory outside the archive.
When omitted it defaults to a sibling ending in `-replay`. Replay checks
the archive’s file ledger before reevaluating the frozen libraries and
comparing results. Current comparison arms bind their ordered rows in
`ARM/results.json`. Older receipts carry inline rows. Joint replay resolves
the request and each card inside its arm and task, checks their byte hashes
and both endpoints against the pinned base, and compares the full card with
location-independent endpoints. Current packets, retries, issuer renders
and comparisons resolve evidence from their own run directory. Current claims on historical runs need the corresponding bound evidence. A private verification deadline leaves the comparison open and preserves its completed prefix. A learner stop at the issued search cap retains its own status. The original
receipt keeps the actual `card_sha256`. All issued task names survive, including `card`, `time`,
`seconds` and `peak_memory`. Two qualifying joint arms report the difference
in total probe and replay **binding instances** on common eligible wins. The
count adds one for each binding of each judged card. In the round-8 shared-wins fixture five arms qualified two task descriptors with identical test and adapter pins. IDs, families and lineage labels differed. All 40 whole-card replays agreed. Generated used 16 probe and 24 replay instances, greedy 8 and 24. Four of the eight probes in one generated row refuted. The sum of scalar work covered zero common scalar wins. Both comparison fixtures returned `transfer-not-demonstrated`. The unchanged older joint receipt and two relocated archives replayed on the round-8 delivery.

For the archived M5 scalar receipt, the round-7 adoption review of `1f44f878` reran 80 arm/task evaluations and reproduced all 49 wins. With no enable switch, the old scorer ran credit audits while the current default is off. On 47 non-base wins credit and cost fields changed. The old and current score schemas also differ. To verify that historical scalar score, run its registered scoring sources and pinned executable. The current command returns `trusted-disagreement / 3` for an unversioned scalar receipt before evaluating the private opening. New receipts record the resolved switch, policy pin and scoring-source digest. To identify a specific historical issue or receipt, compare its digest with the one the issuer recorded.

## Evidence and limits

In the earlier scalar trial, rescoring all 80 archived arm/task rows returned `transfer-not-demonstrated`.
Generated, greedy and the matched-random winner each qualified 11/16 raw
and 8/11 eligible. The first random draw qualified 14/16 and 9/11, including
three eligible cases generated lost. Base qualified 2/16 and 1/11. Two
frozen seeded families used De Morgan-dual templates on the same three-port
Boolean interface. The public circuit benchmark was used for development only. Prior exposure cannot be ruled out.
The recorded trial used no model seat.

In the earlier Boolean trial, with credit off, flagged symbolic search generated a language whose witness
replayed on all eight historical Boolean inputs. In the earlier public copy
fixture, the supplied word replayed on all 16 inputs at rank 7,788 in the
reduced grammar. The full grammar stopped at 1,999,951 work. Enumeration
and the truth-vector fold agreed through size seven. The pair, singleton
and greedy-gap tests remain open.

Comparison replay covers the frozen libraries and task evaluations.
Selection history, calibration and ladder readings are outside the receipt
ledger. The two development paths share the feedback projection and
accumulator. In the earlier controlled selection run, random skipped bank preparation. Greedy prepared twice and
booked one submission, omitting 285 roots and 467 observations. Giving
verdict-only selection opposite first verdicts produced the same second
library. Feedback advantage and end-to-end cost saving remain unmeasured.

At `ba67c729` and `1f44f878` the trial source list hashed 613 paths, including the local
static Python import closure, registered path-loaded files and selected
Rust sources. Freeze records the executable digest when supplied. Running
requires a matching digest. The selector and private scorer use separate
processes under the same operating-system user. The issuer enforces a
packet-only boundary for a separated proposer. The pinned reader records
its own openings. Its trace excludes other process access, timing, Python
runtime files and native dependencies beyond the registered sources and
executable pin.

On the earlier two-row `triple` fixture, interval checking discharged every
arithmetic guard. Precise and Plain each fell from 926 characters to 103.
At the registered archive paths in `5caee2ef`, `a77bbd41` and `1f44f878`, each tree had 0/46 executable originals and 0/46 program documents.
The R2/0 native comparison is missing. The synthetic R2/0 fixture checks
constant wiring. Both award tests caught false credit. Fresh comparison
replay changed from exit 0 to 3 while the witness still replayed against
the original.

The PLG issuer can lower the inherited native defaults of **2,000,000 work, 1,000,000 cells and 4,096 tuples**. The 65,536-byte ingress cap follows the native door’s default document size. The learn profile also limits the number of stored meanings per kind to 4,096, visits at most 10,000 subsets while minimizing an example conflict and admits 64 examples. These caps bound distinct memory, combinatorial-search and input costs. Their magnitudes come from the native profile. PLG has no separate sizing study for them. [Learn door contract](../loops/loop-learn.md) · [Native limits](../../crates/zeno-fcis-loop-doors/src/learn.rs) · [Document ingress](../../crates/zeno-fcis-cli/src/loop_input_limits.rs)

The adapter inherits eight formals, 32 identifier bytes, 12 surface nodes, 20 operations, 32 literals and 256 expanded nodes. The parser profile bounds ingress at 8,192 text bytes, the AST at 512 nodes and the number of hole dimensions at 16. Depth 128 bounds subsequent recursive tree walks after the parser has built the AST. Each hole admits up to 16 choices and the constant range width is at most 65,536. These settings preserve compatibility with the native grammar. The independent depth probe measures the separate pre-descent guard. [Expression profile](../../crates/zeno-fcis-loop-doors/src/expr.rs)

The development fixtures retain ordinary depth 32, 2,048 roots, 100,000 audit steps and a 22-second per-invocation deadline for comparability. Their original numerical sizing is undocumented. Two slots permit a pair, two attempts permit one revision and eight rows cover three Boolean ports. The Boolean trial allows four body nodes for a binary operation, a negation and both formals, five surface nodes and a seven-node bank. Its audit bound adds wiring, collision and intervention costs. Its 25-second whole-run deadline inherits the supervisor contract’s 20-second session plus five seconds for startup, grace and teardown. The fixture supplies no independent estimate of the least sufficient margin. [Supervisor](../../crates/zeno-fcis-cli/src/checker_process.rs) · [Trial](../../integrations/zal/language_trial.py)

The shared 64 MiB worker address-space limit serves the worker and group contracts. The finite-data contract gives the worker 25 CPU seconds, a 16 MiB file-size cap and 64 open files, with 64 tasks per group. The supervisor caps output at 1 MiB, staged entries at 16 and CPU index at 8,191. These bound transport, file enumeration and affinity masks. The two worker startup points do not establish a minimum safe limit. The ladder's defaults of 2,000 characters, 400 tokens, 1,024 nodes and 250,000 chart items accommodate the measured shipped statements. Depth 80 retained a measured Python-frame margin. [Containment policy](../../crates/zeno-fcis-cli/src/containment_policy.rs) · [Ladder limits](ladder/LIMITS.md)

The joint profile accepts one or two encoder axes. One replay witness gives the smallest positive diagnostic sample. Its finite-machine reader admits 64 KiB of source, eight states and events, 96 statements, literal magnitude 32,767, 64 values per variable, 4,096 configurations, 16,384 tuples and within/trace bounds of 64. The common notation limits each string to 16,000 characters, a document to 2,000,000 bytes, and a term to 512 nodes, depth 64, 2,048 edges and 128 primitives. The JSON node ceiling follows from bytes and the JSON depth ceiling is twice the term depth. These guard ingress, finite expansion and recursive evaluation in the named profiles. PLG supplies no separate sizing study for these magnitudes. [Finite machines](../../integrations/zal/behavior2.py) · [Resource policies](../../integrations/zal/finite_resources.py) · [Notation](../../integrations/zal/zal_notation/core.py)

At `a77bbd41`, round 7 retained 63 PLG tests, added ten and passed 73/73.
Its native-checks.sh ran 30 learner tests under `learn::`, invoked the depth
test separately outside that filter, then ran eight learn-document/parser
and eleven CLI tests, 50/50 in total. Its optimized fixture had SHA-256
`fd19cf3166fa79b5255d1720be538832e2bd69622dbfa9943f9f9b7d7f85111e`.
Assertions caught 95 cases (94 Python and one native), comprising 92 distinct
edits. All 59 distinct restored tests passed (58 Python, one native). Both
previously surviving edits have regressions.

Round-8 delivery `1f44f878` passed 84 PLG and 20 standalone joint tests. At `c41440b5`, the native harnesses passed 30 learner, one separate depth, eight parser and eleven CLI tests. Delivery reran retained harnesses, five containment-policy checks and one package check. The attempted clean rebuild stopped at fingerprint lookup in the harness script after the Cargo dependency cache disappeared. The only applicable Rust change since the harness build was a two-line comment. All 60 source-copy pairs matched. The defect sweep at `15177223`, with the test correction and rechecks at `9d16fcd9`, caught 119 Python and three native cases across 118 distinct edits. Each edited file was restored byte for byte. The 68 distinct Python and two native restored tests passed.

The broader delivery sample still had four Python failures and one setup error. Its user-manager sample failed. Repository links passed, and 25 public-document paths awaited review. These are release checks outside the PLG qualification suite.
