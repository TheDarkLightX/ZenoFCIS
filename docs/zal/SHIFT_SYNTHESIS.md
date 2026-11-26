# Shift synthesis in ZenoFCIS 2.8

You have a parameterised controlled-English ZAL specification. You want to try a
different state representation and see whether it preserves a decision. For
example, a withdrawal machine can encode a pause count as one of three classes.
C1 checks that each decoded target answer belongs to the source answer relation.
Require C1 and nonvacuity for total answer transfer. C2 alone checks a weaker existence condition.
Choose the target, grammar, obligations and parameter values. For a searched grammar, Found means that at least one design in the pinned grammar is **finite checked at the listed values**. The Python interpreter checks the required one-step obligations over every admissible source state, including unreachable ones, and every declared input there.

The command line is the supported interface. Use `shift_family.py` for a fixed
encoder and `shift_joint.py` to search encoder tables and decoder menus together.
Use `run.py shift-check` for a concrete card or evidence replay. Python helpers
are internal.

## Start from a controlled-English template

Run from the checkout root on a POSIX system with Python 3.11 or later. Create an output parent
directory and use a fresh child for each run. The counter is a small plumbing
example with the same machine at both endpoints.

```sh
zal=integrations/zal
examples=$zal/examples
out=$(mktemp -d "${TMPDIR:-/tmp}/shift-synthesis.XXXXXXXX")
python3 -B "$zal/run.py" instantiate "$examples/templates/bounded-counter.en.zal" \
  --syntax english --param C=2 --out "$out/counter-C2.zal"
python3 -B "$zal/run.py" check "$out/counter-C2.zal"
```

To use your English source in a family card, set the endpoint `kind` to
`zal-template`, `syntax` to `english`, `path` to the source file relative to the
card and `sha256` to the hash of its exact bytes. Freeze a development and a
held-out file, with a reason for each set. Give the source and target an
accepting-output predicate. A constant true predicate admits every defined
machine decision, including rejections. Choose the shift strength and
obligations before looking for a witness. Hash the completed base card into the
request. See the [family and value file formats](SHIFT_FAMILIES.md) and the
[meaning of the obligations](FINITE_SHIFTS.md).

This command prepares an English copy of the runnable counter request, changing
only the endpoint surface spelling and the associated file pins. The original
request remains available as a symbolic example.

```sh
cp -R "$examples/shift-search/counter" "$out/english-counter"
cp "$examples/templates/bounded-counter.en.zal" "$out/english-counter/"
python3 -B - "$out/english-counter" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
source = root / "bounded-counter.en.zal"
base_path = root / "base.json"
base = json.loads(base_path.read_bytes())
for side in ("source", "target"):
    base[side].update(path=source.name, syntax="english",
                      sha256=hashlib.sha256(source.read_bytes()).hexdigest())
base_path.write_text(json.dumps(base) + "\n", encoding="utf-8")
request_path = root / "request.json"
request = json.loads(request_path.read_bytes())
request["base"]["sha256"] = hashlib.sha256(base_path.read_bytes()).hexdigest()
request_path.write_text(json.dumps(request) + "\n", encoding="utf-8")
PY
```

## Plan and search

Run the plan first. It admits the grammar, checks the structure of the
factorisation and reports the estimated size without judging or writing
results. Read the number of pieces or menus, the number of probe cards and
the required row allowance at each binding. In joint search also read
`fold_slices`. Give each allowance a reason. The plan derives expression size
and declared row requirements for template and concrete machine endpoints,
using each endpoint's declared syntax. Supply the registered allowances when
reproducing an example. A plan can refuse at admission if the grammar or
probe allowance is too small. A joint probe allowance refusal gives the
calculated count, the declared count and the request field `card_allowance.value`.
The judge measures verification work and the
number of surviving replays becomes known during search.

