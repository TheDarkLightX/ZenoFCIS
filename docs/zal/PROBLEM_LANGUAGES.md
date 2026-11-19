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

**2.8 scope.** Typed definitions, scalar original-test replay, and native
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
issuer-supplied `issue.json`. The executable four-row fixture
`Production.test_base_obstruction_then_native_label_capture_and_replay`
builds the pins and walks through the public doors with `PLG_NATIVE` set to
the optimized CLI. A standalone issue generator is outside the supported
workflow. [Executable fixture](../../integrations/zal/test_language_revise.py)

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
returns its saved result. A different submission uses a fresh ID and the
current revision. Native expression keywords such as `plus` are reserved
in definition names and refused during admission.

Full feedback includes the checked development labels and their verdicts.
Verdict feedback returns ordered task statuses. Blind feedback supplies an
empty feedback list. In the masked modes the submission response reports
`recorded` as a transport acknowledgment, and its feedback matches the next
packet. Admission errors still report refusal details. Keep the session
directory and native evidence with the issuer.

The definition's review includes Formula, Typed, Formal reading, Precise
English, Intuitive, Plain and Question. Each reading parses back in the same
theory. The review lists the indexed definition and its finite call graph.
Arithmetic intermediate values have signed-i128 guards. At the top of the
range, `(x + 1) - 1` can fail on the first addition. The graph preserves that
failure even when the final mathematical value is inside the range. Read the
review's status and row count before using a wording as a checked reading.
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
- Joint search uses expanded terms as menu choices. Compare the printed
  plan with the issued card allowance and read the whole-card replay bindings
  in the result. The menu and scoped absence enumerators can stop before
  materializing a shell when the whole shell exceeds their allocation.
  [Joint shift search](SHIFT_JOINT_SEARCH.md)

## Experimental completion and credit

For the issued two-slot Boolean profile, enable symbolic completion with
`search --experimental --session session --revision REVISION --proposer symbolic`.
The separate trial runner also requires `--experimental` to execute
development or an end-to-end comparison.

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
policy can also refuse useful injective words. A separate rule for invertible
unary transformations remains an open owner decision. Joint menus carry
replay evidence without scalar or per-hole invention credit.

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
was issued. The Boolean symbolic proposer can generate words on this
branch. Earlier general ZAL guides describe trees predating that facility.

The replay door checks the frozen comparison. Reproducing selection also
requires the separate frozen trial and its development ledger. The
comparison file ledger omits the selection history, calibration and
ladder readings. There are still two development execution paths. They
share the feedback projection and accumulator. The experimental verdict
selector has no verdict-adaptive revision rule. The first comparison and
the first feedback control establish no feedback advantage. A repeated
greedy selection can spend preparation work before declining to submit.
The available ledger is insufficient for an end-to-end break-even claim.

The trial freeze binds the local Python import closure, known source and
data loaded by path, and the native executable digest. This is a
source-provenance check in a trusted checkout. The selector and private
scorer are separate processes under the same operating-system user.
The issuer must enforce the packet-only boundary for a separated proposer.
The pinned-reader trace shows its own openings. It does not account for
other file access, process timing, Python runtime files, or native build
dependencies beyond the registered sources and executable pin.

The finite review preserves checked arithmetic faults with conservative
guards. Precise, Intuitive, and Plain may render the same guarded statement
even on small domains with safe intermediates. Interval simplification
remains outside this implementation. The historical 46-task replication
is also unavailable because the archive lacks the executable originals and
native receipts, including R2/0. The synthetic R2/0 fixture checks the
constant-wiring mechanism. Planted defects measure the sensitivity of
their named regressions on the exercised production paths.
