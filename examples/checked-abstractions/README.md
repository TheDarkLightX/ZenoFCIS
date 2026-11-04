# Checked representation macros

This library contains three ordered definitions: `eager-or`,
`guarded-inequality`, and `ordered-sum-difference`. The first two retain their
exact Boolean instruction sequences. The last returns both results and attempts
addition before subtraction. Names describe the ordered bodies; they grant no
extra algebraic rewrite rule.

`manifest.json` records the sixteen development originals, their digests,
packages and receipts. `*.entry.json` files hold the three definitions and source
spans. Their entry receipts use the original and package for `program-00`.
The discovery command sorts supplied paths, ranks nonoverlapping occurrences by
saved calls minus definition nodes, and selects only these reviewed body shapes.
It visits contiguous windows, retains constants and exports every escaping local.

For example, after building `zeno-fcis` from this checkout:

```sh
zeno-fcis transform replay \
  --original examples/checked-abstractions/program-00.zcve \
  --macro-package examples/checked-abstractions/program-00.macro.json \
  --receipt examples/checked-abstractions/program-00.receipt.json

zeno-fcis transform replay \
  --original examples/checked-abstractions/program-00.zcve \
  --macro-package examples/checked-abstractions/program-00.macro.json \
  --macro-entry 0 \
  --receipt examples/checked-abstractions/eager-or.entry.receipt.json
```

Use `transform check` with a fresh receipt path to regenerate evidence after a
checker source or dependency-lock change. The receipt binds those identities;
replay does not accept an old verdict solely because the expansion still looks
similar. Both commands require the independently supplied canonical original.
`--candidate`, symbolic options and enumeration limits are separate from the
macro door.

The JSON format is closed. Package fields are `schema`, `profile`,
`original_sha256`, `inputs`, `outputs`, `entries`, `surface`, `roots`, and `bounds`.
Integer domain bounds and constants are decimal strings. A body reference names
a parameter first, then an earlier local; body roots are local indices. A surface
reference is `[instruction, port]`. Calls use `{"call": INDEX, "arguments": [...]}`.
Entry `precondition: "parameter-domains"` means their conjunction; full scalar
domains impose no further restriction. Only full scalar result kinds and empty
`writes`, `effects`, and `private_locals` are admitted.

Expansion computes the complete node and canonical byte counts before allocating
the expanded graph. It retains all original instructions and their order, then
uses the unchanged importer. Acceptance requires exact canonical byte identity.
A macro never becomes a one-Step runtime instruction. This preserves eager arm
failures, checked overflow, and the original budget boundary by construction.
The native witnesses recorded in receipts diagnose successful entry uses; they
are not exhaustive proofs over i128.

The ZAL adapter is `integrations/zal/checked_macros.py`. Supply an entry, its entry
receipt, the receipt SHA-256 from native checking, and a JSON list of argument
ports. It creates a `zal.abstraction/1` context and shows the entry digest, ordered
body, domains and a fixed reading. Edited text and stale bindings refuse. It
registers a parser for that exact digest and has no execution or equivalence
oracle. A supplied receipt remains supplied evidence until native replay.

The focused development checks live in `transform_macros_tests.rs`, the synthesis
`checked_macros` integration test, `tools/test_checked_macros_cli.py`, and
`integrations/zal/test_checked_macros.py`. They cover the mandatory invalid
controls, generated-package admission, native preservation at every budget,
receipt tampering and display bindings. The sixteen development programs are the
only discovery inputs in this example. This is an authoring-node saving, not an
execution speedup, general minimality result, release or application adoption.
