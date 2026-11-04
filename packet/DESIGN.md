# Operator library build design

Generated on 2026-11-04 for checkout `7bd341534d33b08acaa2dc72dd0f6642c5de9a8b`.
This document is copied unchanged to `repo/packet/DESIGN.md` for the required
design commit, because the supplied packet is outside the Git repository.

## Outcome and order

Done means checked entries inserted with the existing `library add`, retained
sessions and emitted artifacts, successful fresh replay and library checks,
an operation coverage table in the guide, and a build report. An admission or
finite test alone never counts as checked. No push, collaborators, network,
checker changes, or complete decision-program lowering are part of this run.

Use the supplied 43 operation cases and both profile-4 targets:
`x86_64-sysv/4` and `rv64-sysv/4` (RV64IM). Preserve the supplied input domains,
overflow refusal, zero-on-refusal result and Boolean preconditions. The packet
does not cover every finite-IR operation: missing Boolean operations, other
comparisons, tables and parameterized arithmetic remain outside this run.

Priority, based on basic decision-program lowering needs:

1. Comparisons `eq` (I128, U128, Bool), `lt` (I128, U128); Bool `and`, `not`;
   `select` (I128, U128, Bool); `to_i128`, `to_u128`: 12 cases.
2. Checked `add`, `sub` (I128, U128, I64 projection): 6 cases. Then legacy
   integer-encoded `eq`, `lt`, `and`, `not`, `select`: 5 cases.
3. Checked `mul` (I128, U128, I64 projection): 3 cases; floor/ceiling division
   (I128, U128, I64 projection): 6 cases.
4. Floor/ceiling MulDiv (I128, U128, I64 projection), signed MulDiv floor:
   7 cases; four- and six-factor ProductsGe (I128, U128): 4 cases.

I64 projection cases still use the packet's two-word integer operand interface
and range checks; they are not silently changed to one-word-only inputs.

## Copy, then templates

Static admission against this checkout accepts exactly these unmodified copies:

- x86: `to_i128`, `to_u128` (release or inlined).
- RV64: inlined `add_i128`, `sub_i128`; release or inlined `mul_i128`,
  `mul_u128`, `to_i128`, `to_u128`, `eq_i128`, `eq_u128`, `eq_bool`,
  `and_bool`, `not_bool`, `eq_legacy`, `and_legacy`, `not_legacy`.

These are admission results, not equivalence proofs. First check copies under
the supplied specifications. Keep original bytes, compiler flags, hashes and
relocation records. Never execute an unresolved relocation as machine code.

For remaining cases reuse `operator-library/tools/templates.py`. Its selection,
carry-chain and I64 projection templates handle priorities 1 and 2. Existing
schoolbook/register multiply, guarded division, Knuth division and unrolled
MulDiv templates cover priorities 3 and 4. Their scratch words are explicit
caller-owned output-region extensions, initially arbitrary and returned zero;
record that interface difference rather than treating it as the copied ABI.
Use copies whenever they prove. For template alternatives try fewer instructions,
then fewer bytes, keeping every attempt and failure. No per-item LLM synthesis.

Every existing operation has a template. Profile-4 search is unavailable in
this checkout; a leftover that needs search is reported as blocked rather than
narrowed into a different profile. No search or optimality claim is predicted.

## Checker and measurement

No checker extension is planned. Stack save/restore, callee-saved registers,
branches, helper calls, SIMD and unsupported instruction forms stay refused.
Nonlinear full-width equivalence may exhaust the solver budget even when code
is admitted. Neither outcome licenses weaker preconditions or a changed spec.
Update `BLOCKERS.md` with fresh evidence and the missing stage.

Use the existing open/candidate/emit/replay/library-add commands. Store new
entries in a separate operator directory under `test-data/machine-code`, so
the original register-only library and its exact target tests stay intact.
The final library check covers every new entry. Retain checker/solver identity,
commands, stdout, exit codes, timings, bytes and rejected proposals.

The built-in `run bench` does not support profile 4. Where a relocation-free
x86 rustc copy is available, use a separate paired native harness for its same
memory interface, after reference-vector checks. Preserve both exact byte
sequences, alternating timing samples, CPU/compiler identity and load. Report
ratios as this-host call costs, including harness overhead, without a general
speedup claim. Otherwise report unavailable, with the reason. No RV64 hardware
measurement is available. Native testing is separate from the SMT verdict.

## Falsifiable predictions and budget

- Predict at least 23 of 43 cases checked on each target (priorities 1 and 2),
  with 2 copied x86 entries and at least 12 copied RV64 entries; RV64 multiply
  may time out. Attempt all 86 operation/target pairs before optional breadth.
- Predict no minimality certificates and no checker-source changes.
- Allow 30 minutes of active heavy work, excluding lock waiting, within a
  60-minute wall budget from the design commit. Each candidate gets 5 seconds
  per solver query; emission/add/replay use the same budget. A successful
  candidate must pass each stage. At most two template alternatives per pair
  exist in the supplied packet. Stop on the total budget and preserve UNKNOWN.
- Native pairs use 100,000 calls per sample and 11 alternating repeats: enough
  to amortize timer setup while keeping shared-machine occupancy short. Record
  dispersion; close ratios are not optimization evidence.
- All solver work, searches and runs over thousands of cases use the shared
  heavy lock, niceness 10, cores 0-11. Light inspections use cores 12-19.
  Keep generated evidence below 256 MiB (ample for these small kernels and
  receipts). No Cargo build is expected; delete any owned build cache at the
  end and report bytes freed. Never delete evidence or Git data.

Only after the operator attempts and replay gates, and only within the same
budget, consider additional offline compiler copies. The requested operator
coverage and honest blockers take priority over a larger catalogue.
