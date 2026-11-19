# Generate and revise a problem language

You have a finite question and an original executable test. The current search
can use integer addition, but its four-node cut leaves it without an expression
for `3x + y` on the issued inputs. You propose a word, `triple`, whose definition
uses addition. The learner can now search for `triple(x) + y`. ZAL shows the
word's meaning on the issued call rows. The native learner expands the word
and checks the resulting program against the original executable test.

Problem-language generation is one use of ZAL. An issue fixes the question and
test before the first attempt. A language adds typed definitions to the search.
Each original test, disclosed development label, derived reading and native
result has its own scope. The issuer can inspect the result and decide whether
the vocabulary captures the intended concepts.

**2.8 scope.** Issuer-operated typed definitions, scalar original-test replay, and native
joint-menu replay are supported as opt-in ZAL tooling. General scalar credit
and automated completion are experimental and disabled by default. Running a
session grants no adoption or deployment authority.

## Open a development session

Run the commands from the repository root with Python 3. Use an optimized
`zeno-fcis` build for the learn adapter. The contained native worker's address
space is smaller than the text segment of some debug builds.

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
nested-call reading check from a checkout, give these fixtures an optimized
native CLI on the same filesystem mount as `TMPDIR`. The fixtures prepare
the pinned issue in scratch and leave credit at its default.
[Executable fixtures](../../integrations/zal/test_language_revise.py)

