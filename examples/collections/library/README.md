# Library members and copies

## Journey

The ask: "members borrow and return copies of a book, a member holds at most
two copies, and no copy is lent twice." Members and copies are maps keyed by
opaque IDs, so the library grows without changing the contract.

```text
zeno-fcis contract collections examples/collections/library
zeno-fcis contract review examples/collections/library
```

## Formal model

`members` maps a `MemberId` to a loan count from 0 to 2; `copies` maps a
`CopyId` to whether it is on loan and its holder, a `MemberId`. A command
names one member (entry 160) and one copy (entry 170). Join and AddCopy
insert entries; Borrow needs a member, a copy on the shelf and a count below
two (reasons 202 to 205); Return needs the holder (206). Laws 502 and 503
record and check the holder.

## Difference

The copy's holder is a stored key. `tally 510 loans_match_copies 110.140 =
count 115 by 146 where 145;` states that, for every member key, its count
equals the number of on-loan copies held by that member. Both maps' changes
are checked together, including a holder changed to or from an unnamed key.
An on-loan copy implies a positive count for its holder, so Return needs no
additional zero-count defense. The holder check remains.

## Scope

Exhaustively checked over the declared admissible view domain, subject to the
[collections premises](../../../docs/COLLECTIONS.md). The grouped tally is an
inductive all-size claim from empty genesis, conditional on runtime framing;
it does not admit arbitrary joins or qualify inconsistent imported maps.

## Lineage

**Background.** P. Wolper, *Expressing Interesting Properties of Programs in
Propositional Temporal Logic*, POPL, 1986, supplies data-independence background.
A. Gupta, I. S. Mumick and V. S. Subrahmanian, *Maintaining Views Incrementally*,
SIGMOD, 1993, studies incremental maintenance of database views.

**What is new here.** The example uses grouped per-key delta obligations across
two maps. Prior-art search pending; no novelty claim is made.

**Scope.** The mathematical argument and its runtime premises are stated in
the collections reference. Small replay checks alone do not prove all sizes.

## Browse dynamic records

The generated app includes `POST /page` and a Browse records form. Choose a
map and supply positive item and byte budgets. Each response preserves original
keys and encoded records in ascending key order. Its opaque continuation binds
the store instance, revision, map and last key. A write between pages refuses
the old continuation. Selecting a key copies it into the chosen command field
and retains the page revision, so a stale selection cannot silently act on a
newer snapshot. All configured principals can read the declared maps; this
profile does not infer per-record view permissions.

Run `tools/check_collection_pages.py --cli PATH --out NEW_DIRECTORY` under the
host heavy lock with an owned target. It checks the generated authenticated
HTTP/SQLite path, sorted page concatenation, restart and selected-key staleness,
with compiled repeated-key, stale-revision and row-substitution controls.
`node tools/test_collection_page_form.mjs` checks the actual browser script's
key selection and refusal state. Records currently appear in canonical encoded
form; typed presentation, filters and joins remain future work.
