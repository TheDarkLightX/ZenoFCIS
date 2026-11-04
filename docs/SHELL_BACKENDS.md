# Shell backend contract

The existing `zeno_fcis_shell::effects::handler::Terminal` trait is the storage
seam. Pure programs request owned `Operation` values and consume owned
`Response` values; they see no connection, transaction or SQL types. The shared
`zeno_fcis_authority::shell_backend` module reconstructs publications from their
original inputs and checks identity and subject. It also owns the canonical
store identity and publication export. SQLite re-exports these helpers for
compatibility. Ingress now depends on Authority and shell, with SQLite only in
its test dependencies.

An engine implements the existing snapshot, commit, history, pending, ACK and
reopen ports. Canonical state/root/chain, original replay keys, receipt identity
and delivery IDs must agree, regardless of engine timing and error strings.
`CommitMode::At` tests the current revision before committing. A stale CAS
refuses even for an old key; recovery uses the original inputs and unversioned
replay, or the pure commit program's audited-history recovery. Reusing a key
with changed input refuses. Wrong ACK IDs or hashes must not change storage.

`Refused` and `NotApplied` require unchanged durable observations. A lost reply
without rollback evidence is `Unknown`; it does not mean a commit failed.
Atomic commit must include state, receipt, replay row and the complete outbox.
Send reloads the approved pending record before transport. A successful local
send report does not establish receipt, authentication or external settlement.

`tests/backend_conformance.rs` in the SQLite crate exercises a `Terminal` using
an independent protocol model. It compares state, version, root, chain, history
keys and pending delivery identities/payloads after success and refusal, replay,
stale CAS, ACK and reopen. The current adapter is real SQLite. The maintained
`tools/check_shell_backend.py --out NEW_DIRECTORY --app GENERATED_APP` runner
also checks transaction interruption, process abort/restart, busy writes,
corruption refusals, forged sends, unknown send recovery, pure protocol tests,
source-planted binding/pending controls and a generated application journey.
Run it under the host heavy lock with an owned Cargo target. Its record binds
the normal path dependency sources and the executed commands. No elapsed-time
or simulation observation is upgraded to engine equivalence.

The extraction preserves immutable decision inputs and returns owned data.
No retained mutable scratch or transaction API enters the pure core. SQLite
transaction/lifecycle code and protected-owner persistence remain engine
specific. Initialization, migration and upgrades still require each engine's
own implementation and qualification; this change does not claim a portable
lifecycle API.

PostgreSQL is not implemented or tested. This offline environment has no
PostgreSQL server tools or cached driver. A future adapter must serialize its
version row before CAS and atomically persist the complete observation set,
classify ambiguous connection loss as Unknown, then pass this same observation
routine and real-engine concurrency, crash, corruption, restart, upgrade,
owner/factory and deployment checks. A fake terminal cannot discharge them.

The common observation routine runs with both ordinary and exclusive opens.
Exclusive recovery keeps the prior connection's external-change monitor while
opening and replaying history through a new connection. It does not perform a
second checkpoint-writing audit: that write would be observed as external by
the retained monitor. Conformance plants this redundant audit and requires the
reopen check to fail, while a separate test still refuses actual external
writes across recovery.
