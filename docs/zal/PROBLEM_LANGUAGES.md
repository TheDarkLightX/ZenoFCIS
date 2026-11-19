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

**2.8 scope.** Issuer-operated typed definitions, scalar original-test replay, and native
joint-menu replay are supported as opt-in ZAL tooling. General scalar credit
and automated completion are experimental and disabled by default. The issuer decides whether the word captures the intended meaning and retains
adoption and deployment authority.

In two earlier, independently issued two-input examples, packet-driven proposers
generated `x+2` and `5x`. Identity and double exhausted their respective cuts.
Both revised words qualified at rank 2. The translation labels were already in
the first packet. The archived five-arm trial returned `transfer-not-demonstrated`.

## Open a development session

Run the commands from the repository root with Python 3. The Linux finite-data
worker inherits its 64 MiB address-space cap from the versioned containment
contract. The separate group-resources profile caps group memory at the same
value. In an earlier build, the 81,579,461-text-byte debug executable stopped
before parsing and the 41,216,969-text-byte optimized fixture ran. These
measurements qualify that fixture at the contract cap. On the round-8 host,
the pinned optimized CLI printed its version with 64 MiB of address space and
failed to start with 32 MiB. Its text section alone exceeds 32 MiB. [Containment contracts](../../crates/zeno-fcis-cli/src/containment_policy.rs) · [Worker](../../crates/zeno-fcis-cli/src/checker_process.rs)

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
reason and evidence fields for every PLG limits entry. The issuer justifies the value. Plan checks the
fields for presence and type. On a joint issue it also checks the positive
values and reasons on the six native joint allowances. For example, a missing
fold value on the second task refuses planning before either base task runs. Four surface nodes admit the displayed unary
call, the other input and their sum, while addition alone cannot fit the four
labels at that cut. The pinned limits document records the
setting, reason and evidence under `surface_nodes`. Plan returns that entry
in `allocations.surface_nodes`.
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

Committing an attempt advances the packet one revision. Its test key identifies
the issued test descriptor. A qualified scalar task row identifies its
executable original by digest. Read qualification from the row for that attempt.
Each completed base or submission binds `runs/ATTEMPT/results.json`,
with one ordered row per issued task, including zero rows on a taskless issue.
The packet checks the bound rows and joint card evidence for its current verdicts and preserves cumulative
confirmed labels. Issuer render and full-feedback retry use the same bound
rows. Missing row bytes give `open / 2` and changed bytes give
`different-problem / 2`. An identical ID, revision and payload can replay its
reply. Earlier sessions can store rows inline, a masked frontier or a refusal
with a partial prefix. A skipped issued task has status `not-run`.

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
guard runs before the parser builds its tree. The identity fixture passed
with 47 printed negations and refused 48. The counts 191 and 195 are derived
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
with `contained-result-json`, and a smaller submission then qualified. Stops
at 124–127 came from an earlier reviewer sweep. [JSON reader](../../integrations/zal/language_io.py) · [Native depth](../../crates/zeno-fcis-loop-doors/src/expr.rs)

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
session whose status identifies the base outcome. Full mode returns the rows
on open and status. Masked base replies follow the issue’s feedback setting. A typed refusal has
`reading_status: not-run`. A taskless admitted language can render an
empty, finite-checked list of definitions.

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
An exact retry of an existing submission continues to use its committed ID.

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
An empty or oversized carrier leaves the reading open. [Reading checker](../../integrations/zal/problem_language.py) · [ZAL ladder](ladder/README.md)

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
  those selected terms. Sorting `p,c` at hole d or reusing a’s ports for b
  gave `trusted-disagreement / 3` at rank 1. Read the plan for card allowance
  and the result for whole-card replay bindings. A shell can exceed its
  allowance before materialization.

