"""Additive declaration lowering and actual factory qualification adapter.

The reference decision table is computed independently by behavior.Model.
The real generated application's Authority must match every declared tuple.
No replacement receipt, publication, application adoption or upgrade is made.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile

from behavior import DECISION_OBLIGATIONS, Formula, Model, Refusal, check
import behavior2
import model_work
from workflow import checker_identity
from finite_resources import LEGACY, component_allowance, SCHEMA_ID_STOP


def check_declaration_ids(project):
    """Larger parser allowances cannot bypass the native allocator's format."""
    # Spec elaborate.rs sorts/checks IDs separately for each declaration kind.
    # Contract internals/declarations.rs small_id narrows these IDs to u16.
    ids = [(kind, int(value)) for kind, value in re.findall(
        r'(?m)^(project|namespace|type|field|variant|reason|component|law|channel)\s+([0-9]+)\b', project)]
    if len(ids) != len(set(ids)) or any(not 0 < value < SCHEMA_ID_STOP for _, value in ids):
        raise Refusal('native declaration IDs overlap or exceed the u16 format')


CORRESPONDENCE_TEST = '''//! ZAL initial state and finite reference decisions versus the library Authority.
#[test]
fn zal_whole_declared_domain_matches_authority() {
    let contract = application::v2_contract::Contract::new();
    let descriptor = contract.descriptor();
    let authority = application::authority(&descriptor).unwrap_or_else(|e| panic!("{e}"));
    let expected_initial: &[i128] = &@INITIAL@;
    assert_eq!(application::genesis_numbers().unwrap_or_else(|e| panic!("{e}")),
               expected_initial, "contract genesis differs from the ZAL initial state");
    // This literal comes from the ZAL interpreter, independently of the contract emitter.
    // Bind the entire table, including refusals, before claiming whole-domain coverage.
    let reference = @REFERENCE@;
    assert_eq!(include_str!("zal-authority-examples.txt"), reference,
               "ZAL reference table changed: missing, repeated or altered decisions");
    let rows = application::examples(reference)
        .unwrap_or_else(|e| panic!("{e}"));
    assert!(!rows.is_empty());
    for row in &rows {
        let checked = application::check(&authority, row);
        assert!(checked.is_ok(), "ZAL decision differs at inputs {:?}: {:?}", row.inputs, checked);
    }
    println!("ZAL whole-domain tuples checked: {}", rows.len());
}
'''


def correspondence_test(table, initial):
    """Bind owned reference text and initial values; no contract policy is read here."""
    return (CORRESPONDENCE_TEST.replace("@INITIAL@", json.dumps(initial))
            .replace("@REFERENCE@", json.dumps("\n".join(table) + "\n")))


def _input_text(witness):
    parts = [f"state {witness['state']}"]
    parts += [f"{name}={json.dumps(value)}" for name, value in sorted(witness.get("variables", {}).items())]
    parts.append(f"event {witness['event']}")
    parts += [f"{name}={json.dumps(value)}" for name, value in sorted(witness["context"].items())]
    return ", ".join(parts)


class ObligationRefusal(Refusal):
    """Lowering refused because a named decision obligation does not hold (plan row RW2)."""

    def __init__(self, obligation, obligations):
        self.obligation, self.obligations = obligation, obligations
        record = obligations.get(obligation) if isinstance(obligations, dict) else None
        status = record.get("status") if isinstance(record, dict) else "unreported"
        if status != "refuted":
            message = f"Lowering refused: {obligation} {status}; no finite result covers the declared domain"
        elif obligation == "determinacy":
            rules = ", ".join(item["rule"] for item in record["decisions"])
            message = (f"Lowering refused: determinacy refuted at {_input_text(record['witness'])}: "
                       f"rules {rules} are all enabled; rule order gives no precedence")
        else:
            traps = "; ".join(f"rule {item['rule']} would set {item['outcome']['variable']} to "
                              f"{item['outcome']['value']}, outside {item['outcome']['range'][0]}..="
                              f"{item['outcome']['range'][1]}" for item in record["rules"])
            message = f"Lowering refused: existence refuted at {_input_text(record['witness'])}: no decision; {traps}"
        super().__init__(message)


def require_decision_obligations(report):
    """Refuse by name a statement whose determinacy or existence does not hold on its declared domain."""
    obligations = report.get("obligations")
    for name in DECISION_OBLIGATIONS:
        record = obligations.get(name) if isinstance(obligations, dict) else None
        if not isinstance(record, dict) or record.get("status") != "holds":
            raise ObligationRefusal(name, obligations)


