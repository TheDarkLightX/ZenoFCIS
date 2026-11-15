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
