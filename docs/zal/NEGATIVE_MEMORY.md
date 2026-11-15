# Scoped negative memory

A loop workspace keeps `W.json.negatives.jsonl` beside its transcript. Each
`zal/negative/1` record carries the problem version, checker identity (Python
source closure and native binary digest), profile, declared domains, exact
candidate digest and source judge event. Records and subsequent statuses form
an append-only hash chain. The existing workspace byte and event allowances
also bound the journal. A modified line is refused. A resealed record that
changes its source judge reply is also refused. This is cooperative local
integrity, not authentication against the owner replacing both files.

Hard `counterexample` and `impossibility` records are derived from typed judge
replies. A missing native identity cannot yield a hard record. Unknown,
inconclusive, not-found, timeout and budget stops are `failure` records with
`budget_stop: true`. Old transcripts lacking a captured checker identity are
not retrospectively certified. A counterexample names its exact candidate;
it never excludes a family. An impossibility retains the native sketch's
complete-space explanation and is scoped to that submitted sketch.

Soft negatives can be proposed in a loop document with either surface:

```text
soft p1: {"attempted":"register-0 four-value abstraction","failure_reason":"needs law 499","scope":"this subject and representation","assumptions":["law 499 pending"],"reported_witness":null,"proposed_generalization":"","alternative_representation":"four-value register quotient","revisit_when":[{"kind":"law-accepted","match":{}}]};
```

The paired English form is `Soft negative p1: {SAME JSON}.`. The object uses
the eight shared Research Kernel / negative-memory field names. Keeping the
whole object in a bounded JSON slot avoids losing assumptions, a reported
witness, or the proposed generalization in the study's shorter prose form.
Those are proposals, not checked facts. The owner can also use `terminal.py
loop say 'soft ...;' --workspace W`. A model cannot submit a hard record.

Read with `terminal.py loop negatives --workspace W [--kind KIND] [--active]`
or MCP `zal_loop_negatives`. `--export nm` emits records for the owner's
`nm.py add` helper, preserving the eight shared fields and supplying that
helper's compatibility fields. Export never certifies a record.

Retrieval always reports `prune: false`. Soft negatives and failures never
prune. A matching hard negative still requires replay by a future NM2 adapter.
Changed problem versions are superseded with an appended status; changed
candidate scopes, checker identities, profiles and bounds are not applied.
This lane does not install a cross-session pruner.

The workspace transcript commits before its journal append. Before committing,
the shell checks the complete prospective journal against the allowances.
After an interrupted append, a missing tail is reconstructed from the committed
transcript for reading and appended on the next save. A partial JSON line is
refused for explicit recovery; it is never silently discarded. Writers use the
existing workspace advisory lock. Returned records are independent copies.
