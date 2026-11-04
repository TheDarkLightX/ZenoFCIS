# Release-independent evaluator identity (2.8 design)

Status: inactive candidate tooling, based on the design/prototype at
`e2b870f4`. Nothing activates this encoding, and no evaluator,
identity encoding, closure pin or fixture changes with this document. It
answers gap row F27-31 in the [2.7 gap register](FACTORY_GAPS_27.md). The
prototype `tools/evaluator_identity_v2_prototype.py` computes, for any git
revision, the current evaluator digest and the digest this design proposes;
no build, gate, store or receipt reads it. This is a design with
measurements, not a proof: the soundness argument below rests on a source
scan and on stated toolchain behaviour, and the switch itself needs
maintainer approval and requalification.

## The problem

Every V2 contract identity ends with the 32-byte evaluator digest:
`identity_bytes(descriptor, evaluator)` frames the word `ZID2`, version 1,
the complete original contract and the digest
(`crates/zeno-fcis-synthesis/src/finite/execution_v2/authority/framing.rs:16`),
and `bind` passes the generated constant `EVALUATOR`
(`crates/zeno-fcis-synthesis/src/finite/execution_v2/authority/bound.rs:90`).
Transform receipts record the same digest as `checker.evaluator_identity`
(`crates/zeno-fcis-cli/src/transform.rs:441`).

The digest is SHA-256 over framed rows, one per path in
`verification/verus/authority_v2_sources.json` (267 paths) and one per build
pin (3 pins). The closure includes `Cargo.toml`, `Cargo.lock` and six crate
manifests, and at 2.7.0 those files carry the release version in 52 places.
A version bump therefore changes every identity and receipt although no
evaluator source changed. A 2.7.0 build refuses a 2.6.0 store of the same
contract with `OtherRelease`, and 2.6.0 adoptions need
`zeno-fcis contract refresh-receipts DIR` (row F27-23).

The 2.7.0-rc.1 to 2.7.0 bump (`777208e1` to `ebc5bbae`) shows the cost.
The route column says how each refresh depends on the version:

| Commit | What moved | Route | After a version-only bump with this design |
| --- | --- | --- | --- |
| `448792c7` | version strings in 66 files | the bump itself | still moves |
| `4b0f82e2` | generated `EVALUATOR` constant | evaluator digest | unchanged |
| `83c55b3f` | 10 CLI files: transform-check/5 known answers, the adopted 2.5 fixture, loop-resume digests | evaluator digest | unchanged |
| `d7564353` | checked-composition program pins and the scalar refinement source manifest (24 files) | evaluator digest; direct manifest bytes | composition pins unchanged; the refinement manifest's entries for the manifests still move |
| `4bf92a86` | 12 manifest pins in the arithmetic proof profiles | direct manifest bytes | still moves |
| `204e22e5` | 4 manifest pins of the arithmetic hand-off | direct manifest bytes | still moves |
| `82e5fcc7` | core family certificates and coupled-application references | evaluator digest (instance identities); CLI executable hash; runtime source inventory | instance identities unchanged; certificates still move with the executable hash and inventory |
| `f464bad8` | security hotspot inventory | direct bytes | still moves |
| `9abc3ab2` | `EVALUATOR` body in 13 Verus profiles | evaluator digest | unchanged |
| `ebc5bbae` | 3 compiler-ID fingerprints | evaluator digest | unchanged |

## Goals and non-goals

Goals:

1. A change confined to the internal release-version strings of the closure
   leaves the evaluator digest unchanged.
2. Every other change keeps changing it: any other byte of a closure file,
   membership, or a pin.
3. Each omission is sound. The generator checks its preconditions and the
   absence of code that can observe the version, and refuses otherwise.
4. Stores and receipts made by an earlier release with the same normalized
   closure are recognised only through a recorded relation that the generator
   recomputes from git, never through a digest supplied at run time.
5. Any manifest form outside the rule is refused, not guessed.

Non-goals:

- Ignoring comments, formatting, documentation or off-by-default feature
  lines. 2.6.0 and 2.7.0 remain different evaluators under this design.
- Reproducible binaries across releases. The version still reaches the
  compiler's crate metadata, so compiled code differs; the digest names the
  source closure and pins, as it does today.
- Removing the direct byte pins of `Cargo.toml`, `Cargo.lock` or crate
  manifests that other gates keep (see the table above).
