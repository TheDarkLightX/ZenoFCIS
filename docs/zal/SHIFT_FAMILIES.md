# Parameterised machine shift cards

`integrations/zal/shift_family.py` prepares machine-template shifts and checks
explicit finite families with the existing [shift judge](FINITE_SHIFTS.md).
This is offline quality assurance of our own open-source tool. Checks confirm
correct behaviour on stated cases and refuse incorrect ones. The tool reports
**finite checked at C in {…}** only when every listed instance is Found. It
makes no claim for other parameter values, useful compression, optimality,
owner acceptance, deployment or production authority.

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
[profile-2 machine template](PARAMETER_TEMPLATES.md). Both symbolic and controlled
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
digest-pinned files. Neither source cards nor existing single-card tools change.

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
bindings refuse. Both endpoint instances are admitted for every binding before
any judge call. Freeze both files before checking: the result records their raw
SHA-256, paths, reasons and bindings, and refuses a changed input file during the
run. Held-out means a caller-declared set; the tool cannot authenticate whether a
person or model previously inspected it. A pilot must freeze larger held-out
values before choosing or tuning proposals.

```sh
python3 -B integrations/zal/shift_family.py check \
  integrations/zal/examples/shift-families/identity.json \
  --development integrations/zal/examples/shift-families/development.json \
  --held-out integrations/zal/examples/shift-families/held-out.json \
  --budget-work 391 --out checked-counter-family
```

There are no default value sets or work budget. The caller supplies a positive
verification allowance for **each instance**; a list of N values can consume
up to N times that verification allowance, with the existing judge's reporting
charges separate. Parsing, substitution and file preparation are outside that
verification meter. Transport uses the existing JSON byte allowance, including
the final newline; oversized family results refuse without truncation.

For each value, the tool runs the unchanged judge and keeps its full ordinary
`result.json` and `evidence.json` byte for byte in an indexed phase directory.
The family packet separates `development` and `held_out` and records verdicts,
obligations, checked parts, coverage/work, unresolved obligations and witnesses.
The judge's witnesses retain their original form. Family `refutations` pair each
one with `bindings`; `refuted_values` lists every Refuted binding even if the
selected witness mode withholds witnesses on incomplete verification.

All Found gives Found and the explicit finite scope. Any Refuted gives Refuted,
even with other Unknown values. Otherwise any Unknown gives Unknown, with its
bindings listed. An endpoint refused by the judge is an unresolved instance,
recorded as Unknown with its named refusal and unresolved obligations. Its
verification work is `null`: the existing exception interface supplies no
metered result. This is neither zero work nor a semantic refutation. Refusal
artifacts are retained, and the remaining values are still attempted.

`--witness-mode`, `--witness-seed` and `--witnesses` pass through unchanged.
An omitted mode remains `None`, letting the judge select its own default
(currently repair, K = 4). No witness mode is added. See
[the witness contract](../../integrations/zal/SHIFT_WITNESSES.md), including
incomplete enumeration and exchange fallback. Exit codes are 0 Found, 1 Refuted,
and 2 Unknown or input/output refusal.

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
  --budget-work 391 --out checked-counter-proposals
```

Each candidate retains its family result and adds target-kind growth and encoder
and decoder expression-node counts. A parameter counts as one term, like its
substituted constant; constant payload data are not expression nodes. An absent
decoder has size `null`. List Found means at least one listed family is Found at
every declared binding. Otherwise an unresolved family gives Unknown; all
Refuted gives Refuted. No candidate is selected or ranked by cost, origin or size.

The shipped counter controls use development C in {1, 2}, held-out C in {5, 6}.
The identity is a degenerate plumbing control. The two proposed decoder controls
are wrong only at 5 and only at 6. The judge must find each control at every other
listed value and refute it at its planted value, including the largest held-out
value. These finite cases establish no general extrapolation guarantee.

## Withdrawal lane admission boundary

The supplied [withdrawal pause template](../../integrations/zal/examples/templates/withdrawal-pause.zal)
has 60(C+1) configurations: two states, five balances, three reserve values, two
must-serve values, and C+1 pauses. Each configuration has 12 fresh inputs, so
there are 720(C+1) tuples. The existing profile admits at most 4,096
configurations, 16,384 tuples and 64 values in one integer range. The actual
parser maximum is therefore min(67, 21, 63) = **21**. C = 22 refuses on tuples;
C = 67 and 68 already refuse on the pause range. The configuration count alone
does not determine admission.

The existing shift table has a separate 4,096-row limit, so only C <= 4 can even
supply that whole-domain table. Those instances still have decision traps in
unreachable, invariant-invalid declared states. For example, waiting with
balance 0, reserved 1, pause 0, must_serve 0, and an unalarmed tick, runs `pay`
and underflows balance to -1. The machine's reachable-state checks can pass
while its whole-domain shift endpoint refuses. The family tool preserves that
refusal. A working withdrawal-family pilot needs an explicitly admitted source
interpretation and sufficient endpoint capacity. Silently dropping states,
changing the supplied template or increasing frozen checker limits would change
the statement being checked.
