# App factory design

Source: `df9e6a9c5e22ac4719b6624e4eb114af74a207ea`, branch
`astra-28-app-factory-20261104`. Generated before implementation. Work is
offline, by one builder. `packet/RULES.md` governs resource use. The corrected
app-profile path is `integrations/zal/APP_PROFILE.md`, as the brief now says.
This document is copied unchanged into `repo/packet/DESIGN.md` for its required
commit; the parent packet directory is outside the repository.

## What the code generates

`crates/zeno-fcis-cli/src/app_factory.rs::scaffold` binds the selected source
tree and checks its Python factory and UI tool against compiled snapshots.
Collection-map contracts take a separate native collection scaffold route.
For scalar contracts, `tools/app_factory.py` reviews the actual contract,
builds a native UI oracle and Wasm runtime offline in a temporary site copy,
checks the interface, invokes the ordinary native scaffold, and compares its
copied project/policy/schema with the review subject. It emits a Rust core,
SQLite session, authenticated `app-server`, fixed context configuration,
embedded assets, a reconciled lock, a journey test and a digest manifest.
The generated core evaluates through library Authority; the UI preview and
manifest grant no publication authority.

`contract_files.rs::scaffold` selects scalar, numeric or collection application
templates. Its `tables/1` refusal concerns the separate owned-table policy,
not ordinary fixed tables expanded into scalar policy/2 contracts.
`site/factory/src/ui.rs::fixed_tables` already binds each fixed-table entry to
its actual scalar field, type, path and input index. Metadata/3 and
`site/public/zenoui/app-contract.js::fixedTables` check that grouping again.
The six-copy example has authored metadata in
`examples/contract-tables/library-limits`; the embedded site test-project has
only project and policy. The native capture test exists but requires an
external capture; the ordinary generated-app checker does not run this example.

The shell's `effects/{registry,program,driver,handler,record}.rs` separates
declared operations, pure commit/retry decisions, response admission, retained
handlers and replay. SQLite `effects/production.rs` implements the terminal;
Send reloads and compares the pending delivery before calling transport.
Generated app ingress and persistence still depend on SQLite. The
withdrawal-queue template additionally exposes opt-in effects and policies.

`integrations/zal/factory.py` lowers finite behavior to contract cases and
independently interpreted reference decisions. It emits empty outboxes.
`app_profile.py` adds explicit command/context roles, UI metadata and source
bindings; the native provenance gate admits finite-fsm/2. `effects.py` parses
`zal/effects/1` signatures and lowers the shell registry. Law text is named
and referenced, not executable handler semantics. Signatures alone therefore
cannot determine a correct new storage engine.

## F27-08: multi-entity and data-rich applications

The smallest first deliverable is the existing fixed-table library as a
complete generated application: six copy entities, three member identities,
two desks, and a state-dependent borrowing limit. Retain the full authored
domain of 589,824 tuples; six is this example's declared inventory, not a new
factory limit. Reuse scalar expansion, the normal Authority, table-list UI,
atomic snapshots, SQLite and original-key recovery. Add a maintained factory
qualification command, native capture checks, explicit expected states and
refusal reasons in its generated journey, and source-planted controls. Do not
invent another entity runtime for this case.

Checks: native descriptor and full-domain UI checks; generated core with
features off; generated HTTP/SQLite app with features on; borrow distinct
copies, reject a second borrower and an excess loan, return only the selected
copy, reject the visitor, retain other rows and the limit, reopen and replay
the exact request. Check the mounted table view against actual snapshots.
Plant incorrect native row coordinates and incorrect scoped writes on the
production path; require a named behavioral failure and restored baseline.

Prediction: the authored example builds through `new --contract --app`
without a special runtime. Every admitted table row identifies its original
state field. A changed coordinate is refused and a changed nonselected copy
cannot commit. The complete native finite report still says 589,824 inputs.

This advances the fixed-table qualification obligation; it does not close
F27-08. To meet the remaining dynamic portion, use the existing collection
runtime's keys and checked operations. Add one read-only page API with an
opaque cursor binding store identity, revision, query and last key. A cursor
from another snapshot refuses; a command binds its selected key and expected
revision. Bound page bytes and item count explicitly at the caller, with
refusal rather than truncation of semantics. Check page concatenation against
an independent sorted snapshot, insertion/deletion between pages, stale/foreign
cursors, key aliasing, restart and resource exhaustion. Prediction: pages at
one revision concatenate to exactly one audited read model, with no omitted
or repeated key. This is subsequent work, not a claim of this first build.

