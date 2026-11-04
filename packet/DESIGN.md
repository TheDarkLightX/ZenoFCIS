# Proof reuse, shared examples and checked rewrites

Registered before code on b8882bc4, on 2026-11-04. Work is offline and alone. The checker alone accepts programs; exclusion evidence is separately replayed. The query encoding, state-search review repairs and portfolio shutdown are outside this change.

## 1. Reuse exclusions

Extend realize's existing records and partitioner. Keep settled leaves even when the length times out. Each leaf retains its palette ranges, original cost bound, examples and query hash, or an arithmetic exclusion. Save each settled leaf immediately through the session/frontier record path, before starting another query. Resume subtracts reusable closed boxes from the full eligible space and asks only the remainder. Reuse is allowed only for the same validated problem and compatible footprint rules. The race's realize worker remains single-process; it never creates a pool.

A byte exclusion at B implies exclusion at C only when C <= B (an unbounded exclusion suffices for every finite bound). Queries replay at their original bound. Before query construction, compute return bytes plus the cheapest encoded form in each slot. If that lower bound reaches the strict byte limit, retain an arithmetic leaf and recompute it on replay.

Independent coverage starts from the full palette box at every eligible length. Replayed leaves must cover it without holes; intersections can refine overlapping records into a disjoint cover. Missing results and timeouts exclude nothing. A complete record must itself partition its claimed space. Portfolio proofs may combine partial records, but must cover every shorter eligible length, including when footprint rules removed dead instructions. Persistence is advisory until replay reconstructs the queries and coverage.

Prediction: on `TINY_RV` from test_machine_code_index, with the bytes objective and bound 12, a short interrupted two-group run followed by a resume will reuse at least one settled leaf and make **zero synthesis solver calls for already settled space**. The combined proof and replay will finish within **30 seconds** of active work, on one process below 8 GB through the shared lock. Queue wait is reported separately. This is a work-reuse prediction, not a universal speedup claim. Cheapest test: interrupt after one real settled leaf, resume through the production entry point, compare with exhaustive_minimum, and reject a removed leaf, reversed bound implication and false arithmetic bound.

## 2. Share counterexamples

Use bounded example data owned by the session. Each entry is keyed by profile family, target, inputs and regions, rather than output expression or palette. Validate complete admissible entry states before accepting them. Existing worker reports carry counterexamples to the race's session; realize and state search read a bounded snapshot at refinement/job boundaries. No worker-owned shared lock is needed. Persist the store across invocations and allow a new session to seed from an existing store. Every returned proof record embeds all examples it used.

Any admissible entry state is a necessary constraint on a universally correct program with the same entry layout. A stale or absent example only causes more search. An arbitrary valid example is sound even if its provenance is untrusted. Incorrect arity, scratch registers, flags, regions or bases must be rejected before they reach a query. Replay never consults the store.

Prediction: for library `reverse-byte-bits-x86` below 54 bytes, retaining its first state-search counterexample will reduce the next run from **two rounds to one**, with discovery and replay within **15 seconds**, one process, at most 250,000 states per layer and 8 GB, under the lock. Also measure realize on `identity-except-rare-x86`: output x except at a fixed word absent from the seed set, where output is zero; palette is mov rax,rdi. Retaining the refuting state should remove **at least one CEGIS round** on the next run within **10 seconds**. Cheapest test: obtain a real checker witness, store it, change the output expression without changing entry shape, and verify it is admitted and actually used; reject a target/layout mismatch and malformed states.

## 3. Checked sequence rewrites

Mine bounded windows from programs already checked in the library and sessions. Candidate replacements come from their windows, palette forms and the empty sequence. Bound the windows, candidate checks and stored rules. Compare sequences using the independent checker's decoded instruction semantics on symbolic values for every modelled register and flag. The initial implementation uses unconditional register-state equality and matching final flag values/definedness; it does not infer arbitrary symbolic preconditions or rename registers. Both sequences must satisfy the model's flag-admission rules. Record sequence bytes, scope, checker/source binding, query hash and the unsat result. Replay rebuilds and solves that equality obligation.

Apply accepted rules at instruction boundaries of an incumbent, within its palette and length bound. Require strictly lower objective cost. Submit every result through the ordinary session checker; only its verdict can update the incumbent. Rules save proposals and cannot establish minimality. A bounded session rule file avoids a separate database. The library is candidate data, not proof authority.

Prediction: on session `redundant-copy-x86` (output x, two consecutive mov rax,rdi instructions), mining and applying a checked rule will find **4 bytes instead of 7**, including return, within **15 seconds**, one process under 8 GB through the lock. The rule and resulting session program will replay. Cheapest test: this production-path rewrite; mutate the stored proof and require rejection, and test a tempting replacement that preserves the result but changes another register or flag.

## Delivery and evidence

Each part is a separate commit with focused tests and documentation. Finish with test_machine_code_realize, test_machine_code_index, test_machine_code_statesearch and test_machine_code_footprint through the shared lock, one heavy invocation at a time. Preserve planted controls, logs and replay records. Exhaustive enumeration checks small coverage claims. The build report records measurements, deviations and omissions; this design stays unchanged. Its copy at repo/packet/DESIGN.md is byte-identical so the design can be committed in the clone.
