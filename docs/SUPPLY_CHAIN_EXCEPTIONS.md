# Supply-chain exceptions

Every entry in this file is narrow, version-specific, and release-blocking when its stated conditions stop being true. Exceptions do not authorize production deployment.

## RUSTSEC-2026-0173: `proc-macro-error2` is unmaintained

Status: retained informational exception for ZenoFCIS 2.8.0, reviewed again
on 2026-12-02 against the locked graph and current upstream metadata. Earlier
reviews: 1.0.0 (2026-09-12).

Exact dependency path in the 2.8.0 lockfile:

```text
proc-macro-error2 2.0.1
-> hax-lib-macros 0.3.7
-> hax-lib 0.3.7
-> libcrux-secrets 0.0.6
-> libcrux-traits 0.0.8
-> libcrux-sha2 0.0.8
-> zeno-fcis-codec 2.8.0
-> zeno-fcis-crypto 2.8.0
```

Disposition:

- the advisory is an unmaintained notice with no CVSS score, vulnerability, patched version, or unaffected version;
- on 2026-12-02 the removal trigger below is met upstream: `libcrux-sha2` 0.0.10 (2026-11-19) depends on
  `libcrux-traits` 0.0.10, `libcrux-secrets` 0.0.8 and `hax-lib` 0.4.x, and `hax-lib-macros` 0.4.x no longer depends
  on `proc-macro-error2`. The upgrade changes `Cargo.lock`, which is part of the evaluator's source closure, so it
  moves the evaluator digest. It is scheduled for the next evaluator refresh after 2.8.0, together with the
  `pin-project-lite` update below, and needs a review of the libcrux provider change and the SHA-256 parity tests;
- the dependency is supplied by the optional independently checked libcrux SHA-256 provider;
- ZenoFCIS never exposes or invokes `proc-macro-error2` as protocol behavior;
- fixed-vector and cross-provider SHA-256 parity tests remain mandatory;
- `cargo audit` ignores exactly `RUSTSEC-2026-0173` and continues to deny every other warning.

Removal trigger: a reviewed libcrux SHA-2 release removes the dependency or the advisory gains a security impact. The exception must then be removed or reconsidered before release.

Review owner: ZenoFCIS release maintainer.

Next review: before every release, and at the next evaluator refresh, where the upgrade above removes this
exception.

## `pin-project-lite` 0.2.17 is yanked

Status: exception for ZenoFCIS 2.8.0, approved by the owner on 2026-12-02.

On 2026-12-02 upstream yanked `pin-project-lite` 0.2.12 through 0.2.18 and published 0.2.19. Its parser had
accepted syntax that `pin-project` rejects: `project_replace` together with `PinnedDrop`, which can break the drop
guarantee, a handwritten `Drop` when `PinnedDrop` is disabled by `cfg`, `PinnedDrop` for a different type, and
unsupported trait names in `#[project(!Unpin)]`. No RustSec advisory was published with the yank.

Exact dependency paths in the 2.8.0 lockfile, normal and build edges, on x86_64-unknown-linux-gnu,
aarch64-apple-darwin and wasm32-unknown-unknown:

```text
pin-project-lite 0.2.17
-> tokio 1.53.3, hyper 1.12.0, hyper-util 0.1.21, http-body-util 0.1.5
-> zeno-fcis-ingress 2.8.0
```

With dev-dependency edges on wasm32-unknown-unknown it also enters test builds through `futures-util` 0.3.33,
`js-sys`, `sqlite-wasm-rs` 0.5.5 and `rusqlite` 0.41.1.

Disposition:

- no release executable contains it; `zeno-fcis-ingress` is a library;
- `cargo test --locked -p zeno-fcis-ingress --all-targets` builds and passes with 0.2.19 (34 passed, 2 ignored on
  2026-12-02), so no use in the locked graph is one of the forms that 0.2.19 rejects;
- a downstream build that resolves its own lockfile does not select a yanked version;
- the update changes `Cargo.lock`, which is part of the evaluator's source closure, so it moves the evaluator digest.
  It is scheduled for the next evaluator refresh after 2.8.0, together with the `libcrux-sha2` upgrade above;
- `deny.toml` sets `yanked = "deny"` and excepts exactly `pin-project-lite@0.2.17`; any other yanked crate, or a
  different version of this one, fails `cargo deny check`. `cargo audit` runs with `--no-yanked`, because it cannot
  except one crate, and continues to deny every other warning.

Removal trigger: the next `Cargo.lock` change, or a RustSec advisory against the version. The exception must then be
removed before release.

Review owner: ZenoFCIS release maintainer.

Next review: before every release.
