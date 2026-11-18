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
workspace with access to that packet alone.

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
current revision. The bounded symbolic proposer is available through
`search --session session --revision REVISION --proposer symbolic` for the
two-slot Boolean profile.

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
  witness replayed against the pinned original. The learn receipt reports the
  native surface representative, indexed expansion, theoretical grammar rank,
  charged learner work and capture evidence.
- `certified-empty` records the complete scoped exclusion given in the
  receipt. `stopped` and `unknown` leave the indicated scope open. A fit to
  disclosed examples can still receive a native counterexample.
- Joint search uses the expanded terms as menu choices. Compare the printed
  plan with the issued card allowance and read the whole-card replay bindings
  in the result. Joint results report finite expressibility and replay scope.
  [Joint shift search](SHIFT_JOINT_SEARCH.md)
- Learner credit uses `contextual-single-call/1`. A direct public wiring that
  reproduces the answer withholds credit on that task. Every actual generated
  call also needs two rows with equal call values and different original
  answers. Removing a credited word must affect the witness, and the trial
  compares its result and work against the stripped base. The original result
  keeps its own verdict. The owner's meaning question about a separate
  category for invertible unary transformations remains open.

## Seal and compare

`seal --session session --revision REVISION` ends revision. The registered
Boolean trial stages the frozen comparison libraries and then invokes
`confirm` with the private commitment opening. The scorer runs the same
original tests across the registered arms and writes a receipt. The `replay`
door regenerates the comparison from separately supplied pinned originals and
checks the recorded evidence.

The public circuit corpus serves as development material. Prior exposure
cannot be ruled out. The held-out trial uses two fixed-seed template families
with recorded ancestry. Specification filters and duplicate handling are
frozen before method execution. The historical 46-task replication is
unavailable because the archive lacks the original executable bytes and
native receipts, including the original and receipt for R2/0. A synthetic
constant-answer control exercises the per-task credit mechanism. Comparative
usefulness and feedback advantage require their registered measurements.