- With one projected port, all four bare-port designs failed at C = 1 and 2.
  All four with the supplied `flip(p) = 1 − p` replayed at C = 1, 2 and 3.
  With ports issued in order `p,c`, flat checking covered 16 designs at
  C = 1 and 2. Only the four rank-3 `flip(p)` designs won. All four
  replayed at C = 1, 2 and 3. In the separate two-hole fixture four of 16 won
  at ranks (2,1). On the earlier two-counter grid, the nonempty bare-port
  menu's search returned `certified-empty`. With the supplied predecessor
  `pred(a) = a − 1`, four cards replayed at (A,B) = (1,1) and (1,2).
  [Executable fixtures](../../integrations/zal/test_language_revise.py) · [Joint shift search](SHIFT_JOINT_SEARCH.md)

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
receipt records the libraries, task rows, native evidence ledger and score. The score reports separate `qualified_raw` and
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
and comparisons resolve evidence from their own run directory. An identical
retry of a legacy inline reply returns its historical payload. The original
receipt keeps the actual `card_sha256`. All issued task names survive, including `card`, `time`,
`seconds` and `peak_memory`. Two qualifying joint arms report the difference
in total probe and replay **binding instances** on common eligible wins. The
count adds one for each binding of each judged card. In the round-8 shared-wins fixture, all five arms qualified both tasks and all
40 replayed cards agreed. Generated consumed eight more binding instances
than greedy. An older unchanged joint receipt and both relocated round-8
fixture archives replayed. Joint rows earn no scalar credit. Replay the
archived scalar M5 trial with its registered sources and pinned executable.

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

At `ba67c729` the trial source list hashed 613 paths, including the local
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
At the registered archive paths in `5caee2ef` and `a77bbd41`, both trees had 0/46 executable originals and 0/46 program documents.
The R2/0 native comparison is missing. The synthetic R2/0 fixture checks
constant wiring. Both award tests caught false credit. Fresh comparison
replay changed from exit 0 to 3 while the witness still replayed against
the original.

The issuer can lower the native learner defaults of 2,000,000 work, 1,000,000
cells and 4,096 tuples. Native defaults also bound meanings per kind at 4,096
and conflict subsets at 10,000. The declaration admits 64 examples. The
65,536-byte issue-document limit follows the native door. The native ABI,
declaration and expression profiles supply the other adapter ceilings,
including eight formals, 32 identifier bytes, 12 surface nodes, 20 operations,
32 integer literals and 256 expanded nodes. The underlying expression parser
also bounds text at 8,192 bytes, nodes at 512, holes and alternatives at 16
each and default constant-range width at 65,536. These are inherited profile
limits. The regression fixture keeps the earlier root, audit, ordinary-depth and
per-invocation time reservations for comparisons at the same cuts. The
two-slot allowance permits a pair, two attempts permit one revision and
eight rows cover three Boolean ports. Individual tests set other allocations
for their specific boundaries. The separate Boolean trial uses a four-node
body to allow a binary operation with a negation and both formals, five
surface nodes, a seven-node expanded bank, and the native whole-run deadline
of 25 seconds. Its audit reservation sums wiring, collision and intervention
costs. These settings qualify those fixtures. [Learner defaults](../../crates/zeno-fcis-loop-doors/src/learn.rs) · [Expression profile](../../crates/zeno-fcis-loop-doors/src/expr.rs) · [Document ingress](../../crates/zeno-fcis-cli/src/loop_input_limits.rs)

At `a77bbd41`, round 7 retained 63 PLG tests, added ten and passed 73/73.
Its native-checks.sh ran 30 learner tests under `learn::`, invoked the depth
test separately outside that filter, then ran eight learn-document/parser
and eleven CLI tests, 50/50 in total. Its optimized fixture had SHA-256
`fd19cf3166fa79b5255d1720be538832e2bd69622dbfa9943f9f9b7d7f85111e`.
Assertions caught 95 cases (94 Python and one native), comprising 92 distinct
edits. All 59 distinct restored tests passed (58 Python, one native). Both
previously surviving edits have regressions.

At round-8 test revision `9d16fcd9`, all 84 PLG tests passed. At `c41440b5` the
native checks passed 30 learner, one separate parser-depth, eight learn-document
and parser, and eleven CLI tests. The defect driver caught 119 Python and
three native cases, comprising 118 distinct production edits. Each edited
file’s before-and-after hashes matched. All 68 distinct Python and two
distinct native tests passed on restored sources.

The earlier release sample recorded four Python failures, one setup error,
and failures of the Rust source-snapshot and user-manager samples. The
registry test passed with its printer supplied. Links passed and 25 public
document paths still needed review. Round 8 refreshed the expression and
program-search snapshots. Full release validation remains open.
