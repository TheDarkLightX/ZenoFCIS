# Shift synthesis in ZenoFCIS 2.8

You have a parameterised controlled-English ZAL specification. You want to try a
different state representation and see whether it preserves a decision. For
example, a withdrawal machine can encode a pause count as one of three classes.
The smaller machine decides the step, and the decoder uses the original
input and the smaller machine's answer to recover the original decision. You
choose the meaning to preserve, the target, the search space and the parameter
values. ZAL interprets the endpoints, judges the proposals and replays the
selected cards.

The command line is the supported interface. Use `shift_family.py` for a fixed
encoder and `shift_joint.py` to search encoder tables and decoder menus together.
Use `run.py shift-check` for a concrete card or evidence replay. Python helpers
are internal.

## Start from a controlled-English template

Run the commands from the checkout root with Python 3. Create an output parent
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
and declared row requirements. The judge measures verification work and the
number of surviving replays becomes known during search.

With a fixed target and encoder, use a decoder skeleton with case holes.
Use slot holes when separate fields can be attributed independently and case
constants when a piece needs different constants in different cases. The
[per-case search reference](SHIFT_SEARCH.md) lists the admission rules and
includes the withdrawal search with a fixed pause encoder.

```sh
request=$out/english-counter/request.json
python3 -B "$zal/shift_family.py" search "$request" --plan
python3 -B "$zal/shift_family.py" search "$request" --out "$out/counter-search"
```

When the encoder is also open, give one or two table axes with finite image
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
grammar at the judged bindings, and smallest and Pareto use expression size
and measured **verification** work.

## Read the verdict

| Verdict | What it establishes |
|---|---|
| `Found` (0) | Read `replays` and the scope of each successful replay. Each listed success is finite checked at its listed values. In per-case search an unreplayed alias agrees on observed outputs at the judged values. In joint search an unreplayed survivor has the fold's scope at the judged bindings only. |
| `Refuted` (1) | For one card, inspect the binding, input and obligation. For a completed search, the declared space has no solution at the judged bindings. Local negatives apply to their identified piece or table cell, decoder and binding. |
| `Unknown` (2) | Read `blocked`, the obligation or the budget stop. A blocked search withholds the folds. Joint search can complete the folds at the judged bindings while no selected design passes replay-only bindings. Read the `replays` for each specific Unknown or Refuted. |
| `refused` (2, stderr) | Admission or exchange failed. Read the named reason before changing the request. |

A family result is a one-step check over every invariant-admissible state
and every declared input at those states. This includes admissible states
that are unreachable. The target must pass its invariant checks and the
encoder must land inside the admissible target domain. Each card still has
its own required obligations. Read [admissible states and finite
strengths](FINITE_SHIFTS.md).

## Check a card, choose witness detail and replay evidence

Both concrete and family checks accept the [witness modes](../../integrations/zal/SHIFT_WITNESSES.md).
The default `repair` reports repair information where available. Use
`first-k --witnesses 1` for a compact result with the first witness per
obligation. Use `first-k-last` for endpoint witnesses, `random` with a recorded
seed for sampled witnesses, `fibres` for conflicts among inputs with the
same encoding, `reasons` for scoped reason evidence, or `cases --cases SPLIT`
for case counts and work. Historical `first` carries diagnostic rows and can
outgrow the exchange limit. Reporting has its own allowance and may be
withheld even after a verification verdict.

```sh
suite=$examples/shift-families/admissible
python3 -B "$zal/shift_family.py" check "$suite/pause-class.json" \
  --development "$suite/development.json" --held-out "$suite/held-out.json" \
  --budget-work 1649162 --machine-row-allowance 15840 \
  --witness-mode first-k --witnesses 1 --out "$out/pause-class"

instance=$out/pause-class/held-out/2
python3 -B "$zal/run.py" shift-check "$instance/card.json" \
  --replay "$instance/evidence.json" --budget-work 1649162 \
  --out "$out/pause-class-replay-C21"
```

The allowance above is the one in the shipped `registration.json`. The
declared 720(C + 1) rows give 15,840 at C=21 and 16,560 at C=22. The parser
ceiling of 16,384 therefore bounds this withdrawal template at C=21. The
registration derives per-card work allowances from declared rows, the
endpoint work and the largest expression. The admissible rows actually
judged can be fewer than the declared rows allowed.

For search results, point `shift-check --replay` at each concrete
`card.json` and `evidence.json` in `replays/<number>/development/<index>/` and
`replays/<number>/held-out/<index>/`. Take the allowance from the request's
`replay_budget_work.value`. Open each instance's record to verify the binding.
The recorded mode and row allowance are replayed by default. Keep each
concrete card and its endpoint files together. Older evidence bound to another
checker build must be regenerated from the original proposal and value files.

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

