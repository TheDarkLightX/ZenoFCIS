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

## Open a development session

Run the commands from the repository root with Python 3. The contained learn
worker has a 64 MiB address-space cap. One measured debug binary had
81,579,461 text bytes and stopped before reading the declaration. The fixture
executable with 41,216,969 text bytes ran the same input.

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
reason and evidence fields for every allocation. The issuer supplies the
justification. For example, four surface nodes admit the displayed unary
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
New base runs and committed submissions bind `runs/ATTEMPT/results.json`,
including after admission and preflight refusals. There is one row per issued
task in order. A skipped task has status `not-run`. Full-feedback retry and
issuer render verify the bound rows. A missing file returns `open / 2` and
changed bytes return `different-problem / 2`. An identical attempt ID,
revision and payload reproduces the saved reply. Older sessions can have
inline rows, a masked task summary or a preflight refusal without a row file.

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
using the first task. Submitted definitions go through the same native reader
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
This measures 1 MiB of stack margin against the reference stack on those forms.
[Native depth test](../../crates/zeno-fcis-loop-doors/src/tests.rs) · [Parser guard](../../crates/zeno-fcis-loop-doors/src/expr.rs)

The expansion-depth ceiling of 128 comes from the native learn and expression
profiles. An issuer can set a smaller positive depth. On `x` in `{0,1}`,
`inc(inc(x))` replayed the `x + 2` original at rank 3, 245 expanded nodes
and depth 123. Full-feedback retry reproduced the reply. Status, packet,
render and a fresh ID worked. The writer rereads the serialized event chain
before publication. The legacy state reader allows 132 JSON levels, the
128-level row envelope plus the four levels to `events[i].result.tasks`.
Inline witnesses and numeric shell keys resumed with their original hashes.
In a separate native delivery sweep, depth 123 arrived and depths 124–128
stopped with `contained-result-json`. At 128 a fresh smaller submission
qualified. [Scalar profile](../../integrations/zal/problem_language.py)

After evaluation, full feedback includes the ordered task statuses and
confirmed labels. Verdict mode gives the ordered statuses and blind mode
gives an empty list. Both masked modes acknowledge completed evaluation with
`recorded`. Admission and adapter refusals retain their status and reason.
After refusal before task evaluation, the packet marks every task `not-run`
and full mode preserves its confirmed labels. Keep the issuer's session and
native artifacts in the issuer workspace.

During development, issuer `render` shows `typed_admission`,
`adapter_outcomes` in attempt order, and `reading_status`, including in
masked sessions. Supply the `language_key`, or the submitted byte digest
for a typed refusal. If a task refuses, the saved run retains its completed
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
projection. Plan accepted a direct `c` over 0..3 and refused `c+0`.

During development, render follows the combined reading unless the latest
attempt for that language had an adapter refusal. Identity returned 1 at
input 1 where the original required 0, while its definition was checked on
0, 1 and 2. Nested double replayed both original inputs. Its three argument
tuples, including 2 at the outer call, exceeded the two-row reading
allowance. One open definition makes a mixed reading `open / 2`.
A two-card allowance that fits the base and refuses a four-card proposal
gives `outside-profile / 2` alongside `reading_status: finite-checked`.
A trusted reading disagreement exits 3. A trusted adapter disagreement also
exits 3 and leaves the session `incomplete`. Subsequent issuer render
reports `incomplete / 2` with the responsible run and its recorded reason.

The reading retains a signed-i128 guard wherever an intermediate interval
can cross that bound. For example, `(x + 1) - 1` can fault on its first
addition. On each listed tuple every parsed rung checks both definedness
values. Boolean results cover both outputs. For integer success, the checker
accepts the evaluated result and checks a different integer. It also requires
the sole output occurrence to be the left side of a required equality when
definedness is true. At fixed arguments the right side is independent of
the output, so accepting the evaluated value fixes the only possible result.
On an integer fault, −1, 0 and 1 exercise all three signs. The checker also
requires definedness to guard every output use on the singleton call. With
definedness false, those guards leave every integer output free. These
claims cover the argument tuples listed. An unavailable or oversized
carrier leaves the reading `open`. [ZAL ladder](ladder/README.md)

## Read the checked results

- `admitted` records typed admission. A scalar task marked `found` has a
  candidate replayed against its pinned executable original. A joint task
  marked `found` has a whole card replayed at every issued replay binding.
  Read the attempt ID with its task row. In the four-row scalar example,
  the witness at rank 13 qualified with 13 roots and stopped at 12.
  Rank counts ordered typed syntax. Native search reports its own work and
  capture evidence.
