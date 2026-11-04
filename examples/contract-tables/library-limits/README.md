# Library loans with a state limit

The ask: members borrow and return copies, with the per-member loan limit read from state.

## Formal model

Six copies record a holder from 0 (shelf) to 3. State field 160 holds a limit
from 1 to 2; commands preserve it. Law 500 compares each holder's count with
`post.100.160`. Law 505 sums `choose(post.100.110[j] == command.101.122, 1, 0)`
and compares the sum with `pre.100.160`. Select evaluates both arms eagerly,
including their traps and ordinary library work charges.

Rules read `pre.100.110[command.101.121]`, write the post key
`110[command.101.121]`, sum over the table, and use `exists` in the occupied-copy
condition. The loader expands these forms into scalar rules before binding.
Input index ranges must fit the table; no runtime indexing operation is added.

```text
zeno-fcis check examples/contract-tables/library-limits/project.zeno --expand
zeno-fcis contract review examples/contract-tables/library-limits
zeno-fcis contract lemma examples/contract-tables/library-limits --lemma 'forall i in table 110 where post.100.110[i] != 0 { count j in table 110 { post.100.110[j] == post.100.110[i] } <= post.100.160 }'
zeno-fcis contract probe decisions examples/contract-tables/library-limits
```

## Difference

The [fixed-limit example](../library-loans/README.md) keeps its existing laws,
domain and decisions. Its table-form policy expands to the same policy bytes.
This example adds a state field and conditional count, so its source and policy
identities differ. Changing the limit changes when the third rule rejects.

## Background

Alfred V. Aho, Ravi Sethi and Jeffrey D. Ullman, *Compilers: Principles,
Techniques, and Tools*, Addison-Wesley, 1986, describes syntax-directed
translation and intermediate representations. Ronald L. Graham, Donald E.
Knuth and Oren Patashnik, *Concrete Mathematics: A Foundation for Computer
Science*, second edition, Addison-Wesley, 1994, covers finite sums and
binomial coefficients. These are the background for finite expansion and
indicator sums; they do not qualify an implementation of this feature.

## What is new here

This release adds table syntax, standalone table-form formulas and
project-aware policy preparation to the existing checked scalar language.
The comparative assessment of that combination is **prior-art search pending**.

## Scope

The declared domain is 8,192 states, 36 commands and 2 desks: 589,824 input
tuples. The finite judges enumerate that domain. Genesis sets the limit to 2;
a state with limit 1 is declared but unreachable from that genesis. Linear
formula expansion does not reduce the finite domain. Metadata/3 binds the six
native field-backed entries to the checked table-list display, alongside the
unchanged scalar limit and command fields. Hidden cell values stay absent.
Decision examples are LLM-generated expectations;
they are regression evidence, not an independent specification of intent.

## Generate and check the application

This is a fixed inventory of six copies. Each command names one copy and one
member. The generated interface groups the six holders into a table and keeps
the per-member limit alongside it. Use the normal app factory from the source
checkout, with Node 22 and the pinned Rust toolchain already installed:

```sh
target/debug/zeno-fcis new ../library-app \
  --contract examples/contract-tables/library-limits --app --scratch ../scratch
```

Review the generated `context.json`: `130` is the librarian desk and `131`
is the visitor. The server supplies this context; the browser does not choose
its permission. Follow the generated README to configure the credential and
start `app-server`. Borrowing or returning a copy requires Review and Confirm.
A rejected request changes no copy. Keep the original request for recovery
after a lost response.

The factory copies `test-data/app-journeys/library-limits.json` into this
application. Its ten requests cover borrowing distinct copies, the occupied
copy and loan-limit refusals, the visitor refusal, and returning only the
holder's selected copy. The fixture states every expected successor, refusal
reason and durable state. Each request is repeated after reopening the store;
successful requests must return identical packets and add only one commit.
The example declares no deliveries, so the expected outbox remains empty.

For a focused qualification, set a Cargo target outside the source checkout
and choose a new output directory. Follow the host's heavy-run locking policy:

```sh
CARGO_TARGET_DIR=../cargo-target python3 -B tools/check_fixed_table_app.py \
  --cli target/debug/zeno-fcis --out ../fixed-table-check
```

The command uses the ordinary factory, checks all 589,824 declared inputs,
tests the generated core with features disabled, and runs the durable journey
with features enabled. Native/Wasm comparisons and the eight UI laws run as
part of generation. Both UI consumers use the same project-aware rule
expansion as contract review, so indexed reads, writes and sums retain their
declared table bindings. Actual HTTP snapshots feed the shared table renderer in a
DOM fixture. It retains each command, exit status, source digest and log in
`checks.json` and neighboring files; failures leave the result incomplete.
`--jobs` selects Cargo parallelism and `--timeout` sets the caller's per-command
run budget. A timeout fails qualification.

Two compiled controls change production code in isolated copies: a native
table entry points at the next scalar field, and the generated HTTP snapshot
swaps copy 0 with copy 5. Each must build, fail its named check, and pass after
byte-identical restoration. A separate policy-input control writes to copy 0
when copy 5 was selected; the unchanged laws must refuse it through Authority.
The ordinary `tools/check_app_factory.py` also includes this example and its
native capture and rendered-snapshot checks.

This qualification uses socket-free HTTP and real SQLite. It supplies no TCP,
Chrome viewport, power-loss or release evidence. Fixed rows need no pagination;
dynamic keyed read models, paginated snapshots and their recovery protocols
remain separate work in F27-08.