- Changing the identity framing, the closure membership, the Verus models or
  the 2.6.0 decision of row F27-23.

## How the digest is computed and consumed today

- Membership. `tools/check_authority_v2.py:38` pins the SHA-256 of the
  manifest file itself (`APPROVED_SOURCE_CLOSURE_SHA256`), and
  `source_manifest` refuses any other manifest (`tools/check_authority_v2.py:65`).
  The Rust test pins the same membership independently
  (`crates/zeno-fcis-synthesis/tests/v2_evaluator_identity.rs:41`).
  `_include_source_extension` is the only path that rewrites both guards
  (`tools/check_authority_v2.py:123`).
- Encoding. `tools/evaluator_identity.py:16` fixes the prefix
  `ZENO-FCIS-EVALUATOR`, NUL and version word 1; `manifest` checks the schema,
  paths and pins (`tools/evaluator_identity.py:31`); `encode` frames the row
  count and each sorted row as path length, path and SHA-256 of the payload
  (`tools/evaluator_identity.py:52`); `digest` hashes the encoding
  (`tools/evaluator_identity.py:65`); `render` writes the constant
  (`tools/evaluator_identity.py:71`). The generated file is excluded from its
  own closure (`tools/evaluator_identity.py:14`).
- Producer and checker. `--generate-sources` writes
  `crates/zeno-fcis-synthesis/src/finite/execution_v2/authority/evaluator.rs`
  (`tools/check_authority_v2.py:70`); `--check-sources` refuses when the
  compiled constant differs from a fresh render
  (`tools/check_authority_v2.py:163`, called at line 483). The Rust test
  recomputes the digest with RustCrypto and compares it with `EVALUATOR`
  (`crates/zeno-fcis-synthesis/tests/v2_evaluator_identity.rs:75`).
- Consumers. Besides identities and receipts, the constant enters the raw
  runtime's evaluator hash (`crates/zeno-fcis-synthesis/src/finite_runtime.rs:186`),
  the finite checker identity (`crates/zeno-fcis-synthesis/src/finite/mod.rs:816`),
  table authorities (`crates/zeno-fcis-synthesis/src/finite/execution_v2/tables/authority.rs:164`),
  oracle reads and lifecycle schemas
  (`crates/zeno-fcis-synthesis/src/finite/execution_v2/oracle/read.rs:52`,
  `crates/zeno-fcis-synthesis/src/finite/execution_v2/oracle/lifecycle_schema.rs:182`),
  loop pipelines (`crates/zeno-fcis-cli/src/loop_pipeline.rs:334`) and
  postcondition reviews (`crates/zeno-fcis-cli/src/contract/review/postconditions.rs:71`).
  All of them follow `EVALUATOR`, so none needs its own change.
- Refusal. `other_release` diagnoses a retained identity that equals a
  lineage member's except the trailing 32 bytes
  (`crates/zeno-fcis-shell-sqlite/src/v2.rs:1362`); `Segments::load` turns
  that case into `Error::OtherRelease` (`crates/zeno-fcis-shell-sqlite/src/v2.rs:1401`)
  with the message at line 2891, and nothing is written. The 2.4.0 precedent,
  `released_identity_lookup` (`crates/zeno-fcis-shell-sqlite/src/v2.rs:1350`),
  maps an identity under the one released evaluator
  (`crates/zeno-fcis-synthesis/src/finite/execution_v2/historical.rs:33`) to
  a lineage position only; historical authorization still needs the retained
  checked context.
- Receipts. A replay that differs only in `checker` names
  `contract refresh-receipts` (`crates/zeno-fcis-cli/src/contract.rs:1640`);
  `refresh_receipts` checks every pair again and lets only the checker
  identity change (`crates/zeno-fcis-cli/src/contract.rs:612`), then
  rewrites each adoption's `receipt_sha256` in the rules
  (`crates/zeno-fcis-cli/src/contract.rs:644`) and generates the lineage from
  the new receipts. The command writes the receipts, the lineage and the
  rules file (`crates/zeno-fcis-cli/src/contract_adopt.rs:262`).

## Which closure bytes are release versions

At `ebc5bbae` the release version `2.7.0` occurs in exactly these places of
the closure, and nowhere in its 256 Rust sources, its other files or its pins:

