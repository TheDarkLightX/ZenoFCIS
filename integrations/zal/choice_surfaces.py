"""Surfaces of one choice site: formula (⋔), typed (any[...]), controlled English and the fan diagram.

Each surface is rendered from the checked statement and parsed back through the ZAL ladder: the header by
ladder.earley over ladder.Rule productions, the predicate by the ladder's own formula grammar for that rung
(symbolic_grammar or grammar(ctx, 'precise')), admitted by ladder.admit and evaluated by ladder.evaluate once per
candidate on tables generated from the statement at the given input. The result is a tagged typed relation:
(site, chooser, lifetime, input, the set of full decisions). No regular expression decides a surface's meaning.
Finite checked at the given input; never proved.
"""

from __future__ import annotations

import copy

import choice
import ladder
from behavior import canonical
from behavior2 import Expr


INPUT_DOMAIN, INPUT_VAR, INPUT_LABEL = "Inputs", "x", "x"
COMPARE = {"==": "=", "!=": "!=", "<": "<", "<=": "<=", ">": ">", ">=": ">="}


def _refuse(code, message, **details):
    raise choice.ChoiceRefusal(code, message, details=details or None)


def _domain_name(site):
    word = site.catalog if site.form == "catalog" else site.binder + "_values"
    return word[0].upper() + word[1:]


def _member(site):
    return site.member if site.form == "catalog" else site.binder


def _references(node, found):
    if isinstance(node, Expr):
        if node.op in ("input", "var", "var_next"):
            found.add((node.op, node.args[0]))
        for arg in node.args:
            _references(arg, found)
    return found


def _symbol_name(op, name, site):
    if op == "var_next":
        return name
    if op == "var":
        return name + "_now"
    return name


def context(model, site):
    """The ladder context of one site: the input domain, the candidate domain and one function per field read."""
    refs = _references(site.where, set())
    symbols = {}
    dom = _domain_name(site)
    for op, name in sorted(refs):
        if op == "input" and site.form == "field" and name == site.binder:
            continue
        args = [dom] if op == "var_next" else [INPUT_DOMAIN]
        noun = name if op != "var" else "current " + name
        symbols[_symbol_name(op, name, site)] = {"kind": "function", "arity": 1, "args": args, "noun": noun,
                                                 "state": False}
    data = {"theory": "steps-over-integers", "id": f"choice_{site.id}", "kind": "law",
            "authority": {"status": "OPEN", "source": "generated from the checked choice statement"},
            "scope": f"choice site {site.id} at one input", "definitions": [], "formula": "0 = 0",
            "domains": {INPUT_DOMAIN: {"member": "input", "plural": "inputs", "noun": "inputs"},
                        dom: {"member": _member(site), "plural": _member(site) + "s", "noun": _member(site) + "s",
                              **({"integer": True} if site.form == "field" else {})}},
            "symbols": symbols}
    return ladder.Context.from_data(data)


def _tree(node, site):
    """The ladder tree of a site predicate, with d the candidate and x the input."""
    op, args = node.op, node.args
    dvar = site.binder
    if op == "int":
        return ("int", args[0])
    if op == "input" and site.form == "field" and args[0] == site.binder:
        return ("var", dvar)
    if op in ("input", "var"):
        return ("call", _symbol_name(op, args[0], site), False, (("var", INPUT_VAR),))
    if op == "var_next":
        return ("call", args[0], False, (("var", dvar),))
    if op in ("add", "sub"):
        return ("+" if op == "add" else "-", _tree(args[0], site), _tree(args[1], site))
    if op == "cmp":
        return (COMPARE[args[0]], _tree(args[1], site), _tree(args[2], site))
    if op == "not":
        return ("not", _tree(args[0], site))
    if op in ("and", "or"):
        result = _tree(args[-1], site)
        for arg in reversed(args[:-1]):
            result = (op, _tree(arg, site), result)
        return result
    if op in ("implies", "iff"):
        return ("=>" if op == "implies" else "<=>", _tree(args[0], site), _tree(args[1], site))
    _refuse("surface-construct", f"{op} in a choice predicate has no ladder rendering yet")


def _wrap(body, site):
    return ("forall", INPUT_VAR, INPUT_DOMAIN, ("forall", site.binder, _domain_name(site), body))


def _range_text(site, symbolic):
    if site.form == "catalog":
        return _domain_name(site)
    return f"{site.low}..{site.high}" if symbolic == "formula" else f"{site.low}..={site.high}"