@model_work.bounded
def lower(model: Model, *, component_steps=LEGACY.component_steps, refinement_only=False) -> dict[str, str]:
    component_allowance(component_steps)
    if isinstance(model, behavior2.Machine):
        return lower_machine(model, component_steps=component_steps, refinement_only=refinement_only)
    if refinement_only:
        raise Refusal("refinement-only export supports profile 2 machines")
    report = check(model, checker_identity())
    require_decision_obligations(report)
    if report["status"] != "pass-with-scope":
        raise Refusal("Lowering needs passing finite-profile checks and no unresolved obligations")
    if len(model.states) < 2:
        raise Refusal("This factory-qualified subset requires at least two states for its independent rejected-genesis check")
    states = {name: 150 + i for i, name in enumerate(model.states)}
    events = {name: 120 + i for i, name in enumerate(model.events)}
    facts = {name: 160 + i for i, name in enumerate(model.facts)}
    reasons = {name: 200 + i for i, name in enumerate(sorted({model.default, *[r.reason for r in model.rules if r.reason]}))}

    def expression(formula: Formula, post=False):
        if formula.op in {"true", "false"}:
            return formula.op
        if formula.op == "fact":
            return f"context.102.{facts[formula.args[0]]}"
        if formula.op == "state":
            return f"{'post' if post else 'pre'}.100.110 == {states[formula.args[0]]}"
        if formula.op == "not":
            return f"!({expression(formula.args[0], post)})"
        return "(" + (" && " if formula.op == "and" else " || ").join(expression(a, post) for a in formula.args) + ")"

    project = ["zeno 1;", f"project 1 {model.name};", "namespace 2 dialogue;",
               "type 100 state ControlState;", "type 101 command Event;",
               "type 102 context Observations;",
               "type 105 data ControlLabel;", "field 110 100 control 105;"]
    if facts:
        project.append("type 106 bool ContextFact;")
        project.extend(f"field {fid} 102 observed_{name} 106;" for name, fid in facts.items())
    else:
        project.extend(["type 106 int UnitContext in 0..=0;", "field 160 102 unit 106;"])
    project.extend(f"variant {sid} 105 state_{name} none;" for name, sid in states.items())
    project.extend(f"variant {eid} 101 event_{name} none;" for name, eid in events.items())
    project.extend(f"reason {rid} refused_{name} precedence {i};" for i, (name, rid) in enumerate(reasons.items()))
    project.extend(["component 400 control {", "  owns 100;", "  reads pre.100;", "  writes post.100;",
                    "  contexts context.102;", f"  budget steps {component_steps};", "}", "merge [400];"])
    # Required structural law is explicitly type-only, not evidence about intent.
    shape = " || ".join(f"post.100.110 == {sid}" for sid in states.values())
    project.append(f"law 500 declared_control_domain on commit, genesis = {shape};")
    kinds = {"500": "StateInvariant"}
    for i, (name, formula) in enumerate(model.invariants, 501):
        project.append(f"law {i} invariant_{name} on commit, genesis = {expression(formula, True)};")
        kinds[str(i)] = "StateInvariant"
    cases = []
    for rule in model.rules:
        cases.append({"rule": rule.id,
                      "when": f"pre.100.110 == {states[rule.source]} && command.101 == {events[rule.event]} && ({expression(rule.guard)})",
                      "class": "Accept" if rule.target else "Reject",
                      "reason": reasons[rule.reason] if rule.reason else None,
                      "post": {"110": states[rule.target]} if rule.target else {}, "outbox": []})
    # The factory's ordered cases are equivalent only because check() proved
    # these guards disjoint over the declared finite domain.
    cases.append({"rule": "default", "when": "true", "class": "Reject",
                  "reason": reasons[model.default], "post": {}, "outbox": []})
    policy = {"schema": "zeno-fcis/template-declarative-policy/2", "template": model.name.replace("_", "-"),
              "roots": {"state": 100, "command": 101, "context": 102},
              "leaf_bindings": {"106": ["Bool"]} if facts else {}, "variables": {},
              "cases": cases, "genesis": {"110": states[model.initial]}, "law_kinds": kinds}

    def example(state, event, context):
        result = model.decide(state, event, context)
        inputs = [states[state], events[event], *[int(context[name]) for name in facts]]
        if not facts:
            inputs.append(0)
        reason = str(reasons[result["reason"]]) if result["reason"] else "-"
        return f"{' '.join(map(str, inputs))} | {result['class'].lower()} {reason} {states[result['state']]} | -"

    table = [example(state, event, context) for state, event, context in model.inputs()]
    # Persistent journey examples must be one actual trace, unlike the whole
    # Cartesian table. Take a deterministic path, then stop on a repeated state.
    journey = []
    state, seen = model.initial, set()
    while state not in seen:
        seen.add(state)
        options = [(event, context) for s, event, context in model.inputs()
                   if s == state and model.decide(s, event, context)["class"] == "Accept"]
        if not options:
            break
        event, context = options[0]
        journey.append(example(state, event, context))
        state = model.decide(state, event, context)["state"]
    # At least one rejection tests its explicit unchanged frame.
    rejects = [(event, context) for s, event, context in model.inputs()
               if s == state and model.decide(s, event, context)["class"] == "Reject"]
    if rejects:
        journey.append(example(state, *rejects[0]))
    correspondence = correspondence_test(table, [states[model.initial]])
    mapping = {"schema": "zal/factory-source-map/1", "revision": model.revision,
               "states": states, "events": events, "context_fields": facts, "reasons": reasons,
               "case_ids": [r.id for r in model.rules] + ["default"],
               "scope": "class, reason, successor and empty deliveries; not Step or publication identity equivalence"}
    check_declaration_ids('\n'.join(project))
    return {"project.zeno": "\n".join(project) + "\n", "v2/policy.json": json.dumps(policy, indent=2) + "\n",
            "tests/decision-examples.txt": "\n".join(journey) + "\n",
            "tests/zal-authority-examples.txt": "\n".join(table) + "\n",
            "tests/zal_correspondence.rs": correspondence, "zal-source-map.json": json.dumps(mapping, indent=2) + "\n"}