| File | Field | Count |
| --- | --- | --- |
| `Cargo.toml` | `[workspace.package] version` | 1 |
| `crates/zeno-fcis-codec/Cargo.toml` | `version = "=2.7.0"` of the internal path dependency | 1 |
| `crates/zeno-fcis-collections/Cargo.toml` | the same, two dependencies | 2 |
| `crates/zeno-fcis-crypto/Cargo.toml` | the same, one dependency | 1 |
| `crates/zeno-fcis-synthesis/Cargo.toml` | the same, four dependencies | 4 |
| `crates/zeno-fcis-core/Cargo.toml`, `crates/zeno-fcis-value/Cargo.toml` | none (`version.workspace = true` only) | 0 |
| `Cargo.lock` | `version` of each `[[package]]` without `source` | 43 |

`Cargo.lock` lists all 43 workspace members, not only the closure crates, so
its rows change on every bump. The excluded path package
`zenofcis-zusd-v1` has its own version `0.1.0` and is not a release-version
string. Registry packages keep their versions and checksums.

The closure's sources compile in seven crates, not six. The six above have
their manifests in the closure. The seventh, `crates/zeno-fcis-contract`,
contributes only `src/internals/graph.rs`, `model.rs` and `policy.rs`, which
compile inside it through `pub mod internals`
(`crates/zeno-fcis-contract/src/lib.rs:39`). Its manifest is outside the
closure and carries five more `=2.7.0` requirements, on the path packages
codec, compose, crypto, spec and synthesis; compose and spec are outside the
closure as well. Neither version hashes those manifest bytes, and the
lockfile rows of the contract, compose and spec packages are among the 43
that version 2 normalizes.

The version can reach the evaluator's compilation by three routes. Each is
closed as follows. The scan counts and the build-script check hold at all
three measured revisions; the macro survey and the scans of the rest of the
seven crates and of `zeno-fcis-spec` were made at `ebc5bbae`.

1. Compile-time variables (`CARGO_PKG_VERSION`, `_MAJOR`, `_MINOR`, `_PATCH`,
   `_PRE`). No closure file contains `CARGO_PKG_` or `option_env!`. The only
   `env!` reads `CARGO_MANIFEST_DIR` inside the test module
   `#[cfg(all(test, not(miri)))] mod semantic_source_tests`
   (`crates/zeno-fcis-synthesis/src/finite/mod.rs:1161`). The manifest
   directory is a build path, and a build path can contain the release
   version (a source archive that unpacks to a versioned directory, for
   example). This read is harmless because the module is compiled only for
   that crate's own tests, which locate the source files they compare; no
   library or binary that computes an identity contains it. Every include is
   a string literal naming a `.rs` file (166 `include_bytes!`, 2
   `include_str!`, 2 Verus-only `include!`), so no manifest is included. All
   of these calls use round brackets; no closure file renames or imports
   `env!`, `option_env!` or an include macro. None of the seven crates has a
   `build.rs` or a `build` or `links` key. The closure defines no
   `macro_rules!` and invokes only `core`, `alloc` and `std` macros and
   Verus macros under `cfg(verus_keep_ghost)`, so no macro from another
   crate expands into an `env!` here. In the rest of the six crates' sources,
   `env!` appears only in `#[cfg(test)]` modules (`CARGO_MANIFEST_DIR`).

   In the contract crate, the three closure files use the crate's
   `ContractError` (`src/contract_error.rs`), the modules `declarations`,
   `delivery`, `expr`, `genesis`, `quantity` and `rules` of `src/internals`,
   which are outside the closure, and types and functions of
   `zeno-fcis-spec`. No file under `src/internals` refers to code of the
   crate outside `src/internals` except `ContractError`. At `ebc5bbae` no
   file under `src/internals`, and not `src/contract_error.rs`, contains
   `CARGO_PKG_`, `option_env!`, `env!`, `TypeId`, `type_name`, `core::any`,
   `std::any` or `macro_rules!`; the only include text there is inside a
   string literal that `tables.rs` emits as generated source
   (`crates/zeno-fcis-contract/src/internals/tables.rs:624`). The spec crate's
   sources contain none of those names. Its `source_digest`
   hashes its own `Cargo.toml` (`crates/zeno-fcis-spec/src/source.rs:22`,
   `:95`) and so observes the version, but nothing under `src/internals`
   names `source_digest` or `SOURCE_FILES`. The contract crate reads
   `CARGO_PKG_VERSION` at
   `crates/zeno-fcis-contract/src/checked_composition.rs:347` and
   `crates/zeno-fcis-contract/src/checked_composition/obligations.rs:361`,
   for checked-composition records, off the evaluator path: nothing under
   `src/internals` names `checked_composition`.