With the frozen eight-family archive available, set `archive` to its
`work` directory. Verify the manifest SHA-256
`caf661fc819e0bc1988c5989420174c21a03854c8aee1ad9f54185f75e28d27f`
and its file hashes. Keep the relative layout of `families/` and
`answer-key/`. The former contains the specifications and values. The
latter supplies the frozen proposed targets and requests needed to reproduce
the original search space.

```sh
for request in "$archive"/answer-key/*/request.json; do
  family=$(basename "$(dirname "$request")")
  python3 -B "$zal/shift_joint.py" search "$request" --plan > "$out/$family.plan.json" || break
  /usr/bin/time -f '%e s, %M KiB peak RSS' -o "$out/$family.time" \
    python3 -B "$zal/shift_joint.py" search "$request" --out "$out/$family" \
    > "$out/$family.stdout.json"
  # Read the packet after exit 0, 1 or 2 before interpreting the verdict.
done
```

| Family | Frozen joint verdict and bindings |
|---|---|
| h1-meter | Found at C in {2, 3, 5, 8, 21} |
| h2-race | Refuted jointly at C in {2, 3, 5, 7} |
| h3-climate | Found at C in {3, 4, 6, 9, 21} |
| h4-carousel | Found at C in {2, 3, 5, 8, 21} |
| h5-loyalty | Found at C in {3, 5, 7, 10, 21} |
| h6-laps | Refuted jointly at C in {2, 3, 5, 21} |
| h7-merge | Four replayed designs Found at C in {2, 3, 5, 8, 21} |
| h8-buffer | Found at C in {2, 3, 6, 9, 12} |

Reuse the concrete evidence replay command for every Found design and binding.
For each planted encoder entry, check the corresponding
`controls/<family>/cards/*-flip-*.json` with `shift_family.py check`, the
family's original development and held-out files, and the probe allowances
from its request. If the archive moved, update the control card's absolute
endpoint paths to the corresponding archived files, retaining their hashes.
Compare `refuted_values` to `answer-key/<family>/control-flip.json`. Compare
the decoder-break witnesses from `control-decoder-break.json` with the new
`negatives.jsonl` and check that the broken decoder has no surviving slice.
Packed probes name a branch's choices. Match those choices against the
whole decoder in `decoders.jsonl`, including the changed hole and the
intended table entries. Equivalent menu choices can survive this control.
The decoy controls under `controls/<family>/single-C*/instance/` can be
rejudged with `run.py shift-check`, the corresponding request's work budget
and its row allowance. For the h6 81-table control, check each card in
`controls/h6-laps/native81/cards/` with the two value files in
`answer-key/h6-laps/native81/`. Plan and run the joint request in that same
answer-key directory and compare the counts with the whole-card checks.

## Limits in 2.8

- The checks cover the listed finite bindings and one-step decisions. All-C
  results, trace refinement, a runtime speed or utility claim, and production
  adoption require their own evidence. For example, the pause-class decoder
  still reads the original pause count.
- Search starts with a proposed target and a declared finite grammar.
  Unguided target invention, the historical candidate trace option and
  persistent cross-invocation endpoint reuse are outside this workflow.
  The sampled trace study found equal work with the selected natural order,
  and the unguided scheduling study completed two of 30 registered runs.
  Search artifacts retain scoped cell witnesses and complete selected replay
  cards. Pair negatives are available as evidence, without an automatic
  cross-request pruning policy.
- Two-axis folding has worst-case exponential time in the first axis.
  Memory depends on the live slices and the memoised union of projected
  tables. Measured fold cost set the frozen h2 and h8 maxima at 7 and 12.
  An unseen
  encoder key at a replay binding has no table entry and fails the encoder.
  Add a judged binding that declares the key to search for an entry.
- Slot search requires exactly one source answer per input and checks a
  conservative product budget. Its minimum is by size. Per-slot Pareto work
  and exact work prediction are available only for the single-hole-per-case
  form, where the work factors are independently measured. Listing every
  smallest tie and every selected Pareto tie can still be large even when
  counting the space takes few probe cards.
- The JSON exchange limit still applies to a result. Use compact witness
  modes, bounded requests or individually checked cards for a large
  candidate set. A full first-mode report, a large case report or a large
  candidate list may refuse by name. Problem-card and export endpoint
  capacities keep their separate bounds.
- These commands use the Python ZAL checker. The earlier Rust reference
  needs a separate conformance update for admissible domains, the machine
  header aliases and the revised receipts. [Family format and
  compatibility](SHIFT_FAMILIES.md)
