# Finite tables and representation shifts

These tools run offline. They report finite checked results on the declared
domain, with no acceptance or deployment authority.

## Tool-made tables

From the repository root:

```
python3 -B integrations/zal/run.py table integrations/zal/examples/order.zal --out /tmp/order-table.json
python3 -B integrations/zal/run.py export integrations/zal/examples/order.zal --out /tmp/order-export
python3 -B integrations/zal/run.py table /tmp/order-export --model-source integrations/zal/examples/order.zal --out /tmp/order-export-table.json
```

Output paths must be new. Standard output includes a seven-field
`zal/evidence-card/1`; the output file is a `zal.finite-table/1`.
The table records its generator, source digest, checker identity, domain digest,
and row count. Model tables include every declared input, including unreachable
configurations. Range traps are explicit fault outputs. Overlapping rules refuse
because they do not define one decision. A table generation does not establish
that the model's invariants or temporal claims hold.

Exported `tests/zal-authority-examples.txt` files are ZAL interpreter references,
not evidence that the native Authority was run. Their original model is required
so the tool can regenerate and compare the entire export, including its reference
table. Arbitrary contract directories without that source refuse by name.
Export tables use the native numeric layout and the lowering's admitted pre-state
domain; model tables use symbolic names and the whole declared domain.

`zal_notation.reasoning.check_relation(..., require_provenance=True)` regenerates
both tables from their named sources and refuses any change in source, generator,
domain, or rows. This option is an I/O preparation boundary; the default relation
comparison remains an inert finite-data operation and its existing outputs are
unchanged. A source path is local provenance, not owner authentication. Pin and
review the source statement itself when choosing the problem to solve.

The table and JSON exchange limits are imported from the existing finite-relation
and notation profiles; over-limit inputs refuse, without truncating enumeration.
No table result claims optimality, cost, or a total representation transfer.

## Shift judge

The supported interface is the `run.py shift-check` command line. Python
helpers are internal. See [shift synthesis](SHIFT_SYNTHESIS.md) for family
search and replay.

```
python3 -B integrations/zal/run.py shift-check integrations/zal/examples/shifts/T1.json --budget-work 1000 --out /tmp/shift-T1
python3 -B integrations/zal/run.py shift-check --candidates integrations/zal/examples/shifts/T4.json --budget-work 1000 --out /tmp/shift-T4
```

Since 2.8 a command with no `--witness-mode` reports in repair mode with K = 4
(the owner's decision of 2026-11-17; see
[SHIFT_WITNESSES.md](../../integrations/zal/SHIFT_WITNESSES.md), "Default mode").
Add `--witness-mode first` for the historical first-mode output with its
diagnostic rows. The endpoint revisions below intentionally refresh
source-bound identities. The admissible-domain revision intentionally changes model endpoint results.

The budget is caller chosen. It charges each finite predicate pair, each visited
expression term, graph search work, and each source, model or export row.
Model/export table generation shares the invocation meter; a verified cached
table costs one lookup rather than another enumeration. Export regeneration
validates the pinned artifact structure before its interpreted rows are admitted. Exhaustion
leaves unresolved obligations. The semantic step bound is instead part of the
statement or candidate, includes a reason, and refutes a candidate that exceeds
it. Exit codes are 0 Found, 1 Refuted, and 2 Unknown or refused. A witnessed
refutation remains a refutation if later enumeration stops; the unfinished
coverage is recorded separately. `result.json` and `evidence.json` retain the
full result and seven-field evidence card.

`zal/shift-card/1` pins both statement digests, proposes an encoder and decoder,
declares the decoder's interface and semantic bound, and requests obligations:

- C1: every target answer at the encoded input decodes to a source answer.
- nonvacuity: every encoded input has a target answer (required for total transfer).
- C2: a source answer implies the existence of a target answer.

The tool enumerates the complete declared answer universe, evaluates the
predicate itself, and checks every valid target answer. Answer lists and cost
fields in a shift card are refused. `sound-for-yes` requires C1;
`sound-for-no` requires C2; `exact` requires both, even when the `required` array
omits them. Here exact means **existence equivalence with sound decoding**. It
does not claim that every source answer is the decoding of a target answer.

Endpoints are finite problem cards, ZAL models, or source-checked ZAL exports. A `zal-model` endpoint adds `"form": "finite-state-machine"`. Omitting `form` means that same form; every other form refuses by name. The general kind stays `zal-model`.
Arbitrary native contracts require the native Authority and refuse in this
Python profile. Endpoint predicate faults also refuse: a faulty specification
cannot supply an answer relation. The MCP route is
`zal_shift_check {card_path, budget_work}`; it returns the same result read-only,
in the default mode (it has no mode parameter).

`zal/shift-candidates/1` lists candidate IDs, paths and per-candidate work
allowances, each bounded by the command allowance. All must pin the same source
problem. It retains a Found member when another remains Unknown, lists the
unresolved candidates, and never ranks by cost or reports Optimal.

For finite-state-finite-state-machine template sources and parameterised encoder/decoder proposals, see
[shift families](SHIFT_FAMILIES.md). The separate family entry point delegates
each concrete instance to this judge, with an explicit machine row allowance.

## Finite state machine endpoint row allowance (2.8)

`run.py shift-check --machine-row-allowance N` (Python keyword
`machine_row_allowance=N`) lets a `zal-model` endpoint use its admitted machine
input domain directly, without constructing the smaller `zal.finite-table/1`
exchange representation. It scans the declared domain through the existing interpreter, then judges every input at every admissible configuration, including unreachable ones. See the versioned domain rule below. An admissible-state trap, overlap, predicate fault or non-Boolean predicate refuses.

The named ceiling `shift_check.MAX_FINITE_STATE_MACHINE_ROWS` imports `behavior2.MAX_TUPLES`
(16,384): the parser admits at most that many input tuples, and each tuple
produces exactly one decision row. The caller must pass an actual positive
integer no greater than that ceiling; Booleans, excessive allowances and a
machine with even one row over its allowance refuse. This is a theoretical
parser-domain bound, without a measured memory claim. The caller still chooses
and accounts for work independently. The allowance is recorded under
`execution_semantics.machine_row_allowance`, included in the invocation cache
key, and enforced on replay. A replay without the option uses the recorded
allowance; an explicit mismatch refuses.