2. Crate metadata. Cargo hashes the package version into the crate metadata,
   which reaches symbol names and the crate's stable identifier, and with it
   `TypeId` values. No closure file names `TypeId`, `type_name`, `core::any`
   or `std::any` (the many `type_id` matches are fields and methods of
   canonical values that return a schema type number), and no closure code
   reads symbol names. Compiled binaries of two releases still differ.
3. Lockfile agreement. `cargo --locked` refuses a lockfile that disagrees
   with the manifests. The normalization keeps this as a precondition: every
   closure crate must be recorded once, as a path package at the workspace
   version, and every internal requirement must be exactly `=VERSION`.

Outside the closure files, the CLI and the rest of `crates/zeno-fcis-contract`
read `CARGO_PKG_VERSION` for reports, generated application manifests,
checked-composition records and tool records. Those values are not part of a
contract identity or of a transform receipt's `checker` field, and this
design does not change them.

## Normalization

Version 2 of the evaluator identity uses the version 1 framing with version
word 2 (`ZENO-FCIS-EVALUATOR`, NUL, `00000002`), so the two encodings never
frame the same bytes. Each row is the path and the SHA-256 of its normalized
payload; pins are unchanged. Normalization rewrites only these fields,
replacing the release version `R` by the placeholder `@release`:

- `Cargo.toml`: the `version` line of `[workspace.package]`.
- Each closure crate manifest (`crates/*/Cargo.toml` in the closure): the
  `version` requirement `=R` of each dependency that has a `path`, in
  `[dependencies]`, `[dev-dependencies]`, `[build-dependencies]` and their
  `target` forms. The text becomes `=@release`.
- `Cargo.lock`: the `version` of each `[[package]]` that has no `source` and
  records `R`.

All other bytes are hashed as committed, including comments (a comment line
that names a path dependency at `=R` keeps its `R`), features,
edition and `rust-version`, registry requirements, registry versions equal to
`R`, dependency lists, `.cargo/config.toml`, `rust-toolchain.toml`, Rust
sources and pins.

Preconditions, each refused by name when it fails:

- every normalized file is UTF-8 TOML, and `R` is a semantic version without
  build metadata;
- the placeholder occurs in no normalized file before normalization;
- every closure crate inherits `version.workspace = true`, has no `build` or
  `links` key, and no dependency uses `workspace = true`;
- every internal path requirement is exactly `=R`;
- `Cargo.lock` is version 3 or 4, holds only packages, and records each
  closure crate exactly once, as a path package at `R`;
- after the line rewrite, each file parses to exactly the original's parsed
  form with only the fields above replaced. A multi-line dependency table or
  any other form the line rules do not rewrite fails this check;
- no closure source matches the observer scan: `CARGO_PKG_*`; any call of
  `env!`, `option_env!`, `include!`, `include_str!` or `include_bytes!`,
  whatever its delimiter (round, square or curly brackets) and whatever the
  spacing around `!`, except an include of a `.rs` literal and
  `env!("CARGO_MANIFEST_DIR")` inside an inline `#[cfg(test)]` or
  `#[cfg(all(test, ...))]` module (from its `mod NAME {` line at column 0 to
  the next line at column 0, which must be `}`, the layout rustfmt gives a
  module body); a path or rename that could call one of those macros under
  another name (`core::include_str` or `std::env` not followed by `!` or
  `::`, or `include_str as`, `env as` and the like); `macro_rules!`, whose
  `$name!` fragments could call one; `TypeId`, `type_name`, `core::any` or
  `std::any`;
- no crate directory that holds a closure path has a `build.rs` (for
  `crates/zeno-fcis-contract/src/internals/graph.rs` that directory is
  `crates/zeno-fcis-contract`), and the manifest of such a crate, when it is
  outside the closure, has no `build` or `links` key.

Why each omission is sound. The workspace version and the lockfile versions
of path packages reach the closure files only by the three routes above,
each closed. The six crates whose manifests are in the closure depend only on
each other and on registry packages, and every dependency list stays hashed.
The three contract files also compile inside `zeno-fcis-contract`, whose
lockfile row and those of its path dependencies `zeno-fcis-compose` and
`zeno-fcis-spec` are normalized. That is sound only because the code those
files use has no version read, which the survey under route 1 records at
`ebc5bbae` (the spec crate's `source_digest` reads its manifest, and nothing
those files use names it); the observer scan does not cover that code (see
Risks). A path dependency's `=R` requirement is only compared with the path
package's version; the path selects the source.