With a fixed target and encoder, use a decoder skeleton with case holes.
Use slot holes when separate fields can be attributed independently and case
constants when a piece needs different constants in different cases. The
[per-case search reference](SHIFT_SEARCH.md) lists the admission rules and
includes the withdrawal search with a fixed pause encoder. At `83b89502` and `d13f5d16` the English counter returned Found at C in {1, 2, 3, 4, 6} with five kernel instances and 787 verification units. Rendering both frozen h1 endpoints in English recovered the same encoder and decoder at C in {2, 3, 5, 8, 21}.

```sh
request=$out/english-counter/request.json
python3 -B "$zal/shift_family.py" search "$request" --plan
python3 -B "$zal/shift_family.py" search "$request" --out "$out/counter-search"
```

When the encoder is also open, give one axis for an independent join or two for a conditioned join. Supply table axes with finite image
sets and a decoder skeleton with shared menus. Keep the target fixed. The
following example first plans and then checks the wide withdrawal search
at C in {2, 3, 4, 5, 6, 8, 21}.

```sh
request=$examples/shift-joint/withdrawal/wide/request.json
python3 -B "$zal/shift_joint.py" search "$request" --plan
python3 -B "$zal/shift_joint.py" search "$request" --out "$out/withdrawal-joint"
```

The [joint search reference](SHIFT_JOINT_SEARCH.md) explains the conditioned
fold, branch packing and the dual counter example. With one axis the fold
multiplies the passing choices at each key, after fixing the shared decoder.
With two axes it fixes a first-axis map and intersects the compatible
second-axis choices. It skips slices with an empty column. Selecting replays
uses disjoint products, so an insufficient allowance can be reported before
enumerating any of the selected designs. Counts describe the declared
grammar at the judged bindings. The proposer calculates the smallest designs and Pareto ties. Fixed search with multiple slots reports minimum size and a conservative work bound.
Add the actual probe calls in the individual `runs/*/result.json` files to the parent’s `kernel_replay.instances` for the total native calls. The parent counts the selected and enumerated designs it executed. Historical Stay used 12 probe and 24 replay
instances against 36 whole-card instances. Grid used 24 plus 16 against 432. These counts precede the kernel.

## Read the verdict

| Verdict | What it establishes |
|---|---|
| `Found` (0) | At least one literal member passed a whole-card replay at every listed binding. Each attempted candidate keeps its own status and receipts, including failures beside a successful candidate. |
| `Refuted` (1) | A concrete or family design has a native counterexample. A list needs one for each member. For a grammar, the kernel must compile and enumerate the registered choices itself and obtain a native counterexample for each. |
| `Unknown` (2) | The checked inputs and available work left an obligation unresolved. Read `reason`, `enumeration` and the per-binding records. An admitted endpoint that cannot supply a decision relation at one binding permits a counterexample at another. |
| `refused` (2, stderr) | The command names the failed admission, integrity check, reporting request or transport check. |

The kernel opens the request, base, endpoints and value cards itself. It checks reference digests, compiles each submitted selection and instantiates the concrete source and target for each binding. A native result or refusal file identifies the instance and its outcome. The parent derives scope, work and witness fields from the native execution and binds the receipt to the registered call. At publication it checks original input file stamps (device, inode, size, modification and change times) and rehashes generated artifacts, including the probes. A receipt-binding, checker-identity or reporting refusal aborts publication with its reason. Fold counts, estimated rankings, groups and diagnostic disagreements appear in `proposal.json`. An oversized diagnostic report leaves a short record with the transport reason. An optional proposer observation failure can coexist with a verdict established by the kernel. The kernel decides whether enumeration is necessary from its own executed candidates. Fixed search emits `zal/shift-search-result/3` and joint search emits `zal/shift-joint-search-result/2`.

The optional `enumeration_work` registration has a positive integer `value` and a nonempty `reason`. The plan gives the product of the number of literal designs, the number of listed bindings (development plus replay-held-out), and `replay_budget_work.value`. A missing registration gives `kernel-enumeration-work-not-registered`. A smaller allowance gives `kernel-enumeration-work-exceeded`. Both stop enumeration before its first native call. A selected candidate can still establish Found.

`kernel_replay` counts native attempts and verification work, including metered refusals. Probes and selected candidates have separate costs. Negative results use the native counterexamples from enumeration directly.