## F27-06: effectful ZAL and plan review

Use the finite-fsm/2 bridge in `docs/zal/APPLICATION_BRIDGE.md`: constant
destinations, typed finite payloads, ordered sends attached to accepting rules,
explicit idempotency ordinals, and step requirements over send counts. Keep
the interpreter's deliveries independent of policy emission. Lower to existing
channels, outboxes and delivery laws; reject unsupported expressions and sends
on rejects. The plan lists destination, order, payload, units and emitting
conditions, bound to the model and source. The UI confirms the actual preview's
deliveries and invalidates consent when that packet changes.

Checks: full-domain interpreter/Authority correspondence including every
delivery field; native provenance and generated UI; original-key recovery,
failed/unknown sends, restart before ACK and receiver deduplication. Plant
dropped/reordered sends, destination substitution, post-state payload reads,
wrong keys and hidden confirmation changes. Prediction: the proposed refund
example yields the same 144 decisions in both implementations, now with exact
ordered deliveries, and each planted semantic change fails. Any unsupported
profile must refuse before app emission. Existing format/type/domain bounds
remain explicit; a larger profile needs its own budget and qualification.

## F27-18: backend-independent shell and PostgreSQL

First extract the already-used storage observations from the SQLite adapter:
snapshot, checked commit/CAS/replay, audited history, pending records, ACK,
reopen and upgrade. Share canonical publication/receipt/delivery identities
and refusal classification, while retaining engine-specific transaction code.
Do not expose raw SQL transactions to the pure programs. A PostgreSQL handler
must atomically store state, receipt, replay and outbox; its commit row/version
lock must serialize writers before checking the expected revision. Report an
ambiguous connection loss as Unknown and recover with original inputs.

Checks: one independent observation model against both real engines, including
same-key conflicts, stale CAS, concurrent writers, interrupted commits and ACK,
history corruption, restart, upgrades and factory/owner integration. Supply a
local PostgreSQL server and cached driver before building this item; neither
server nor client was found on PATH at intake. Prediction: successful runs
have identical canonical observations and refused mutations have no durable
change; a lost committed reply recovers the same receipt exactly once per
replay key. Engine timing and error text need not match. No simulation result
can substitute for the real PostgreSQL tests or its deployment premises.

## Shell generation from ZAL effect descriptions

Generate wiring from a checked selection of qualified handler implementations,
not implementation bodies inferred from prose laws. Add a closed handler
catalog binding each implementation digest to covered ports, capabilities,
footprints, outcome frames and its conformance evidence. A shell description
selects a terminal, optional layers and explicit configuration. The generator
checks exact port coverage, allowed footprints, law obligations and ordering,
then emits the Rust wiring and a manifest. Unknown ports, missing evidence,
stale source identities or incompatible layers refuse. Another shell kind
becomes possible when its actual terminal (for example PostgreSQL) satisfies
that same contract.

Qualification must run the emitted wiring, not just the catalog: port schema
checks, independent law/model comparison, fault schedules, transcript replay,
durable restart and planted handler defects. New laws need executable
predicates or proof obligations and explicit environmental assumptions; text
equality is insufficient. Prediction: changing one admitted terminal source
invalidates its binding, and dropping an ACK port or widening a footprint
prevents generation. A signature with no qualified terminal emits no runnable
shell. This keeps one program/driver protocol and one catalog instead of a
second semantics language for arbitrary I/O.

## Build order and evidence boundary

1. F27-08 fixed-table application qualification, end to end. It exercises the
   current factory and has a small finite example and independent row laws.
2. F27-06 finite effect bridge and confirmed plans. It reuses the qualified
   application path and existing delivery machinery.
3. F27-18 shared storage contract and real PostgreSQL terminal, conditional on
   the required offline tools being present.
4. Shell wiring generation from qualified terminals; then dynamic F27-08
   snapshots/pages. Wiring has useful alternatives only after the terminal
   obligations are discharged; dynamic data needs a separate read model.

This run commits the design first, then builds item 1. Broader rows stay open
where their obligations remain. Every heavy run uses the shared lock and an
owned target below 8 GB. Preserve logs, remove that target at the end and
report freed bytes. No push, collaborators, network, release claim, general
proof or external exactly-once claim.
