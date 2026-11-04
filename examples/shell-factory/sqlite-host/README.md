# Generate the qualified SQLite shell

This selection supports scalar applications; collection shell selections refuse.
Place this `shell.json` and `effects.zal` alongside an application's
`project.zeno`, `v2/policy.json` and `ui.json`, then run the normal
`zeno-fcis new NEW_APP --contract CONTRACT --source SOURCE_TREE --app --scratch SCRATCH`.
The app factory checks the selection before preparing the app, emits
`src/generated_shell.rs` and `shell-manifest.json`, and routes both the server
and its journeys through that generated open function.

The description selects the existing SQLite terminal with exclusive opening,
host transport and host time. The initial catalog admits an empty layer list.
Unknown terminals, optional layers, configuration values, ports, footprints,
frames or laws refuse. This is wiring generation, not synthesis of storage
transactions from prose. A second terminal needs its own real implementation
and the common conformance evidence before it can enter the closed catalog.

The catalog pins normal path dependency sources, the native registry and
terminal digest, test sources and completed check log digests. Each law points
to executable checks, with host assumptions retained. Those finite checks are
not universal proofs. The generator checks full typed signatures as well as
source and evidence bindings; comparing law text alone never admits a handler.
The emitted Rust rechecks the compiled terminal and registry identities before
opening storage, then checks coverage of every requested port.

For maintainers, run `tools/check_shell_backend.py` under the host heavy lock
with an owned target and an already generated effect app. Register that exact
completed record with:

```
python3 -B tools/shell_factory.py qualify --record RUN/qualification.json
```

Rebuild the CLI after changing its pinned catalog or generation tools. Source
changes require affected conformance again. This record is locally inspectable
qualification evidence, not an attestation, release approval or publication
capability. The host still reviews transport, time, authentication and storage
premises. In particular, a supplied time adapter must keep ticks monotonic
within an epoch and jitter below its requested bound. Protocol checks do not
qualify an arbitrary host adapter. Initialization, migration and upgrades
remain SQLite-specific.

`tools/check_shell_wiring.py --cli CLI --contract EFFECT_CONTRACT --out NEW_RUN`
runs the emitted server journey, failed/unknown sends and restart, a real lost
commit reply through the generated terminal, and exact transcript replay.
It plants missing ACK coverage, widened footprints, missing evidence, stale
implementation source, an incorrect emitted runtime identity and a compiled
handler defect beneath the emitted wiring. Refused
selections leave no generated shell files. PostgreSQL, arbitrary new handlers,
optional policy/record layer selection and deployment qualification remain open.