A fixed-encoder probe that exhausts its verification work allowance stops
the proposer fold. A row allowance can leave one binding unresolved while a whole-card failure at another listed binding excludes that design. A grammar-wide Refuted requires a counterexample for each design. A concrete
check can also establish a counterexample before the verification budget is
exhausted. Inspect `unknown_values` on the family packet and
`coverage.completed` on the concrete receipt to see how far checking reached.

A Found family result is a one-step check over every invariant-admissible state
and every declared input at those states. This includes admissible states
that are unreachable. The target must pass its invariant checks and the
encoder must land inside the admissible target domain. Each card still has
its own required obligations. Read [admissible states and finite
strengths](FINITE_SHIFTS.md).

## Check a card, choose witness detail and replay evidence

Both concrete and family checks accept the [witness modes](../../integrations/zal/SHIFT_WITNESSES.md).
The default is `repair` with K = 4, registered and measured in H1d and H1e (`shift_witness.py`). Use
`first-k --witnesses 1` for the least positive listing with the first witness per
obligation. Use `first-k-last` for endpoint witnesses, `random` with a recorded
seed for sampled witnesses, `fibres` for conflicts among inputs with the
same encoding, `reasons` for scoped reason evidence, or `cases --cases SPLIT`
for case counts and work. Historical `first` carries diagnostic rows and can
outgrow the exchange limit. Reporting has its own allowance. If a rich result and its available reduced report exceed the exchange profile, repair, first-k-last and reasons can retain first-mode witnesses with the requested policy, implementation identity, framed size and actual transport refusal. The resulting framed packet must fit the reader. Case mode retains the requested split and ordered labels.

```sh
suite=$examples/shift-families/admissible
python3 -B "$zal/shift_family.py" check "$suite/pause-class.json" \
  --development "$suite/development.json" --held-out "$suite/held-out.json" \
  --budget-work 1649162 --machine-row-allowance 15840 \
  --witness-mode first-k --witnesses 1 --out "$out/pause-class"

family=$out/pause-class/result.json
instance=$(python3 -B - "$family" 21 <<'PYB'
import json
import sys
from pathlib import Path

family = Path(sys.argv[1])
result = json.loads(family.read_bytes())
rows = result["development"] + result["held_out"]
entry, = [row for row in rows if row["bindings"] == {"C": int(sys.argv[2])}]
print(family.parent / entry["artifacts"])
PYB
)
python3 -B "$zal/run.py" shift-check "$instance/card.json" \
  --replay "$instance/evidence.json" --budget-work 1649162 \
  --out "$out/pause-class-replay-C21"
```

The example’s 1,649,162 verification units come from the pause-class entry in the [admissible registration](../../integrations/zal/examples/shift-families/admissible/registration.json). The
declared 720(C + 1) rows give 15,840 at C=21 and 16,560 at C=22. The former parser
ceiling of 16,384 bounded the registered withdrawal template at C=21. The
registration derives per-card work allowances from declared rows, the
endpoint work and the largest expression. The admissible rows actually
judged can be fewer than the declared rows allowed.

For a proposer-selected design, `replays/<number>/result.json` maps each binding to its instance directory and records the work allowance. For a winner found by enumeration, `replays` points to `enumeration/<number>/family.json` and the per-binding receipts. That directory contains the phase directories and the family card. For an enumerated grammar, `enumeration.witnesses` has a binding, design ordinal, obligation, native witness and pinned concrete card and receipt for every excluded design. Read the verification ceiling from that receipt’s coverage. The parent’s `refutation` names the first such witness. Proposer diagnostics are written to `proposal.json`. The registered native ceilings are in `checked_allowances`. A family list names each member under `candidates`.

Standalone family checking runs each listed binding once and builds the family packet from its native receipts. The previous two-pass verifier took four extra calls and 188 verification units on the four-binding counter identity at `83b89502`. Concrete manifest members execute their own digest-checked endpoints. A partial random listing retains the native counterexample under the member and its exclusion. Run `shift-check --replay` and compare framed receipt bytes.
A standalone concrete check executes the pinned whole card once and checks that the receipt describes that call. Use `--replay` to compare the resulting evidence card with an earlier one. The Python and CLI concrete and value checks require a new output directory when one is supplied.