Exactness. The placeholder occurs nowhere before normalization, so the
original is recovered from the normalized bytes by writing `R` back at each
placeholder. Two closures with the same version 2 digest are therefore, up to
a SHA-256 collision, byte-identical except where each holds its own release
version, consistently.

## Predecessor-digest relation

The relation records the earlier digests of an unchanged evaluator. It is a
proposed reviewed file, `verification/verus/evaluator_predecessors.json`
(schema `zeno-fcis/evaluator-predecessors/1`), with one row per earlier
release: the release, its commit and its version 1 digest. The generator
reads each commit with `git show`, recomputes both digests, and refuses
unless the recomputed version 1 digest equals the row's and the version 2
digest equals the current closure's. It then renders a library-owned
constant `PREDECESSORS` beside `EVALUATOR`. Run-time code would never accept
a digest from a caller.

The relation exists for the transition from version 1. After the switch, a
version-only release yields the same identity directly, so the file stops
growing. When the evaluator changes, recomputation refuses every row, so the
rows are removed, and earlier stores get `OtherRelease` as today, correctly.

Measured at `ebc5bbae` (`relation ebc5bbae 777208e1 v2.6.0`): 2.7.0-rc.1
(`777208e1`, version 1 digest `52f38519…2149`) is a predecessor; 2.6.0 is not,
because four normalized rows differ (see Measurement). A 2.8 build whose
closure differs from 2.7.0 only in versions would list 2.7.0 (`8ec86c10…54c8`)
and, if its stores exist, 2.7.0-rc.1.

## Migrating stores and receipts

Stores. Add a lookup beside `released_identity_lookup`: a retained identity
whose prefix equals a lineage member's and whose trailing digest is in
`PREDECESSORS` maps to that member's position. Nothing is relabelled. A
library constructor binds an Authority whose identity is the descriptor
framed with one `PREDECESSORS` entry, so `state`, `--audit` and replay
recompute the retained subjects with the retained identity. Whether such a
store may also take new commits under its retained identity, or must first be
upgraded, is a maintainer decision; this design recommends allowing commits,
because the predecessor's source closure and pins equal the current ones
except for release-version strings. Every other
trailing digest keeps `OtherRelease`, and every other mismatch keeps
`Identity`. 2.6.0 stores stay refused.

New stores use the version 2 identity, and later version-only releases open
them with no lookup.

Receipts. At the switch, `checker.evaluator_identity` moves from the version
1 digest to the version 2 digest once. Adopted contracts run
`zeno-fcis contract refresh-receipts DIR` once. It checks every pair again,
writes receipts that differ only in `checker`, rewrites each adoption's
`receipt_sha256` in the rules file, and regenerates the lineage from the new
receipts, so the switch changes the rules file of every adopted contract
directory. The replay message already names the command. After the
switch, version-only releases leave receipts byte-identical. Accepting a
predecessor digest during replay is possible but not recommended: a receipt
states a recomputation, and a one-time refresh keeps that statement exact.

Derived identities (finite checker, raw runtime, oracle schemas,
composition pins, core instance identities) follow `EVALUATOR` and need no
migration code; their fixtures are regenerated at the switch.

## Measurement

Commands, run on this repository with the prototype:

```text
python3 tools/evaluator_identity_v2_prototype.py digest v2.6.0 777208e1 ebc5bbae
python3 tools/evaluator_identity_v2_prototype.py compare v2.6.0 777208e1
python3 tools/evaluator_identity_v2_prototype.py compare 777208e1 ebc5bbae
```

| Revision | Release | Version 1 digest | Version 2 digest |
| --- | --- | --- | --- |
| `v2.6.0` (`7d175c47`) | 2.6.0 | `f213221ee84c4b996860ef4ae73f93d94c296a85d8267ca551b56e5d7f2344e1` | `12e4cf00205613546a35dd9b70414c759d29436ae2f91afa01f4086d8eca3143` |
| `777208e1` | 2.7.0-rc.1 | `52f385199c1c91363c0f744a2ef218ddf9e762590646df5c78664743dc312149` | `cbdcadb3f350ab22c47b0745a44f104adcc797f12917b9a5e10b122480645af6` |
| `ebc5bbae` | 2.7.0 | `8ec86c10e09224376f326840b53485a51575faa1fc8e0008004ec474b7d654c8` | `cbdcadb3f350ab22c47b0745a44f104adcc797f12917b9a5e10b122480645af6` |