def render_surfaces(model, site_id, state, variables, event, context):
    site = model.site(site_id)
    ctx = globals()["context"](model, site)
    free = site.where == Expr("true")
    body = None if free else _tree(site.where, site)
    if body is not None:
        ladder.validate(_wrap(body, site), ctx)
    member = _member(site)
    formula = f"{site.id} → {choice.CHOICE_GLYPH}[{site.chooser}] {site.binder} ∈ {_range_text(site, 'formula')}"
    typed = f"{site.id} -> {choice.TYPED_KEYWORD}[{site.chooser}] {site.binder} in {_range_text(site, 'typed')}"
    what = (f"{member} {site.binder}" if site.form == "catalog"
            else f"{site.binder} from {site.low} to {site.high}")
    english = f"At {site.id}, the {site.chooser} {choice.choice_phrase(site.chooser)} {what}"
    if body is not None:
        formula += " | " + ladder.body_text(body, "formula", ctx)
        typed += " where " + ladder.body_text(body, "typed", ctx)
        english += " such that " + ladder.body_text(ladder.reading_tree(body, ctx), "precise", ctx)
    english += "."
    relation = tagged_relation(model, site_id, state, variables, event, context)
    edges = relation["decisions"]
    lines = [f"{INPUT_LABEL} → [{site.id} | {site.chooser} | {choice.LIFETIME_WORDS[site.lifetime]}]"]
    lines += [f"  {'└' if i == len(edges) - 1 else '├'}→ {d['label'].replace('=', ' = ')}" for i, d in enumerate(edges)]
    if not edges:
        lines.append("  └┄→ none allowed")
    rows = {"schema": "zal/choice-fan/1", "input_label": INPUT_LABEL, "input": relation["input"], "site": site.id,
            "chooser": site.chooser, "lifetime": site.lifetime,
            "edges": [{"label": d["label"], "decision": {k: v for k, v in d.items() if k != "label"}} for d in edges]}
    return {"formula": formula, "typed": typed, "english": english, "diagram": "\n".join(lines) + "\n",
            "rows": copy.deepcopy(rows), "legend": legend()}


def legend():
    return {"symbol": f"{choice.CHOICE_GLYPH}[chooser]", "typed": f"{choice.TYPED_KEYWORD}[chooser]",
            "words": f"the caller {choice.CALLER_PHRASE}; the system or a player {choice.CHOICE_PHRASE}",
            "reading": "one allowed decision is taken each time the site is reached; at least one must be allowed; "
                       "every law must hold for each",
            "finite": f"{choice.CHOICE_GLYPH} is finite any: a choice from a finite declared set, finite checked; "
                      f"{choice.UNBOUNDED_GLYPH} (unbounded any) is refused by name in this profile"}


def tagged_relation(model, site_id, state, variables, event, context):
    site = model.site(site_id)
    return {"site": site.id, "chooser": site.chooser, "lifetime": site.lifetime,
            "input": {"state": state, "variables": dict(variables), "event": event, "context": dict(context)},
            "decisions": choice.answers(model, site_id, state, variables, event, context)}


def _int_rules():
    return [ladder.Rule("@CINT", ("$INT",), lambda v: int(v[0])),
            ladder.Rule("@CINT", ("-", "$INT"), lambda v: -int(v[1])),
            ladder.Rule("@CINT", ("−", "$INT"), lambda v: -int(v[1]))]


def _header_rules(kind):
    """Productions for the header of each surface; the predicate is the ladder's own @F."""
    rules = _int_rules()

    def header(*shape, body, phrase=None):
        def action(values, shape=shape, body=body, phrase=phrase):
            slots = dict(zip(shape, values))
            return ("header", slots.get("$SITE"), slots.get("$CHOOSER"), slots.get("$VAR"),
                    slots.get("$DOM", slots.get("$MEMBER")),
                    slots.get("@LOW"), slots.get("@HIGH"), values[-1] if body else None, phrase)
        names = tuple("$NAME" if s in ("$SITE", "$CHOOSER", "$VAR", "$DOM", "$MEMBER") else
                      "@CINT" if s in ("@LOW", "@HIGH") else s for s in shape)
        rules.append(ladder.Rule("@CHOICE", names + (("@F",) if body else ()), action))

    if kind == "formula":
        for body, tail in ((True, ("|",)), (False, ())):
            header("$SITE", "→", choice.CHOICE_GLYPH, "[", "$CHOOSER", "]", "$VAR", "∈", "$DOM", *tail, body=body)
            header("$SITE", "→", choice.CHOICE_GLYPH, "[", "$CHOOSER", "]", "$VAR", "∈", "@LOW", ".", ".", "@HIGH",
                   *tail, body=body)
    elif kind == "typed":
        for body, tail in ((True, ("where",)), (False, ())):
            header("$SITE", "-", ">", choice.TYPED_KEYWORD, "[", "$CHOOSER", "]", "$VAR", "in", "$DOM", *tail,
                   body=body)
            header("$SITE", "-", ">", choice.TYPED_KEYWORD, "[", "$CHOOSER", "]", "$VAR", "in", "@LOW", ".", ".",
                   "=", "@HIGH", *tail, body=body)
    else:
        for body, tail in ((True, ("such", "that")), (False, ())):
            for phrase in (choice.CHOICE_PHRASE, choice.CALLER_PHRASE):  # both verbs parse; parse_surface checks it
                words = tuple(phrase.split())
                header("At", "$SITE", ",", "the", "$CHOOSER", *words, "$MEMBER", "$VAR", *tail, body=body, phrase=phrase)
                header("At", "$SITE", ",", "the", "$CHOOSER", *words, "$VAR", "from", "@LOW", "to", "@HIGH", *tail,
                       body=body, phrase=phrase)
    return rules