A concrete family instance replay uses these files.

- Look up the binding and work allowance in the parent family packet. The concrete CLI needs the card, endpoint files, receipt and recorded allowance. For a named search witness compare the concrete-card and evidence byte digests to the pins in `refutation`.
- `card.json` and `evidence.json` from the instance's `artifacts` directory.
- The endpoint files named by `card.json`. A family instance has `source.zal`
  and either `target.zal` or `target.json`. Preserve their relative paths and
  exact bytes. For other concrete cards, follow both endpoint references and
  include every file they name. Export endpoints need the declared
  `model_source` file and these files inside the export directory:
  `project.zeno`, `v2/policy.json`, `tests/decision-examples.txt`,
  `tests/zal-authority-examples.txt`, `tests/zal_correspondence.rs` and
  `zal-source-map.json`.
- For `shift-check --candidates --replay`, the original candidate manifest,
  every candidate file in manifest order, each candidate's endpoints and the
  list evidence. The list receipt binds the bytes of every member.

The recorded witness policy, including a case split if present, and the row
allowance are replayed by default. Relative endpoint references travel with
the card. Absolute references still require the named locations. Compare the
original and regenerated bytes with
`cmp "$instance/evidence.json" "$out/pause-class-replay-C21/evidence.json"`.
Regenerate historical evidence with the checker build used for the new run.
A concrete receipt identifies its model bytes. The parent packet identifies
their family binding.

## Reproduce the scoped examples

For the shipped declared-state-era withdrawal controls, use
`examples/shift-families/withdrawal`. Use its development and held-out files,
and the work and row allowances in `allowance.json`,
`pause-class-round-1-allowance.json` and `pause-class-allowance.json`.
Run `shift_family.py check` as above for `identity.json`,
`wrong-only-at-4.json`, `wrong-only-at-21.json` and `pause-class-round-{1,2}.json`.
For the invariant-admissible series, use `examples/shift-families/admissible`
and its `registration.json`. The same check covers its identity, two
wrong-only controls, pause class, both free-balance cards, `inadmissible-only`
and `admissible-unreachable`. At C in {1, 2, 3, 4, 21}, the last two are
respectively Found and Refuted because count=2 is inadmissible and count=1
is admissible but unreachable.

The round-2 held-out replay packet contains `MANIFEST.json`,
`CONTROL-SHA256.json`, `families/`, `answer-key/` and `controls/`. The
frozen manifest pins all 181 original members, including the specifications,
targets, requests, registered values and archived search packets. The
supplemental manifest pins the original control cards and endpoints. Run the
walkthrough from this checkout on POSIX with Python 3.11 or later and GNU time. It uses the
unpacked packet and a fresh output directory.

```sh
packet=/path/to/heldout-packet
python3 -B tools/replay_shift_walkthrough.py preflight --packet "$packet"
python3 -B tools/replay_shift_walkthrough.py heldout --packet "$packet" --out "$out/heldout"
python3 -B tools/replay_shift_walkthrough.py shipped --out "$out/withdrawal-admissible"
```

The preflight verifies both manifest digests, every member and the eight
top-level requests before running a judge. Missing or changed files cause a
nonzero exit. The walkthrough plans each request, checks its exit and packet
together, and compares the archived folds, chosen designs, probe and
design replay counts and binding records with the new run. It checks selected whole-card outcomes and registered budgets against the receipts. It relocates the selected concrete instances and compares receipt bytes. At `83b89502` the frozen walkthrough recorded 73 command outcomes, including plans. The separate relocated-replay audit on that revision recorded 47 matching receipts, comprising 45 positive instances and two negative witnesses. These eight archived requests use symbolic syntax.

