# All 24 catalogue families: executable examples

`inventory()` reports every exact catalogue ID. `run_example(id)` executes a
small fixed fixture using the pinned copy of the implementation, not a saved
output or a reconstructed sketch. All 24 families are supported. The call
accepts only an ID; inputs, source paths, function names, and code are not
caller-controlled.

## What the result means

- `example-agreement`: this invocation's actual semantic output equals the
  independently hand-calculated expected fixture, preserving exact types.
- `example-mismatch`: actual execution differed from that fixture.
- `source_changed`: a required source or imported adapter identity changed.
  `executed` explicitly records whether candidate execution had already occurred;
  no agreement or output is retained. Ordinary preexecution refusal executes none.
- Unknown IDs, string subclasses, and non-string IDs raise `ValueError`.
- `authority` is always `none`. This is **one fixed example**, not a proof over
  a domain, an arbitrary-input API, speed evidence, novelty, or admission into
  the synthesis grammar.

`output` contains semantic observations; `raw_output` additionally retains
implementation diagnostics (for example comparisons or relaxations). Those
counters are not compared to the semantic reference and imply no runtime claim.
`fixture.expected_reason` explains the independent hand calculation. Persistent
range-sum explicitly executes build, assignment, and old/new version queries.
The output's `projection` names the transparent semantic projection.

## Source and execution boundary

The 15 files in `sources/` are byte-identical copies of earlier Python
implementations, and `_pins.py` fixes their SHA-256 digests. What this
repository checks about them is limited to the fixed examples described here
and, for 13 recipes, the finite checks that `recipe_checks.py` runs. The
browse-only status the workbench catalogue shows for these families is
**historical** and does not describe this adapter's capabilities. The copies do
not contain copied book prose. Required bytes are all verified before any
source loads. The very same bytes are compiled and executed with a fixed import
whitelist and an invocation-local `common` binding. There are no source reads
outside this directory, absolute source paths, `sys.path` changes,
`sys.modules` registrations, retained algorithm scratch, result caches, dynamic
caller imports, network requests, native execution, or filesystem writes.
Whole original modules are copied rather than modifying their internal imports
or extracting function text: each module keeps its copied bytes and internal
dependencies.
The fixed-example path never calls their oracles, generators or deliberately
wrong controls. A separate tool, `recipe_checks.py` in the workbench directory,
does: for 13 recipes it runs each module's own enumerator against its own oracle
and mutant through this adapter's verified loader (see that file).

All three adapter files (`__init__.py`, `_registry.py`, `_pins.py`) are snapshotted
at import. Inventory and execution compare disk bytes against that imported
identity, refusing edits, deletion, or symlink substitution. Checks run before
lookup/loading/candidate execution and after semantic operations. A mid-call
change reports `source_changed` with `executed: true` and discards outputs; a
preexecution change reports `executed: false`. Returned adapter hashes always
name the imported snapshot, never freshly edited bytes. These are not
signed attestations and do not defend against a party rewriting the application
and its pins together. CPython and standard-library modules are the host trust
base. Result dictionaries/lists are fresh serialization objects, not retained
aliases or authoritative proof objects. Normal Python import may itself emit
bytecode unless launched with `-B`; fixture execution does not write files.

## Checks

From the repository root:

```sh
python3 -B -m unittest discover -s tools/catalogue_workbench/tests -t tools/catalogue_workbench -p 'test_known_recipes.py' -v
python3 -O -B -m unittest discover -s tools/catalogue_workbench/tests -t tools/catalogue_workbench -p 'test_known_recipes.py' -v
```

The suite checks exact 24-ID coverage, real executions, strict ID refusal,
immutable fixture data, no state/cache aliasing, exact-type equality, changed and
missing dependencies, symlink refusal, mismatch detection with an injected wrong
candidate, JSON size below 32 KiB, and isolated relocated-copy operation.
Beyond these fixed examples, the only checks of these implementations here are
the 13 recipe checks that `recipe_checks.py` runs; no wider claim about them is
established in this repository. To expand this example inventory, author and
review new immutable fixtures and expected semantics in `_registry.py`; do not
expose it as a remote registration or arbitrary-argument interface.