def parse_surface(model, kind, text, state, variables, event, context, rows=None):
    """Parse one surface back to its tagged relation at the given input."""
    if kind == "diagram":
        return _parse_diagram(model, text, rows, state, variables, event, context)
    tokens = ladder.tokenize(text)
    if kind == "english":
        if not tokens or tokens[-1] != ".":
            _refuse("surface-syntax", "a controlled-English choice sentence ends with a full stop")
        tokens = tokens[:-1]
    # The site and catalog name the context; parse the header once to find them, then the predicate in it.
    candidates = []
    for site in model.sites:
        ctx = globals()["context"](model, site)
        body_rules = ladder.symbolic_grammar(False) if kind in ("formula", "typed") else ladder.grammar(ctx, "precise")
        try:
            trees = ladder.earley(tokens, [*body_rules, *_header_rules(kind)], "@CHOICE")
        except ladder.Refusal:
            continue
        for tree in trees:
            _, site_id, chooser, var, dom, low, high, body, phrase = tree
            if site_id != site.id:
                continue
            if phrase is not None:
                choice._check_verb(chooser, phrase, f"the {kind} surface of {site.id}")
            if kind == "english" and site.form == "catalog":
                if dom != _member(site):
                    continue
                dom = _domain_name(site)
            candidates.append((site, ctx, chooser, var, dom, low, high, body))
    meanings = {}
    for site, ctx, chooser, var, dom, low, high, body in candidates:
        if var != site.binder:
            continue
        if site.form == "catalog" and kind != "english" and dom != _domain_name(site):
            continue
        if site.form == "field" and (low, high) != (site.low, site.high):
            continue
        admitted = None
        if body is not None:
            try:
                admitted = ladder.admit([_wrap(body, site)], ctx)
            except ladder.Refusal:
                continue
            key = canonical(ladder.normal(admitted, ctx))
        else:
            key = "free"
        meanings.setdefault((site.id, chooser, key), (site, ctx, chooser, admitted))
    if len(meanings) != 1:
        _refuse("surface-ambiguous" if meanings else "surface-syntax",
                f"expected exactly one admitted reading of the {kind} surface, found {len(meanings)}")
    site, ctx, chooser, admitted = next(iter(meanings.values()))
    if chooser not in choice.CHOOSERS and chooser not in {p for p, _ in model.base.players}:
        _refuse("choice-unknown-chooser", f"{chooser} is not system, caller or a declared player")
    decisions = _evaluate(model, site, ctx, admitted, state, variables, event, context)
    return {"site": site.id, "chooser": chooser, "lifetime": site.lifetime,
            "input": {"state": state, "variables": dict(variables), "event": event, "context": dict(context)},
            "decisions": decisions}


def _candidate_decisions(model, site, state, variables, event, context):
    """Each candidate's full decision at the input, from the statement's own outcome rules."""
    from choice import _ChoiceStep, _decision
    found = []
    for candidate, rule in zip(site.candidates, site.rules):
        scoped = {**context, **dict(candidate.binding)}
        step = _ChoiceStep(state, dict(variables), event, scoped)
        result = model.base._settle(step, rule, state, dict(variables))
        if result[0] == "trap":
            continue
        step.choice, step.site = candidate.label, site.id
        found.append((candidate, step, _decision(step, site)))
    return found


