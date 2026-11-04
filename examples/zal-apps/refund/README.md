# Refund desk with explicit effects

This finite-fsm/2 example has 144 tuples: three control states, four values of
paid, two events, three amounts and two authorization values. Approval sends
an ordered payment instruction followed by an audit record. The audit payload
reads the original paid value even though approval changes it. Desk permission
is server context; the caller selects the event and amount.

```
python3 -B integrations/zal/run.py effect-app --source examples/zal-apps/refund/model.zal --binding examples/zal-apps/refund/binding.json --plan
python3 -B integrations/zal/run.py effect-app --source examples/zal-apps/refund/model.zal --binding examples/zal-apps/refund/binding.json --out NEW_CONTRACT
zeno-fcis new NEW_APP --contract NEW_CONTRACT --source SOURCE_TREE --app --scratch SCRATCH
```

The effect plan names destinations, payload labels/units, order, keys, guards,
concrete witnesses and state/event pairs that never send. It is bound to the
source and model revision and retained privately by the native scaffold.
It grants no acceptance or execution authority. The generated UI confirms the
actual preview, including deliveries. A changed preview invalidates consent;
the durable transport also compares the fresh server preview before dispatch.

The initial adapter accepts symbolic `effects 1`, constant ASCII destinations,
bounded integer payloads, accepting-rule sends and standalone constant send
count comparisons. Existing finite-fsm/2 input/domain/source bounds still
apply. Other payload types, controlled-English effect syntax, compound send
requirements, temporal requirements and profile 3 are refused. Schema IDs use
disjoint reserved ranges and must fit u16. Idempotency ordinals must fit the
policy/2 reader's nonnegative i128 JSON integer range. The ordinary compiler enforces its
own declared schema/program limits; the adapter never reduces a model domain.

Run `tools/check_effectful_zal_app.py --cli PATH --out NEW_DIRECTORY` with an
owned Cargo target and the host heavy lock. It checks the generated app,
reference/Authority agreement, original-key restart, failed/unknown delivery,
receiver deduplication and production emitter/confirmation controls. The file
receiver is a local test destination; receipt of an instruction does not show
that a payment settled. PostgreSQL, live TCP and browser layout are outside
this qualification.