At each revision the prototype's version 1 digest equals the compiled
`EVALUATOR` constant of that revision, so the prototype reproduces the
current encoding. The manifest is byte-identical at the three revisions; the
normalization replaced 52 fields at each (1 + 8 + 43).

`777208e1` to `ebc5bbae`: version 1 rows differ in `Cargo.lock`, `Cargo.toml`
and the codec, collections, crypto and synthesis manifests; after
normalization no row differs, and the version 2 digests are equal.

`v2.6.0` to `777208e1`: after normalization `Cargo.lock`, `Cargo.toml` and the
collections, crypto and synthesis manifests are equal, so their differences
were versions only. Four rows still differ:

- `crates/zeno-fcis-codec/Cargo.toml` adds
  `value-profile-2 = ["zeno-fcis-value/value-profile-2"]`;
- `crates/zeno-fcis-value/Cargo.toml` adds a comment line and
  `value-profile-2 = []`;
- `crates/zeno-fcis-codec/src/lib.rs` adds a documented
  `#[cfg(feature = "value-profile-2")] pub mod profile2;` and changes the
  documentation of `CanonicalEncode` from "the four closed library
  value/envelope types" to "the closed library value/envelope types";
- `crates/zeno-fcis-value/src/lib.rs` adds a documented
  `#[cfg(feature = "value-profile-2")] pub mod profile2;`.

The feature is off by default, but those are source bytes, and version 2
omits only release versions, so 2.6.0 and 2.7 keep different version 2
digests. The documentation change is not a feature line; any byte counts.

A planted version-only bump of the current closure (the 52 fields set to
`9.9.9` by plain text replacement, registry packages untouched) changes the
version 1 digest and keeps the version 2 digest; the prototype's tests
recompute this on every run.

## Requalification at the switch

Switching changes the value of `EVALUATOR` once, from the version 1 to the
version 2 encoding. That has the blast radius of a version bump, plus the
reviewed code:

- `tools/evaluator_identity.py` (version 2 encoding and normalization) and
  `tools/check_authority_v2.py` (generation, the observer scan, the
  predecessor record). Recording the encoding version in the manifest would
  change the membership pin and the Rust guard as well.
- `crates/zeno-fcis-synthesis/tests/v2_evaluator_identity.rs`: an
  independent Rust recomputation of the version 2 digest, with the same line
  rules and no new dependency, and a version 2 fixed vector beside
  `verification/verus/evaluator_encoding_vector.txt`.
- The generated constant and `PREDECESSORS`; the shell's predecessor lookup
  and the predecessor-bound Authority constructor, with their Verus
  specifications.
- Proof gates: the gate snapshots at `ebc5bbae` show 19 gates binding
  `crates/zeno-fcis-synthesis/src/finite/execution_v2/authority/evaluator.rs`,
  which holds the `EVALUATOR` constant: account-data, arithmetic-pilot,
  authority, canonical-bytes, catalog, checked-assembly, checker, composition,
  decision, envelope-frame, finite-execution, guarded-laws, laws,
  metered-execution, original-output, protected-input, publication,
  scalar-query and schema-binding. All of them except arithmetic-pilot also
  bind `verification/verus/authority_v2_sources.json`. Three gates
  (quantity-arithmetic, signed-arithmetic, u128) publish no snapshot and are
  rerun. The switch also moves the `EVALUATOR` body entries of the 13 Verus
  profiles and the 3 compiler-ID fingerprints refreshed in `9abc3ab2` and
  `ebc5bbae`, and the authority gate's bound sources include both tools above.
- Fixtures: the transform-check/5 known answers, the adopted 2.5 fixture and
  the loop-resume digests (`83c55b3f`), the checked-composition pins
  (`d7564353`), the core family certificates and coupled-application
  references (`82e5fcc7`), and new retained stores made by the 2.7.0 release
  for the predecessor lookup, exported like the 2.6.0 inputs of
  `tools/check_contract_upgrade_26.py`.