def _partial(node, accepted):
    """Fold the step's outcome class into a requirement; return a Python bool when it is constant."""
    op = node.op
    if op == "accepted":
        return accepted
    if op in {"true", "false"}:
        return op == "true"
    if op == "not":
        inner = _partial(node.args[0], accepted)
        return not inner if isinstance(inner, bool) else behavior2.Expr("not", (inner,))
    if op in {"and", "or"}:
        parts = [_partial(a, accepted) for a in node.args]
        if (False if op == "and" else True) in parts:
            return op == "or"
        kept = tuple(p for p in parts if not isinstance(p, bool))
        return op == "and" if not kept else kept[0] if len(kept) == 1 else behavior2.Expr(op, kept)
    if op == "implies":
        premise, conclusion = (_partial(a, accepted) for a in node.args)
        if premise is False or conclusion is True:
            return True
        if premise is True:
            return conclusion
        return behavior2.Expr("not", (premise,)) if conclusion is False else behavior2.Expr("implies", (premise, conclusion))
    if op == "iff":
        left, right = (_partial(a, accepted) for a in node.args)
        if isinstance(left, bool) and isinstance(right, bool):
            return left == right
        if isinstance(left, bool) or isinstance(right, bool):
            constant, other = (left, right) if isinstance(left, bool) else (right, left)
            return other if constant else behavior2.Expr("not", (other,))
        return behavior2.Expr("iff", (left, right))
    return node


# Fixed prefix of the historical native field layout. Additional observations
# use disjoint spillover IDs after the state fields.
FIRST_FACT_FIELD = 160
FIRST_INPUT_FIELD = 164
FIRST_VARIABLE_FIELD = 170


def machine_fields(model):
    fact_slots = FIRST_INPUT_FIELD - FIRST_FACT_FIELD
    input_slots = FIRST_VARIABLE_FIELD - FIRST_INPUT_FIELD
    variables = {item.name: FIRST_VARIABLE_FIELD + i for i, item in enumerate(model.variables)}
    spill = FIRST_VARIABLE_FIELD + len(variables)
    inputs = {item.name: FIRST_INPUT_FIELD + i if i < input_slots else spill + i - input_slots
              for i, item in enumerate(model.inputs)}
    spill += max(0, len(inputs) - input_slots)
    facts = {name: FIRST_FACT_FIELD + i if i < fact_slots else spill + i - fact_slots
             for i, name in enumerate(model.facts)}
    return facts, inputs, variables