### Portable receipt replay

Receipts record the endpoint paths as declared in the card and verify
each endpoint's exact bytes. Export receipts retain both the export path
and the `model_source` locator. A complete packet with relative references
can move as a directory and replay byte for byte. A candidate-list receipt also records
`candidate_scope.members`, the ordered ID and exact file SHA-256 of every
admitted candidate, including candidates skipped after budget exhaustion.
Replay regenerates that field before comparing the receipt. An Unknown
receipt states the declared domain and its actual coverage. All witness
modes have a new checker identity. Recheck older proposals to generate
receipts for this build. The [walkthrough](SHIFT_SYNTHESIS.md) lists the
files and command needed for replay.

Omitting this option uses the finite-state-machine parser’s own tuple ceiling. Both capacity paths use the same admissible-state semantics. Problem cards still use
`reasoning.MAX_CASES` for their complete D x Y relation; its allowance is not
raised here. Exchange tables, relation tools and ZAL export endpoints retain
their existing limits. The family entry point requires the row allowance with
no default and passes it to every instance. The MCP tool retains its existing
interface and default capacity.

### Historical row-allowance identity revision

The preceding row-allowance change was an intentional source-identity revision in both first and non-first
modes. The later admissible-domain revision below supersedes its byte-preservation boundary. The first identity changes from
`733cfd51854e7fdd5d1cafe78f3868459c2bb67d70926ca5fe74996ed9ffec09`
to `403d12d539336ce54c05e7cbf084654ae6b2802fa08856df6a109ba1ff8dac17`; repair/reasons changes from
`a9ef0604c9e92caeefc177f27f9310f8e20777116abfd13353ead93cc68f55cd`
to `84b71005ff0c9171431c58ef8ca0723f19dc55bd67634d6f86a317b8635a0ed2`.
First mode now binds the actual checker source; the historical byte
golden is checked after projecting only the new `semantics_version` value to
its recorded identity. The two frozen-baseline qualification drivers perform
the converse identity-only projection; they still compute and compare every
decision field independently. The 24 shipped cases preserve every nonidentity
byte in first and repair modes. Changed fields are problem and target
`semantics_version` (also inside candidate results) and non-first
`evidence.witness_policy.implementation_sha256`. Old recorded shift evidence
with those identities must be regenerated; old reason-store rows are out of
scope by `judge_build`. The value checker identity changes through its shift
checker dependency. The review wrapper's own identity does not change here;
its displayed freshness alone does not establish that old shift evidence
replays. Use the shift replay command to check it.

## Admissible model endpoint domain (2.8 versioned change)

A `zal-model` endpoint is a ZAL model in the form of a finite state machine.
Its shift domain is **admissible states: every declared invariant holds**, with
**every input** at each such state. This includes admissible states unreachable
from the initial configuration. It excludes invariant-invalid declared states.
The source and target must satisfy their invariants on reachable states; otherwise
the endpoint refuses with `reachable-invariants` and the invariant name. The
target must also pass its own invariant-preservation check, or it refuses with
`target: invariant-preservation` and the invariant name. Other temporal or
transition claims are outside this one-step shift judgment.

The interpreter scans every declared tuple to construct reachability before it
filters the domain. A reachable invariant violation cannot disappear through the
filter. A range trap at an admissible configuration still refuses. A trap only at
inadmissible configurations does not refuse. Source and target evidence state the
domain in words and report declared, admissible and reachable configuration
counts. Row capacity still bounds the complete declared scan; work charges that
scan, configuration/invariant checks, reachable vertices and edges, and the
admissible relation and expression evaluations.

Every encoded input must belong to the target's admissible input domain. Failure
is Refuted under obligation `encoder`, reason
`encoder-output-outside-admissible-target-domain`, with the source input and its
encoded value. Family results pair that witness with its parameter bindings.

`zal-export` endpoints keep the lowering's numeric layout and admitted pre-state
domain. Lowering already uses the invariants and checks its model; changing that
reference format would change a separate contract artifact. The standalone
`table` command still reports raw declared decisions, including explicit traps.
Problem-card domains and predicates are unchanged. Checker identities and old
recorded evidence must be refreshed for this intentional semantic revision.

### Identities for the admissible-domain and naming revision

These are intentional source-bound revisions. Old shift evidence must be
regenerated. The review and value checker dependency identities also change;
a wrapper freshness label does not replay a shift receipt. Model relation metadata binds the shift checker, whose identity includes the
interpreter and table-generator closure. Problem-card first-mode judgment bytes remain identical after
projecting source identities alone. Default repair notices for Found cards are
a separately declared reporting change with zero reporting work.

| Checker | Before | After |
|---|---|---|
| shift_first | `403d12d539336ce54c05e7cbf084654ae6b2802fa08856df6a109ba1ff8dac17` | `3b1e36eca6562a387baba14372a81978ce840035c4dd94000ff2609dcc5d231f` |
| shift_repair | `84b71005ff0c9171431c58ef8ca0723f19dc55bd67634d6f86a317b8635a0ed2` | `40c698163fccc50d9c61e5294c4fb9ca083b70fa299a915d3d39ef47e413ed92` |
| review_checker | `9067ecf65eabb90b7d87699a99bb8a288a7c1ee64a8b4eb858c04949269f6c4e` | `6bf50374285a6dfabb45f1c37d83d306d7b89134373ae834efef1de581a6f702` |
| value_checker | `056e714083c0fd7aa1612a48c9011d9b0c25842affc55492ea423b1ca592e1f7` | `8804f4e10cd9c03977bfff089cbc6d4dad2358ed87bbe530b9687b856a0ce540` |

The historical `shift-first-bytes.json` remains byte identical. The separate
`shift-admissible-first-bytes.json` binds this revision without projections.
Frozen-baseline qualification still independently compares problem cards and
exports. Model endpoints use current first mode as the explicit comparison
reference for feedback modes, since the old domain is intentionally different;
the admissible-domain tests, old/new family controls and production-defect
checks qualify that change separately. Qualification records label each case's
reference so this boundary is visible.