Recommendation: make the switch in the same assembly as the 2.8.0-rc.1
version bump. The bump forces the same refreshes, so the switch then adds
review and controls, not another requalification round. After that, a
version-only release leaves the evaluator digest and everything derived
from it unchanged; the direct manifest pins, the hotspot inventory, the
core certificates' executable hash and the version strings still move, and
gates that bind manifest bytes still see a changed input, which the
repository's evidence-reuse rule handles with the reviewed difference.

## Tests and planted controls

`tools/test_evaluator_identity_v2_prototype.py` builds small git repositories
and checks:

- the version 1 framing equals `tools/evaluator_identity.py` and the fixed
  vector, and version 2 differs only in the version word;
- a version-only change keeps the version 2 digest, while a registry package
  at the release version and a path package at its own version keep their
  bytes;
- each of 14 other changes moves the digest: a source byte, a source
  behaviour, a registry requirement, a registry checksum, a registry package
  at the release version, a path package at its own version, a locked
  dependency list, a feature line, internal dependency features, a manifest
  comment, the edition, the toolchain file, a pin and membership;
- 16 malformed closures are refused by name, among them a missing or
  non-release version, a duplicate key, a crate with its own version, a stale
  internal requirement, a multi-line dependency table, a lockfile that
  disagrees, an already present placeholder, a symlinked source and a
  verifier pin that differs;
- a comment line naming a path dependency at `=R` keeps its bytes, so a
  version-only change moves the version 2 digest;
- version observers refuse version 2: `env!("CARGO_PKG_VERSION")`, a computed
  `env!` name, another compile-time variable, `option_env!`, an include of
  `Cargo.toml`, the same calls with square brackets
  (`include_str!["../Cargo.toml"]`), curly brackets
  (`env!{"CARGO_CRATE_NAME"}`) or spaces around `!` (`option_env !("X")`,
  `include_str! (...)`), a renamed import (`use core::include_str as text;`,
  `use core::{include_str as text};`), a `macro_rules!` that calls a `$name!`
  fragment, `env!("CARGO_MANIFEST_DIR")` outside a test module and after the
  end of one, `TypeId`, `type_name`, a `build.rs`, and a `build.rs` or a
  `build` key of a crate whose manifest is outside the closure but which
  holds a closure source; `env!("CARGO_MANIFEST_DIR")` inside a
  `#[cfg(all(test, not(miri)))]` module, multi-line and square-bracket `.rs`
  includes, and a crate whose manifest is outside the closure without a build
  script are accepted;
- a version-only bump of this repository's closure keeps the digest, the
  repository head's version 1 digest equals its compiled constant, and, when
  the three commits are present, the table above is recomputed.

Planted defects in the prototype, each run once against the planted cases
while the prototype was generated: letting the lockfile rule rewrite registry
packages, skipping the structural check, skipping the observer scan, skipping
the placeholder check, hashing the raw files for version 2, dropping the
lockfile agreement, accepting any internal requirement, allowing any literal
`env!` name and ignoring `build.rs`; and, after review, the earlier scan that
saw only round brackets with no space before `!`, dropping the rename and
`macro_rules!` rules, admitting `env!("CARGO_MANIFEST_DIR")` anywhere,
letting a test module run to the end of the file, taking crate directories
from closure manifests only, skipping the key check of a manifest outside the
closure, and rewriting comment lines. Each made the tests fail; these runs
are not part of the committed tests.

The switch adds: the Rust recomputation with the same planted edits; a store
made by the 2.7.0 release opened by `state` and `--audit`; a store whose
trailing digest is not a predecessor still refused with `OtherRelease`; a
changed prefix still `Identity`; nothing written on refusal; and a
predecessor row for 2.6.0 refused by the generator, naming the four rows.

## Risks

- The observer scan is a text guard over the closure, not an analysis of
  compiled code. A route it does not see, such as a future dependency macro
  that expands to `env!`, would make an omission unsound. Each membership
  change and each new dependency used by the closure needs that review. The
  test-module rule relies on rustfmt layout, which the repository's format
  check enforces: a module's span ends at the next line at column 0, and if
  that line is not `}` the module is not recognised and its `env!` is
  refused. In a file that is not formatted, non-test code could fall inside
  a recognised span.
- The guard does not see version reads in code outside the closure that is
  compiled with or called by closure files: the non-closure modules of
  `crates/zeno-fcis-contract/src/internals`, the crate's `ContractError`, and
  `zeno-fcis-spec`. Today only a survey covers them. That membership gap
  already exists (a change to that code moves neither digest), but version 2
  changes how a version read there behaves: under version 1 a release bump
  moved the digest anyway, while under version 2 it keeps it. Bringing those
  files into the closure, or extending the scan to every crate that compiles
  a closure file and to its path dependencies, would close it.