def profile2_expressions(model, *, _paths=None, _event_path="command.101"):
    """Pure syntax lowering shared by export and advisory law proposals.

    No model execution or law verdict occurs here. Returned closures own only
    fresh name maps; the caller cannot mutate them or the immutable model.
    """
    states = {name: 150 + i for i, name in enumerate(model.states)}
    events = {name: 120 + i for i, name in enumerate(model.events)}
    fact_fields, input_fields, variables = machine_fields(model)
    facts = {name: f"context.102.{field}" for name, field in fact_fields.items()}
    inputs = {name: f"context.102.{field}" for name, field in input_fields.items()}
    if _paths is not None:
        facts = {name: _paths[name] for name in facts}
        inputs = {name: _paths[name] for name in inputs}

    def term(node, root):
        """root names where variables are read: pre, post, or the requirement law's pre/post pair."""
        op = node.op
        if op == "int":
            return str(node.args[0]) if node.args[0] >= 0 else f"({node.args[0]})"
        if op == "input":
            return inputs[node.args[0]]
        if op in {"var", "var_next"}:
            return f"{root[op == 'var_next']}.100.{variables[node.args[0]]}"
        return f"({term(node.args[0], root)} {'+' if op == 'add' else '-'} {term(node.args[1], root)})"

    def expression(node, root, law=False):
        """Case guards read a Boolean fact directly; a law formula's atoms must be comparisons."""
        op = node.op
        if op in {"true", "false"}:
            return op
        if op == "fact":
            return facts[node.args[0]] + (" == 1" if law else "")
        if op in {"state", "state_next"}:
            return f"{root[op == 'state_next']}.100.110 == {states[node.args[0]]}"
        if op == "event":
            return f"{_event_path} == {events[node.args[0]]}"
        if op == "not":
            return f"!({expression(node.args[0], root, law)})"
        if op in {"and", "or"}:
            return "(" + (" && " if op == "and" else " || ").join(expression(a, root, law) for a in node.args) + ")"
        if op == "implies":
            return f"({expression(node.args[0], root, law)} -> {expression(node.args[1], root, law)})"
        if op == "iff":
            left, right = expression(node.args[0], root, law), expression(node.args[1], root, law)
            return f"(({left} -> {right}) && ({right} -> {left}))"
        if op == "cmp":
            return f"({term(node.args[1], root)} {node.args[0]} {term(node.args[2], root)})"
        raise Refusal(f"unsupported lowering: {op}")

    return term, expression


def profile2_proposal(model, kind, name, formula, first_id):
    """Lower an invariant/requirement without checking whether it is true.

    Export uses these same expressions and outcome folding. The binary must
    check the returned laws; even a false proposal must reach that checker.
    """
    _, expression = profile2_expressions(model)
    if kind == "invariant":
        return (f"law {first_id} invariant_{name} on commit, genesis = "
                f"{expression(formula, ('post', 'post'), True)};",)
    laws = []
    for scope, accepted, roots in [("accept", True, ("pre", "post")),
                                   ("reject", False, ("pre", "pre"))]:
        folded = _partial(formula, accepted)
        if folded is True:
            continue
        body = "false" if folded is False else expression(folded, roots, True)
        laws.append(f"law {first_id + len(laws)} require_{name}_{scope} on {scope} = {body};")
    return tuple(laws)