## Witness mode cases and per-case search (2.8 versioned change)

Witness mode `cases` reports, for a caller's case split over `x`, the exact failing-input count, the first witness,
the verification work and a decoded-output digest of each case and obligation; `shift_family.py search` uses it to
search a declared grammar of per-case decoder pieces. Both are described in [per-case shift search](SHIFT_SEARCH.md).
Verdicts, obligations, verification work and witnesses of every existing mode are unchanged.

The judge's sources change (`shift_check.py`, `shift_witness.py`) and `shift_cases.py` joins the judge closure, so
the source-bound identities change and older shift evidence must be regenerated. Measured with
`probe_checker_identities.py` at `35e8eeec` and at this revision's closing judge sources:

| Checker | Before (`35e8eeec`) | After |
|---|---|---|
| shift_first | `3b1e36eca6562a387baba14372a81978ce840035c4dd94000ff2609dcc5d231f` | `45a15deee727f0a906ad5ddbf923af3b301102bc07dbf9d326f2a4d10895d4df` |
| shift_repair (every non-first mode) | `40c698163fccc50d9c61e5294c4fb9ca083b70fa299a915d3d39ef47e413ed92` | `75a032af39c9595df81870220da6b027107da428740d60f78387e83ca36c651c` |
| value_checker | `8804f4e10cd9c03977bfff089cbc6d4dad2358ed87bbe530b9687b856a0ce540` | `04d23147b04924c92ebff679685f19b016d4de1b5cfcdbaa708346a9392afeee` |
| review_checker | `6bf50374285a6dfabb45f1c37d83d306d7b89134373ae834efef1de581a6f702` | unchanged |

The first-mode golden for this revision is `test-data/shift-cases-first-bytes.json`. The admissible-domain golden
`shift-admissible-first-bytes.json` stays byte identical, and a test maps the new first identity back to the old one
in every shipped card's first-mode output and matches that golden exactly: the identity strings are the only bytes
that change (57 of the 86 output digests contain one).

### Round 2: per-field reports in mode cases (2.8)

Round 2 of the per-case search adds declared output `fields` to the case split. Only `shift_cases.py` changes in the
judge closure, so the first-mode identity, the value checker and the review checker do not move, and the non-first
identity does. Measured with `probe_checker_identities.py` at the round-1 closing commit `5dadac51` and at this
revision:

| Checker | Before (`5dadac51`) | After |
|---|---|---|
| shift_first | `45a15deee727f0a906ad5ddbf923af3b301102bc07dbf9d326f2a4d10895d4df` | unchanged |
| shift_repair (every non-first mode, cases included) | `75a032af39c9595df81870220da6b027107da428740d60f78387e83ca36c651c` | `5a44475199904e2d1d95609a426309e75e90593157e8bbb01f3afa0f857cb0e6` |
| value_checker | `04d23147b04924c92ebff679685f19b016d4de1b5cfcdbaa708346a9392afeee` | unchanged |
| review_checker | `6bf50374285a6dfabb45f1c37d83d306d7b89134373ae834efef1de581a6f702` | unchanged |

`test-data/shift-search-2-identity-bytes.json`, generated at `5dadac51`, holds the repair-mode and cases-mode CLI
outputs of every shipped card and the first-mode family files of the pause-class card at C in {1, 2}; a test maps the
new non-first identity back to the old one and matches every output digest. Non-first evidence recorded before this
revision must be regenerated; first-mode evidence still replays.

### Decision obligations before lowering (plan row RW2, 2.8)