def _evaluate(model, site, ctx, admitted, state, variables, event, context):
    """Evaluate the parsed predicate once per candidate on tables generated at this input."""
    probe = choice.decide_all(model, state, variables, event, context)
    if probe["site"] != site.id:
        return []
    chosen = []
    for candidate, step, decision in _candidate_decisions(model, site, state, variables, event, context):
        if admitted is None:
            chosen.append(decision)
            continue
        member = candidate.label if site.form == "catalog" else dict(candidate.binding)[site.binder]
        fixture = {"domains": {INPUT_DOMAIN: ["input"], _domain_name(site): [member]}, "symbols": {}}
        for name, symbol in ctx.data["symbols"].items():
            if symbol["args"][0] == INPUT_DOMAIN:
                field = name[:-len("_now")] if name.endswith("_now") and name[:-len("_now")] in variables else name
                value = variables[field] if field in variables and name.endswith("_now") else context[field]
                fixture["symbols"][name] = {"rows": [[["input"], value]]}
            else:
                fixture["symbols"][name] = {"rows": [[[member], step.post_values[name]]]}
        closed = ("exists", INPUT_VAR, INPUT_DOMAIN, ("exists", site.binder, _domain_name(site),
                                                    admitted[3][3]))
        if ladder.evaluate(closed, ctx, fixture):
            chosen.append(decision)
    return chosen


def _diagram_rules():
    rules = []
    for words in choice.LIFETIME_WORDS.values():
        shape = ("$NAME", "→", "[", "$NAME", "|", "$NAME", "|", *words.split(), "]")
        rules.append(ladder.Rule("@FAN", shape, lambda v, w=words: ("fan", v[0], v[3], v[5], w)))
    rules.append(ladder.Rule("@FAN", ("├", "→", "$NAME"), lambda v: ("edge", v[2], False)))
    rules.append(ladder.Rule("@FAN", ("└", "→", "$NAME"), lambda v: ("edge", v[2], True)))
    # A field-form candidate is the binder with its value: price = 1.
    rules.append(ladder.Rule("@FAN", ("├", "→", "$NAME", "=", "@CINT"), lambda v: ("edge", f"{v[2]}={v[4]}", False)))
    rules.append(ladder.Rule("@FAN", ("└", "→", "$NAME", "=", "@CINT"), lambda v: ("edge", f"{v[2]}={v[4]}", True)))
    rules.extend(_int_rules())
    rules.append(ladder.Rule("@FAN", ("└", "┄", "→", "none", "allowed"), lambda v: ("none",)))
    return rules


def _parse_diagram(model, text, rows, state, variables, event, context):
    """The fan's lines through ladder.earley; each visible edge is checked against its machine-readable row."""
    if rows is None:
        _refuse("diagram-rows-missing", "a fan diagram is read with its machine-readable rows")
    parsed = []
    for line in text.splitlines():
        if line.strip():
            values = ladder.earley(ladder.tokenize(line.strip()), _diagram_rules(), "@FAN")
            if len(set(values)) != 1:
                _refuse("diagram-syntax", f"line has {len(set(values))} readings: {line.strip()}")
            parsed.append(values[0])
    if not parsed or parsed[0][0] != "fan":
        _refuse("diagram-syntax", "a fan starts with INPUT → [SITE | CHOOSER | LIFETIME]")
    _, label, site_id, chooser, lifetime_words = parsed[0]
    edges = parsed[1:]
    if any(item[0] == "fan" for item in edges) or (edges and edges[-1][0] == "edge" and not edges[-1][2]) or any(
            item[0] == "edge" and item[2] for item in edges[:-1]):
        _refuse("diagram-syntax", "one fan per diagram; ├ marks every edge but the last, └ the last")
    site = model.site(site_id)
    lifetime = next(k for k, v in choice.LIFETIME_WORDS.items() if v == lifetime_words)
    visible = sorted(item[1] for item in edges if item[0] == "edge")
    if (rows.get("site"), rows.get("chooser"), rows.get("lifetime"), rows.get("input_label")) != (
            site_id, chooser, lifetime, label):
        _refuse("diagram-row-mismatch", "the fan header and its rows name different sites, choosers or lifetimes")
    if sorted(edge["label"] for edge in rows["edges"]) != visible:
        _refuse("diagram-row-mismatch", "the visible edges and the machine-readable rows differ",
                visible=visible, rows=sorted(edge["label"] for edge in rows["edges"]))
    given = {"state": state, "variables": dict(variables), "event": event, "context": dict(context)}
    if canonical(rows["input"]) != canonical(given):
        _refuse("diagram-row-mismatch", "the rows are for a different input")
    by_label = {d["label"]: d for _, _, d in _candidate_decisions(model, site, state, variables, event, context)}
    decisions = []
    for edge in sorted(rows["edges"], key=lambda e: e["label"]):
        decision = by_label.get(edge["label"])
        if decision is None or {k: v for k, v in decision.items() if k != "label"} != edge["decision"]:
            _refuse("diagram-row-invalid", f"edge {edge['label']} is not that candidate's decision at this input")
        decisions.append(decision)
    order = [c.label for c in site.candidates]
    decisions.sort(key=lambda d: order.index(d["label"]))
    return {"site": site_id, "chooser": chooser, "lifetime": lifetime, "input": given, "decisions": decisions}
