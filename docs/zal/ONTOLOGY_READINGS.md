# Ontology readings: one meaning, several levels

ZAL's ontology notation is exact on purpose. Names are JSON-quoted, each statement has one line and one fixed
template, and nothing is guessed from free text. That makes it reliable for a checker and awkward for a person.
`integrations/zal/zal_notation/ontology_readings.py` adds views above it, so a person can read and state the same
meaning at the level they are comfortable with:

| View | Use it to | Writable |
| --- | --- | --- |
| Questions | State meaning by choosing answers to closed questions | Yes: answers compile to a document |
| Plain reading | Understand what each thing is, what follows and why | No: it is computed from the classification |
| Diagram | See the same reasoning: what is stated, then each conclusion joined to its premises | No |
| Precise English | Read or write every statement in ordinary words | Yes: parses back to the identical document |
| Notation | The exact statement the checker reads | Yes: the source of truth |
| Formula | A compact description-logic view for technical readers | No |

Every writable view is checked by parsing it back, and Precise English that would not parse back to the identical
document is refused rather than shown. A sentence that matches no statement, or matches more than one, is refused
and never guessed. None of these views adds meaning or authority: classification stays with
`ontology.py`, and anything not concluded is unknown, not false.

## One example at every level

The [DeFi arithmetic example](../../integrations/zal/examples/ontology/defi_arithmetic.english.txt) declares a swap
balance and a signed profit and loss. In the notation, one rule reads:

```text
Axiom "wide-requirement": if an individual is "Amount" and has "usesRepresentation" some "FullWidth", then it is "NeedsWideArithmetic".
```

With the phrases of [its vocabulary](../../integrations/zal/examples/ontology/defi_arithmetic.vocabulary.json), the
same rule in Precise English is:

```text
wide-requirement: If X is an amount and X is represented as Y and Y is full width, then X needs wide arithmetic.
```

As a formula: `[wide-requirement] Amount ⊓ ∃usesRepresentation.FullWidth ⊑ NeedsWideArithmetic`. The plain reading
states the conclusion with its reasons:

> The swap balance is an amount. It is represented as u256. So it needs wide arithmetic, because it is an amount,
> it is represented as u256 and u256 is full width (rule wide-requirement).

The diagram draws the swap balance, then what is stated about it (an amount, represented as u256, and the fact
that u256 is full width, which is explained in u256's own drawing), then the conclusion, joined to those three
premises by its rule. A link that a rule concludes is treated the same way as a concluded class: it is read with
"So ..., because ..." and drawn as a conclusion, never as something stated. Conclusions follow the facts they rest
on.

## Vocabulary

A vocabulary (`zal.ontology-vocabulary/1`) gives names their phrases:

- a class phrase is a predicate: `"is an amount"`, `"needs wide arithmetic"`;
- an individual phrase is a noun phrase: `"the swap balance"`;
- a property phrase places `{subject}` first and `{object}` once: `"{subject} is represented as {object}"`.

Phrases use plain words separated by single spaces, or a quoted name. A name without a phrase gets one from its
spelling (`NeedsCare` becomes `needs care`, `Amount` becomes `is amount`), or its quoted name when that would
collide or start with a reserved word. A vocabulary is refused when two names share a phrase (plain phrases are
compared without case, quoted names exactly), when one individual phrase begins another, or when a phrase starts
with a reserved word. A quoted name is written with its braces escaped, so a name such as `"{object}"` is never
read as a placeholder. Rules are written with the variables X, Y, Z
and so on, so they never depend on individual phrases.

## Questions

A question template (`zal.ontology-questions/1`) has a base ontology and closed questions. Each option adds facts;
options of a choose-one question exclude each other and may state the same fact identifier. `compile_answers`
builds the document a set of answers states, and `recover_answers` returns the answers a document states. A
document that changes anything the questions do not ask about, or states only part of an option, is refused with a
reason, so a person never loses information by switching to the questions. A template is refused when its answers
could not be recovered exactly: when one option's facts contain another's, or when an option states nothing,
except a single such option of a choose-one question (such as "Not sure").

The catalogue workbench uses a template for its routing requests: what the request works on, what it should
answer, and whether all values are exact integers. "Not sure" is a valid answer; the route is then reported as not
established.

## Command line

From `integrations/zal`:

```sh
python3 -m zal_notation.ontology_readings --source examples/ontology/defi_arithmetic.english.txt \
    --vocabulary examples/ontology/defi_arithmetic.vocabulary.json --rung plain
python3 -m zal_notation.ontology_readings --source examples/ontology/defi_arithmetic.english.txt \
    --vocabulary examples/ontology/defi_arithmetic.vocabulary.json --rung precise > precise.txt
python3 -m zal_notation.ontology_readings --from-precise --source precise.txt \
    --vocabulary examples/ontology/defi_arithmetic.vocabulary.json
```

The last command prints the exact notation again. `--rung` accepts `formula`, `precise`, `plain`, `diagram` and
`all`; the last two print JSON. With a document that uses default phrases, `--rung precise --json` prints the
complete vocabulary that `--from-precise` needs. Precise English is printed only after it parses back to the
document, as in the bundle of all readings. A refused input exits 2 with its reason.

## What a reading establishes

Parsing back proves only that a reading and the document say the same thing in this profile: the same
declarations, rules and facts under the same identifiers. It does not check that a phrase describes its name well,
that the ontology matches a person's unstated intent, or anything about behaviour. Meaning is compared in a normal
form that ignores the order of declarations, statements and guards; two documents with different normal forms are
not thereby shown to mean different things.

Run the tests from `integrations/zal`:

```sh
python3 -m unittest zal_notation.tests.test_ontology_readings
```