@model_work.bounded
def lower_machine(model: behavior2.Machine, *, _bindings=None, component_steps=LEGACY.component_steps,
                  refinement_only=False) -> dict[str, str]:
    """Lower profile 2 to the contract; constructs without a contract form refuse by name."""
    component_allowance(component_steps)
    if model.players or model.games:
        raise Refusal("unsupported lowering: game players and properties; use export-game")
    safety = []
    for name, formula in model.properties:
        shape = behavior2.property_shape(formula)
        if shape["kind"] != "safety":
            raise Refusal(f"unsupported lowering: temporal property {name}")
        safety.append((name, shape["goal"]))
    for name, _ in model.fairness:
        raise Refusal(f"unsupported lowering: fairness assumption {name}")
    for kind, _ in model.obligations:
        raise Refusal(f"unsupported lowering: unresolved {kind}")
    report = behavior2.check(model, checker_identity())
    require_decision_obligations(report)
    if report["status"] != "pass-with-scope":
        raise Refusal("Lowering needs passing finite-profile checks and no unresolved obligations")
    # The two-state rule serves the factory scaffold's rejected-genesis check (qualify).
    # A refinement-only export is compared by native refine-check, never qualified, and is
    # marked so in its source map; the refusal stays for every factory-bound export.
    if len(model.states) < 2 and (not refinement_only or _bindings is not None):
        raise Refusal("This factory-qualified subset requires at least two states for its independent rejected-genesis check")
    states = {name: 150 + i for i, name in enumerate(model.states)}
    events = {name: 120 + i for i, name in enumerate(model.events)}
    facts, inputs, variables = machine_fields(model)
    reasons = {name: 200 + i for i, name in enumerate(sorted({model.default, *[r.reason for r in model.rules if r.reason]}))}

    if _bindings is not None:
        names = {*facts, *inputs}
        if (type(_bindings) is not dict or set(_bindings) != names
                or any(type(source) is not str or source not in {"command", "context"}
                       for source in _bindings.values())):
            raise Refusal("app binding must assign every model observation to one supported root")
        bindings = dict(_bindings)
        positions = {**facts, **inputs}
        paths = {name: f"{bindings[name]}.{101 if bindings[name] == 'command' else 102}.{field}"
                 for name, field in positions.items()}
        event_path = "command.101.119"
    else:
        bindings, paths, event_path = None, None, "command.101"
    term, expression = profile2_expressions(model, _paths=paths, _event_path=event_path)

    observed = bool(facts or inputs) if bindings is None else any(source == "context" for source in bindings.values())
    project = ["zeno 1;", f"project 1 {model.name};", "namespace 2 dialogue;",
               "type 100 state ControlState;", "type 101 command Event;",
               "type 102 context Observations;",
               "type 105 data ControlLabel;"]
    if bindings is not None:
        project.append("type 103 data EventAction;")
    if facts:
        project.append("type 106 bool ContextFact;")
    if not observed:
        if bindings is None:
            project.extend(["type 106 int UnitContext in 0..=0;", "field 160 102 unit 106;"])
        else:
            project.extend(["type 104 int UnitContext in 0..=0;", "field 159 102 unit 104;"])
    # These ranges are the legacy type-ID layout. Extra variable types follow
    # the input types to avoid collisions while preserving every legacy ID.
    first_variable_type, first_input_type = 107, 111
    variable_type_gap = first_input_type - first_variable_type

    def variable_type(i):
        if i < variable_type_gap:
            return first_variable_type + i
        return first_input_type + len(inputs) + i - variable_type_gap
    project.extend(f"type {variable_type(i)} int Variable{i} in {v.low}..={v.high};" for i, v in enumerate(model.variables))
    project.extend(f"type {first_input_type + i} int Input{i} in {v.low}..={v.high};" for i, v in enumerate(model.inputs))
    project.append("field 110 100 control 105;")
    project.extend(f"field {fid} 100 var_{name} {variable_type(i)};" for i, (name, fid) in enumerate(variables.items()))
    if bindings is not None:
        project.append("field 119 101 action 103;")
    project.extend(f"field {fid} {101 if bindings is not None and bindings[name] == 'command' else 102} observed_{name} 106;"
                   for name, fid in facts.items())
    project.extend(f"field {fid} {101 if bindings is not None and bindings[name] == 'command' else 102} input_{name} {first_input_type + i};"
                   for i, (name, fid) in enumerate(inputs.items()))
    project.extend(f"variant {sid} 105 state_{name} none;" for name, sid in states.items())
    project.extend(f"variant {eid} {101 if bindings is None else 103} event_{name} none;" for name, eid in events.items())
    project.extend(f"reason {rid} refused_{name} precedence {i};" for i, (name, rid) in enumerate(reasons.items()))
    project.extend(["component 400 control {", "  owns 100;", "  reads pre.100;", "  writes post.100;",
                    "  contexts context.102;", f"  budget steps {component_steps};", "}", "merge [400];"])
    shape = " || ".join(f"post.100.110 == {sid}" for sid in states.values())
    project.append(f"law 500 declared_control_domain on commit, genesis = {shape};")
    kinds = {"500": "StateInvariant"}
    for i, (name, formula) in enumerate(model.invariants, 501):
        project.append(f"law {i} invariant_{name} on commit, genesis = {expression(formula, ('post', 'post'), True)};")
        kinds[str(i)] = "StateInvariant"
    property_laws = {name: [] for name, _ in safety}
    # Reserve two law IDs per possible accept/reject pair. Preserve the legacy
    # group bases when the preceding group fits entirely before them.
    first_requirement = max(520, 501 + len(model.invariants))
    first_property = max(540, first_requirement + 2 * len(model.requirements))
    for prefix, claims, first_law in [("require", model.requirements, first_requirement),
                                      ("property", safety, first_property)]:
        law = first_law
        for name, formula in claims:
            # A rejection keeps every field, so its post-state reads are the pre-state.
            for scope, accepted, root, kind in [("accept", True, ("pre", "post"), "AuthoritySubjectRecipient"),
                                                ("reject", False, ("pre", "pre"), "RejectNoAuthority")]:
                folded = _partial(formula, accepted)
                if folded is True:
                    continue
                body = "false" if folded is False else expression(folded, root, True)
                project.append(f"law {law} {prefix}_{name}_{scope} on {scope} = {body};")
                kinds[str(law)] = kind
                if prefix == "property":
                    property_laws[name].append(law)
                law += 1

    def update(item):
        value = term(item.term, ("pre", "post"))
        if item.op == "=":
            return item.term.args[0] if item.term.op == "int" else value
        return f"pre.100.{variables[item.variable]} {'+' if item.op == '+=' else '-'} {value}"

    cases = []
    for rule in model.rules:
        post = {"110": states[rule.target], **{str(variables[u.variable]): update(u) for u in rule.updates}} if rule.target else {}
        cases.append({"rule": rule.id,
                      "when": f"pre.100.110 == {states[rule.source]} && {event_path} == {events[rule.event]} && ({expression(rule.guard, ('pre', 'pre'))})",
                      "class": "Accept" if rule.target else "Reject",
                      "reason": reasons[rule.reason] if rule.reason else None, "post": post, "outbox": []})
    # The factory's ordered cases are equivalent only because check() proved
    # these guards disjoint over the declared finite domain.
    cases.append({"rule": "default", "when": "true", "class": "Reject",
                  "reason": reasons[model.default], "post": {}, "outbox": []})
    policy = {"schema": "zeno-fcis/template-declarative-policy/2", "template": model.name.replace("_", "-"),
              "roots": {"state": 100, "command": 101, "context": 102},
              "leaf_bindings": {"106": ["Bool"]} if facts else {}, "variables": {},
              "cases": cases,
              "genesis": {"110": states[model.initial], **{str(variables[v.name]): v.initial for v in model.variables}},
              "law_kinds": kinds}
    names = [v.name for v in model.variables]

    def admissible(state, values):
        probe = behavior2._Step(state, values, None, {})
        return all(behavior2.holds(f, probe) for _, f in model.invariants)

    observations = sorted((field, name) for name, field in {**facts, **inputs}.items())

    def example(state, values, event, context):
        result = model.decide(state, values, event, context)
        inputs_row = [states[state], *[values[n] for n in names], events[event]]
        if bindings is None:
            inputs_row.extend(int(context[name]) for _, name in observations)
        else:
            for source in ("command", "context"):
                inputs_row.extend(int(context[name]) for _, name in observations if bindings[name] == source)
        if not observed:
            inputs_row.append(0)
        reason = str(reasons[result["reason"]]) if result["reason"] else "-"
        post = [states[result["state"]], *[result["variables"][n] for n in names]]
        return f"{' '.join(map(str, inputs_row))} | {result['class'].lower()} {reason} {' '.join(map(str, post))} | -"

    domain = [row for row in model.inputs_domain() if admissible(row[0], row[1])]
    # ZAL safety ranges over reachable executions; contract laws cover every
    # admissible pre-state. Refuse a strengthening that would change decisions
    # on unreachable inputs instead of silently changing the reference model.
    for row in domain:
        step = model.outcome(*row)[1]
        for name, goal in safety:
            if not behavior2.holds(goal, step):
                raise Refusal(f"unsupported lowering: temporal property {name} does not hold on every admissible step")
    table = [example(*row) for row in domain]
    # One deterministic persistent journey from genesis, stopping on a repeated configuration.
    journey, seen = [], set()
    state, values = model.initial, model.initial_values()
    contexts = list(model.contexts())
    while (state, tuple(values[n] for n in names)) not in seen:
        seen.add((state, tuple(values[n] for n in names)))
        options = [(event, context) for event in model.events for context in contexts
                   if model.decide(state, values, event, context)["class"] == "Accept"]
        if not options:
            break
        event, context = options[0]
        journey.append(example(state, values, event, context))
        result = model.decide(state, values, event, context)
        state, values = result["state"], result["variables"]
    rejects = [(event, context) for event in model.events for context in contexts
               if model.decide(state, values, event, context)["class"] == "Reject"]
    if rejects:
        journey.append(example(state, values, *rejects[0]))
    mapping = {"schema": "zal/factory-source-map/2", "profile": model.profile, "revision": model.revision,
               "states": states, "events": events, "context_fields": facts, "input_fields": inputs,
               "variable_fields": variables, "reasons": reasons,
               "case_ids": [r.id for r in model.rules] + ["default"],
               "laws": {k: v for k, v in kinds.items()},
               "property_laws": property_laws,
               "reference_domain": {"admissible_tuples": len(table), "declared_tuples": report["input_tuples"],
                                    "excluded": "pre-states that break a declared invariant; the contract's genesis "
                                                "and commit laws keep every held state admissible"},
               "correspondence": "tested correspondence, not a theorem",
               "scope": "class, reason, successor control state and variables, and empty deliveries; "
                        "not Step or publication identity equivalence"}
    if refinement_only:
        mapping["export_use"] = ("refinement-only: for native contract refine-check against an existing contract; "
                                 "not factory-qualified, not for qualify or new --contract")
    if bindings is not None:
        mapping.update(schema="zal/factory-source-map/3", event_field=119,
                       bindings={name: {"root": bindings[name], "field": field, "path": paths[name]}
                                 for name, field in {**facts, **inputs}.items()},
                       context_fields={name: field for name, field in facts.items() if bindings[name] == "context"},
                       unit_context_field=None if observed else 159)
    check_declaration_ids('\n'.join(project))
    return {"project.zeno": "\n".join(project) + "\n", "v2/policy.json": json.dumps(policy, indent=2) + "\n",
            "tests/decision-examples.txt": "\n".join(journey) + "\n",
            "tests/zal-authority-examples.txt": "\n".join(table) + "\n",
            "tests/zal_correspondence.rs": correspondence_test(
                table, [states[model.initial], *[v.initial for v in model.variables]]),
            "zal-source-map.json": json.dumps(mapping, indent=2) + "\n"}


