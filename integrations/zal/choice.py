"""Opt-in ZAL profile zal/finite-fsm-choice/1: the step-level "any" construct (finite any) and its finite judge.

A declared choice move at a rule outcome: the named chooser takes exactly one decision from the finite set the
predicate allows, each time the site is reached (`any[CHOOSER] ...`); `initially any[CHOOSER] ...` fixes one value
for the run. Tie-breaks are named policies outside the meaning. Inside a declared choice, determinacy is replaced
by existence (M2), class (M3) and robustness (M4); outside, the RW2 obligations are unchanged.

This module is new and outside the hashed checker closure of workflow.py, so every statement without the choice
header keeps its exact bytes, identity and check output (J1). It reuses the profile 2 and 3 parser, evaluator,
temporal checker and game solvers unchanged. Every verdict is finite checked on the declared domain, never proved.
No eval, model calls, I/O beyond the CLI, authority capabilities or production effect execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import itertools
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import behavior2  # noqa: E402
from behavior import NAME, Refusal, canonical, competing, obligation_record, source_lines  # noqa: E402
from behavior2 import (INTEGER, PROFILE_3, Expr, Input, Rule, Update, _Step, _outcome_data, combine,  # noqa: E402
                       holds, step_data, value_of)


PROFILE = "zal/finite-fsm-choice/1"
HEADER = {False: "zal 3 choice;", True: "ZAL version 3 with choice."}
CARRIER_HEADER = {False: "zal 3;", True: "ZAL version 3."}
# OWNER (2026-11-18T08:31Z): ⋔ is finite any, the construct built here; ⊛ is unbounded any, refused by name in
# this finite profile. Each surface word is one constant so the owner's choice changes every surface at once.
CHOICE_GLYPH = "⋔"
UNBOUNDED_GLYPH = "⊛"
TYPED_KEYWORD = "any"
UNBOUNDED_KEYWORD = "any_unbounded"
# The verb follows the chooser (lead default accepted by the owner, 2026-11-18): the caller is given a permission,
# "may choose any one" (the free-choice form); the system and players take a value, "chooses any one". One constant
# each; choice_phrase picks one, and a sentence with the other verb is refused (choice-verb).
CHOICE_PHRASE = "chooses any one"
CALLER_PHRASE = "may choose any one"
NOT_ALLOWED = "choice_not_allowed"
OBLIGATIONS_SCHEMA = "zal/choice-obligations/1"
OBLIGATIONS_SCOPE = "finite checked on the declared domain"
FRESH, RUN = "fresh", "run"
LIFETIME_WORDS = {FRESH: "each activation", RUN: "once per run"}
CALLER = "caller"
CHOOSERS = ("system", CALLER)
# Each choice domain is admitted exactly as one integer input's range is (behavior2.MAX_RANGE values), so a
# choice adds at most one input's worth of enumeration to the profile's existing caps; no new limit.
MAX_CANDIDATES = behavior2.MAX_RANGE
CHOICE_WORDS = frozenset({TYPED_KEYWORD, UNBOUNDED_KEYWORD, "where", *CHOOSERS, FRESH, "fixed", RUN, "mixed",
                          "returned", "policy", "secret", "catalog", "decision", "hides", "first", "last",
                          "greatest", "value"})
MIXED_EN = ", which may mix acceptance and rejection"
RETURNED_EN = ", reporting the chosen value"
POLICY_RULES = ("first", "last", "least", "greatest")

DETERMINACY_MEANING = ("Outside a declared choice, at most one rule or choice site is enabled; a choice site counts "
                       "as one rule; rule order gives no precedence.")
EXISTENCE_MEANING = ("At least one decision: the enabled rule's outcome within range, the explicit default when "
                     "nothing is enabled, or a nonempty allowed set where a choice site is enabled (the default "
                     "never fills an empty choice).")
CLASS_MEANING = ("Every allowed decision of an enabled choice site has one business class, unless the site "
                 "declares mixed.")
ROBUSTNESS_MEANING = ("Every invariant, requirement, temporal property and game holds on every run that takes any "
                      "allowed decision at each fresh site, and for every allowed value of each initially-any "
                      "choice; a game choice belongs to the forcing player only when that player is its chooser.")
TWO_RUN_MEANING = ("For each declared secret input, on equal public inputs every public decision possible with one "
                   "secret value is possible with every other (one step, both directions).")
LOWERING_MEANING = ("The named selector is total on the active admissible inputs, every selected decision is in "
                    "the allowed set, and the lowered dispatcher returns exactly that decision.")
DETERMINACY_DOMAIN = "every declared configuration, event and context"
ADMISSIBLE_DOMAIN = "every admissible configuration (each invariant holds), event and context"


class ChoiceRefusal(Refusal):
    """A named refusal of the choice profile; `code` names it and `details` carries any witness."""

    def __init__(self, code, message, *, details=None, location=None):
        super().__init__(f"{code}: {message}", location=location)
        self.code, self.details = code, details


def _refuse(code, message, **details):
    raise ChoiceRefusal(code, message, details=details or None)


@dataclass(frozen=True)
class Candidate:
    label: str
    target: str | None
    reason: str | None
    updates: tuple
    binding: tuple = ()

    def data(self):
        return [self.label, self.target, self.reason, [u.data() for u in self.updates], [list(b) for b in self.binding]]


@dataclass(frozen=True)
class Catalog:
    name: str
    member: str
    entries: tuple  # Candidate, sorted by label

    def data(self):
        return [self.name, self.member, [c.data() for c in self.entries]]


@dataclass(frozen=True)
class Site:
    id: str
    source: str
    event: str
    guard: Expr
    chooser: str
    form: str  # "catalog" or "field"
    binder: str
    where: Expr
    candidates: tuple
    catalog: str | None = None
    low: int | None = None
    high: int | None = None
    template: tuple | None = None  # (target, reason, updates) of the field form
    mixed: bool = False
    returned: bool = False
    lifetime: str = FRESH
    member: str | None = None  # the catalog's member noun, for the controlled English
    rules: tuple = field(default=(), compare=False, repr=False)

    def data(self):
        return {"id": self.id, "source": self.source, "event": self.event, "guard": self.guard.data(),
                "chooser": self.chooser, "lifetime": self.lifetime, "form": self.form, "binder": self.binder,
                "catalog": self.catalog, "range": None if self.low is None else [self.low, self.high],
                "where": self.where.data(), "mixed": self.mixed, "returned": self.returned,
                "candidates": [c.data() for c in self.candidates]}


@dataclass(frozen=True)
class InitialChoice:
    name: str
    chooser: str
    low: int
    high: int
    where: Expr
    lifetime: str = RUN

    def data(self):
        return [self.name, self.chooser, self.lifetime, self.low, self.high, self.where.data()]

    def allowed(self):
        return [v for v in range(self.low, self.high + 1) if holds(self.where, _Step(None, {}, None, {self.name: v}))]


@dataclass(frozen=True)
class Policy:
    name: str
    site: str
    rule: str
    term: Expr | None = None

    def data(self):
        return {"name": self.name, "site": self.site, "rule": self.rule,
                "term": None if self.term is None else self.term.data()}

    @property
    def revision(self):
        return hashlib.sha256(canonical(self.data()).encode()).hexdigest()


@dataclass(frozen=True)
class Secret:
    name: str
    input: str

    def data(self):
        return [self.name, self.input]


@dataclass(frozen=True)
class ChoiceMachine:
    base: behavior2.FiniteStateMachine
    catalogs: tuple
    sites: tuple
    initial_choices: tuple
    policies: tuple
    secrets: tuple

    def __post_init__(self):
        index = {}
        for site in self.sites:
            index.setdefault((site.source, site.event), []).append(site)
        object.__setattr__(self, "_site_index", {k: tuple(v) for k, v in index.items()})

    def data(self):
        """The meaning: everything except the named policies, which are implementation choices."""
        return {"profile": PROFILE, "base": self.base.data(), "catalogs": [c.data() for c in self.catalogs],
                "sites": [s.data() for s in self.sites], "initially": [c.data() for c in self.initial_choices],
                "secrets": [s.data() for s in self.secrets]}

    def policy_data(self):
        return [p.data() for p in self.policies]

    @property
    def revision(self):
        return hashlib.sha256(canonical(self.data()).encode()).hexdigest()

    def site(self, site_id):
        found = next((s for s in self.sites if s.id == site_id), None)
        if found is None:
            _refuse("choice-unknown-site", f"no choice site {site_id}")
        return found

    def policy(self, name):
        found = next((p for p in self.policies if p.name == name), None)
        if found is None:
            _refuse("choice-unknown-policy", f"no policy {name}")
        return found

    @property
    def run_binders(self):
        return {c.name for c in self.initial_choices}

    def render(self, english=False):
        return render(self, english)


# ------------------------------------------------------------------------------------------------- rendering

def _outcome_text(target, reason, updates, english):
    if target is None:
        return f"reject because {reason} and keep the state unchanged" if english else f"reject {reason} unchanged"
    if english:
        changes = " and ".join(u.render(True) for u in updates)
        return f"move to {target}" + (f" with {changes}" if changes else "")
    return ", ".join([f"accept {target}", *[u.render() for u in updates]])


def _chooser_text(chooser):
    return chooser


def choice_phrase(chooser):
    """The controlled-English verb phrase of a choice made by `chooser`."""
    return CALLER_PHRASE if chooser == CALLER else CHOICE_PHRASE


def _check_verb(chooser, phrase, where):
    if phrase != choice_phrase(chooser):
        _refuse("choice-verb", f"{where}: the {chooser} {choice_phrase(chooser)}; \"{phrase}\" is the verb of "
                f"{'the caller' if phrase == CALLER_PHRASE else 'the system and players'}")


def _site_line(site, english):
    if english:
        head = (f"Rule {site.id}: when the state is {site.source} and the event is {site.event}, "
                f"if {site.guard.render(True)}, the {_chooser_text(site.chooser)} {choice_phrase(site.chooser)} ")
        flags = (MIXED_EN if site.mixed else "") + (RETURNED_EN if site.returned else "")
        if site.form == "catalog":
            return head + f"{site.member} {site.binder} such that {site.where.render(True)}{flags}."
        target, reason, updates = site.template
        return (head + f"{site.binder} from {site.low} to {site.high} such that {site.where.render(True)}{flags}; "
                f"then {_outcome_text(target, reason, updates, True)}.")
    head = f"rule {site.id}: {site.source} + {site.event} [{site.guard.render()}] -> {TYPED_KEYWORD}[{site.chooser}] "
    flags = (", mixed" if site.mixed else "") + (", returned" if site.returned else "")
    if site.form == "catalog":
        return head + f"{site.binder} in {site.catalog} where {site.where.render()}{flags};"
    target, reason, updates = site.template
    return (head + f"{site.binder} in {site.low}..={site.high} where {site.where.render()}{flags}: "
            f"{_outcome_text(target, reason, updates, False)};")


def _policy_line(policy, english):
    if english:
        what = f"the value {policy.term.render(True)}" if policy.rule == "value" else f"the {policy.rule} allowed decision"
        return f"Policy {policy.name} for {policy.site}: take {what}."
    what = f"value {policy.term.render()}" if policy.rule == "value" else policy.rule
    return f"policy {policy.name} for {policy.site}: {what};"


def _initial_line(item, english):
    if english:
        return (f"Initially, the {_chooser_text(item.chooser)} {choice_phrase(item.chooser)} {item.name} from {item.low} to "
                f"{item.high} such that {item.where.render(True)}, to keep for this run.")
    return f"initially {TYPED_KEYWORD}[{item.chooser}] {item.name} in {item.low}..={item.high} where {item.where.render()};"


def _binder_input_line(name, low, high, english):
    return (f"The input {name} is an integer from {low} to {high} inclusive." if english
            else f"input {name} in {low}..={high};")


def render(model, english=False):
    binder_lines = {_binder_input_line(c.name, c.low, c.high, english): c for c in model.initial_choices}
    lines, placed = [], False
    for line in model.base.render(english).splitlines():
        if line == CARRIER_HEADER[english]:
            lines.append(HEADER[english])
        elif line in binder_lines:
            if not placed:
                lines.extend(_initial_line(c, english) for c in model.initial_choices)
                placed = True
        else:
            lines.append(line)
    for catalog in model.catalogs:
        lines.append(f"Catalog {catalog.name}: each decision is one {catalog.member}." if english
                     else f"catalog {catalog.name}: {catalog.member};")
        for entry in catalog.entries:
            outcome = _outcome_text(entry.target, entry.reason, entry.updates, english)
            lines.append(f"Decision {entry.label} in {catalog.name}: {outcome}." if english
                         else f"decision {entry.label} in {catalog.name}: {outcome};")
    lines += [_site_line(site, english) for site in model.sites]
    lines += [_policy_line(p, english) for p in model.policies]
    lines += [f"Secret {s.name}: the input {s.input} is hidden from every observer." if english
              else f"secret {s.name}: hides {s.input};" for s in model.secrets]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------------------- parsing

# The group of the verb phrase in the English patterns that name a chooser (the chooser is the group before it).
VERB_GROUP = {"initially": 1, "site": 5}


def _patterns(english):
    phrase = "(" + "|".join(map(re.escape, (CHOICE_PHRASE, CALLER_PHRASE))) + ")"
    if english:
        return {
            "catalog": rf"Catalog ({NAME}): each decision is one ({NAME})\.",
            "decision": rf"Decision ({NAME}) in ({NAME}): (move to .+|reject because .+)\.",
            "policy": rf"Policy ({NAME}) for ({NAME}): take (?:the ({NAME}) allowed decision|the value (.+))\.",
            "secret": rf"Secret ({NAME}): the input ({NAME}) is hidden from every observer\.",
            "initially": rf"Initially, the ({NAME}) {phrase} ({NAME}) from ({INTEGER}) to ({INTEGER}) such that (.+), "
                         r"to keep for this run\.",
            "site": rf"Rule ({NAME}): when the state is ({NAME}) and the event is ({NAME}), if (.+?), "
                    rf"the ({NAME}) {phrase} (.+)\.",
        }
    return {
        "catalog": rf"catalog ({NAME}): ({NAME});",
        "decision": rf"decision ({NAME}) in ({NAME}): (.+);",
        "policy": rf"policy ({NAME}) for ({NAME}): (?:({NAME})|value (.+));",
        "secret": rf"secret ({NAME}): hides ({NAME});",
        "initially": rf"initially ({re.escape(TYPED_KEYWORD)}\b.*?) ({NAME}) in ({INTEGER})\.\.=({INTEGER}) where (.+);",
        "site": rf"rule ({NAME}): ({NAME}) \+ ({NAME}) \[(.+?)\] -> ({TYPED_KEYWORD}\b.*);",
    }


def _chooser_slot(text):
    """The bracket after `any`: exactly one chooser; lifetime comes from the position, never from a slot."""
    match = re.fullmatch(rf"{re.escape(TYPED_KEYWORD)}(\s*\[(.*?)\])?\s*(.*)", text)
    if not match or match[1] is None:
        _refuse("choice-bare-any", f"a choice needs its chooser in brackets: {TYPED_KEYWORD}[system], {TYPED_KEYWORD}[caller] or {TYPED_KEYWORD}[PLAYER]")
    slots = [item.strip() for item in match[2].split(",")] if match[2].strip() else []
    if not slots or not slots[0]:
        _refuse("choice-missing-chooser", f"name who chooses: {TYPED_KEYWORD}[system], {TYPED_KEYWORD}[caller] or {TYPED_KEYWORD}[PLAYER]")
    if len(slots) > 1:
        if "fixed" in slots[1:]:
            _refuse("choice-per-input-fixed", "a choice fixed per input (same request, same answer) has no check "
                    "yet; use a fresh site or initially any")
        _refuse("choice-slot", "the bracket names only the chooser; the lifetime comes from the position")
    return slots[0], match[3]


def parse(text, syntax="symbolic"):
    if not isinstance(text, str):
        _refuse("choice-source", "source must be text")
    if UNBOUNDED_GLYPH in text or re.search(rf"\b{UNBOUNDED_KEYWORD}\b", text):
        _refuse("choice-unbounded", "unbounded choice needs a proof route; this finite profile checks only a "
                "finite declared set (finite any)")
    if CHOICE_GLYPH in text:
        _refuse("choice-formula-in-source", f"{CHOICE_GLYPH} is the formula rung; the source spells it any[...]")
    if syntax not in ("symbolic", "english"):
        _refuse("choice-source", "choose symbolic or english syntax")
    english = syntax == "english"
    lines = source_lines(text)
    if not lines or lines[0][2] != HEADER[english]:
        _refuse("choice-header", f"the choice profile starts with `{HEADER[english]}`")
    if len(lines) > behavior2.MAX_STATEMENTS:
        _refuse("choice-source", f"source exceeds {behavior2.MAX_STATEMENTS} statements (the profile's statement cap)")
    patterns = _patterns(english)
    carrier, found = [], {key: [] for key in patterns}
    for number, (physical, column, line) in enumerate(lines, 1):
        if number == 1:
            carrier.append(CARRIER_HEADER[english])
            continue
        for key, pattern in patterns.items():
            match = re.fullmatch(pattern, line)
            if match:
                groups = match.groups()
                if english and key in VERB_GROUP:  # the chooser and its verb phrase; the verb must follow the chooser
                    chooser, phrase = groups[VERB_GROUP[key] - 1], groups[VERB_GROUP[key]]
                    _check_verb(chooser, phrase, f"statement {number}")
                    groups = groups[:VERB_GROUP[key]] + groups[VERB_GROUP[key] + 1:]
                found[key].append((groups, (physical, column)))
                if key == "initially":
                    carrier.append(_binder_input_line(groups[1], groups[2], groups[3], english))
                break
        else:
            if ((re.search(rf"\b{TYPED_KEYWORD}\b", line) and not english)
                    or (english and any(p in line for p in (CHOICE_PHRASE, CALLER_PHRASE)))):
                _refuse("choice-without-site", f"statement {number}: a choice is a move at a rule outcome or "
                        "an initially declaration; it cannot stand in a law, guard or formula")
            carrier.append(line)
    base = behavior2.parse("\n".join(carrier) + "\n", syntax)
    return _elaborate(base, found, english)


def _valid_name(name, declared):
    if not re.fullmatch(NAME, name) or name in behavior2.RESERVED or name in CHOICE_WORDS:
        _refuse("choice-name", f"{name} is not an admissible name here")
    if name in declared:
        _refuse("choice-name", f"{name} is already declared")


def _choosers(base):
    players = {name for name, _ in base.players}
    if players & set(CHOOSERS):
        _refuse("choice-reserved-chooser", "system and caller are choosers, not player names")
    return {*CHOOSERS, *players}


def _elaborate(base, found, english):
    states = set(base.states)
    declarations = base.declarations
    declared = {base.name, base.default, *base.states, *base.events, *base.facts, *declarations["inputs"],
                *declarations["variables"], *[r.id for r in base.rules], *[n for n, _ in base.invariants],
                *[n for n, _ in base.requirements], *[n for n, _ in base.fairness], *[n for n, _ in base.properties],
                *[g[0] for g in base.games], *[p for p, _ in base.players]}
    choosers = _choosers(base)
    used = set(declared)
    catalogs, members = {}, {}
    for (name, member), _ in found["catalog"]:
        _valid_name(name, used)
        used.add(name)
        if member in members.values():
            _refuse("choice-name", f"catalog member noun {member} is used twice")
        catalogs[name], members[name] = [], member
    labels = set()
    for (label, catalog, outcome), location in found["decision"]:
        if catalog not in catalogs:
            _refuse("choice-unknown-catalog", f"decision {label} names no declared catalog {catalog}")
        _valid_name(label, used | labels)
        labels.add(label)
        target, reason, updates = behavior2._outcome_parts(label, outcome, english, declarations, states, PROFILE_3)
        catalogs[catalog].append(Candidate(label, target, reason, updates))
    catalog_values = []
    for name in sorted(catalogs):
        entries = tuple(sorted(catalogs[name], key=lambda c: c.label))
        if not entries or len(entries) > MAX_CANDIDATES:
            _refuse("choice-catalog-size", f"catalog {name} needs 1..{MAX_CANDIDATES} decisions")
        catalog_values.append(Catalog(name, members[name], entries))
    by_member = {c.member: c for c in catalog_values}
    by_name = {c.name: c for c in catalog_values}
    used |= labels
    initial = []
    for groups, location in found["initially"]:
        if english:
            chooser, name, low, high, where_text = groups
        else:
            chooser, rest = _chooser_slot(groups[0])
            if rest:
                _refuse("choice-bare-any", f"initially {TYPED_KEYWORD}[CHOOSER] NAME in LOW..=HIGH where PREDICATE")
            name, low, high, where_text = groups[1:]
        if chooser not in choosers or chooser == "caller":
            _refuse("choice-unknown-chooser", f"initially any needs the system or a declared player, not {chooser}")
        where = behavior2.parse_formula(where_text, {"facts": set(), "inputs": {name}, "variables": set(),
                                                     "states": set(), "events": set()}, "guard", english)
        item = InitialChoice(name, chooser, int(low), int(high), where)
        if not item.allowed():
            _refuse("choice-empty-initial", f"initially any {name}: no value satisfies its predicate")
        initial.append(item)
    if len({c.chooser for c in initial}) > 1:
        _refuse("choice-mixed-initial-choosers", "every initially-any choice of one statement has one chooser")
    sites = []
    for groups, location in found["site"]:
        if english:
            rid, source, event, guard_text, chooser, rest = groups
        else:
            rid, source, event, guard_text, outcome = groups
            chooser, rest = _chooser_slot(outcome)
        if chooser not in choosers:
            _refuse("choice-unknown-chooser", f"site {rid}: {chooser} is not system, caller or a declared player")
        _valid_name(rid, used)
        used.add(rid)
        if source not in states or event not in base.events:
            _refuse("choice-site", f"site {rid} refers to an undeclared state or event")
        guard = behavior2.parse_formula(guard_text, declarations, "guard", english)
        sites.append(_site(rid, source, event, guard, chooser, rest, english, base, by_member, by_name, used))
    sites.sort(key=lambda s: s.id)
    site_ids = {s.id for s in sites}
    policies = []
    for groups, location in found["policy"]:
        name, site_id, rule, term_text = groups
        _valid_name(name, used)
        used.add(name)
        if site_id not in site_ids:
            _refuse("choice-policy-unknown-site", f"policy {name} names no choice site {site_id}")
        site = next(s for s in sites if s.id == site_id)
        term = None
        if term_text is not None:
            rule = "value"
            parser = behavior2._Parser(term_text, declarations, english)
            term = parser.term()
            if parser.index != len(parser.tokens):
                _refuse("choice-policy", f"policy {name}: unexpected token {parser.peek()}")
            behavior2.admit_formula(term, declarations, "guard")
        elif rule not in POLICY_RULES:
            _refuse("choice-policy", f"policy {name}: use first, last, least, greatest or value TERM")
        elif rule in ("least", "greatest") and site.form != "field":
            _refuse("choice-policy", f"policy {name}: least and greatest order a field; a catalog uses first or last")
        policies.append(Policy(name, site_id, rule, term))
    secrets = []
    for (name, item), _ in found["secret"]:
        _valid_name(name, used)
        used.add(name)
        if item not in declarations["inputs"] or item in {c.name for c in initial}:
            _refuse("choice-secret", f"secret {name}: {item} is not a declared input")
        secrets.append(Secret(name, item))
    return ChoiceMachine(base, tuple(catalog_values), tuple(sites), tuple(sorted(initial, key=lambda c: c.name)),
                         tuple(sorted(policies, key=lambda p: p.name)), tuple(sorted(secrets, key=lambda s: s.name)))


def _flags(text, english):
    words = {MIXED_EN: "mixed", RETURNED_EN: "returned"} if english else {", mixed": "mixed", ", returned": "returned"}
    found = set()
    while text:
        key = next((k for k in words if text.startswith(k)), None)
        if key is None or words[key] in found:
            _refuse("choice-form", "flags are mixed and returned, each at most once")
        found.add(words[key])
        text = text[len(key):]
    return "mixed" in found, "returned" in found


def _site(rid, source, event, guard, chooser, rest, english, base, by_member, by_name, used):
    declarations = base.declarations
    states = set(base.states)
    if english:
        field_form = re.fullmatch(rf"({NAME}) from ({INTEGER}) to ({INTEGER}) such that (.+?)"
                                  rf"((?:{re.escape(MIXED_EN)}|{re.escape(RETURNED_EN)})*); then (.+)", rest)
        catalog_form = re.fullmatch(rf"({NAME}) ({NAME}) such that (.+?)((?:{re.escape(MIXED_EN)})?)", rest)
    else:
        field_form = re.fullmatch(rf"({NAME}) in ({INTEGER})\.\.=({INTEGER}) where (.+?)((?:, mixed|, returned)*): (.+)",
                                  rest)
        catalog_form = re.fullmatch(rf"({NAME}) in ({NAME}) where (.+?)((?:, mixed)?)", rest)
    if field_form:
        binder, low, high, where_text, flags, outcome = field_form.groups()
        low, high = int(low), int(high)
        _valid_name(binder, used)
        if not low <= high or high - low + 1 > MAX_CANDIDATES:
            _refuse("choice-range", f"site {rid}: a choice range holds 1..{MAX_CANDIDATES} values")
        mixed, returned = _flags(flags, english)
        scoped = {**declarations, "inputs": set(declarations["inputs"]) | {binder}}
        where = behavior2.parse_formula(where_text, scoped, "step", english)
        template = behavior2._outcome_parts(rid, outcome, english, scoped, states, PROFILE_3)
        target, reason, updates = template
        candidates = tuple(Candidate(f"{binder}={value}", target, reason, updates, ((binder, value),))
                           for value in range(low, high + 1))
        return _with_rules(Site(rid, source, event, guard, chooser, "field", binder, where, candidates, None, low,
                                high, template, mixed, returned))
    if catalog_form:
        if english:
            member, binder, where_text, flags = catalog_form.groups()
            catalog = by_member.get(member)
        else:
            binder, name, where_text, flags = catalog_form.groups()
            catalog = by_name.get(name)
        if catalog is None:
            _refuse("choice-unknown-catalog", f"site {rid} names no declared catalog")
        _valid_name(binder, used)
        mixed, _ = _flags(flags, english)
        where = behavior2.parse_formula(where_text, declarations, "step", english)
        return _with_rules(Site(rid, source, event, guard, chooser, "catalog", binder, where, catalog.entries,
                                catalog.name, None, None, None, mixed, False, FRESH, catalog.member))
    _refuse("choice-form", f"site {rid}: {TYPED_KEYWORD}[CHOOSER] NAME in CATALOG where PREDICATE, or "
            f"{TYPED_KEYWORD}[CHOOSER] NAME in LOW..=HIGH where PREDICATE: OUTCOME")


def _with_rules(site):
    rules = tuple(Rule(site.id, site.source, site.event, behavior2.TRUE, c.target, c.reason, c.updates)
                  for c in site.candidates)
    object.__setattr__(site, "rules", rules)
    return site


def _read_source(path):
    """The text of a source file, or a refusal by name (choice-source-unreadable) carrying the path."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        reason = error.strerror if isinstance(error, OSError) and error.strerror else type(error).__name__
        _refuse("choice-source-unreadable", f"{path}: {reason}", path=str(path))