| Family | Historical verdict and scope at `83b89502` |
|---|---|
| h1-meter | Found at C in {2, 3, 5, 8, 21} |
| h2-race | Refuted jointly at C in {2, 3, 5, 7} |
| h3-climate | Found at C in {3, 4, 6, 9, 21} |
| h4-carousel | Found at C in {2, 3, 5, 8, 21} |
| h5-loyalty | Found at C in {3, 5, 7, 10, 21} |
| h6-laps | Refuted jointly at C in {2, 3, 5, 21} |
| h7-merge | Four designs Found, finite checked at C in {2, 3, 5, 8, 21} |
| h8-buffer | Found at C in {2, 3, 6, 9, 12} |

The held-out command also rechecks the six encoder-entry controls, the
decoder-break witnesses, and the four single-binding controls for the
decoys. The h6-laps census judges all 81 whole cards at C in {2, 3} and
compares the counts with the joint fold. At `d13f5d16` the shipped walkthrough recorded 30 Found, 11 Refuted and one plan. The frozen run matched round six with 53 Found, 8 Refuted, 2 Unknown and eight plans. Six of eight frozen families stayed finite checked at their listed values, with 45 byte-identical relocated positive receipts. The h6 census also matched round six with 81 Refuted, one Unknown and one plan. Three of the 81 tables passed at C=2, one at C=3 and zero at both. The archived h2 and h6 requests have no enumeration work registration. Their round-seven search verdicts were Unknown.

```sh
python3 -B tools/replay_shift_walkthrough.py census --packet "$packet" --out "$out/h6-census"
```

## Limits in 2.8

- The `83b89502` census had five rows per grammar: enumeration and four proposal routes. Across three 16-design grammars, 96 design–binding decisions gave 1, 0 and 1 winners. The six selected fixed or joint programs matched the literal encoder and decoder. The separate review recorded 54 byte-identical receipt replays, including 38 negative confirmations. Each positive grammar took 12 packed, 20 whole-decoder, 32 fixed and 34 list executions. The corresponding empty costs were 17, 33, 32 and 64. At two bindings, one enumeration pass cost 32 and standalone-family enumeration cost 64. Those empty-grammar costs used the retired exclusion verifier. The round-six census at `d966cd5e` measured 12 packed, 20 whole-decoder, 38 fixed and 64 list executions on each positive grammar. The empty grammar used 25, 33, 40 and 80 respectively. That round replayed every displayed member phase. The census logged 638 native executions and 104 byte-identical CLI replays (16 positive and 88 negative, 83 distinct receipt hashes). At `d13f5d16`, each positive grammar used 2 kernel calls plus 8 probes for packed search (3,320 units), 2 plus 16 for whole-decoder (5,976), 14 plus 16 for fixed (9,360), and 32 plus 0 for a family list (10,624). The empty grammar used 16 plus 8 packed (7,168), 16 plus 16 whole-decoder or fixed (9,824), and 32 plus 0 for a list (10,624). The run recorded 69 byte-identical negative receipt replays with 57 distinct hashes.
- The checks cover the listed finite bindings and one-step decisions. All-C
  results, trace refinement, a runtime speed or utility claim, and production
  adoption require their own evidence. For example, the pause-class decoder
  still reads the original pause count.
- Search starts with a proposed target and a declared finite grammar.
  Unguided target invention, the historical candidate trace option and
  persistent cross-invocation endpoint reuse are outside this workflow.
  The historical guide at `9546df8a` reports equal work for the sampled trace order and two completions in 30 unguided scheduling runs. The underlying run revisions are absent from this checkout.
  Search artifacts retain scoped cell witnesses and complete selected replay
  cards. Pair negatives are available as evidence, without an automatic
  cross-request pruning policy.
- Two-axis folding has worst-case exponential time in the first axis.
  Memory depends on the live slices and the memoised union of projected
  tables. The frozen h2 and h8 value files cite measured search cost for C=7 and C=12. They give no separate fold timing.
  An unseen
  encoder key at a replay binding has no table entry and fails the encoder.
  Add a judged binding that declares the key to search for an entry.