def write_new(files: dict[str, str], destination: Path, *, exact_utf8=False):
    """Preflight encodings; optionally preserve exact UTF-8 bytes and newlines."""
    if destination.exists() and (destination.is_symlink() or any(destination.iterdir())):
        raise Refusal("Export destination must be absent or an empty directory")
    encoded = {name: contents.encode("utf-8" if exact_utf8 else "ascii") for name, contents in files.items()}
    destination.mkdir(parents=True, exist_ok=True)
    for name, contents in files.items():
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if exact_utf8:
            path.write_bytes(encoded[name])
        else:
            path.write_text(contents, encoding="ascii")


def refine_check(model, contract: Path, cli: Path, max_checks=262144):
    """Compare a contract to the existing ZAL lowering through the native checker.

    The identity abstraction keeps the lowered state and input layouts. This
    shell grants no authority and implements no decisions or refinement verdict.
    """
    files = lower(model)
    states = len(model.states)
    if isinstance(model, behavior2.Machine):
        for variable in model.variables:
            states *= variable.high - variable.low + 1
    pins = {"schema": "zeno-fcis/contract-refinement/1", "abstraction": list(range(states)),
            "invalid_state_law": 500}

    def bounded_source(path):
        # The native refinement profile admits at most 1 MiB per source.
        with path.open("rb") as stream:
            data = stream.read((1 << 20) + 1)
        if len(data) > 1 << 20:
            raise Refusal("Contract refinement source exceeds 1 MiB")
        return data

    for side, project, policy in [("abstract", files["project.zeno"].encode("ascii"), files["v2/policy.json"].encode("ascii")),
                                  ("concrete", bounded_source(contract / "project.zeno"), bounded_source(contract / "v2/policy.json"))]:
        pins[f"{side}_project_sha256"] = hashlib.sha256(project).hexdigest()
        pins[f"{side}_policy_sha256"] = hashlib.sha256(policy).hexdigest()
    with tempfile.TemporaryDirectory(prefix="zal-refinement-") as temporary:
        work = Path(temporary)
        write_new(files, work / "abstract")
        mapping = work / "abstraction.json"
        mapping.write_text(json.dumps(pins), encoding="ascii")
        command = [str(cli.resolve()), "contract", "refine-check", str(work / "abstract"), str(contract.resolve()),
                   "--abstraction", str(mapping), "--max-checks", str(max_checks), "--format", "json"]
        try:
            checked = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
        except subprocess.TimeoutExpired as error:
            raise Refusal("Native refinement did not finish within 120 seconds; no refinement result") from error
    result = json.loads(checked.stdout)
    return {"schema": "zal/contract-refinement/1", "revision": model.revision, "checker": checker_identity(),
            "status": result.get("verdict", result.get("status")), "contract_check": result,
            "scope": "native finite refinement of the existing lowering, with identical state and input layouts; "
                     "ZAL correspondence is tested separately by the generated Authority examples",
            "authority": "none"}, checked.returncode


