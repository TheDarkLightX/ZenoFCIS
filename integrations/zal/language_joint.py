"""Emit only the menus of a pinned native joint request."""
from pathlib import Path
from copy import deepcopy

import behavior2
import shift_family_card as cards
import shift_joint
import shift_search

from language_io import atomic_bytes, decode, path_parts, publish
from language_selection import canonical, digest
from problem_language import Refusal, Stopped, domain_values, expand, fields, native_expr, require, terms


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
        require(len(path) == 3 and path[1] == "variables", "nonpublic machine projection", "policy-refused")
        term = expr = ["get", ["get", ["var", path[0]], ["const", "variables"]], ["const", path[2]]]

    if term[:1] == ["const"] and type(term[1]) in (bool, int):
        actual = "Bool" if type(term[1]) is bool else "Int"
        low = high = term[1]
    else:
        bounds = next((bounds for root in shift_joint.INTERFACES[interface]
                       for name, bounds in variables[root].items()
                       if term == ["get", ["get", ["var", root], ["const", "variables"]], ["const", name]]), None)
        require(bounds is not None, "unissued projection or local initializer", "policy-refused")
        actual, (low, high) = "Int", bounds
    require(actual == kind, "wrong joint projection sort", "policy-refused")
    allowed = domain_values(domain)
    require(low in allowed and high in allowed,
            f"joint projection {path} supplies {low}..{high} outside declared {domain}", "outside-profile")
    return expr


def variable_ranges(endpoint, raw, bindings):
    if endpoint["kind"] == cards.TEMPLATE_KIND:
        template = behavior2.parse_template(raw.decode("ascii"), endpoint.get("syntax", "symbolic"))
        models = (cards.bound_bindings(template, binding) for binding in bindings)
    elif endpoint["kind"] == "zal-model":
        models = [behavior2.parse_any(raw.decode("ascii"), endpoint.get("syntax", "symbolic"))]
    else:
        return {}
    ranges = {}
    for model in models:
        for v in getattr(model, "variables", ()):
            low, high = ranges.get(v.name, (v.low, v.high))
            ranges[v.name] = min(low, v.low), max(high, v.high)
    return ranges


def read_task(reader, owner, adapter, ports):
    fields(adapter, "kind request_template hole_ports dependencies", "joint adapter")
    request_path, request = reader.get(owner, adapter["request_template"])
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
    require(base_path.relative_to(request_path.parent).as_posix() in content, "missing base dependency")
    resolved = {}
    for role in ("source", "target"):
        endpoint = base[role]
        relative = (base_path.parent / Path(*path_parts(endpoint["path"]))).relative_to(request_path.parent)
        require(relative.as_posix() in content and digest(content[relative.as_posix()]) == endpoint["sha256"],
                f"missing pinned joint {role}", "different-problem")
        resolved[role] = relative.as_posix()
    bindings = {}
    for value in request["values"].values():
        path_parts(value)
        require(value in content, "missing pinned joint values", "different-problem")
        for binding in decode(content[value])["values"]:
            bindings[canonical(binding)] = binding
    variables = {root: variable_ranges(base[role], content[resolved[role]], bindings.values())
                 for root, role in (("x", "source"), ("z", "target"))}
    decoder = request["decoder"]
    sites = binding_sites(decoder["skeleton"])
    holes = hole_ports["holes"]
    require(set(holes) == set(sites) == set(decoder["menus"]), "incomplete shared-hole projections")
    require(decoder["interface"] in shift_joint.INTERFACES, "unknown joint decoder interface")
    projections = {}
    for hole, entries in holes.items():
        require(type(entries) is list and len(entries) == len(ports), "incomplete joint port list")
        projections[hole] = []
        for entry, port in zip(entries, ports):
            fields(entry, "kind path", "joint projection")
            require(entry["kind"] == port["domain"]["kind"],
                    "joint hole port sorts differ from public interface", "policy-refused")
            projections[hole].append(projection(entry, sites[hole], decoder["interface"], variables, port["domain"]))
    return request, projections, content, holes


def matches_binding(core, emitted, issued):
    """Match the native tree against the independently checked, indexed expansion."""
    tag = core[0]
    if tag == "port":
        path = issued[core[1]]["path"]
        if path[0] == "local":
            return emitted == ["var", path[1]]
        # Peel the selectors off the native tree in reverse. The authority is
        # the path in the pinned hole-ports document, independent of emission.
        for selector in reversed(path[1:]):
            if not (type(emitted) is list and len(emitted) == 3 and emitted[0] == "get"
                    and emitted[2] == ["const", selector]):
                return False
            emitted = emitted[1]
        return emitted == ["var", path[0]]
    if tag == "Int":
        return (type(emitted) is list and len(emitted) == 2 and emitted[0] == "const"
                and type(emitted[1]) is int and emitted[1] == int(core[1]))
    return (type(emitted) is list and len(emitted) == len(core) and emitted[0] == tag
            and all(matches_binding(child, actual, issued) for child, actual in zip(core[1:], emitted[1:])))


def joint(task, language, directory, limits):
    directory.mkdir()
    template, projections, content, issued_holes = task["_joint"]
    request = deepcopy(template)
    decoder = request["decoder"]
    for name, data in content.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_bytes(path, data)
    kinds = [port["domain"]["kind"] for port in task["ports"]]
    count, lowerings = 1, {}
    for hole, ports in sorted(projections.items()):
        sizes = {i: (cards.expression_nodes({"expression": p}), 1 if p[0] == "var" else 3)
                 for i, p in enumerate(ports)}
        emitted, mapping = [], []
        for rank, node in enumerate(terms(language, kinds, limits["roots"]), 1):
            core = expand(node, language, limits["expanded_nodes"], limits["expanded_depth"], sizes)
            expression = native_expr(core, ports)
            emitted.append({"text": f"term-{rank}-{digest(canonical(expression))}", "expression": expression})
            mapping.append({"rank": rank, "surface": node, "core": core})
        require(bool(emitted), "empty generated joint menu", "outside-profile")
        count *= len(emitted)
        if count > limits["roots"] or count > request["fold_allowance"]["value"]:
            raise Stopped("raw joint grammar product exceeds allocation")
        decoder["menus"][hole] = emitted
        lowerings[hole] = mapping
    # Check the final menu under its issued hole ID, before sending it to the judge.
    for hole, issued in issued_holes.items():
        menu = decoder["menus"][hole]
        mapping = lowerings[hole]
        require(len(menu) == len(mapping), f"joint menu length differs at hole {hole}", "trusted-disagreement")
        for row, entry in zip(mapping, menu):
            require(matches_binding(row["core"], entry["expression"], issued),
                    f"joint port binding differs at hole {hole}, rank {row['rank']}", "trusted-disagreement")
    path = directory / "language-request.json"
    publish(path, request)
    publish(directory / "lowering.json", {"schema": "zal/language-lowering/1", "menus": lowerings})
    try:
        plan = shift_joint.plan_path(path)
        publish(directory / "plan.json", plan)
        result = shift_joint.search_path(path, out=directory / "judge")
    except (ValueError, OSError) as error:
        raise Refusal(str(error), "outside-profile") from error
    status = result["status"]
    replay = any(r["status"] == "Found" and r["agrees"] for r in result["replays"])
    return {"task": task["id"], "status": {"Found": "found" if replay else "unknown",
                                          "Refuted": "certified-empty", "Unknown": "unknown"}[status],
            "scope": result["scope"], "evaluation": result["evaluation"],
            "cost": result["judge_calls"], "plan": plan, "replays": result["replays"]}