- The version still reaches crate metadata. The argument relies on no
  closure code reading `TypeId` values, type names or symbols.
- The line rules accept only the forms the repository uses. Moving internal
  dependencies to `[workspace.dependencies]` or writing multi-line tables
  refuses generation until the rule is extended and reviewed.
- The `value-profile-2` modules are outside the closure, and an
  `--all-features` build compiles them into the codec and value crates. No
  closure code refers to them beyond the feature-gated declarations. This
  membership question predates this design and is unchanged by it.
- A predecessor-bound Authority is a new authority boundary. It must take
  digests only from the generated constant, and its scope (read and replay,
  or also new commits) must be decided and specified.
- The prototype reads committed blobs. The generator must read the working
  tree, as today, and the two must agree on a clean checkout.

## Maintainer approval

These need maintainer approval before any change:

- changing the evaluator digest encoding, which changes `EVALUATOR`, every
  identity and receipt, and the closure-generation code; and, if the
  encoding version is recorded in the manifest, the closure pin;
- the predecessor record and the constructor that binds a predecessor
  identity;
- whether predecessor stores may take new commits or are read-only until
  upgraded;
- whether receipts require the one-time `refresh-receipts` (recommended) or
  replay accepts predecessor digests; the refresh rewrites the receipts, the
  `receipt_sha256` of each adoption in the rules file and the lineage of
  every adopted contract directory;
- release timing: with the 2.8.0-rc.1 bump (recommended) or separately.

## Scope

This document and the prototype establish what the proposed digest computes
on the three measured revisions, and that the planted cases behave as stated.
They do not implement the switch, do not change any identity, store, receipt
or fixture, and are not a proof that the release version is unobservable: the
evidence is a source scan of the closure at the measured revisions, a
survey at `ebc5bbae` of the code outside the closure that the closure files
use, and the stated behaviour of Cargo and rustc. The gate list above
comes from the snapshots at `ebc5bbae`; the switch assembly must take its
exact set from its own snapshot comparison.


## Inactive candidate tooling on the 2.8 line

`tools/evaluator_identity_v2_candidate.py` uses this prototype's exact encoding
and normalization to prepare a reviewable candidate from the **working tree**.
It accepts only the current approved closure-manifest pin, recomputes every
predecessor's committed v1 digest and normalized bytes, refuses any changed
normalized row, and rereads the current sources before publication. It emits
`evaluator-predecessors.json` and `evaluator-candidate.rs` in a new directory
outside the source tree. `check` recomputes both artifacts, including every
recorded predecessor. No runtime consumer reads either file.

```
python3 -B tools/evaluator_identity_v2_candidate.py prepare --out OUT \
  --predecessor v2.7.0 --predecessor 777208e1
python3 -B tools/evaluator_identity_v2_candidate.py check OUT
python3 -B tools/evaluator_identity_v2_candidate.py activate
```

Prepare/check exit 0 only for `candidate-checked`, with `active: false`.
Malformed, changed or forged inputs exit 1. An approval boundary exits 2:
`activate` always refuses with `MaintainerApprovalRequired`; an output path
inside the source tree or a changed closure pin refuses the same way.
The candidate has at most 64 predecessor rows and 1 MiB of relation metadata,
so review and parsing work stay bounded. Working-tree source reads have a
64 MiB aggregate cap; the approved closure is much smaller. The byte cap is
not a statement about peak physical memory or solver work.

Tests retain the prototype's release-only/source/pin/observer controls and add
working-tree changes, source drift, altered relation digests, altered generated
Rust, duplicate predecessors, changed pin and forbidden activation/output paths.
`ZENO_IDENTITY_TEST_KEEP=DIR` retains their synthetic Git repositories when the
host's evidence rules require preserving Git data.

Still required before activation: the maintainer's closure/encoding and
predecessor-authority decisions, whether old stores may commit or only replay,
the receipt migration decision, independent Rust recomputation, the actual
predecessor-bound Authority/store/receipt integration and its negative controls,
and the 19 named proof gates plus the other switch qualifications listed above.
The original observer-scan/transitive-source assumptions remain; this tooling
is preparation evidence, not a proof of release-version unobservability.
