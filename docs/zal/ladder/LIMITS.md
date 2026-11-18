# Ladder budgets: operation, unit and reason

The ladder (`integrations/zal/ladder.py`) has five budgets. `ladder.LIMITS` records each one's operation, unit,
basis and reason, and `ladder.limits(NAME=value, ...)` lets a caller run with its own values. That call refuses,
by name, an undeclared limit, a value that is not a positive `int`, and a value above the limit's ceiling. A stop
is `UNKNOWN` for the intended parse and names the limit and its value, for example
`UNKNOWN:tree-budget MAX_DEPTH=80 levels per tree exceeded`. A stop inside a nested parse, or on one of several
readings, makes the whole parse `UNKNOWN`. Before 2.8 such a stop could be reported as the semantic refusal
`question-task`, or another reading could be chosen.

| Limit | Default | Operation | Unit | Basis | Ceiling |
|---|---|---|---|---|---|
| `MAX_TEXT` | 2,000 | `tokenize`: length of one input text | Unicode code points | caller-adjustable | `sys.get_int_max_str_digits()` (4,300 by default) |
| `MAX_TOKENS` | 400 | `tokenize`: tokens before Earley parsing | ladder tokens | caller-adjustable | none |
| `MAX_NODES` | 1,024 | `bounded`: nodes of a syntax or expanded tree | tree nodes | caller-adjustable | none |
| `MAX_DEPTH` | 80 | `bounded`: depth of a syntax or expanded tree | tree levels | derived | `(recursion limit − caller depth − 13) // 5` |
| `EARLEY_MAX_ITEMS` | 250,000 | `earley`: distinct chart items, semantic values included | chart items | caller-adjustable | none |

## Reasons

**`MAX_DEPTH` (derived).** The recursive walkers (validate, expand, normal, fold, render, legend, clean) recurse
once per tree level. Every walked tree is bounded first: `render` bounds its input, `parse` bounds each reading,
and `expand` bounds each expansion, including `exists1`. The worst walker uses at most 5 Python frames per level
plus 13 above its caller. That figure was measured on seven deep-tree shapes: chains of `not`, `+`, binders,
alternating `and`/`or`, definition calls, restricted universals and counts. The outside definition is CPython's
recursion limit, 1,000 by default. So a caller at depth c may set `MAX_DEPTH` up to `(1000 − c − 13) // 5`. The
default of 80 needs 413 frames above the caller. Callers were measured at 19 to 20 frames deep, both from
`unittest` and from the MCP bridge (`mcp.Bridge.call`), so the default leaves about 567 frames free. The ceiling
there is 193. The default is a policy value below that ceiling. It was kept so that no existing statement changes
its verdict.

**`MAX_TEXT` (caller-adjustable; ceiling from an outside definition).** Every digit run in a text becomes an
`int` literal. CPython refuses to convert more than `sys.get_int_max_str_digits()` digits (4,300 by default) and
raises `ValueError`, which is not a named refusal. A caller may therefore raise `MAX_TEXT` only up to that number.
The default of 2,000 has no derivation.

**`MAX_TOKENS`, `MAX_NODES`, `EARLEY_MAX_ITEMS` (caller-adjustable).** These defaults have no derivation. They are
kept because every shipped statement passes them with the margins measured below. Callers whose statements need
more set their own values.

## Measurements

Command: `taskset -c 21 nice -n 19 python3 -B work/scripts/measure_limits.py repo/integrations/zal OUT.json`, plus
`measure_frames_extra.py` for the three-depth check (lane `opus-28-cnl-repairs-1`). Machine: AMD Ryzen Threadripper
1950X, CPython 3.12.3, one CPU (21), recursion limit 1,000, int digit limit 4,300. Date: 2026-11-18.

Frames per level (least recursion limit that succeeds, above the caller). There were 90 walker/shape pairs at
depths 20 and 60. The worst slope was 5.0, from a definition-call chain rendered or parsed on the plain and
question rungs; the worst intercept was 13. The three-depth check gave 58, 108 and 158 frames at tree depths 12,
22 and 32, which is exactly linear.

Shipped statements (15 examples, every rung, 105 parses): at most 97 tokens and 434 characters (the fee-rounding
question), 2,803 chart items (the fee-rounding typed formula), 45 expanded nodes and depth 20 (the bounded alarm
withdrawal), 0.17 s and 342 KB peak per parse.

Boundary fixtures at the defaults:

| Fixture | Rung | Tokens | Least chart items | Seconds | Peak bytes |
|---|---|---|---|---|---|
| balanced conjunction of 32 atoms | typed | 283 | 14,996 | 0.161 | 2,918,596 |
| balanced conjunction of 32 atoms | question | 356 | 4,977 | 0.156 | 1,096,432 |
| `exists1` nested 4 deep | question | 83 (437 before 2.8, refused) | 635 | 0.023 | 90,137 |
| `exists1` nested 6 deep | question | 115 | 839 | 0.097 | 114,461 |

The question for `exists1` nested d deep now has 17, 35, 51, 67, 83, 99 and 115 tokens for d = 0 to 6, a constant
16 tokens per level. Before 2.8 it had 17, 49, 109, 221, 437 and 861 tokens. Its normal form, which parse-back
compares, still expands `exists1`: 281 nodes at depth 5, 569 at depth 6, and above `MAX_NODES` from depth 7, where
parse-back is `UNKNOWN` and names `MAX_NODES`. `normal()` on `exists1` nested 16 deep (an 18-node formula) stops in 0.02 s with
`UNKNOWN:tree-budget MAX_NODES=1024`; at `7e16921e` it returned a 655,353-node normal form after 32.1 s
(`work/probe/budget_base.py` of lane `opus-28-cnl-integrate-1`, CPU 21, 2026-11-18; the limits search measured
65.3 s on CPU 20). The test is `test_ladder_choice_lexicon.NormalFormBudgetTests`. `within k` on the temporal test signature at horizon 256 computes
its normal form for k up to 39 and stops at k = 255 with `MAX_DEPTH`.

Every number here is finite checked on the stated fixtures and machine only.
