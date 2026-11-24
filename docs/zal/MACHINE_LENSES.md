# Machine lenses

The machine profile extends the lens host beyond its legacy Mealy port layout.
Use a profile-1/2 .zal source; a source context retains its exact lines, path and
SHA-256. The tool regenerates its complete table through the existing SP2 table
generator. Proposed row tables are never accepted as source. Results are finite
checked on the declared domain. No theorem-kernel, cost or minimum-orbit claim.

Examples (supply an explicit --budget-work):

```
python3 -B integrations/zal/run.py lens check integrations/zal/examples/ladder_symmetry2.zal --lens automorphism-group --generators integrations/zal/examples/lenses/rivals.json --budget-work 1000000
python3 -B integrations/zal/run.py lens check integrations/zal/examples/order.zal --lens execution-tree --depth 3 --budget-work 1000000
```

apply constructs an unchecked candidate. check may construct and check directly,
or replay --application FILE. restore requires --application and an explicit
--budget-work and returns the reconstructed table. verify replays a saved receipt;
matching a Refuted/Unknown receipt does not turn it into a passing lens. JSON
contexts and abstraction-library entries still use the existing routes. MCP
zal_lens_model_source takes model_path; the existing apply/check/verify/restore
tools accept the resulting context. Native restore has optional budget_work in
the shared schema and requires it for this profile. Legacy Mealy defaults remain
unchanged, including refusal of explicit None; machine calls never inherit them.

Automorphism parameters optionally name generators as `{id, swap}` entries;
omitting the list uses the model's declared symmetries. Generator files have
schema zal/symmetry-generators/1 and generators only. Swap text is the existing
ZAL name/value/input swap body. The existing four obligations decide admission:
automorphism, claim invariance, player preservation and finite declaration bounds.
The existing MAX_GENERATORS and machine configuration/tuple profiles apply.
A separate union-find audit checks generated configuration orbits and transport
words; transported representative rows must reconstruct the entire source table.
The rivals example has 36 orbits over 54 configurations. An empty generator set
has one orbit per configuration and reduction=false; it is never a quotient-found
or minimum-orbit claim. Altered representative rows cannot be restored.

Execution parameters require depth D, bounded by the existing MAX_TRACE. Optional
claim_depth must be at most D. The tool unfolds every input prefix from genesis,
including rejects, and keeps explicit frontier continuation rows for restoration.
These retained rows are table data, not an extra unfolded tree level. Checking
uses the geometric path count, unique trace prefixes and interpreter replay;
restoration folds repeated configurations and retains the frontier rows to recover
the full table on every configuration reached within D. Dropping a branch cannot
pass merely because the constructor repeats its omission. Tree growth has a
closed-form work preflight; insufficient B is Unknown, never a claim about D+1.

A zal/machine-lens-candidates/1 manifest contains id/budget_work entries, each
with lens_id/parameters or an application. `lens check MODEL.zal --candidates
LIST --budget-work N` shares one meter across construction and checks, retains a
Found incumbent, names unresolved alternatives and every refuted exclusion, and
marks unreached candidates NotEvaluated. No list reports optimality or emptiness.
All source/table/view values are owned snapshots or frozen values. Preparation
handles are rechecked against their pinned source and cannot supply a verdict.

Raw source admission and decisions share the invocation's meter and SP2's
interpreter row iterator. There is no fixed raw configuration/tuple ceiling.
The public finite-table exchange keeps its relation-format case allowance;
that packaging allowance does not restrict these raw machine checkers.