```sh
export PLG_NATIVE=/absolute/path/to/optimized/zeno-fcis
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
`sha256` of the file bytes. Each limit records the value, unit, basis, reason
and evidence. The learn adapter uses a pinned native executable and a pinned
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

The next packet has the next revision number, the frozen test digest and the
issued development feedback. Repeating the same attempt ID, revision and bytes
returns its saved result. In full feedback, retry and issuer render both
read the task rows from `runs/ATTEMPT/results.json` and verify the digest
in the session event. That file holds the full witness for each new attempt.
A missing file gives `open`, and changed bytes give `different-problem`.
A different submission uses a fresh ID and the
current revision. Native expression keywords such as `plus` are reserved
in definition names and refused during admission. The attempt ID `base`
is reserved for the issuer's base run. A refusal of that ID leaves the
revision and proposal allowance available for a fresh attempt. The learn
adapter checks input names at plan time. The native learner reserves
`min`, `max`, and `abs`. Its vocabulary constructor also reserves
expression keywords, including `plus` and `if`, and output names such as
`out0`. The names `out00` and `outlet` are valid.

With development tasks, the planner passes the base declaration to the
pinned native learner. Before submitting definitions for original-test
evaluation, the adapter also sends the exact printed bodies through the
same reader. Both probes run with zero work and zero cells. The expected
reply is the first enumeration debit reaching the zero-work budget after
declaration parsing. A parser refusal returns `outside-profile`, spends
the submitted attempt and leaves development open for the next revision.

The native parser caps simultaneous recursive descents at 192 to bound
stack use before it has a tree whose depth it can inspect. Its entry to an
atom uses three descents. Each printed `(!child)` adds four on the path to
the atom. On the identity fixture, 47 negations use 191 descents and pass.
48 need 195 and receive a named refusal. The probe inherits 192 from the
pinned parser. Its stack cost per descent and the safety margin at 192 remain
unmeasured. [Native expression parser](../../crates/zeno-fcis-loop-doors/src/expr.rs)

The `x + 2` fixture qualifies `inc(inc(x))` at its issued cut of 245
expanded nodes and depth 123. Status, packet, retry, render and a fresh
submission work with full feedback. The writer checks the event chain on
the bytes it will publish. Earlier events with an inline witness or
numeric shell counts retain their original hashes on resume. A native transport stop can occur inside the expression
limits. The depth-128 fixture returns `stopped` with reason
`contained-result-json` and permits a fresh submission.

Full feedback includes the checked development labels and their verdicts.
Verdict feedback returns ordered task statuses. Blind feedback supplies an
empty feedback list. In the masked modes the submission response reports
`recorded` as a transport acknowledgment, and its feedback matches the next
packet. Admission errors still report refusal details. Keep the session
directory and native evidence with the issuer.

The issuer's `render` command takes the returned `language_key`. If typed
admission itself refused a submission, use the digest of its submitted
bytes. The response gives `typed_admission`, `adapter_outcomes` in attempt
order, and `reading_status`. Each completed adapter evaluation lists its
task verdicts with the available counterexample, scope and witness digests.
A task refusal retains the preceding task verdicts in issue order and
identifies the refusing task and reason. In full feedback the candidate
reply includes those rows, and the next packet marks skipped tasks `not-run`
with their previously confirmed labels. For a typed refusal, the outcome
list is empty and the reading is `not-run`. This issuer view also works in
masked sessions. The packet remains the proposer's interface.

The seven readings of an admitted definition parse back in the same theory. The observation table lists each
argument tuple with its result or arithmetic fault. The carrier starts with
the typed product of issued port values. For a qualified scalar witness it also
includes the argument tuples observed at each call site across the original
input domain. The response identifies the witness by its original and
candidate digests and marks tuples outside the port product. For example,
`double(double(x))` with `x` in `{0,1}` uses `2` at the outer call.
The issuer can inspect `observations` and `carrier.qualified_calls` together.
An argument that fails before the definition can run is recorded by its
input ordinal.
Joint rendering covers the issued port product. Planning checks that the
declared ports cover the projected source and target variable ranges at all
search and replay bindings. A local contributes the range of its bound
initializer. The joint outcome supplies the card replay scope.

For completed evaluations, the render exit follows the definition reading.
A refuted scalar original can accompany a checked reading, and a replayed
original can accompany an open reading. If the latest attempt ended with
an adapter refusal, render returns that
refusal and exit while still showing the independent reading. For example,
a two-card allowance that fits the base but refuses a four-card proposal
returns `outside-profile / 2` together with `reading_status: finite-checked`.

The reading keeps each signed-i128 inequality whose intermediate interval
can cross that bound on the listed arguments. At the top of the range,
`(x + 1) - 1` can fail on the first addition. Each rung tries both
definedness assignments. It checks both Boolean outputs, or a successful
integer result and a different integer. On an integer fault it tries
−1, 0 and 1. On the singleton call it also checks that every occurrence of the output
in the parsed formula lies in the consequent of an implication guarded by
definedness. When the call is undefined, the implication holds
for every integer output. A reading is `finite-checked` over the tuples it lists.
An unavailable or oversized carrier leaves the reading `open`.
[ZAL ladder](ladder/README.md)

## Read the checked results

- `admitted` records a valid typed proposal. `found` records a concrete
  witness replayed against the pinned original. The learn receipt reports its
  native representative, indexed expansion, one-based grammar rank, charged
  learner work and capture evidence. A witness at the issued root allowance
  fits. Rank counts ordered typed syntax. The native learner tracks its
  own meaning search and work separately.
- `refuted` includes the checked original-test counterexample.
  `certified-empty` covers the reconstructed scoped exclusion. In full mode
  both exit 1. `unknown` and `stopped` leave the search open and exit 2.
  `mixed` retains each row and exits 2 when any row remains open, otherwise
  1 when any row is a checked negative. A trusted disagreement exits 3.
  A deadline that interrupts learner delivery leaves an attempt with unknown
  actual usage and charges the remaining work and cell reservation.
- Joint search uses expanded terms as menu choices. The adapter checks each
  emitted tree against the indexed expansion of its surface term, including
  each port's position in the issued projection list. A mismatch returns
  `trusted-disagreement` before the native judge runs. Compare the printed
  plan with the issued card allowance and read the whole-card replay bindings
  in the result. The menu and scoped absence enumerators can stop before
  materializing a shell when the whole shell exceeds their allocation.
  A distinct word can be necessary. In the fixture whose decoder returns
  `1 − menu(p)`, flat checking refutes all four encoder tables with the bare
  port at both search bindings. All four pass with the proposed
  `flip(p) = 1 − p`, and all four whole cards replay at the third binding.
  With ports issued as `p, c`, the winning menu entry is third, `flip(p)`.
  A separate two-counter grid fixture requires a predecessor word on the
  positive branch of a counter decrement. Its bare-port menu gives
  `certified-empty`. Adding `pred(a) = a − 1` gives `found`.
  Four grid cards replay at (A,B) = (1,1), (1,2). Both fixtures use
  issuer-supplied words. Run `test_flip_is_required_in_joint_menu` and
  `test_grid_drop_requires_predecessor_in_joint_menu` on
  `test_language_revise.Production` from the fixtures directory.
  [Executable fixtures](../../integrations/zal/test_language_revise.py) · [Joint shift search](SHIFT_JOINT_SEARCH.md)

## Experimental completion and credit

For the issued two-slot Boolean profile, flagged symbolic search generates a
language and submits it for the same development checks as an external
proposal. Run
`search --experimental --session session --revision REVISION --proposer symbolic`.
The separate trial runner also requires `--experimental` to execute
development or an end-to-end comparison. It uses the issue's proposal
allowance as a per-arm ceiling and records actual submissions in its
development-selection ledger.

To use scalar credit, the issuer must pin a credit file with
`"enabled": true` under the `contextual-single-call/1` policy. Every used
word is tested on the protected output's entire finite domain with every
ordered, type-compatible wiring of public ports and **profile-issued**
literals. A literal available only in definition bodies still counts.
Any matching wiring of a used word withholds credit for that task. Each
actual call also needs equal call values on two rows with different answers.
Neutralizing each used word must affect the witness, and the issued stripped
comparison must show a gain. These checks cover one call at a time. Several
individually insufficient calls can collectively encode an answer. The
policy can also refuse useful injective words. An audit label stop preserves
an already replayed `found` for raw and eligible qualification. It records
`credit-unknown` and counts attempted and completed audit labels separately.
A rule for invertible unary transformations remains an open owner decision.
Joint menus carry replay evidence without scalar or per-hole invention credit.

## Comparison replay

`seal --session session --revision REVISION` ends revision. Experimental
comparison uses an issuer-frozen set of libraries and a private commitment
opening. Confirmation runs the same original tests across the arms. The
receipt binds the libraries, raw task rows, original-test evidence and
the comparison. The score reports separate `qualified_raw` and
`qualified_eligible` counts.

```sh
python3 -B integrations/zal/language_revise.py replay \
  --receipt comparison/receipt.json --private sealed.json \
  --issue relocated/issue.json --out fresh-replay
