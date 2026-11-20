"""Decide a card candidate: build each card from ranks and tables, judge it.

The only delegated step is the named family judge, shift_family.check_path,
whose module digest the verdict reports. Everything else - menu decoding,
skeleton filling, encoder construction, staging - is derived here from the
issued pins and the candidate.
"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import behavior2
import finite_program
import shift_family
import shift_family_card as cards
import shift_joint
import shift_search

from .grammar import IssuedGrammar, expanded
from .model import domain_values
from .wire import (Refusal, agree, canonical, decode, digest, fields, path_parts,
                   require)


def binding_sites(tree):
    sites = {}

    def visit(node, path=(), scope=None):
        scope = {} if scope is None else scope
        if node[0] == "shared":
            sites.setdefault(node[1], []).append(scope)
        elif node[0] not in {"const", "var", "param"}:
            for index, child in shift_search.children(node):
                child_scope = scope
                if node[0] == "let" and index == 3:
                    require(node[1] not in scope and node[1] not in ("x", "z"),
                            "shadowed decoder local", "policy-refused")
                    child_scope = {**scope, node[1]: (path, node[2])}
                visit(child, (*path, index), child_scope)

    visit(tree)
    return sites


def projection(entry, scopes, interface, variables, domain):
    path, kind = entry["path"], entry["kind"]
    require(type(path) is list and path and all(type(x) is str for x in path),
            "invalid joint projection", "policy-refused")
    if path[0] == "local":
        require(len(path) == 2 and all(path[1] in s for s in scopes),
                "local projection must resolve at every shared occurrence", "policy-refused")
        binders = [s[path[1]] for s in scopes]
        require(all(b[0] == binders[0][0] for b in binders),
                "shared local resolves to different binders", "policy-refused")
        term = binders[0][1]
        expr = ["var", path[1]]
    else:
        require(len(path) == 3 and path[1] == "variables", "nonpublic machine projection",
                "policy-refused")
        term = expr = ["get", ["get", ["var", path[0]], ["const", "variables"]],
                       ["const", path[2]]]

    if term[:1] == ["const"] and type(term[1]) in (bool, int):
        actual = "Bool" if type(term[1]) is bool else "Int"
        low = high = term[1]
    else:
        bounds = next((bounds for root in shift_joint.INTERFACES[interface]
                       for name, bounds in variables[root].items()
                       if term == ["get", ["get", ["var", root], ["const", "variables"]],
                                   ["const", name]]), None)
        require(bounds is not None, "unissued projection or local initializer",
                "policy-refused")
        actual, (low, high) = "Int", bounds
    require(actual == kind, "wrong joint projection sort", "policy-refused")
    allowed = domain_values(domain)
    require(low in allowed and high in allowed,
            f"joint projection {path} supplies {low}..{high} outside declared {domain}",
            "outside-profile")
    return expr


def variable_ranges(endpoint, raw, bindings):
    if endpoint["kind"] == cards.TEMPLATE_KIND:
        template = behavior2.parse_template(raw.decode("ascii"),
                                            endpoint.get("syntax", "symbolic"))
        models = (cards.bound_bindings(template, binding) for binding in bindings)
    elif endpoint["kind"] == "zal-model":
        models = [behavior2.parse_any(raw.decode("ascii"),
                                      endpoint.get("syntax", "symbolic"))]
    else:
        return {}
    ranges = {}
    for model in models:
        for v in getattr(model, "variables", ()):
            low, high = ranges.get(v.name, (v.low, v.high))
            ranges[v.name] = min(low, v.low), max(high, v.high)
    return ranges


def read_task(reader, owner, adapter, ports):
    """Load and validate every pin a joint task binds, returning closed data."""
    fields(adapter, "kind request_template hole_ports dependencies", "joint adapter")
    request_path, request = reader.get(owner, adapter["request_template"])
    # Validate the joint judge's named allocations before opening any session.
    for field in ("fold_allowance", "card_allowance", "replay_allowance", "budget_work",
                  "replay_budget_work", "machine_row_allowance"):
        try:
            shift_search.named_value(request.get(field), field.replace("_", " "))
        except ValueError as error:
            raise Refusal(str(error), "malformed") from error
    _, hole_ports = reader.get(owner, adapter["hole_ports"])
    fields(hole_ports, "schema holes", "hole ports")
    require(hole_ports["schema"] == "zal/language-hole-ports/1", "hole-port profile")
    require(type(adapter["dependencies"]) is list, "joint dependency list")
    content = {}
    for pin in adapter["dependencies"]:
        path, raw = reader.get(request_path, pin, raw=True)
        relative = path.relative_to(request_path.parent).as_posix()
        require(relative not in content, "duplicate joint dependency")
        content[relative] = raw
    base_path, base = reader.get(request_path, request["base"])
    require(base_path.relative_to(request_path.parent).as_posix() in content,
            "missing base dependency")
    resolved = {}
    endpoints = {}
    for role in ("source", "target"):
        endpoint = base[role]
        relative = (base_path.parent / Path(*path_parts(endpoint["path"]))) \
            .relative_to(request_path.parent)
        require(relative.as_posix() in content
                and digest(content[relative.as_posix()]) == endpoint["sha256"],
                f"missing pinned joint {role}", "different-problem")
        resolved[role] = relative.as_posix()
        endpoints[role] = content[relative.as_posix()]
    sets = {}
    set_docs = {}
    for role, name in request["values"].items():
        path_parts(name)
        require(name in content, "missing pinned joint values", "different-problem")
        document = decode(content[name])
        fields(document, "id reason schema values", "joint value set")
        set_docs[role] = document
        sets[role] = document["values"]
    require({"development", "held_out", "replay_held_out"} <= set(sets),
            "joint request omits an issued binding role", "different-problem")
    replay_bindings = {canonical(binding) for binding in sets["replay_held_out"]}
    require(all(canonical(binding) in replay_bindings for binding in sets["held_out"]),
            "replay role omits an issued held-out binding", "different-problem")
    flat = [binding for role in sets.values() for binding in role]
    variables = {root: variable_ranges(base[role], endpoints[role], flat)
                 for root, role in (("x", "source"), ("z", "target"))}
    decoder = request["decoder"]
    sites = binding_sites(decoder["skeleton"])
    holes = hole_ports["holes"]
    require(set(holes) == set(sites) == set(decoder["menus"]),
            "incomplete shared-hole projections")
    require(decoder["interface"] in shift_joint.INTERFACES, "unknown joint decoder interface")
    projections = {}
    for hole, entries in holes.items():
        require(type(entries) is list and len(entries) == len(ports),
                "incomplete joint port list")
        projections[hole] = []
        for entry, port in zip(entries, ports):
            fields(entry, "kind path", "joint projection")
            require(entry["kind"] == port["domain"]["kind"],
                    "joint hole port sorts differ from public interface", "policy-refused")
            projections[hole].append(
                projection(entry, sites[hole], decoder["interface"], variables,
                           port["domain"]))
    source = base["source"]
    if source["kind"] == cards.TEMPLATE_KIND:
        parsed = behavior2.parse_template(endpoints["source"].decode("ascii"),
                                          source.get("syntax", "symbolic"))
        models = [cards.bound_bindings(parsed, bindings)
                  for bindings in sets["development"] + sets["held_out"]]
    else:
        models = [behavior2.parse_any(endpoints["source"].decode("ascii"),
                                      source.get("syntax", "symbolic"))]
    axes = []
    for axis in request["encoder_axes"]:
        values = {k for m in models for v in m.variables if v.name == axis["from"]
                  for k in range(v.low, v.high + 1)}
        require(bool(values), "missing issued encoder keys", "different-problem")
        axes.append(dict(axis, keys=sorted(values)))
    return {"request": request, "projections": projections, "content": content,
            "holes": holes, "base": base, "endpoints": endpoints, "sets": sets,
            "set_docs": set_docs, "axes": axes, "base_path": base_path}


def fill(skeleton, choices):
    """Instantiate the issued skeleton with independently emitted expressions."""
    if isinstance(skeleton, list):
        if skeleton[:1] == ["shared"]:
            return choices[skeleton[1]]
        return [fill(element, choices) for element in skeleton]
    if isinstance(skeleton, dict):
        return {key: fill(value, choices) for key, value in skeleton.items()}
    return skeleton


def shape(term):
    if term[0] in ("var", "const"):
        return 1, 1
    children = [shape(child) for child in term[1:]]
    return 1 + sum(n for n, _ in children), 1 + max(d for _, d in children)


def emitted(core, ports):
    """Lower an expanded term to the machine expression: port i names projections[i]."""
    tag = core[0]
    if tag == "port":
        return ports[core[1]]
    if tag == "Int":
        return ["const", int(core[1])]
    return [tag, *(emitted(child, ports) for child in core[1:])]


def issued_encoder(base, axes, tables):
    encoder = deepcopy(base["encoder"])
    slots = encoder["expression"][1]["variables"][1]
    for axis in axes:
        name = axis["from"]
        values = tables[name]
        require(set(values) == {str(k) for k in axis["keys"]} and
                all(type(v) is int and v in axis["image"] for v in values.values()),
                "unissued encoder table", "malformed")
        selector = ["get", ["get", ["var", "x"], ["const", "variables"]], ["const", name]]
        tree = ["const", "no-table-entry"]
        for k in reversed(axis["keys"]):
            tree = ["if", ["eq", selector, ["const", k]], ["const", values[str(k)]], tree]
        slots[axis["to"]] = tree
    return encoder


def card_agrees(instances):
    """A design agrees when the judge found it on every binding with coverage."""
    return bool(instances) and all(i["verdict"] == "Found" and
                                   (i.get("coverage") or {}).get("completed") is True
                                   for i in instances)


def card_check(context, task, language, candidate):
    """card-qualified when a candidate design's card agrees on every binding."""
    require(type(candidate) is dict and set(candidate) <= {"task", "designs"},
            "card candidate carries unissued fields", "malformed")
    require(candidate.get("task") == task["id"], "candidate belongs to another task")
    joint = task["_joint"]
    request, decoder = joint["request"], joint["request"]["decoder"]
    limits = context["limits"]
    kinds = [d["kind"] for d in task["domain"]]
    holes = joint["holes"]
    grammar = IssuedGrammar(language, kinds)
    total = sum(grammar.shells)
    require(total > 0 and total ** len(holes)
            <= min(limits["roots"], request["fold_allowance"]["value"]),
            "joint menu exceeds issued grammar allocation", "outside-profile")
    designs = candidate.get("designs")
    require(type(designs) is list, "invalid card designs")
    require(designs, "no candidate designs", "open")
    require(len(designs) <= request["replay_allowance"]["value"],
            "joint replay allowance", "outside-profile")
    sets, endpoints, base, axes = joint["sets"], joint["endpoints"], joint["base"], joint["axes"]
    judged = []
    for index, design in enumerate(designs):
        fields(design, "choices tables", "card design")
        require(set(design["choices"]) == set(holes), "card design holes differ from issue")
        choices = {}
        for hole, label in design["choices"].items():
            require(type(label) is str and label.startswith("term-"),
                    f"card design label is not a menu entry at hole {hole}")
            rank, _, checksum = label[5:].rpartition("-")
            require(rank.isdecimal() and 1 <= int(rank) <= total,
                    f"card design rank outside menu at hole {hole}")
            term = grammar.term(int(rank))
            expression = emitted(expanded(term, language, limits), joint["projections"][hole])
            require(digest(canonical(expression)) == checksum,
                    f"card choice does not name the issued term at hole {hole}",
                    "malformed")
            nodes, depth = shape(expression)
            require(nodes <= limits["expanded_nodes"] and depth <= limits["expanded_depth"],
                    "joint expression exceeds issued expansion allocation", "outside-profile")
            choices[hole] = expression
        expression = fill(decoder["skeleton"], choices)
        encoder = issued_encoder(base, axes, design["tables"])
        with TemporaryDirectory() as scratch:
            scratch = Path(scratch)
            card = deepcopy(base)
            card["id"] = f"verdict-card-{index}"
            card["encoder"] = encoder
            card["decoder"] = {"interface": decoder["interface"],
                               "program": {"schema": finite_program.PROFILE,
                                           "expression": expression}}
            for role, raw in endpoints.items():
                path = scratch / role
                path.write_bytes(raw)
                card[role]["path"] = str(path)
            card_path = scratch / "card.json"
            card_path.write_bytes(canonical(card))
            for role, raw_doc in joint["set_docs"].items():
                (scratch / role).write_bytes(canonical(raw_doc))
            direct = shift_family.check_path(
                card_path, development=scratch / "development",
                held_out=scratch / "replay_held_out",
                budget_work=request["replay_budget_work"]["value"],
                machine_row_allowance=request["machine_row_allowance"]["value"],
                out=scratch / "check", witness_mode="first-k",
                witnesses=shift_search.REPLAY_WITNESSES)
        agree(canonical([r["bindings"] for r in direct["development"]])
              == canonical(sets["development"])
              and canonical([r["bindings"] for r in direct["held_out"]])
              == canonical(sets["replay_held_out"]),
              "whole-card judge changed the issued bindings")
        instances = direct["development"] + direct["held_out"]
        judged.append({"choices": design["choices"], "card_sha256": digest(canonical(card)),
                       "agrees": card_agrees(instances),
                       "bindings": {canonical(i["bindings"]).decode("ascii"):
                                    i["verdict"] for i in instances}})
    return ("card-qualified" if any(d["agrees"] for d in judged) else "no-verdict",
            {"task": task["id"], "designs": judged,
             "judge": {"module": "shift_family", "file_sha256": digest(
                 Path(shift_family.__file__).read_bytes())}})
