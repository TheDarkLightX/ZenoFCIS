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
prune. A matching hard negative requires the scoped native replay described below.
Changed problem versions are superseded with an appended status; changed
candidate scopes, checker identities, profiles and bounds are not applied.
Only the scoped precheck described below may prune across sessions.

The workspace transcript commits before its journal append. Before committing,
the shell checks the complete prospective journal against the allowances.
After an interrupted append, a missing tail is reconstructed from the committed
transcript for reading and appended on the next save. A partial JSON line is
refused for explicit recovery; it is never silently discarded. Writers use the
existing workspace advisory lock. Returned records are independent copies.

## Re-open events and retries

An owner answer emits `law-accepted` after it is recorded. A checked lens emits
`lens-checked`; the profile-2 CLI check emits `symmetry-accepted` after all
symmetry obligations pass. To associate these separate tools with one loop,
set `ZAL_LOOP_WORKSPACE` to its path. The event includes the checked source and
receipt identities. Repeating the same checked-tool event is idempotent.

The journal also compares its last environment snapshot with the current
problem, checker/profile/bounds, and registered tool/lens names. Changes emit
`model-edited`, `profile-extended`, or `facility-added`. Reads expose any pending
reconciliation without changing files; the next mutating operation persists it.
A new version of the same model can recall its old soft idea; a different
subject or an unmatched event detail cannot do so.

`terminal.py loop reopen --workspace W --event KIND --detail '{"law":499}'`
can explicitly notify the loop. This is recall only: the notification does not
accept law 499 or change a contract. MCP `zal_loop_reopened` is read-only.

An active soft record with a matching trigger gets an appended `reopened`
status and appears in the packet. Resubmit its idea using the same candidate
ID. A positive judge reply appends `resolved`; a refutation appends `active`
with the new blocking reason. Unknown or a budget stop leaves it reopened and
records the retry. A native checked duplicate counts as a successful retry
only when its equivalence verdict and receipt replay both match. None of these
statuses accepts a requirement or prunes a candidate.


## Scoped replay and cross-session transport (lane A2)

`terminal.py loop init --contract DIR --workspace W --import-negatives OLD_W`
imports an ordinary, source-pinned earlier workspace. Retrieval itself prunes
nothing. Each program attempt checks exact subject version, original bytes,
checker identities, native checked-i128 profile, declared domains and candidate
scope. Only an identical submitted AST can reuse a counterexample; only an exact
sketch can reuse its complete-space impossibility certificate. One counterexample
never rejects a family. Changed context, soft advice, measurements, budget stops,
missing provenance and inconclusive replays never prune.

The Python tree has no independent native witness verifier. It opens a fresh
pinned native session and reruns the exact candidate or sketch, then checks the
reported witness or complete-space certificate against the saved record. This
costs one native attempt; no saving in search work is claimed. Refused or changed
replays fall through to normal judging. The audit lists `pruned_by_hard`,
`not_applied`, fresh replay details and `budget_stops_never_prune: true`. Reuse
never replaces the incumbent with a fresh-session incumbent. Invariant/rule
reading reuse also requires the current scope and a fresh native verdict.

`terminal.py loop negatives --workspace W --export kb --out NEW_DIR` writes
`layer.json` and its SHA-256-bound `state.json` in the native 2.7 KB Layer format.
`ZENO_FCIS_KB=NEW_DIR/layer.json zeno-fcis kb facts --subject SHA` can load it.
Hard artifacts carry the eight shared skill fields and native provenance as
pending outputs. Certified facts and KB candidates remain empty: the release
certifier has no ZAL adapter, and serialization cannot grant pruning authority.
This lane adds the ZAL exporter, not the out-of-scope native `kb certify` adapters.
All transport artifacts require replay; tool-identity changes leave them pending.
No soft or budget-stopped record is exported as a hard artifact. Source imports
are one hop and checked against their original workspace and journal on reuse.

The scope is finite checked on the declared domain. N1 through N4, exact-scope
and family controls, inconclusive replay, incumbent retention, import provenance
and native descriptor loading are checked offline against the pinned 2.7 binary.