```

`--issue` is optional. A relocated issue and its relative pins must match
the recorded digests. `--out` names a fresh directory outside the archive.
When omitted it defaults to a sibling ending in `-replay`. Replay checks
the archive's file ledger before reevaluating the frozen libraries. Use the
original registered source and native executable for the archived M5 trial.

## Evidence and limits

The first Boolean trial returned **`transfer-not-demonstrated`**. Generated,
greedy, and matched-random winner each qualified **11 of 16 raw** and **8 of
11 eligible** cases. The first matched draw qualified 14 raw and 9 eligible.
Generated tied greedy and the matched winner. The first draw also qualified
three eligible cases that generated lost. Two frozen seeded families used
De Morgan-dual templates on the same three-port Boolean interface. The
public development corpus has unknown prior exposure, and no model seat
was issued. On a historical eight-input Boolean fixture, the flagged
symbolic route generated a language, qualified a witness and replayed its
expansion against the issued original. Earlier general ZAL guides describe
trees predating that facility.

The replay door checks the frozen comparison. Reproducing selection also
requires the separate frozen trial and its development ledger. The
comparison file ledger omits the selection history, calibration and
ladder readings. There are still two development execution paths. They
share the feedback projection and accumulator. The experimental verdict
selector has no verdict-adaptive revision rule. The first comparison and
the first feedback control establish no feedback advantage. The random arm
skips bank preparation. A repeated greedy selection can spend preparation
work before declining to submit. One measured repeat omitted 285 roots
and 467 observations. Changing the first verdict in that control left the
next library unchanged. End-to-end cost and a benefit from verdict feedback
remain unmeasured.

The trial freeze binds the local Python import closure, known source and
data loaded by path, and the native executable digest. This is a
source-provenance check in a trusted checkout. The selector and private
scorer are separate processes under the same operating-system user.
The issuer must enforce the packet-only boundary for a separated proposer.
The pinned-reader trace shows its own openings. It does not account for
other file access, process timing, Python runtime files, or native build
dependencies beyond the registered sources and executable pin.

On the two-row `triple` fixture, interval checking discharges every
arithmetic guard. The Precise and Plain readings each use 103 characters.
The historical 46-task replication is still unavailable because the archive lacks the executable originals and
native receipts, including R2/0. The synthetic R2/0 fixture checks the
constant-wiring mechanism. Two end-to-end checks catch an award of credit
to bare whole-answer or issued-literal wiring. Fresh comparison replay
also detected a changed award with the native original replay still valid.
These checks cover the exercised paths. Broader release validation remains
open.