The decision obligations of [lowering](LOWERING.md#determinacy-and-existence) change the interpreter closure
(`behavior.py`, `behavior2.py`, `factory.py`, `run.py`, `diagnostics.py`). Every identity that binds the interpreter
moves; no shift decision changes. Measured in-process on 2026-11-18 at `7e16921e` and at this revision:

| Checker | Before (`7e16921e`) | After |
|---|---|---|
| interpreter (`workflow.checker_identity`) | `13b6bd03aa21069fabe3e42a075f57222c466a722a06f5562afc90bcca9c452d` | `6433b4ef7c8e634d94a35f6c4e0a31f9d9ddc97286df99d9094cf1c6f682987a` |
| shift_first | `45a15deee727f0a906ad5ddbf923af3b301102bc07dbf9d326f2a4d10895d4df` | `f18c12ee5b6fc082e504ffb97e9340d77e9f1cb5a4c22e72290daa81e251df7c` |
| shift_repair (every non-first mode, cases included) | `5a44475199904e2d1d95609a426309e75e90593157e8bbb01f3afa0f857cb0e6` | `367c8a3b00e7ba77fd072eee9d4307912b53f6dbea949aa57b3d97bc848eff31` |
| value_checker | `04d23147b04924c92ebff679685f19b016d4de1b5cfcdbaa708346a9392afeee` | `e86274c83364fab7528ff05ddb32ccd5091512c44b44178143127dcf5a9c5e84` |
| review_checker | `6bf50374285a6dfabb45f1c37d83d306d7b89134373ae834efef1de581a6f702` | `aaad92ca38977554188ebc6c5cfd0e879f7a76f812bdaf6dfa09013d282d3921` |

`test_shift_cases.VersionedChangeTests` maps the new first identity back and matches the admissible-domain golden.
`test_shift_search_round2.IdentityMappingTests` maps both new identities back and matches the round-2 golden. So the
identity strings are the only bytes that change. The 57 digests of `test-data/shift-cases-first-bytes.json` that
contain the first identity were regenerated, and its header is unchanged. Evidence recorded before this revision must
be regenerated.

### Controlled-English ladder repairs (2.8)

The ladder repairs of [the ladder guide](ladder/README.md#controlled-english-repairs-28) change `ladder.py` and
`ladder_en.json`, both in the interpreter closure (`workflow._disk_checker_identity`). Every identity that binds the
interpreter moves; no shift decision changes. Measured in-process on 2026-11-18 at `7e16921e` and at this revision
(this lane is a sibling of RW2 on `7e16921e`, so its identities are not RW2's):

| Checker | Before (`7e16921e`) | After |
|---|---|---|
| interpreter (`workflow.checker_identity`) | `13b6bd03aa21069fabe3e42a075f57222c466a722a06f5562afc90bcca9c452d` | `951e654133b4637f327cbc3f22f4851ad0e50e08b65d589f01ad3ff129da715b` |
| shift_first | `45a15deee727f0a906ad5ddbf923af3b301102bc07dbf9d326f2a4d10895d4df` | `51f9084531b014649b7dcc1d943be001d5bedae4620fcb9d629384a2d9c9af3c` |
| shift_repair (every non-first mode, cases included) | `5a44475199904e2d1d95609a426309e75e90593157e8bbb01f3afa0f857cb0e6` | `5840acbd8447d6d90a9fc2bd7d17ab25ff18ecbfc828e651f070ce710ae3dee4` |
| value_checker | `04d23147b04924c92ebff679685f19b016d4de1b5cfcdbaa708346a9392afeee` | `3abe3d281096d38c409c510ae6a14f2b1d13c199be02411976b0a81e81639170` |
| review_checker | `6bf50374285a6dfabb45f1c37d83d306d7b89134373ae834efef1de581a6f702` | `355f1e16eaa4cffb19e269e971cd876c255d6380573f9eb3610c0b6284d88a18` |

`test_shift_cases.VersionedChangeTests` maps the new first identity back and matches the admissible-domain golden,
so the identity strings are the only bytes that change. The 57 digests of `test-data/shift-cases-first-bytes.json`
that contain the first identity were regenerated, header unchanged; `test_shift_search_round2.IdentityMappingTests`
also projects the first identity (the same change RW2 made). Evidence recorded before this revision must be
regenerated. Merging this lane with RW2 moves the identities again; both goldens are then regenerated once.

### Merge of RW2, the any construct and the ladder repairs (2.8)

The integration branch merges the ladder repairs (`c7de2eeb`) into RW2 with the any construct (`9092319c`). The any
construct leaves the interpreter closure unchanged (the identities at `9092319c` equal RW2's), so the merge moves every
identity once, from both sides. Measured in-process on 2026-11-18:

| Checker | RW2 and the any construct (`9092319c`) | Ladder repairs (`c7de2eeb`) | Merged |
|---|---|---|---|
| interpreter (`workflow.checker_identity`) | `6433b4ef7c8e634d94a35f6c4e0a31f9d9ddc97286df99d9094cf1c6f682987a` | `951e654133b4637f327cbc3f22f4851ad0e50e08b65d589f01ad3ff129da715b` | `57250f2252fbd41b5095f2ddb4182c84bd7cb7cc758c82b823f261266c465596` |
| shift_first | `f18c12ee5b6fc082e504ffb97e9340d77e9f1cb5a4c22e72290daa81e251df7c` | `51f9084531b014649b7dcc1d943be001d5bedae4620fcb9d629384a2d9c9af3c` | `479638958a6b12a324bb5ac441d5dc04f3dc92d337905e35ac3e3270dd7e52ab` |
| shift_repair (every non-first mode, cases included) | `367c8a3b00e7ba77fd072eee9d4307912b53f6dbea949aa57b3d97bc848eff31` | `5840acbd8447d6d90a9fc2bd7d17ab25ff18ecbfc828e651f070ce710ae3dee4` | `78e2b1a74d730552f4acab83767d2c194d60b70df95538e8f5b479e479df47b5` |
| value_checker | `e86274c83364fab7528ff05ddb32ccd5091512c44b44178143127dcf5a9c5e84` | `3abe3d281096d38c409c510ae6a14f2b1d13c199be02411976b0a81e81639170` | `ff8dd9f0f3f77602bda53599d371d66f39d05eca3b20b04d7fd7ffa5f6c43ecb` |
| review_checker | `aaad92ca38977554188ebc6c5cfd0e879f7a76f812bdaf6dfa09013d282d3921` | `355f1e16eaa4cffb19e269e971cd876c255d6380573f9eb3610c0b6284d88a18` | `d5e39cfb32deb7e8a9e5141926655a177ba5f49b190237cb02f180376725ff2e` |

`test_shift_cases.VersionedChangeTests` passed on the merged tree before the 57 digests of
`test-data/shift-cases-first-bytes.json` were regenerated once (header unchanged). Two more records bind the
interpreter identity: `test-data/choice-legacy-baseline.json` (its 7 `run.py check` digests were regenerated only
after each one, with the new identity mapped back, matched its recorded digest) and the three `"checker"` lines of the
[ZAL guide](README.md) that `test_game2` compares. Later ladder changes on this branch move these identities again;
the section that makes them records the new values.

### Free choice and lexicon admission in the ladder (2.8)

The ladder's free-choice rules and lexicon admission ([ladder guide](ladder/README.md#free-choice-and-lexicon-admission-28))
change `ladder.py`, in the interpreter closure. Every identity that binds the interpreter moves once more; no shift
decision changes. Measured in-process on 2026-11-18:

| Checker | Merged (`12cfc21e`) | After |
|---|---|---|
| interpreter (`workflow.checker_identity`) | `57250f2252fbd41b5095f2ddb4182c84bd7cb7cc758c82b823f261266c465596` | `9021b63c47e4743d00c239ac7ef87d1ad648ae52046b5ed17021f180591308c2` |
| shift_first | `479638958a6b12a324bb5ac441d5dc04f3dc92d337905e35ac3e3270dd7e52ab` | `4b26db2cf981c4705788a4109cd50e81b015f7465387e1df07c9c79001cb384d` |
| shift_repair (every non-first mode, cases included) | `78e2b1a74d730552f4acab83767d2c194d60b70df95538e8f5b479e479df47b5` | `f60293ee9b2b35e9ec9ee2b2854229d388ade779c5bf6e1a4317b2786a386b05` |
| value_checker | `ff8dd9f0f3f77602bda53599d371d66f39d05eca3b20b04d7fd7ffa5f6c43ecb` | `9a20823fbc4a3d0811fa8d7118293329e80c36759d6411a919fd8ac519bc8237` |
| review_checker | `d5e39cfb32deb7e8a9e5141926655a177ba5f49b190237cb02f180376725ff2e` | `73a5fb35c7eb217fd19b2e0fb799a1d44eda9a0ad6073cec8cc3a64446284bb6` |

`test_shift_cases.VersionedChangeTests` passed before the 57 digests of `test-data/shift-cases-first-bytes.json` were
regenerated (header unchanged). The 7 digests of `test-data/choice-legacy-baseline.json` were regenerated after each
one, with the new identity mapped back, matched its recorded digest, and the three `"checker"` lines of the
[ZAL guide](README.md) were moved. Evidence recorded before this revision must be regenerated.

### Free choice by computed polarity (2.8)

The polarity rule, the reading rule and the choice legend line change `ladder.py` again (choice.py and
choice_surfaces.py are not in the closure). Measured in-process on 2026-11-18; the same checks preceded the same
regeneration (57 first-mode digests, 7 choice legacy digests, 3 guide lines):

| Checker | Before (`43591448`) | After |
|---|---|---|
| interpreter (`workflow.checker_identity`) | `9021b63c47e4743d00c239ac7ef87d1ad648ae52046b5ed17021f180591308c2` | `6df2b8e6a47ca9cd22ab23786efb156f29ff56402d2d33b81f782983d82aad1a` |
| shift_first | `4b26db2cf981c4705788a4109cd50e81b015f7465387e1df07c9c79001cb384d` | `ce0c40c6ed33166debc89baf09af392d84cf2cef313e52b5d5cae767bfb464ab` |
| shift_repair (every non-first mode, cases included) | `f60293ee9b2b35e9ec9ee2b2854229d388ade779c5bf6e1a4317b2786a386b05` | `54c53d8d4b8c14f7145bd16b5297efc192cfb2e4c095912c3565cf4d5b64c2f5` |
| value_checker | `9a20823fbc4a3d0811fa8d7118293329e80c36759d6411a919fd8ac519bc8237` | `72f9ea10ea98425e0557a1e1db0f1b50fdc124b790919ea2c7f9b89a52249d1f` |
| review_checker | `73a5fb35c7eb217fd19b2e0fb799a1d44eda9a0ad6073cec8cc3a64446284bb6` | `fe48b871f1b65ab778000152edc386597e973874a4390d94fd80a34978caa054` |

## Finite expressions and problem statements

This Python lane uses the separately versioned `zal/finite-expression/1` profile.
It does not reinterpret `.zcve` bytes or claim the native evaluator's Step
semantics. Each program is an object with `schema` and a prefix-array
`expression`. The executable examples are under `integrations/zal/examples/shifts`.
An encoder has variable `x`; a decoder has `z` and, only for the declared
`g: D x Y' -> Y` interface, `x`. A problem predicate has `x` and `y` and must
return an actual Boolean. Boolean and integer values are distinct.

Operations are `const`, `var`, `get`, `record`, `list`, `let`, `if`, `not`,
`eq`, `ne`, `lt`, `le`, `gt`, `ge`, `add`, `sub`, `mul`, `div`, `mod`, `and`, `or`,
`range`, `all`, `any`, and `sum`. `range(a,b)` excludes b. Division is floor
division; remainder follows that division. Arithmetic is signed i128 and faults
on overflow or division by zero. Conditionals evaluate only the selected branch;
binary Boolean operations and quantifiers evaluate all their operands. A step
visits a term. Graph operators additionally charge their explicit pair scans and
search states; this is an abstract execution model, not a runtime estimate.

### Expression argument shapes

Every child named `term`, `object`, `key`, `value`, `body`, `a` or `b` below is
another tagged expression array. A field name in a `record` is literal syntax;
a field name passed to `get` is an expression, usually `["const", "field"]`.

| Operation | JSON expression | Meaning |
|---|---|---|
| constant | `["const", value]` | Literal JSON data; nested strings are never variable references. |
| variable | `["var", "name"]` | Read a declared input or bound name. |
| field/index | `["get", object, key]` | Object field by string key, or list element by integer index. |
| record | `["record", {"field": term, "other": term}]` | Evaluate each field expression into an object. |
| list | `["list", term, term]` | Evaluate its zero or more item expressions. |
| binding | `["let", "name", value, body]` | Bind the evaluated value in the body; input names cannot be shadowed. |
| conditional | `["if", condition, then_term, else_term]` | Evaluate one branch after a Boolean condition. |
| negation | `["not", term]` | Boolean negation. |
| comparisons | `["eq", a, b]`, `["ne", a, b]`, `["lt", a, b]`, `["le", a, b]`, `["gt", a, b]`, `["ge", a, b]` | Structural typed equality, or integer ordering. |
| arithmetic | `["add", a, b]`, `["sub", a, b]`, `["mul", a, b]`, `["div", a, b]`, `["mod", a, b]` | Signed i128 arithmetic. |
| conjunction/disjunction | `["and", term, term]`, `["or", term, term]` | Zero or more Boolean terms; eager evaluation. |
| range | `["range", a, b]` | Integer list from a inclusive to b exclusive. |
| quantified list | `["all", "name", list_term, body]`, `["any", "name", list_term, body]`, `["sum", "name", list_term, body]` | Bind each list element in the body; Boolean all/any or integer sum, with every body evaluated. |
| graph tests | `["trail-exists", mask, vertices]`, `["even-or-two-odd", mask, vertices]`, `["edge-connected", mask, vertices]` | Both arguments are integer expressions. |
| family parameter | `["param", "C"]` | Family preparation substitutes an integer constant; absent from concrete programs. |

For example, reading a stored balance uses
`["get", ["get", ["var", "x"], ["const", "variables"]], ["const", "balance"]]`.
`["get", ["var", "x"], "variables"]` refuses because the key is not a tagged
expression. A record is `["record", {"balance": ["const", 0]}]`; an inert object
literal is `["const", {"balance": 0}]`.

### Finite state machine input and answer records

A profile-2 or profile-3 endpoint input `x` has this shape (names and values come
from the declared model):

```json
{"state":"ready","variables":{"count":0},"event":"bump","context":{"authorized":true,"amount":1}}
```

`state` is the control label. `variables` holds every stored integer variable.
`event` is one declared event. `context` holds every fresh Boolean observation
and bounded integer input. Empty maps remain `{}`. Profile 1 has the same
`state`, `event` and `context` fields and omits `variables`.

An answer `y` (and the target answer `z` supplied to the decoder) is a decision:

```json
{"class":"Accept","state":"ready","variables":{"count":1},"reason":null}
```

A rejection has `"class":"Reject"`, its declared reason string, and the
unchanged state and variables. Profile 1 again omits `variables`. The interpreter's
diagnostic `rule` is omitted from answers. A trap is an endpoint refusal within
the admissible domain, never an answer. `accepting_output` receives both `x`
and `y`; it must return Boolean and selects which defined decisions count as
answers. `["const", true]` includes both Accept and Reject. The encoder must
produce the target's entire input record. The decoder must produce a source
answer record, including its exact field names; extra or missing fields do not
match a source answer.

The graph operators `trail-exists`, `even-or-two-odd`, and `edge-connected` take
a bit mask and vertex count. Bits name lexicographically ordered unordered pairs;
graphs are simple and undirected. An empty graph has a trail; isolated vertices
do not disconnect its edges. The graph domain must fit the finite relation
profile. The source trail interpreter uses edge search; the QA oracle uses
independent subset dynamic programming.

`zal/problem-card/1` declares `id`, a mapping of finite type names to existing
ZAL type syntax, `instance_type`, `answer_type`, `predicate`, `semantic_bound`,
and `assumptions`. The predicate is the problem's test, fixed by its source
digest. Types, including records, variants and bounded lists, are enumerated by
the existing finite-type engine. D times Y must fit its imported relation-case
allowance. There is no proposer-supplied answer-table field.

T1–T5 are retained as fixtures. All 64 four-vertex simple graphs confirm the
Euler reduction. In that domain the degree-only criterion also agrees: the
proposed disconnected counterexample needs more vertices. The five-vertex
triangle-plus-disjoint-edge fixture demonstrates C1 failure and C2 preservation
when connectivity is omitted; the empty graph supplies a nonvacuous positive
control in that same two-instance problem.

### Public finite APIs (SP3)

`run.py relation --left LEFT.json --right RIGHT.json --relation equivalence`
exposes `check_relation`; add `--exact` for exact abstraction,
`--input-map`, `--left-observation`, `--right-observation` for JSON arrays,
and `--require-provenance` to regenerate both source tables before comparing.
Without provenance this judges the supplied finite tables only. It does not
establish the full answer universe of a problem or a total representation shift.

`run.py lens source CONTRACT.json --out SOURCE.json` creates an existing lens
source from finite-library contract data. Then use `lens discover SOURCE.json`,
`lens apply SOURCE.json --lens parity-quotient --budget-work N --out APP.json`,
`lens check SOURCE.json --application APP.json --budget-work N --out RECEIPT.json`,
`lens verify SOURCE.json --application APP.json --receipt RECEIPT.json`, and
`lens restore SOURCE.json --application APP.json`. An entry may instead be
`{"library": LIBRARY, "entry_digest": DIGEST}`. Construction and restore are
queries. Receipt verification reproduces a receipt, including a refuted one;
its evidence card never converts that into a positive semantic verdict.

`run.py finite-library fit|distinguish|meet|product --left A.json --right B.json
--budget-work N` and `finite-library projection --left A.json --mapping MAP.json
--budget-work N` call the existing APIs. Product retains the API's disjoint
resource-declaration requirement. Incomplete work remains Unknown.

All routes return the API result under `result`, a separate seven-field
`evidence_card`, and `exit_code`. `--out` preserves the raw API result in a new
file so commands can be chained directly. MCP has matching read-only
`zal_relation_check`, `zal_lens_source|discover|apply|check|verify|restore`, and
`zal_finite_fit|distinguish|projection|meet|product` tools. They accept JSON values
instead of file arguments. Their scope is the existing finite API scope; no
acceptance or optimality is implied.

### Finite problem commands (SP15)

`run.py problem check CARD.json --budget-work B` checks every declared D × Y
pair, reports predicate faults and all inputs with no answer, and checks
pointwise realizability. Found here means every input has an answer and the
predicate is defined on every pair. A well-formed relation can still have no
answer on an input: that is Refuted for pointwise realizability, with
`interpretation_defined: true`. A verification stop is Unknown.

`run.py problem table CARD.json --budget-work B --out TABLE.json` emits the
same complete relation with generator, source, domain, answer-universe and
interpreter digests. Answers are tagged `{"kind":"answer","value":Y}`.
A row with no answer uses `{"kind":"no-answer"}`; predicate faults are tagged
separately. Those tags make empty/faulty relations transportable through the
existing nonempty-row table format. They are never valid mathematical answers:
SP1 interprets the original problem directly and retains its empty sets.
Provenance checking regenerates this table, including all answers and tags.
The command can produce a diagnostic table while exiting 1 for a nonrealizable
problem. Unknown never emits a partial table.

MCP `zal_problem_check` takes `card_path` and `budget_work`. The problem
statement is the version-pinned test; these tools do not grant owner agreement
to a proposed statement. This lane's predicate evaluator is explicitly
`zal/finite-expression/1`; native `.zcve` and arbitrary ladder theories require
their own semantic adapters and are refused. The finite types support records,
variants and bounded lists, with a cardinality check before enumeration.

### Whole-composition value (SP14)

`run.py shift-value VALUE.json --budget-work B --out NEW_DIRECTORY` replays the
pinned shift; a supplied assertion that it was Found is never enough. C1 and
nonvacuity must pass. The value card names a preprocessing expression, target
solver and incumbent, each with its own reasoned execution bound. The target
solver is checked over the entire declared target domain, including inputs
outside the encoder image; the incumbent is checked over every source input.
Only then can the composition be timed.

The checked executable is `decode(x, target_solver(encode(x), preprocessing))`.
The target solver receives `x` and the preprocessing result `p`. The encoder
and decoder retain the shift card's interfaces and bound. Every cost includes

```text
construction / declared reuse_queries + encode + target_solver + decode
```

The card must state the reuse count and its reason, and a nonnegative rational
weight for every source input, summing exactly to one. Certified costs are
expected or worst-case counts of the finite-expression evaluator's term and
search-state visits. These are exact in that stated unit-cost model, not CPU
instruction counts or asymptotic bounds. Parsing, compilation and correctness
checking are excluded explicitly for both candidates. No proposed numeric
costs or timing samples are accepted.

An estimated metric requires the caller's repeat count, warmup count, time
allowance and a statement of whether evaluation data influenced selection.
The tool runs the frozen, checked expressions in a fresh serial child process.
It records each complete weighted-workload timing, preprocessing timing, the
environment, sample mean, sample variance and observed range. The range and
variance describe those repeats; they are not population confidence bounds.
A semantic failure is rejected before timing. A work stop or child timeout
returns Unknown without partial sample means. Coverage retains consumed verification
and measurement work on both failures and stops. If a timed-out child cannot return
its meter, the retained count is explicitly a lower bound (`work_exact: false`).
Exact logical counts remain in
a separate evidence field and cannot turn the timing result into certified cost.
The repeat/input grid uses the existing finite relation-entry allowance as a
transport bound; it is refused rather than truncated.

`--candidates MANIFEST.json` accepts `zal/value-candidates/1` with entries
`{id,path,budget_work}`. Comparisons require the same source version, units,
metric, workload and reuse count. A found candidate remains Found if another
candidate is unresolved. Estimated ranking says lowest estimated cost among
evaluated candidates under this workload; it never says Optimal. Even a
certified count comparison makes no global search-optimality claim.

Portable examples are `examples/values/certified.json` and `estimated.json`.
Their budgets, bounds and repeat settings are demonstration caller choices,
not production defaults. For example:

```sh
python3 -B integrations/zal/run.py shift-value integrations/zal/examples/values/certified.json --budget-work 10000 --out /tmp/value-counts
python3 -B integrations/zal/run.py shift-value integrations/zal/examples/values/estimated.json --budget-work 10000 --out /tmp/value-timings
```

## Value and input symmetries

Profile 2 admits `symmetry s: swap values count (1 2);` and
`symmetry s: swap inputs (first second);`. Typed machines accept nullary variant
case names in value pairs, for example `(not_sent unknown)`. Pairs are disjoint;
inputs must have equal declared domains (and identical types in typed machines).
The initial configuration, transition outcomes including traps, and every claim
must remain invariant. Fresh input values are transformed with the state when
checking transitions. Generators compose into full finite orbits; factory tables
still enumerate the complete concrete domain. `check --no-symmetry` validates
the same obligations and then checks the full graph. These checks establish no
optimality or cost claim. A successful CLI check can notify the loop selected by
`ZAL_LOOP_WORKSPACE`; new generator kinds are registered as recall facilities.

## Cross-profile comparison

`run.py diff FIRST.zal SECOND.zal` now includes profile 1 into profile 2 when
needed. The inclusion retains every rule and invariant and adds no variables,
inputs or execution bound. Unresolved obligations refuse. The original profile-1
interpreter checks all generated decisions before comparison; equal domains,
initial state, class, successor and reason are required. Same-profile outputs are
unchanged. `run.py convert FIRST.zal --to-profile 2 --out NEW.zal` saves only an
independently checked inclusion, using exclusive creation, and returns its card.

## Checked contract readings

`run.py lift CONTRACT --out NEW.zal --cli NATIVE --max-checks B --seconds T`
generates a profile-2 scalar reading and a `.source-map.json` sidecar only after
native refinement succeeds. `--syntax english` emits the paired English surface.
`run.py refine-check NEW.zal CONTRACT --cli NATIVE` recognizes that sidecar and
rechecks the source-layout adapter. Ordinary model refinement is unchanged.

The adapter retains native root, field and variant identifiers, component budgets
and laws. Ordered cases become disjoint ZAL rules; every supported law becomes an
invariant or requirement. Native claims are listed as not lifted. The native
judge checks regenerated cases against the source contract, including unreachable
tuples, and the tool checks domain cardinalities and all lifted law observations.
Channels, payload variants, noncontiguous variants, unsupported law scopes or
updates, and law-invalid declared pre-states refuse by name. This is a checked
reading of that supported subset, not a general native-to-ZAL compiler. Native
timeouts and work exhaustion supply no positive result; the caller sets both
allowances. Source and checker digests bind the reading. No cost, optimality,
publication or execution permission is claimed.

## Meaning under a finite interpretation

`ladder.py same-under A.json B.json --interpretation I.json --max-domain N
--budget-work B` checks formulas under an explicit interpretation of B's primitive
symbols in A's vocabulary. The `zal/finite-interpretation/1` document declares a
bijection of domains, a finite set of integer function values, premises, and
formula/symbol evaluation bounds with reasons. See `examples/same-under/`.

The tool enumerates every predicate/function table in the declared signature,
including primed state functions, for every nonempty carrier-size vector up to N.
Integer carriers are explicitly initial segments `0..n-1`; other carriers are
uninterpreted labels. Integer function values are a separate finite restriction.
This is not a claim over all unbounded integer functions. Narrative scope and
fixture tables do not act as premises. Temporal/recovery models are unsupported.
Arithmetic uses checked i128 and eager logic. An undefined evaluation or a bound
violation refutes the stated definedness/bound obligation on that model.

Closed-form counts and unique model identities check enumeration coverage.
Preflight work includes table construction; an allowance stop is Unknown.
Unsatisfiable premises yield `vacuous`, never a positive equivalence. A positive
result reads `same-on-models-up-to-N`, with all restrictions on its evidence card.
The existing `same` normal-form comparison is unchanged. `ladder_tools.same_under`
provides the same operation on revision-bound catalog statements.

## Cooperative review of additional kinds

`terminal.py init --source FILE --workspace NEW.json [--budget-work B]` admits
profile-2/3 and typed machines, ladder JSON, ontology JSON, shift/value requests
and evidence cards. Shift/value requests require the caller's B; relative source
references resolve beside FILE. Profile-1 workspaces retain their existing format.
The new workspace format is `zal/shared-workspace/2`.

Use `show`, `propose FILE`, `candidate` (or `review`), `story`, `diff`, and the
existing displayed-candidate `accept` gesture. Review includes the rendering,
checker report, concrete witnesses and exact statement/behavior changes. Acceptance
binds revision, English rendering digest, card digest and checker identity and
rechecks validity. Stale, failed, unfinished and unverified checks block acceptance.
Ladder acceptance agrees to the statement meaning; it is not a truth certificate.
Ontology consistency is conditional on its admitted rule profile.

Bare evidence cards are review-only: a digest does not authenticate their claims.
For replayable shift evidence, use `zal/review-evidence/1` with `request` (the shift
request) and `evidence_card`. The card must match fresh checking; the only allowed
annotation change is keeping optimality explicitly `unresolved`. Value requests
can collect empirical samples. Acceptance retains those samples, rechecks the
semantic/count evidence, and continues to label the cost estimated. It does not
present a fresh measurement or convert a sample into a certified bound.

MCP `zal_propose` uses the same kinds and accepts only proposals. There is no
accept or owner-answer tool. These local files and gestures coordinate cooperating
clients; they do not authenticate a person against a process that can replace both
the workspace and its history, and confer no execution/publication authority.

## Observation-game symmetry

`observations.py game MODEL PROFILE --out NEW_DIR` admits context-free profile-2
machines with state/event symmetry declarations. The existing observation profile
assigns owners and labels to control states, so variables, fresh inputs and extra
temporal/game claims need a richer observation interface and are refused here.

In addition to model automorphisms, the tool checks owners, permitted events,
observation-label bijections, equal costs, and preservation of bad/service sets.
Monitor counters are preserved. With partial observation it constructs the full
history-belief graph, then solves the safety fixed point on symmetry orbits.
It lifts winning regions, strategies and losing ranks to the full graph. The
independent arena checker checks that complete certificate against the full arena;
replay regenerates the orbit evidence as well. Existing profile-1 outputs are
unchanged apart from the intentionally refreshed source identity.

The delivery worlds swap is refused when retry costs 2 and stop costs 1. Equal
costs give the same winning/losing verdict as full search under both partial and
perfect observation. Response bounds still count original model transitions.
The reduction makes no runtime-cost or optimality claim.


Functional endpoints and declared decoders (follow-up A2)

A `zal-model` or `zal-export` reference used for an existence claim (C2 or
nonvacuity) must include `accepting_output`, with `program` (a finite expression
using `x` and outcome `y`) and its own `semantic_bound`. Its answer set contains
only outcomes for which that predicate returns true. A predicate fault or a
non-Boolean result refuses the endpoint. Model outcomes use `class: "Accept"`;
export reference outcomes use `class: "accept"`. The predicate states which
meaning is intended. C1 compares full outcome records canonically.

C2-only cards may omit `decoder`; the result explicitly says none was declared.
Every declared decoder is evaluated on all valid target answers, whatever the
strength. Faults and values outside the source universe fail `decoder`; C1 also
checks the source relation. `checked_parts` records these checks and the number
of cases for each claim. A requested claim with zero cases is reported vacuous,
with Unknown when there is no refutation; it never supplies a passing claim.
All results remain finite checked on the declared domain.


Fixture bounds and graph domains

`tools/measure_shift_examples.py --budget-work N --out measurements.json`
checks all declared predicate pairs and reports the exact maximum expression and
graph visits for each problem fixture. `--write` updates bounds with measured
reasons and refreshes matching fixture source pins. T3 and the C2 decoder-bound
review control deliberately retain their two-step contract; their reason states
why they fail. Other review fault controls record the measured fault prefix.

The finite problem profile caps D x Y at MAX_CASES because each pair is one
predicate decision in the complete relation table. For an exhaustive graph
domain this also bounds the number of edge subsets (at most twelve independent
edge bits for 4,096 graphs). A small explicitly declared subset has no such edge
cap: graph evaluation streams pair visits under b and B, without first allocating
all pairs or vertices. It never truncates a graph or an answer universe.


Expression and proposal convenience

The expression profile includes signed-integer `gt` and `ge`. `and` and `or`
accept any number of Boolean operands and evaluate them eagerly. Empty and is
true; empty or is false. Single operands are still type checked. Shift cards and
candidate manifests accept the key `id`, as problem cards and candidate entries
already do; it is optional for compatibility with existing shift files. A declared
ID appears in the result. Digest refusals show expected and actual SHA-256.

Within one invocation, tables are cached by verified kind, version, semantics,
syntax, accepting predicate and machine row allowance. Only completed tables are cached, using immutable
relation values and canonical metadata. Source bytes are still admitted and
rechecked. There is no persistent cache or mutable alias in returned evidence.


Total decision problems

A problem card may declare `form: "decision"`, replace `predicate` with `decision`
(a finite expression using x only), and use exactly the Boolean answer universe.
The tool evaluates d(x) under the declared semantic bound and defines phi(x,y) as
y=d(x). The answer set is {false} when the answer is no, and {true} when yes.
A fault or a non-Boolean decision refutes the problem statement; an exhausted
verification budget is Unknown. Enumeration tests both answer values. This form
supports total transfer when C1 and nonvacuity hold, with C1 checking preservation
of the Boolean decision. `form: "witness-search"` retains the predicate phi(x,y)
form, and is the default for existing cards. Empty witness sets keep their meaning.
See examples/shifts/README.md for the form of every shipped problem example.

File-based problem verdicts bind raw source SHA-256 and path. In-memory problem
checks bind their canonical admitted statement. A faulted row is not reported as
a known no-answer input: its predicate/decision was undefined, so only the fault
is evidence. Stopped coverage is explicitly incomplete.