def load(path):
    text = _read_source(path)
    first = next((line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")), "")
    model = parse(text, "english" if first == HEADER[True] else "symbolic")
    return model


# ------------------------------------------------------------------------------------------------ semantics

class _ChoiceStep(_Step):
    __slots__ = ("choice", "site")

    def __init__(self, state, values, event, context):
        super().__init__(state, values, event, context)
        self.choice = self.site = None


def _needs_post(node):
    return isinstance(node, Expr) and (node.op in {"var_next", "state_next", "accepted"}
                                       or any(_needs_post(a) for a in node.args))


def _public(step, site=None):
    result = {"class": "Accept" if step.accepted else "Reject", "state": step.post_state,
              "variables": dict(step.post_values), "reason": step.reason}
    if site is not None and site.returned:
        result["returned"] = {site.binder: dict(next(c.binding for c in site.candidates if c.label == step.choice))[site.binder]}
    return result


def _decision(step, site):
    return {**_public(step, site), "label": step.choice}


def _evaluate(model, state, values, event, context):
    """('overlap', rules, sites) | ('trap', rule, variable, value) | ('step', step) | ('choice', site, allowed, info)."""
    base = model.base
    probe = _Step(state, values, event, context)
    rules = [r for r in base._index.get((state, event), ()) if holds(r.guard, probe)]
    sites = [s for s in model._site_index.get((state, event), ()) if holds(s.guard, probe)]
    if len(rules) + len(sites) > 1:
        return ("overlap", rules, sites)
    if not sites:
        return base._settle(_ChoiceStep(state, values, event, context), rules[0] if rules else None, state, values)
    site = sites[0]
    allowed, trapped, allowed_traps = [], [], []
    post_free = not _needs_post(site.where)
    for candidate, rule in zip(site.candidates, site.rules):
        scoped = {**context, **dict(candidate.binding)}
        step = _ChoiceStep(state, values, event, scoped)
        result = base._settle(step, rule, state, values)
        if result[0] == "trap":
            trapped.append(candidate.label)
            if post_free and holds(site.where, _Step(state, values, event, scoped)):
                allowed_traps.append((candidate.label, result[2], result[3]))
            continue
        step.choice, step.site = candidate.label, site.id
        if holds(site.where, step):
            step.context = dict(context)
            allowed.append(step)
    return ("choice", site, allowed, {"tried": [c.label for c in site.candidates], "trapped": trapped,
                                      "allowed_traps": allowed_traps})


def _witness(state, values, event, context):
    return {"state": state, "variables": dict(values), "event": event, "context": dict(context)}


def _validate(model, state, variables, event, context):
    model.base._validate_input(state, variables, event, context)


def decide_all(model, state, variables, event, context):
    """Every decision the statement allows at one input, with the enabled site or rule."""
    _validate(model, state, variables, event, context)
    result = _evaluate(model, state, dict(variables), event, dict(context))
    if result[0] == "overlap":
        _refuse("choice-overlap", "overlapping rules or sites; no precedence is implied",
                rules=[r.id for r in result[1]] + [s.id for s in result[2]])
    if result[0] == "trap":
        _refuse("choice-trap", f"rule {result[1].id} would set {result[2]} to {result[3]}")
    if result[0] == "step":
        return {"site": None, "decisions": [_outcome_data(result[1])]}
    _, site, allowed, info = result
    return {"site": site.id, "decisions": [_decision(s, site) for s in allowed], "tried": info["tried"]}


def answers(model, site_id, state, variables, event, context):
    """The allowed full decisions of one site at one input; empty when the site is not enabled there."""
    model.site(site_id)
    found = decide_all(model, state, variables, event, context)
    return found["decisions"] if found["site"] == site_id else []


def _contexts(model, fixed=None):
    for context in model.base.contexts():
        if fixed is None:
            if all(context[c.name] in c.allowed() for c in model.initial_choices):
                yield context
        elif all(context[name] == value for name, value in fixed.items()):
            yield context


def _admissible(model, state, values):
    return behavior2.configuration_invariant_failure(model.base, state, values) is None


def _domain(model, fixed=None, admissible_only=True):
    contexts = list(_contexts(model, fixed))
    for state, values in model.base.configurations():
        if admissible_only and not _admissible(model, state, values):
            continue
        for event in model.base.events:
            for context in contexts:
                yield state, values, event, context


def relation_rows(model):
    """Every admissible input with its allowed set of public decisions, in canonical order."""
    rows = []
    for state, values, event, context in _domain(model):
        result = _evaluate(model, state, values, event, context)
        if result[0] == "choice":
            site = result[1]
            found = sorted({canonical(_public(s, site)) for s in result[2]})
            rows.append([canonical(_witness(state, values, event, context)), site.id, found])
        elif result[0] == "step":
            rows.append([canonical(_witness(state, values, event, context)), None,
                         [canonical(_public(result[1]))]])
        else:
            rows.append([canonical(_witness(state, values, event, context)), None, [result[0]]])
    return rows


def relation_key(model):
    """Equal iff the tagged relations are equal: interface (site, chooser, lifetime) and rows of full decisions."""
    if isinstance(model, behavior2.FiniteStateMachine):
        rows = []
        for state, values, event, context in model.inputs_domain():
            if behavior2.configuration_invariant_failure(model, state, values) is not None:
                continue
            result = model.outcome(state, values, event, context)
            outcome = canonical(_public(result[1])) if result[0] == "step" else result[0]
            rows.append([canonical(_witness(state, values, event, context)), None, [outcome]])
        interface = []
    else:
        rows = relation_rows(model)
        interface = [[s.id, s.source, s.event, s.chooser, s.lifetime] for s in model.sites]
        interface += [[c.name, c.chooser, c.lifetime, c.allowed()] for c in model.initial_choices]
    return hashlib.sha256(canonical({"schema": "zal/choice-relation/1", "interface": interface,
                                     "rows": rows}).encode()).hexdigest()


# ------------------------------------------------------------------------------------------------- the check

def checker_identity():
    """The reused ZAL closure identity plus this profile's own source."""
    import workflow
    digest = hashlib.sha256(b"zal/choice-checker/1\0")
    digest.update(workflow.checker_identity().encode())
    for name in ("choice.py", "choice_surfaces.py"):
        path = HERE / name
        digest.update(name.encode() + b"\0" + (path.read_bytes() if path.exists() else b""))
    return digest.hexdigest()


class _ChoiceGraph(behavior2._Graph):
    """The complete allowed step table and the reachable configuration graph of one choice function."""

    def __init__(self, model, fixed):
        super().__init__(model.base)
        self.choice_model = model
        self.contexts = list(_contexts(model, fixed))
        self.tuples = len(self.configs) * len(model.base.events) * len(self.contexts)


def _choice_functions(model):
    if not model.initial_choices:
        return [None]
    names = [c.name for c in model.initial_choices]
    return [dict(zip(names, values)) for values in itertools.product(*[c.allowed() for c in model.initial_choices])]


def _select(model, policy, state, values, event, context, allowed_labels=None):
    site = model.site(policy.site)
    if allowed_labels is None:
        result = _evaluate(model, state, values, event, context)
        allowed_labels = [s.choice for s in result[2]] if result[0] == "choice" and result[1].id == site.id else []
    order = [c.label for c in site.candidates if c.label in allowed_labels]
    if policy.rule in ("first", "least"):
        return order[0] if order else None
    if policy.rule in ("last", "greatest"):
        return order[-1] if order else None
    value = value_of(policy.term, _Step(state, values, event, context))
    if site.form == "field":
        return f"{site.binder}={value}"
    return site.candidates[value].label if 0 <= value < len(site.candidates) else f"#{value}"


def _build_graph(model, fixed, selectors=None):
    graph = _ChoiceGraph(model, fixed)
    steps = [[] for _ in graph.configs]
    for ci, (state, _) in enumerate(graph.configs):
        values = graph.value_dicts[ci]
        for event in model.base.events:
            for context in graph.contexts:
                result = _evaluate(model, state, values, event, context)
                if result[0] == "step":
                    chosen = [result[1]]
                elif result[0] == "choice":
                    chosen = result[2]
                    if selectors and result[1].id in selectors:
                        label = selectors[result[1].id](state, values, event, context, [s.choice for s in chosen])
                        chosen = [s for s in chosen if s.choice == label]
                else:
                    continue
                for step in chosen:
                    step.pre = ci
                    step.post = graph.index[(step.post_state, tuple(step.post_values[n] for n in graph.names))]
                    steps[ci].append(step)
    graph.explore(steps)
    return graph


def _decision_obligations(model):
    """M1 determinacy, M2 existence and M3 class from one enumeration of the declared domain."""
    overlap = empty = mixed = None
    inputs = admitted = active = 0
    for state, values, event, context in _domain(model, admissible_only=False):
        inputs += 1
        ok = _admissible(model, state, values)
        admitted += ok
        result = _evaluate(model, state, values, event, context)
        if result[0] == "overlap":
            if overlap is None:
                overlap = (state, values, event, context, result)
            continue
        if not ok:
            continue
        if result[0] == "trap" and empty is None:
            _, rule, variable, value = result
            empty = {"kind": "range-trap", "witness": _witness(state, values, event, context),
                     "decisions": [], "rules": [behavior2._rule_decision(model.base, rule, state, values, event, context)]}
        if result[0] != "choice":
            continue
        active += 1
        _, site, allowed, info = result
        if empty is None and info["allowed_traps"]:
            label, variable, value = info["allowed_traps"][0]
            empty = {"kind": "allowed-candidate-leaves-range", "site": site.id, "label": label,
                     "variable": variable, "value": value, "witness": _witness(state, values, event, context)}
        elif empty is None and not allowed:
            empty = {"kind": "empty-active-choice", "site": site.id, "witness": _witness(state, values, event, context),
                     "decisions": [], "candidates_tried": info["tried"], "candidates_outside_range": info["trapped"]}
        classes = {s.accepted for s in allowed}
        if mixed is None and len(classes) > 1 and not site.mixed:
            accept = next(s for s in allowed if s.accepted)
            reject = next(s for s in allowed if not s.accepted)
            mixed = {"site": site.id, "witness": _witness(state, values, event, context),
                     "accept": _decision(accept, site), "reject": _decision(reject, site)}
    if overlap is None:
        determinacy = obligation_record(DETERMINACY_MEANING, DETERMINACY_DOMAIN, inputs)
    else:
        state, values, event, context, (_, rules, sites) = overlap
        competitors = [behavior2._rule_decision(model.base, r, state, values, event, context) for r in rules]
        for site in sites:
            allowed = _evaluate_site_only(model, site, state, values, event, context)
            competitors.append({"rule": site.id, "outcome": {"class": "Choice", "site": site.id,
                                                             "decisions": allowed}})
        determinacy = obligation_record(DETERMINACY_MEANING, DETERMINACY_DOMAIN, inputs,
                                        competing(_witness(state, values, event, context),
                                                  sorted(competitors, key=lambda item: item["rule"])))
    existence = obligation_record(EXISTENCE_MEANING, ADMISSIBLE_DOMAIN, admitted, empty)
    existence["active_inputs"] = active
    for item in model.initial_choices:
        if not item.allowed():
            existence.update(status="refuted", kind="empty-initial-choice", site=item.name)
    klass = obligation_record(CLASS_MEANING, ADMISSIBLE_DOMAIN, active, mixed)
    return determinacy, existence, klass


def _evaluate_site_only(model, site, state, values, event, context):
    single = ChoiceMachine(model.base.__class__(**{**_machine_fields(model.base), "rules": ()}), model.catalogs,
                           (site,), model.initial_choices, (), ())
    result = _evaluate(single, state, values, event, context)
    return [_decision(s, site) for s in result[2]] if result[0] == "choice" else []


def _machine_fields(machine):
    return {name: getattr(machine, name) for name in behavior2.FiniteStateMachine.__dataclass_fields__}


def _owner_of_choice(model, site_id, player):
    site = model.site(site_id)
    return 0 if site.chooser == player else 1


def _choice_game_graph(graph, model, player):
    """behavior2._game_graph with one more layer: a choice node for each site owned by the forcing player."""
    base = model.base
    state_owner = {state: owner for owner, states in base.players for state in states}
    config_index = {ci: index for index, ci in enumerate(graph.order)}
    descriptors = [("configuration", graph.configs[ci][0], tuple(zip(graph.names, graph.configs[ci][1])))
                   for ci in graph.order]
    owners = [0 if state_owner[graph.configs[ci][0]] == player else 1 for ci in graph.order]
    successors = [[] for _ in graph.order]
    has_context = bool(base.facts or base.inputs)

    def add(owner, descriptor, targets):
        owners.append(owner)
        descriptors.append(descriptor)
        successors.append(list(targets))
        return len(owners) - 1

    for ci in graph.order:
        source, state = config_index[ci], graph.configs[ci][0]
        pairs = tuple(zip(graph.names, graph.configs[ci][1]))
        groups = {}
        for step in graph.steps[ci]:
            groups.setdefault((step.event, canonical(step.context)), []).append(step)

        def targets(group, event):
            site = group[0].site
            if site is not None and len(group) > 1 and _owner_of_choice(model, site, player) == 0:
                return [add(0, ("choice", state, pairs, event, site), [config_index[s.post] for s in group])]
            return [config_index[s.post] for s in group]

        def opponent_choice(group):
            return group[0].site is not None and len(group) > 1 and _owner_of_choice(model, group[0].site, player) == 1

        if state_owner[state] == player:
            for event in base.events:
                event_groups = [g for (e, _), g in groups.items() if e == event]
                if not event_groups:
                    continue
                reached = [t for g in event_groups for t in targets(g, event)]
                if has_context or any(opponent_choice(g) for g in event_groups):
                    successors[source].append(add(1, ("context", state, pairs, event), reached))
                else:
                    successors[source].extend(reached)
        else:
            for (event, _), group in groups.items():
                successors[source].extend(targets(group, event))
    false_labels = tuple(False for _ in descriptors)
    return behavior2._GameGraph(tuple(tuple(row) for row in successors), tuple(owners), false_labels, (),
                                tuple(descriptors), tuple(range(len(graph.order))), config_index[graph.start],
                                bool(base.variables or base.facts or base.inputs))


def _game_verdict(graph, model, name, player, objective, payload):
    base_game = _choice_game_graph(graph, model, player)
    if objective == "within" and any(node[0] == "choice" for node in base_game.configurations):
        # behavior2's two deadline solvers count one configuration step through at most one context layer; a
        # choice owned by the forcing player adds a second layer they do not count. The other objectives use
        # shape-general solvers (attractors and Zielonka) and are unaffected.
        _refuse("choice-deadline-game", f"game {name}: a deadline game in which the forcing player owns a choice "
                "has no solver for the extra move layer yet")
    if objective == "within":
        bound, formula = payload.args
        goal = tuple(behavior2._configuration_holds(formula, node) for node in base_game.configurations)
        fixed = behavior2._deadline_fixed_winners(base_game, goal, bound)
        parity = behavior2._deadline_parity_winners(base_game, goal, bound)
        game = base_game
    else:
        game = behavior2._reduce_game(base_game, model.base, objective, payload)
        fixed = behavior2._fixed_point_winners(game)
        parity = behavior2._parity_winners(game)
    if fixed != parity:
        return "unknown"
    return game.initial in fixed


def _laws(model, graph, choice_function):
    """None when every law holds on this choice function's runs; else (law, kind, witness)."""
    base = model.base
    function = {} if choice_function is None else {"choice_function": choice_function}
    for ci in graph.order:
        name = behavior2.configuration_invariant_failure(base, graph.configs[ci][0], graph.value_dicts[ci])
        if name is not None:
            return name, "invariant", {**graph.config_data(ci), **function,
                                       "trace": [_step_record(s) for s in graph.trace_to(ci)]}
    admitted = [s for ci, row in enumerate(graph.steps) if _admissible(model, *graph.configs[ci][:1],
                                                                       graph.value_dicts[ci]) for s in row]
    for step in admitted:
        if step.accepted:
            name = behavior2.configuration_invariant_failure(base, step.post_state, step.post_values)
            if name is not None:
                return name, "invariant-preservation", {"step": _step_record(step), **function}
    for name, formula in base.requirements:
        failed = next((s for s in graph.reachable_steps() if not holds(formula, s)), None)
        reachable = failed is not None
        failed = failed or next((s for s in admitted if not holds(formula, s)), None)
        if failed is not None:
            return name, "requirement", {"step": step_data(failed), "reachable": reachable,
                                         "choice": {"site": failed.site, "label": failed.choice},
                                         "trace": [_step_record(s) for s in graph.trace_to(failed.pre)] if reachable else None,
                                         "english": formula.render(True), **function}
    for name, formula in base.properties:
        found = behavior2._check_property(graph, base, name, formula)
        if found is not None:
            witness = {"english": formula.render(True), "kind": found["kind"], **function}
            if "trace" in found:
                witness["trace"] = [_step_record(s) for s in found["trace"]]
            else:
                witness.update(prefix=[_step_record(s) for s in found["prefix"]],
                               cycle=[_step_record(s) for s in found["cycle"]])
            return name, "property", witness
    return None


def _step_record(step):
    record = step_data(step)
    if getattr(step, "site", None) is not None:
        record["choice"] = {"site": step.site, "label": step.choice}
    return record


def check(model, *, policy=None, checker=None):
    """M1 to M4 and the statement-level M9 on the declared domain; with `policy`, M4 on that implementation."""
    checker = checker_identity() if checker is None else checker
    determinacy, existence, klass = _decision_obligations(model)
    obligations = {"schema": OBLIGATIONS_SCHEMA, "scope": OBLIGATIONS_SCOPE, "determinacy": determinacy,
                   "existence": existence, "class": klass}
    report = {"profile": PROFILE, "revision": model.revision, "checker": checker, "authority": "none",
              "policy": policy, "obligations": obligations, "properties": {},
              "scope": ("Finite atomic steps over declared control states and integer variables; a fresh site "
                        "takes any allowed decision on each activation and an initially-any choice one allowed "
                        "value per run; laws cover every such run, games give a choice to the forcing player only "
                        "when it is the chooser. Finite checked on the declared domain, never proved.")}
    failed = next((n for n in ("determinacy", "existence", "class") if obligations[n]["status"] == "refuted"), None)
    if failed is not None:
        obligations["robustness"] = {"status": "not-run", "meaning": ROBUSTNESS_MEANING}
        obligations["two_run"] = {"status": "not-run", "meaning": TWO_RUN_MEANING}
        return {**report, "status": "counterexample", "obligation": failed}
    selectors = None
    if policy is not None:
        chosen = model.policy(policy)
        selectors = {chosen.site: lambda s, v, e, c, allowed, p=chosen: _select(model, p, s, v, e, c, allowed)}
    functions = _choice_functions(model)
    robustness = {"status": "holds", "meaning": ROBUSTNESS_MEANING, "domain": "every run from the initial "
                  "configuration" + (" for every allowed initially-any value" if model.initial_choices else ""),
                  "runs": "fresh" if not model.initial_choices else "per choice function"}
    if model.initial_choices:
        robustness["choice_functions"] = [dict(f) for f in functions if f is not None]
    graphs = {}
    for function in functions:
        graph = graphs[canonical(function)] = _build_graph(model, function, selectors)
        found = _laws(model, graph, function)
        if found is not None:
            law, kind, witness = found
            robustness.update(status="refuted", law=law, kind=kind, witness=witness)
            break
    if robustness["status"] == "holds":
        initial_chooser = model.initial_choices[0].chooser if model.initial_choices else None
        for name, player, objective, payload in model.base.games:
            judged = [(f, _game_verdict(graphs[canonical(f)], model, name, player, objective, payload))
                      for f in functions]
            verdicts = {canonical(f): verdict for f, verdict in judged}
            if "unknown" in verdicts.values():
                robustness.update(status="unknown", law=name, kind="game", diagnostic="solvers disagree")
                break
            exists = initial_chooser == player
            wins = any(verdicts.values()) if exists else all(verdicts.values())
            losing = [f for f, verdict in judged if not verdict]
            if not wins:
                robustness.update(status="refuted", law=name, kind="game", player=player,
                                  quantifier="exists" if exists else "forall",
                                  losing_choice_functions=[f for f in losing if f is not None] or None)
                break
            report["properties"][name] = {"status": "pass-with-scope", "kind": "game", "player": player,
                                          "objective": objective, "initial_wins": True,
                                          "quantifier": "exists" if exists else "forall",
                                          "solvers": ["fixed-point", "parity"]}
    for name, formula in model.base.properties:
        if robustness["status"] == "holds":
            report["properties"][name] = {"status": "pass-with-scope",
                                          "kind": behavior2.property_shape(formula)["kind"]}
    obligations["robustness"] = robustness
    obligations["two_run"] = two_run(model)
    graph = next(iter(graphs.values()))
    report.update(input_tuples=graph.tuples, configurations=len(graph.configs),
                  reachable_configurations=len(graph.order))
    failed = next((n for n in ("robustness", "two_run") if obligations[n]["status"] in ("refuted", "unknown")), None)
    if failed is not None:
        return {**report, "status": "counterexample" if obligations[failed]["status"] == "refuted" else "unknown",
                "obligation": failed}
    return {**report, "status": "unsupported" if model.base.obligations else "pass-with-scope"}


# --------------------------------------------------------------------------------------------- M9 two runs

def two_run(model, table=None):
    """M9 on one step: equal public inputs, every secret value, the same set of public decisions."""
    if not model.secrets:
        return {"status": "not-applicable", "meaning": TWO_RUN_MEANING, "secrets": []}
    lookup = None if table is None else _table_index(table)
    for secret in model.secrets:
        groups = {}
        for state, values, event, context in _domain(model):
            public = {k: v for k, v in context.items() if k != secret.input}
            where = _witness(state, values, event, public)
            key = canonical(where)
            result = _evaluate(model, state, values, event, context)
            if result[0] == "choice":
                site, steps = result[1], result[2]
                if lookup is not None and site.id == table["site"]:
                    label = lookup.get(canonical(_witness(state, values, event, context)))
                    steps = [s for s in steps if s.choice == label]
                decisions = {canonical(_public(s, site)): _public(s, site) for s in steps}
            elif result[0] == "step":
                decisions = {canonical(_public(result[1])): _public(result[1])}
            else:
                continue
            group = groups.setdefault(key, (where, {}))
            group[1][str(context[secret.input])] = [decisions[k] for k in sorted(decisions)]
        for where, by_secret in groups.values():
            if len({canonical(v) for v in by_secret.values()}) > 1:
                return {"status": "refuted", "meaning": TWO_RUN_MEANING, "secret": secret.input,
                        "law": secret.name, "witness": where,
                        "observations": dict(sorted(by_secret.items())),
                        "implementation": None if table is None else table["policy"]}
    return {"status": "holds", "meaning": TWO_RUN_MEANING, "secrets": [s.input for s in model.secrets],
            "implementation": None if table is None else table["policy"]}


# ------------------------------------------------------------------------------------------------- M6 diff

def _interface(model):
    items = {}
    for site in model.sites:
        items[site.id] = {"site": [site.source, site.event], "chooser": site.chooser, "lifetime": site.lifetime}
    for item in model.initial_choices:
        items[item.name] = {"site": ["initially"], "chooser": item.chooser, "lifetime": item.lifetime}
    return items


def diff(old, new):
    """Relation (narrowed, widened), interface (site, chooser, lifetime), policy and laws, each separately."""
    interface = []
    a, b = _interface(old), _interface(new)
    for key in sorted(a.keys() | b.keys()):
        if key not in a or key not in b:
            present = a.get(key) or b.get(key)
            field_name = "lifetime" if present["site"] == ["initially"] else "site"
            interface.append({"site": key, "field": field_name, "before": a.get(key, {}).get(field_name if field_name != "site" else "site"),
                              "after": b.get(key, {}).get(field_name if field_name != "site" else "site")})
            continue
        for name in ("site", "chooser", "lifetime"):
            if a[key][name] != b[key][name]:
                interface.append({"site": key, "field": name, "before": a[key][name], "after": b[key][name]})

    def domain(m):
        base = m.base
        inputs = [i.data() for i in base.inputs if i.name not in m.run_binders]
        return [base.states, base.events, base.facts, inputs, [v.data()[:3] for v in base.variables]]
    relation = {"comparison": "domain-changed", "added": [], "removed": [], "changed": []}
    if domain(old) == domain(new) and old.run_binders == new.run_binders:
        for state, values, event, context in _domain(old):
            before, after = _labelled(old, state, values, event, context), _labelled(new, state, values, event, context)
            where = _witness(state, values, event, context)
            if before[0] is None and after[0] is None:
                if before[1] != after[1]:
                    relation["changed"].append({"input": where, "before": before[1], "after": after[1]})
                continue
            old_set, new_set = {k for k, _ in before[1]}, {k for k, _ in after[1]}
            relation["removed"] += [{"input": where, "site": before[0], "label": label}
                                    for key, label in before[1] if key not in new_set]
            relation["added"] += [{"input": where, "site": after[0], "label": label}
                                  for key, label in after[1] if key not in old_set]
            if (before[0] is None) != (after[0] is None):
                relation["changed"].append({"input": where, "before": before[0], "after": after[0]})
        if relation["changed"]:
            relation["comparison"] = "different"
        elif relation["added"] and relation["removed"]:
            relation["comparison"] = "incomparable"
        else:
            relation["comparison"] = ("widened" if relation["added"] else "narrowed" if relation["removed"]
                                      else "unchanged")
    policies = {"changed": old.policy_data() != new.policy_data(), "selected_rows_changed": []}
    old_names = {p.name: p for p in old.policies}
    for policy in new.policies:
        prior = old_names.get(policy.name)
        if prior is None or prior.site != policy.site or relation["comparison"] == "domain-changed":
            continue
        before = _selected(old, selector_table(old, prior.name))
        after = _selected(new, selector_table(new, policy.name))
        for key in sorted(before.keys() | after.keys()):
            # Labels name candidates of one statement; the comparison is of the selected full decisions.
            if before.get(key, (None, None))[1] != after.get(key, (None, None))[1]:
                where = (before.get(key) or after.get(key))[2]
                policies["selected_rows_changed"].append({"input": where, "policy": policy.name,
                                                          "before": before.get(key, (None,))[0],
                                                          "after": after.get(key, (None,))[0]})
    laws = [name for name in ("invariants", "requirements", "fairness", "properties", "games", "players")
            if old.base.data().get(name, []) != new.base.data().get(name, [])]
    if [s.data() for s in old.secrets] != [s.data() for s in new.secrets]:
        laws.append("secrets")
    return {"interface": interface, "relation": relation, "policy": policies, "laws": laws,
            "old_revision": old.revision, "new_revision": new.revision,
            "scope": "every admissible input of the declared domain; finite checked"}


def _selected(model, table):
    """Each selector row as (label, the selected public decision), keyed by input."""
    site = model.site(table["site"])
    found = {}
    for row in table["rows"]:
        where = row["input"]
        steps = _candidate_steps(model, site, where["state"], where["variables"], where["event"], where["context"])
        step = steps.get(row["label"])
        found[canonical(where)] = (row["label"], None if step is None else canonical(_public(step, site)), where)
    return found


def _labelled(model, state, values, event, context):
    result = _evaluate(model, state, values, event, context)
    if result[0] == "choice":
        site = result[1]
        return site.id, sorted((canonical(_public(s, site)), s.choice) for s in result[2])
    if result[0] == "step":
        return None, [canonical(_public(result[1]))]
    return None, [result[0]]


# ------------------------------------------------------------------------------------------ M5 composition

def compose(first, second, *, event):
    """S then T: every accepted intermediate decision of S has a continuation in T and T's laws hold on it."""
    if event not in second.events:
        _refuse("compose-event", f"{event} is not an event of the second statement")
    graph = _build_graph(first, _choice_functions(first)[0])
    seen, continuations = {}, 0
    for step in graph.reachable_steps():
        if step.accepted:
            seen.setdefault(canonical([step.post_state, step.post_values]), step)
    for key, step in seen.items():
        intermediate = {"state": step.post_state, "variables": dict(step.post_values)}
        if step.post_state not in second.states:
            return {"status": "refuted", "kind": "no-continuation", "intermediate": intermediate,
                    "reason": "the intermediate state is not a state of the second statement"}
        values = {v.name: step.post_values.get(v.name, v.initial) for v in second.variables}
        for context in second.contexts():
            result = second.outcome(step.post_state, dict(values), event, dict(context))
            if result[0] != "step" or result[1].rule == "default":
                return {"status": "refuted", "kind": "no-continuation", "intermediate": intermediate,
                        "context": context, "outcome": result[0] if result[0] != "step" else "default",
                        "from": {"site": step.site, "label": step.choice}}
            continuations += 1
            for name, formula in second.requirements:
                if not holds(formula, result[1]):
                    return {"status": "refuted", "kind": "continuation-law", "law": name,
                            "intermediate": intermediate, "context": context, "step": step_data(result[1]),
                            "from": {"site": step.site, "label": step.choice}}
    return {"status": "holds", "intermediate_answers": len(seen), "continuations": continuations,
            "meaning": "every accepted intermediate decision reachable in the first statement has a rule-decided "
                       "continuation in the second, and the second's requirements hold on each (demonic "
                       "composition); finite checked"}


# ----------------------------------------------------------------------------- policies, M7 lowering, M8 replay

def _digest(table):
    body = {k: v for k, v in table.items() if k != "digest"}
    return hashlib.sha256(canonical(body).encode()).hexdigest()


def selector_table(model, policy_name):
    """The named selector as an exported table: one row per active admissible input of its site."""
    policy = model.policy(policy_name)
    rows = []
    for state, values, event, context in _domain(model):
        result = _evaluate(model, state, values, event, context)
        if result[0] == "choice" and result[1].id == policy.site:
            label = _select(model, policy, state, values, event, context, [s.choice for s in result[2]])
            rows.append({"input": _witness(state, values, event, context), "label": label})
    table = {"schema": "zal/choice-selector-table/1", "statement_revision": model.revision, "site": policy.site,
             "policy": policy.name, "policy_revision": policy.revision, "rows": rows}
    table["digest"] = _digest(table)
    return table


def with_rows(table, rows):
    changed = {**table, "rows": rows}
    changed["digest"] = _digest(changed)
    return changed


def _table_index(table):
    return {canonical(row["input"]): row["label"] for row in table["rows"]}


def _field_name(site):
    name = f"choice_{site.id}"
    if not re.fullmatch(NAME, name) or name in behavior2.RESERVED:
        _refuse("choice-field-name", f"site {site.id}: the command field name {name} is not admissible")
    return name


def _field_value(site, label):
    if site.form == "field":
        match = re.fullmatch(rf"{re.escape(site.binder)}=(-?[0-9]+)", label or "")
        return int(match[1]) if match else None
    labels = [c.label for c in site.candidates]
    return labels.index(label) if label in labels else None


def _rename(node, old, new):
    if not isinstance(node, Expr):
        return node
    if node.op == "input" and node.args[0] == old:
        return Expr("input", (new,))
    args = tuple(_rename(a, old, new) for a in node.args)
    return combine(node.op, list(args)) if node.op in ("and", "or") else Expr(node.op, args)


def _pre(node, target, updates, site_id):
    """A step formula read on one candidate's decision, as a pre-state guard (post fields substituted)."""
    if not isinstance(node, Expr):
        return node
    op = node.op
    if op == "var_next":
        update = next((u for u in updates if u.variable == node.args[0]), None)
        current = Expr("var", (node.args[0],))
        if update is None:
            return current
        if update.op == "=":
            return update.term
        if update.term.op not in behavior2.ATOMIC_TERMS:
            _refuse("choice-lowering-term", f"site {site_id}: a compound increment cannot be read before the step")
        return Expr("add" if update.op == "+=" else "sub", (current, update.term))
    if op == "state_next":
        return Expr("state", node.args) if target is None else Expr("true" if target == node.args[0] else "false")
    if op == "accepted":
        return Expr("true" if target is not None else "false")
    args = tuple(_pre(a, target, updates, site_id) for a in node.args)
    return combine(op, list(args)) if op in ("and", "or") else Expr(op, args)


def _lowered_model(model):
    """The deterministic lowering: each site becomes a checked command field and rules that check it."""
    base = model.base
    if model.initial_choices:
        _refuse("choice-lowering-initial", "lowering an initially-any choice needs a genesis selector; not built")
    if any(site.chooser not in CHOOSERS for site in model.sites):
        _refuse("choice-lowering-player", "a choice owned by a game player is a strategy, not an application field")
    inputs, rules = list(base.inputs), list(base.rules)
    ids = {r.id for r in base.rules}
    for site in model.sites:
        name = _field_name(site)
        if site.form == "field":
            inputs.append(Input(name, site.low, site.high))
            target, reason, updates = site.template
            renamed = tuple(Update(u.variable, u.op, _rename(u.term, site.binder, name)) for u in updates)
            where = _pre(_rename(site.where, site.binder, name), target, renamed, site.id)
            cases = [(site.id, where, target, reason, renamed)]
        else:
            inputs.append(Input(name, 0, len(site.candidates) - 1))
            cases = []
            for index, candidate in enumerate(site.candidates):
                where = combine("and", [Expr("cmp", ("==", Expr("input", (name,)), Expr("int", (index,)))),
                                        _pre(site.where, candidate.target, candidate.updates, site.id)])
                cases.append((f"{site.id}_{candidate.label}", where, candidate.target, candidate.reason,
                              candidate.updates))
        for rid, where, target, reason, updates in cases:
            if not re.fullmatch(NAME, rid) or rid in ids:
                _refuse("choice-lowering-name", f"lowered rule name {rid} is not admissible or not distinct")
            ids.add(rid)
            rules.append(Rule(rid, site.source, site.event, combine("and", [site.guard, where]), target, reason,
                              updates))
        refused = f"{site.id}_not_allowed"
        if not re.fullmatch(NAME, refused) or refused in ids:
            _refuse("choice-lowering-name", f"lowered rule name {refused} is not admissible or not distinct")
        ids.add(refused)
        allowed = combine("or", [w for _, w, _, _, _ in cases]) if len(cases) > 1 else cases[0][1]
        rules.append(Rule(refused, site.source, site.event, combine("and", [site.guard, Expr("not", (allowed,))]),
                          None, NOT_ALLOWED, ()))
    fields = {**_machine_fields(base), "inputs": tuple(sorted(inputs, key=lambda i: i.name)),
              "rules": tuple(sorted(rules, key=lambda r: r.id)), "profile": PROFILE_3}
    return behavior2.FiniteStateMachine(**fields)


def _dispatch_model(lowered_model, model, site_id, label, state, variables, event, context):
    site = model.site(site_id)
    value = _field_value(site, label)
    if value is None:
        _refuse("choice-dispatch", f"{label} is not a candidate of site {site_id}")
    full = {**context, _field_name(site): value}
    for other in model.sites:
        full.setdefault(_field_name(other), _field_value(other, other.candidates[0].label))
    return lowered_model.decide(state, variables, event, full)


def _candidate_steps(model, site, state, values, event, context):
    """Each candidate's own decision at one input (allowed or not), from the statement's outcome rules."""
    found = {}
    for candidate, rule in zip(site.candidates, site.rules):
        step = _ChoiceStep(state, dict(values), event, {**context, **dict(candidate.binding)})
        if model.base._settle(step, rule, state, dict(values))[0] == "step":
            step.choice, step.site, step.context = candidate.label, site.id, dict(context)
            found[candidate.label] = step
    return found


def lowering_check(model, table):
    """M7: the selector is total on the site's active admissible inputs, stays in A(x), and dispatch agrees."""
    site = model.site(table["site"])
    lowered = _lowered_model(model)
    index = _table_index(table)
    rows = 0
    for state, values, event, context in _domain(model):
        result = _evaluate(model, state, values, event, context)
        if result[0] != "choice" or result[1].id != site.id:
            continue
        rows += 1
        where = _witness(state, values, event, context)
        label = index.get(canonical(where))
        allowed = {s.choice: s for s in result[2]}
        decisions = _candidate_steps(model, site, state, values, event, context)
        if label is None:
            return {"status": "refuted", "meaning": LOWERING_MEANING, "kind": "selector-not-total",
                    "witness": where, "site": site.id, "policy": table["policy"]}
        if label not in allowed:
            return {"status": "refuted", "meaning": LOWERING_MEANING, "kind": "outside-answer-set",
                    "witness": where, "selected": label, "allowed": sorted(allowed), "site": site.id,
                    "policy": table["policy"]}
        dispatched = _dispatch_model(lowered, model, site.id, label, state, values, event, context)
        expected = _public(decisions[label], site) if label in decisions else None
        if expected is not None:
            expected.pop("returned", None)
        if {k: dispatched[k] for k in ("class", "state", "variables", "reason")} != expected:
            return {"status": "refuted", "meaning": LOWERING_MEANING, "kind": "dispatch-differs",
                    "witness": where, "selected": label, "dispatched": dispatched, "expected": expected,
                    "site": site.id, "policy": table["policy"]}
    if len(index) != rows:
        return {"status": "refuted", "meaning": LOWERING_MEANING, "kind": "selector-rows-outside-site",
                "site": site.id, "policy": table["policy"]}
    return {"status": "holds", "meaning": LOWERING_MEANING, "site": site.id, "policy": table["policy"],
            "rows": rows, "scope": OBLIGATIONS_SCOPE}


def _require_checked(model):
    """The source checks (check: M1 to M4 and M9 on the statement) must pass before lowering. A policy is not meaning:
    a statement whose laws fail for some allowed decision has no contract, whichever selector would be pinned."""
    report = check(model)
    if report["status"] == "pass-with-scope":
        return
    failed = report.get("obligation")
    record = report["obligations"].get(failed, {}) if failed else {}
    details = {"status": report["status"], "obligation": failed, "kind": record.get("kind"),
               "witness": record.get("witness"), "statement_revision": model.revision}
    details.update({key: record[key] for key in ("site", "law", "rules", "sites") if key in record})
    if report["status"] == "unsupported":
        details.update(kind="unresolved-obligations", unresolved=[list(o) for o in model.base.obligations])
    raise ChoiceRefusal("choice-lowering-unchecked",
                        f"lowering needs a source whose checks pass; check reports {report['status']}"
                        + (f" ({failed} {record.get('status')}, {details['kind']})" if failed else ""),
                        details=details)


def _site_policies(model, policy):
    """{site: policy name} chosen by the caller: None (no choice), one NAME (the single-name form: it selects at the
    system site that declares it; policy names are unique in a statement) or a {site: name} mapping, which names
    only system sites and only their own policies."""
    systems = [s.id for s in model.sites if s.chooser == "system"]
    if policy is None:
        return {}
    if isinstance(policy, str):
        site = next((p.site for p in model.policies if p.name == policy and p.site in systems), None)
        # A name no system site declares is asked of every system site, so the first one refuses it as before.
        return {site: policy} if site is not None else {s: policy for s in systems}
    if not isinstance(policy, dict):
        _refuse("choice-policy-form", "a policy choice is one NAME or a {site: name} mapping")
    for site, name in policy.items():
        if site not in systems:
            _refuse("choice-policy-unknown-site", f"{site} is not a system choice site of this statement "
                    f"(system sites: {', '.join(systems) or 'none'})")
        declared = [p.name for p in model.policies if p.site == site]
        if name not in declared:
            _refuse("choice-policy-mismatch", f"site {site}: {name} is not one of its policies "
                    f"({', '.join(declared) or 'none declared'})")
    return dict(policy)


def lower(model, policy=None, table=None):
    """Lower to a deterministic statement and a contract: a named selector per system site, refusals by name.
    The source checks run first (choice-lowering-unchecked). `policy` chooses the selectors (_site_policies); a
    site the caller leaves out keeps its one declared policy, and a site with several needs an explicit choice."""
    _require_checked(model)
    chosen = _site_policies(model, policy)
    tables = {}
    for site in model.sites:
        if site.chooser != "system":
            continue
        if table is not None and table["site"] == site.id:
            tables[site.id] = table
            continue
        declared = [p.name for p in model.policies if p.site == site.id]
        name = chosen.get(site.id)
        if name is None:
            if len(declared) > 1:
                _refuse("choice-policy-ambiguous", f"site {site.id} declares several policies ({', '.join(declared)}); "
                        f"choose one: --policy {site.id}=NAME, or {{\"{site.id}\": NAME}}")
            name = declared[0] if declared else None
        if name not in declared:
            _refuse("choice-policy-missing", f"site {site.id}: lowering a system choice needs one named total "
                    "selector (policy NAME for SITE: ...)")
        tables[site.id] = selector_table(model, name)
    lowered = _lowered_model(model)
    records = {site_id: lowering_check(model, t) for site_id, t in tables.items()}
    for record in records.values():
        if record["status"] != "holds":
            raise ChoiceRefusal("lowering-refuted", f"M7 refuted ({record['kind']}) at site {record['site']}",
                                details=record)
    two = [two_run(model, t) for t in tables.values()] or [two_run(model)]
    for record in two:
        if record["status"] == "refuted":
            raise ChoiceRefusal("lowering-refuted", f"M9 refuted for secret {record['secret']} under the selector",
                                details=record)
    lowering = {"status": "holds" if records else "not-applicable", "meaning": LOWERING_MEANING, "sites": records}
    if len(records) == 1:
        lowering.update(next(iter(records.values())))
    bindings = {name: "context" for name in [*lowered.facts, *[i.name for i in lowered.inputs]]}
    for site in model.sites:
        bindings[_field_name(site)] = "command"
    import factory
    files = factory.lower_machine(lowered, _bindings=bindings)
    pins = {"schema": "zal/choice-policy-pins/1", "statement_revision": model.revision,
            "lowered_revision": lowered.revision,
            "fields": {site.id: {"field": _field_name(site), "chooser": site.chooser,
                                 "values": [_field_value(site, c.label) for c in site.candidates],
                                 "labels": [c.label for c in site.candidates]} for site in model.sites},
            "policies": {site_id: {"name": t["policy"], "revision": t["policy_revision"], "table_digest": t["digest"],
                                   "rows": t["rows"]} for site_id, t in tables.items()},
            "refusal_reason": NOT_ALLOWED,
            "replay": "regenerate each committed choice with the pinned selector table, check it is in the "
                      "historical allowed set, compare it with the committed value, then re-dispatch"}
    files["zal-choice-policy.json"] = json.dumps(pins, indent=2) + "\n"
    return {"model": lowered, "statement": model, "tables": tables, "files": files,
            "obligations": {"lowering": lowering, "two_run": two[0]}, "statement_revision": model.revision}


def dispatch(lowered, site_id, label, state, variables, event, context):
    """The lowered dispatcher's decision when the command field carries the candidate `label`."""
    return _dispatch_model(lowered["model"], lowered["statement"], site_id, label, state, variables, event, context)


def select(lowered, site_id, state, variables, event, context):
    table = lowered["tables"].get(site_id)
    if table is None:
        _refuse("choice-policy-missing", f"site {site_id} has no selector in this lowering")
    label = _table_index(table).get(canonical(_witness(state, variables, event, context)))
    return {"label": label, "decision": dispatch(lowered, site_id, label, state, variables, event, context)}


def receipt(model, table, state, variables, event, context):
    """The committed record of one choice: input, site, chosen value, decision and every pin."""
    site = model.site(table["site"])
    where = _witness(state, variables, event, context)
    label = _table_index(table).get(canonical(where))
    allowed = {d["label"]: d for d in answers(model, site.id, state, variables, event, context)}
    if label not in allowed:
        _refuse("receipt-outside-answer-set", f"the selector chose {label}, outside the allowed set")
    lowered = _lowered_model(model)
    decision = {k: v for k, v in allowed[label].items() if k != "label"}
    return {"schema": "zal/choice-receipt/1", "statement": model.base.name, "statement_revision": model.revision,
            "lowered_revision": lowered.revision, "site": site.id, "chooser": site.chooser,
            "lifetime": site.lifetime, "policy": {"name": table["policy"], "revision": table["policy_revision"]},
            "table_digest": table["digest"], "input": where,
            "chosen": {"label": label, "field": _field_name(site), "value": _field_value(site, label)},
            "decision": decision}


def replay(model, record, table):
    """M8: pins, historical membership, regeneration with the pinned selector, then re-dispatch."""
    if record.get("statement_revision") != model.revision:
        return {"status": "pin-mismatch", "pin": "statement", "stored": record.get("statement_revision"),
                "current": model.revision}
    if (_digest(table) != table.get("digest") or table["digest"] != record["table_digest"]
            or table["policy_revision"] != record["policy"]["revision"] or table["site"] != record["site"]):
        return {"status": "pin-mismatch", "pin": "policy", "stored": record["policy"],
                "supplied": {"name": table["policy"], "revision": table["policy_revision"]},
                "note": "supply the historical selector the receipt pins; a new selector is a separate drift report"}
    where = record["input"]
    allowed = sorted(d["label"] for d in answers(model, record["site"], **where))
    stored = record["chosen"]["label"]
    if stored not in allowed:
        return {"status": "membership-failure", "stored": stored, "allowed": allowed, "input": where}
    regenerated = _table_index(table).get(canonical(where))
    if regenerated != stored:
        return {"status": "replay-disagreement", "stored": stored, "regenerated": regenerated, "input": where}
    dispatched = _dispatch_model(_lowered_model(model), model, record["site"], stored, **where)
    decision = {k: v for k, v in record["decision"].items() if k != "returned"}
    if {k: dispatched[k] for k in ("class", "state", "variables", "reason")} != decision:
        return {"status": "decision-disagreement", "stored": record["decision"], "dispatched": dispatched}
    return {"status": "replayed", "label": stored, "input": where}


# ------------------------------------------------------------------------------------------------------ CLI

def _load_any(path):
    text = _read_source(path)
    first = next((line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")), "")
    if first in (HEADER[False], HEADER[True]):
        return load(path)
    return behavior2.parse_any(text, "english" if first.startswith("ZAL") else "symbolic")


def _cli_policy(values):
    """--policy values: none, one NAME, or SITE=NAME once per site (choice-policy-form otherwise)."""
    if not values:
        return None
    pairs = [value.split("=", 1) for value in values]
    if all(len(pair) == 2 for pair in pairs):
        sites = [site for site, _ in pairs]
        if len(set(sites)) != len(sites):
            _refuse("choice-policy-form", "name each site once: --policy SITE=NAME")
        return dict(pairs)
    if len(values) == 1:
        return values[0]
    _refuse("choice-policy-form", "give one --policy NAME, or --policy SITE=NAME once per site, not both")


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="ZAL finite any (zal/finite-fsm-choice/1): check, diff, lower")
    sub = parser.add_subparsers(dest="command", required=True)
    check_cmd = sub.add_parser("check")
    check_cmd.add_argument("path")
    check_cmd.add_argument("--policy")
    diff_cmd = sub.add_parser("diff")
    diff_cmd.add_argument("old")
    diff_cmd.add_argument("new")
    lower_cmd = sub.add_parser("lower")
    lower_cmd.add_argument("path")
    lower_cmd.add_argument("--policy", action="append",
                           help="NAME (one policy, at the site that declares it) or SITE=NAME, once per site")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            report = check(load(args.path), policy=args.policy)
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0 if report["status"] == "pass-with-scope" else 1
        if args.command == "diff":
            print(json.dumps(diff(load(args.old), load(args.new)), indent=2, sort_keys=True))
            return 0
        lowered = lower(load(args.path), policy=_cli_policy(args.policy))
        print(json.dumps({"obligations": lowered["obligations"], "files": sorted(lowered["files"]),
                          "statement_revision": lowered["statement_revision"],
                          "lowered_revision": lowered["model"].revision}, indent=2, sort_keys=True))
        return 0
    except ChoiceRefusal as error:
        print(json.dumps({"status": "refused", "code": error.code, "message": str(error),
                          "details": error.details}, indent=2, sort_keys=True, default=str))
        return 2
    except Refusal as error:
        print(json.dumps({"status": "refused", "code": "zal-refusal", "message": str(error)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