- Slot search requires exactly one source answer per input, a loop-free
  skeleton and loop-free pieces. It checks a conservative product budget.
  Multiple slots support minimum size and a conservative work bound. Single-hole-per-case search also supports Pareto work and exact work prediction from independently measured factors. Listing every
  smallest tie and every selected Pareto tie can still be large even when
  counting the space takes few probe cards.
- The JSON exchange limit still applies to a result. Use compact witness
  modes, bounded requests or individually checked cards for a large
  candidate set. A full first-mode report, a large case report or a large
  candidate list may refuse by name. Problem-card and export endpoint
  capacities keep their separate bounds. The exchange writer requires the framed output to fit the same
  2,000,000-byte reader that reopens it. A problem card admits 4,096 input/answer pairs. Each pair takes a
  predicate decision. The ordinary export relation admits 4,096 inputs, 4,096 outputs and 16,384 entries.
  The cap includes UTF-8 encoding and the trailing newline. At 2,000,000
  bytes a compact object with 999,996 one-digit array elements took 0.83 s and
  35,692 KiB peak RSS to read and validate with CPython 3.12.3 on x86-64
  (2026-11-20). Boundary tests also reopen emitted files and refuse one byte
  over. A string of 16,000 characters can contribute up to 64,000 UTF-8 bytes,
  and a 128-character name up to 512 bytes. The 4,096-bit integer budget limits a
  decimal magnitude to 1,234 digits. The 4,300-character lexical cap follows
  CPython's default integer conversion ceiling and applies before conversion
  to both numeric hooks. The reader refuses integer `-0`, nonfinite values and
  decimal floats whose binary64 shortest decimal changes the source value.
  Each JSON occurrence takes at least one byte. The JSON depth guard is twice
  the 64-level term guard for paired object and children containers, with
  the envelope counted too. The notation profile's 512 nodes, 2,048 edges
  and 128 primitives per glyph bound the work of each traversal. Each edge
  traversal visits at most 2,048 edges, and the node glyph traversal visits up
  to 65,536 primitives.
  A boundary graph with 512 nodes and 2,048 edges occupied 175,672 bytes.

  A compact table at all three limits occupied 124,503 bytes and took 0.08 s
  to validate and encode on that host. Equal input and output capacities
  let the value sides use the same profile. The 16,384-entry ceiling allows
  four outcomes per row on average across the full input domain, with a
  separate cap of 64 on one row. Problem-card admission checks one predicate
  per pair, so its 4,096 cap bounds the Cartesian product. A range
  materializes one value per index and uses the 4,096-value input capacity.
  Each runtime value scan visits up to one relation's worth of JSON
  occurrences, counting aliases each time. Measured value retains one timing
  row per repeat and input, up to the same 16,384 entries. The byte limit
  also applies to those inputs and timing rows. Finite-program arithmetic uses
  signed 128-bit integers.

  The finite-type declaration limit of 64 and member limit of 32 bound the
  declaration graph to 2,048 direct member slots. The 32-character type name
  follows the ZAL identifier width. Expanded types have a separate eight-level
  nesting limit. A raw byte value is bounded to 1 MiB and the same element
  limit applies to lists under `zal/finite-types/1`. A 64-by-32 declaration
  graph at the identifier limit was admitted and counted in 0.02 s on the
  same host. Integer magnitude is bounded by unsigned 64-bit width, which
  takes at most 20 decimal digits. Cardinalities above 2⁴⁰⁹⁶ receive a
  threshold report, keeping exact magnitude arithmetic and printed decimal
  size bounded independently of the type's cardinality.
  [Reader](../../integrations/zal/zal_notation/core.py) · [Relations](../../integrations/zal/zal_notation/reasoning.py) · [Problem cards](../../integrations/zal/problem_card.py) · [Finite expressions](../../integrations/zal/finite_program.py) · [Finite type format](EFFECTS.md)
- These commands use the Python ZAL checker. The earlier Rust reference
  needs a separate conformance update for admissible domains, the machine
  header aliases and the revised receipts. [Family format and
  compatibility](SHIFT_FAMILIES.md)