def qualify(model: Model, root: Path, cli: Path, output: Path | None = None):
    files = lower(model)
    if not cli.is_file():
        raise Refusal("Build the pinned zeno-fcis CLI first")
    report = {"schema": "zal/factory-qualification/1", "revision": model.revision,
              "checker": checker_identity(),
              "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
              "authoring_hashes": {name: hashlib.sha256((Path(__file__).parent / name).read_bytes()).hexdigest()
                                   for name in ["behavior.py", "factory.py", "workflow.py",
                                                *(["behavior2.py"] if isinstance(model, behavior2.Machine) else [])]},
              "cli_sha256": hashlib.sha256(cli.read_bytes()).hexdigest(),
              "declaration_hashes": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files.items()},
              "authority": "none", "checks": [], "status": "unfinished"}
    with tempfile.TemporaryDirectory(prefix="zal-factory-") as temporary:
        work = Path(temporary)
        def public(text):
            for actual, neutral in [(str(cli), "<zeno-fcis-cli>"), (str(work), "<temporary>"),
                                    (str(root), "<source>"),
                                    (os.environ.get("CARGO_TARGET_DIR", str(root / "target/zal-app")), "<target>")]:
                text = text.replace(actual, neutral)
            return text
        contract, app = work / "contract", work / "app"
        write_new(files, contract)
        commands = [
            [str(cli), "generate", "contract", str(contract), "--format", "json"],
            [str(cli), "generate", "contract", str(contract), "--check", "--format", "json"],
            [str(cli), "contract", "review", str(contract), "--max-tuples", "1024", "--out", str(work / "review.json"), "--format", "json"],
            [str(cli), "new", str(app), "--contract", str(contract), "--source", str(root)],
        ]
        for command in commands:
            result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=120, check=False)
            report["checks"].append({"command": [public(arg) for arg in command],
                                     "exit_code": result.returncode, "stdout": public(result.stdout[-8000:]), "stderr": public(result.stderr[-2000:])})
            if result.returncode:
                if output:
                    output.write_text(json.dumps(report, indent=2) + "\n")
                return report
        for name in ["tests/zal-authority-examples.txt", "tests/zal_correspondence.rs"]:
            (app / name).write_text(files[name])
        lock_command = ["cargo", "+1.97.1", "generate-lockfile", "--manifest-path", str(app / "Cargo.toml"), "--offline"]
        locked = subprocess.run(lock_command, cwd=root, capture_output=True, text=True, timeout=60, check=False)
        report["checks"].append({"command": [public(arg) for arg in lock_command],
                                 "exit_code": locked.returncode, "stdout": public(locked.stdout[-2000:]), "stderr": public(locked.stderr[-2000:])})
        if locked.returncode:
            if output:
                output.write_text(json.dumps(report, indent=2) + "\n")
            return report
        report["application_lock_sha256"] = hashlib.sha256((app / "Cargo.lock").read_bytes()).hexdigest()
        command = ["cargo", "+1.97.1", "test", "--manifest-path", str(app / "Cargo.toml"), "--locked", "--offline", "--", "--nocapture"]
        result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=240, check=False,
                                env={**os.environ, "CARGO_TARGET_DIR": os.environ.get("CARGO_TARGET_DIR", str(root / "target/zal-app"))})
        report["checks"].append({"command": [public(arg) for arg in command],
                                 "exit_code": result.returncode, "stdout": public(result.stdout[-10000:]), "stderr": public(result.stderr[-3000:])})
        report["status"] = "pass-with-scope" if result.returncode == 0 else "unfinished"
        report["input_tuples"] = (sum(1 for _ in model.inputs()) if isinstance(model, Model)
                                  else files["tests/zal-authority-examples.txt"].count("\n"))
    if output:
        output.write_text(json.dumps(report, indent=2) + "\n")
    return report