- In full feedback, `refuted` and `certified-empty` exit 1. The former has a
  checked counterexample and the latter a scoped exclusion. `unknown` and
  `stopped` exit 2. A `mixed` submission retains its rows and exits 2 if any
  row is `unknown` or `stopped`. Every other `mixed` submission exits 1.
  When delivery of a completed 137-work, 128-cell search was withheld, the
  receiver recorded unknown actual usage and charged the full remaining
  reservation of 2,000,000 work and 1,000,000 cells.
- Joint search emits expanded terms as menu choices. Before judging, the
  adapter matches each final menu entry to its indexed expansion and to
  that hole's paths in the pinned issue. With ordered ports `p,c`, the
  sorting defect stopped at hole `d`, rank 1. Reusing hole `a`'s projection
  for hole `b` stopped at `b`, rank 1. A mismatch gives
  `trusted-disagreement`. Read the plan for the card allowance and the
  result for the whole-card replay bindings. A shell can exceed its
  allowance before materialization.
- With one projected port, all four bare-port designs failed at C = 1 and 2.
  All four with the supplied `flip(p) = 1 − p` replayed at C = 1, 2 and 3.
  With ports issued in order `p,c`, flat checking covered 16 designs at
  C = 1 and 2. Only the four rank-3 `flip(p)` designs won. All four
  replayed at C = 1, 2 and 3. On the two-counter grid, the nonempty bare-port
  menu's search returned `certified-empty`. With the supplied predecessor
  `pred(a) = a − 1`, four cards replayed at (A,B) = (1,1) and (1,2).
  [Executable fixtures](../../integrations/zal/test_language_revise.py) · [Joint shift search](SHIFT_JOINT_SEARCH.md)

## Experimental completion and credit

For the issued two-slot Boolean profile, flagged symbolic search generates
12 typed word bodies. Of 66 unordered pairs, 60 form admissible libraries.
The selected library goes to the development checks. Run
`search --experimental --session session --revision REVISION --proposer symbolic`.
The trial runner also requires `--experimental`. When the issue allowed one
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
credit for `call-value-can-encode-answer`. The general policy for invertible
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
the archive's file ledger before reevaluating the frozen libraries and
comparing results. Run-directory prefixes in the joint plan request path
and replay card path may differ. The task-keyed maps retain every issued
name, including `card`, `time`, `seconds` and `peak_memory`. Replay the
archived M5 trial with its registered sources and pinned executable.

## Evidence and limits

Rescoring all 80 archived arm/task rows returned `transfer-not-demonstrated`.
Generated, greedy and the matched-random winner each qualified 11/16 raw
and 8/11 eligible. The first random draw qualified 14/16 and 9/11, including
three eligible cases generated lost. Base qualified 2/16 and 1/11. Two
frozen seeded families used De Morgan-dual templates on the same three-port
Boolean interface. Prior model exposure to the public corpus is unknown.
The recorded trial used no model seat.

With credit off, flagged symbolic search generated a language whose witness
replayed on all eight historical Boolean inputs. In a separate public copy
fixture, the supplied word replayed on all 16 inputs at rank 7,788 in the
reduced grammar. The full grammar stopped at 1,999,951 work. Enumeration
and the truth-vector fold agreed through size seven. The pair, singleton
and greedy-gap tests remain open.

Comparison replay covers the frozen libraries and task evaluations.
Selection history, calibration and ladder readings are outside the receipt
ledger. The two development paths share the feedback projection and
accumulator. Random skipped bank preparation. Greedy prepared twice and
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

On the two-row `triple` fixture, interval checking discharged every
arithmetic guard. Precise and Plain each fell from 926 characters to 103.
At the registered archive paths, the historical tree and the reviewed
checkout both had 0/46 executable originals and 0/46 program documents.
The R2/0 native comparison is missing. The synthetic R2/0 fixture checks
constant wiring. Both award tests caught false credit. Fresh comparison
replay changed from exit 0 to 3 while the witness still replayed against
the original.

At `ba67c729`, 63/63 problem-language tests and 49/49 native checks passed.
The defect runs caught 75 edits and passed 48 distinct tests on restored
sources. Those 63 tests also passed with either of two additional defects,
a reused hole projection and an extra successful integer output. Both now
have regressions. The release sample had four Python failures, one Python
error and two Rust failures. Supplying the registry printer fixed its sample.
Markdown links passed and 25 public-document paths still needed review.
Full release validation remains open.
